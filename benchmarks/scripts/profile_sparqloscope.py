#!/usr/bin/env python3
"""perf profiles of Sparqloscope queries, in a throwaway container per build.

Uses the image and the index volume of a `sparqloscope_ab.py` run. Per query: one warm run, then the query repeated for about --seconds
under `perf record`, the runtime tree of QLever and the flat and inclusive
perf reports (with --callers also callers and annotate). Output per query in
<out-dir>/<query>/<build>-{tree.json,flat.txt,inclusive.txt}.
"""
import argparse
import json
import math
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

import common as c

TOKEN = "profile"
PERF = "P=$(ls /usr/lib/linux-tools/*/perf | head -1); cd /tmp && $P"


def sh(cmd, check=True):
    return subprocess.run(cmd, shell=True, check=check, text=True,
                          capture_output=True)


def http(port, params=None, data=None, timeout=600):
    url = f"http://localhost:{port}/"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, data=data)
    request.add_header("Accept", "application/qlever-results+json")
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return r.read()


def run_query(port, sparql):
    http(port, {"cmd": "clear-cache", "access-token": TOKEN})
    start = time.time()
    body = http(port, data=urllib.parse.urlencode({"query": sparql}).encode())
    return time.time() - start, json.loads(body)


def perf_report(name, args):
    return sh(f"docker exec -u 0 {name} bash -c '{PERF} {args} 2>/dev/null'",
              check=False).stdout


def start_container(name, image, volume, index, args):
    """Server container with perf installed, returns the pid of the server."""
    sh(f"docker rm -f {name}", check=False)
    sh(f"docker run --privileged -e QLEVER_DISABLE_KERNEL_BUG_WORKAROUND=1 "
       f"--memory={args.memory} --memory-swap={args.memory} --cpus={args.cpus} "
       f"-d -u $(id -u):$(id -g) -v {volume}:/index -p {args.port}:{args.port} "
       f"-w /index --name {name} --init --entrypoint bash {image} -c "
       f"'qlever-server -i {index} -j 8 -p {args.port} -m "
       f"{args.memory_for_queries} -c 1G -e 1G -k 200 -s 300s -a {TOKEN} "
       f"> /tmp/server-log.txt 2>&1'")
    sh(f"docker exec -u 0 {name} bash -c 'apt-get update -qq >/dev/null && "
       "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "
       "linux-tools-generic binutils >/dev/null 2>&1; "
       "echo -1 > /proc/sys/kernel/perf_event_paranoid'")
    for _ in range(600):
        try:
            http(args.port, {"cmd": "stats"})
            break
        except OSError:
            time.sleep(1)
    return sh(f"docker exec {name} pgrep -x qlever-server").stdout.split()[0]


def profile_query(name, pid, build, query, sparql, args):
    out = Path(args.out_dir) / query
    out.mkdir(parents=True, exist_ok=True)
    t, _ = run_query(args.port, sparql)  # warm run, fills the page cache
    reps = min(200, max(1, math.ceil(args.seconds / max(t, 0.01))))
    sh(f"docker exec -u 0 -d {name} bash -c '{PERF} record -e cpu-clock -F 199 "
       f"--call-graph dwarf,8192 -p {pid} -o /tmp/perf.data "
       f"> /tmp/perf.log 2>&1'")
    time.sleep(1.5)
    times, tree = [], None
    for _ in range(reps):
        t, tree = run_query(args.port, sparql)
        times.append(t)
    sh(f"docker exec -u 0 {name} pkill -INT -x perf", check=False)
    for _ in range(600):
        if sh(f"docker exec {name} pgrep -x perf", check=False).returncode:
            break
        time.sleep(0.5)
    (out / f"{build}-tree.json").write_text(json.dumps(
        {"time": tree.get("time"), "reps": reps, "client_times": times,
         "runtimeInformation": tree.get("runtimeInformation")}, indent=1))
    (out / f"{build}-flat.txt").write_text(perf_report(
        name, "report -i perf.data --stdio --no-children --sort symbol "
        "--percent-limit 1 -g none"))
    (out / f"{build}-inclusive.txt").write_text(perf_report(
        name, "report -i perf.data --stdio --children --sort symbol "
        "--percent-limit 5 -g none"))
    if args.callers:
        (out / f"{build}-callers.txt").write_text(perf_report(
            name, "report -i perf.data --stdio --no-children --sort symbol "
            "--percent-limit 2 -g caller,0.5,callee,function,percent "
            "--max-stack 12"))
        (out / f"{build}-annotate.txt").write_text(perf_report(
            name, "annotate -i perf.data --stdio | head -400"))
    return min(times), reps


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queries", required=True,
                        help="file with one query name per line")
    parser.add_argument("--benchmark", required=True,
                        help="Sparqloscope benchmark (`<dataset>.benchmark.tsv`)")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--build", action="append", default=[],
                        help="label of the benchmark run (default: legacy and "
                        "split)")
    parser.add_argument("--checkout",
                        default=Path.home() / "dev-builds/qlever/qlever",
                        help="checkout of the images, for their tag")
    parser.add_argument("--image", action="append", default=[],
                        metavar="BUILD=IMAGE", help="image instead of the tag "
                        "of --checkout")
    parser.add_argument("--data-dir-name", default="dblp-medium",
                        help="name of the data dir of the run (part of the "
                        "volume name)")
    parser.add_argument("--dataset", default="dblp")
    parser.add_argument("--seconds", type=float, default=3.0,
                        help="profiled time per query")
    parser.add_argument("--callers", action="store_true",
                        help="also the callers and the annotated assembly")
    parser.add_argument("--memory", default="14g")
    parser.add_argument("--cpus", default="4")
    parser.add_argument("--memory-for-queries", default="12G")
    parser.add_argument("--port", type=int, default=7099)
    args = parser.parse_args()

    queries = Path(args.queries).read_text().split()
    sparql = {}
    for line in Path(args.benchmark).read_text().splitlines():
        name, query = line.split("\t", 1)
        sparql[name.split(" [")[0]] = query
    images = dict(spec.split("=", 1) for spec in args.image)
    for build in args.build or ["legacy", "split"]:
        image = images.get(build, f"{c.image_tag(build, args.checkout)}-{build}")
        volume = f"qlsq-{args.data_dir_name}-{args.dataset}-{build}"
        name = f"qlprof-{build}"
        pid = start_container(name, image, volume, f"{args.dataset}-{build}",
                              args)
        for i, query in enumerate(queries, 1):
            try:
                t, reps = profile_query(name, pid, build, query, sparql[query],
                                        args)
                c.say(f"{build} {i}/{len(queries)} {query}: {t:.3f} s x{reps}")
            except Exception as e:
                out = Path(args.out_dir) / query
                out.mkdir(parents=True, exist_ok=True)
                (out / f"{build}-error.txt").write_text(repr(e))
                c.say(f"{build} {i}/{len(queries)} {query}: ERROR {e!r}")
                sh(f"docker exec -u 0 {name} pkill -INT -x perf", check=False)
        sh(f"docker rm -f {name}", check=False)


if __name__ == "__main__":
    main()
