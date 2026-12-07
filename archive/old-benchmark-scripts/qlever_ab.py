#!/usr/bin/env python3
"""A/B benchmark with QLever's `qlever` tool, natively or in Docker.

Every round and every build (the order alternates): `qlever index` (fresh
index), `qlever start` (load time), `qlever benchmark-queries` (cache cleared
before every query) and `qlever stop`. A target is a build dir (native) or a
QLever checkout (--container, the image is built from its `Dockerfile`, both
builds then run with the same limits). Same output files as
`run_ab_benchmark.py`.
"""
import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import common as c

DATASET = "scientists"


class Target:
    def __init__(self, label, path, container):
        self.label, self.path, self.container = label, Path(path), container
        self.image = None


# Images and checkouts (container mode)

def ensure_image(target, args, logs):
    c.check_checkout(target.path)
    target.image = c.image_tag(target.label, target.path)
    cmd = ["docker", "buildx", "build", "--builder", c.BUILDER, "--load",
           "--progress", "plain", "--build-arg", "RUN_TESTS=false", "-t",
           target.image, "-f", str(target.path / "Dockerfile"), str(target.path)]
    if args.dry_run:
        print(f"would build on {args.build_cpus} CPUs:", shlex.join(cmd))
        return
    if c.image_exists(target.image):
        print(f"image {target.image} exists, not rebuilding")
        return
    c.ensure_builder(args.build_cpus)
    log_path = logs / f"docker_build_{target.label}.log"
    c.say(f"building image {target.image} on {args.build_cpus} CPUs, "
          f"log {log_path}")
    start = time.perf_counter()
    with open(log_path, "w") as log:
        if subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT).returncode:
            sys.exit(f"docker build failed, see {log_path}")
    c.say(f"built {target.image} in {(time.perf_counter() - start) / 60:.1f} min")


def checkout(repo, ref, directory):
    """A full local clone (real `.git`) at `ref`."""
    if not directory.exists():
        subprocess.run(["git", "clone", "--local", "-q", str(repo),
                        str(directory)], check=True)
    subprocess.run(["git", "-C", str(directory), "checkout", "-q", ref],
                   check=True)


def qlever_command(target, sub_args, cwd, args):
    """The shell command for `qlever <sub_args>`. In container mode the
    `docker run` that `qlever --show` prints, with the resource limits."""
    if not target.container:
        return "qlever " + shlex.join(sub_args)
    result = subprocess.run(["qlever", sub_args[0], "--show", *sub_args[1:]],
                            cwd=cwd, capture_output=True, text=True)
    lines = [line for line in c.ansi_free(result.stdout + result.stderr)
             .splitlines() if line.strip() and not line.startswith("Command:")
             and "You passed the argument" not in line]
    cmd = "\n".join(lines)
    if args.cpus:
        cmd = cmd.replace("docker run", f"docker run --cpus={args.cpus}")
    if args.memory:
        cmd = cmd.replace("docker run", f"docker run --memory={args.memory} "
                          f"--memory-swap={args.memory}")
    return cmd


# One round of one build

def write_round_dir(base, target, args, settings_json, queries):
    """A fresh directory with Qleverfile, input and queries.tsv."""
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    # A copy, not a symlink: a container only sees the mounted directory.
    shutil.copy(args.nt_file, base / f"{DATASET}.nt")
    (base / "queries.tsv").write_text("".join(
        f"{c.query_name(i, q)}\t{' '.join(q['sparql'].split())}\n"
        for i, q in enumerate(queries)))
    if target.container:
        index_binary = server_binary = ""
        runtime = f"SYSTEM = docker\nIMAGE = {target.image}\n"
    else:
        index_binary = f"INDEX_BINARY = {target.path / 'qlever-index'}\n"
        server_binary = f"SERVER_BINARY = {target.path / 'qlever-server'}\n"
        runtime = "SYSTEM = native\n"
    (base / "Qleverfile").write_text(f"""[data]
NAME = {DATASET}
DESCRIPTION = Scientists benchmark
FORMAT = ttl

[index]
INPUT_FILES = {DATASET}.nt
CAT_INPUT_FILES = cat ${{INPUT_FILES}}
SETTINGS_JSON = {settings_json}
{index_binary}
[server]
PORT = {args.port}
{server_binary}MEMORY_FOR_QUERIES = {args.memory_for_queries}
CACHE_MAX_SIZE = 0B
NUM_THREADS = {args.threads}
TIMEOUT = 60s

[runtime]
{runtime}""")


class MemorySampler(threading.Thread):
    """Peak memory of the server (process or container) in MiB."""

    def __init__(self, target, port):
        super().__init__(daemon=True)
        self.target, self.port, self.peak, self.stop = target, port, 0.0, False

    def sample(self):
        if self.target.container:
            out = c.run_text(["docker", "stats", "--no-stream", "--format",
                              "{{.MemUsage}}", f"qlever.server.{DATASET}"])
            m = re.match(r"([0-9.]+)\s*([KMG]i?B)", out)
            if m:
                return float(m.group(1)) * {"K": 1 / 1024, "M": 1,
                                            "G": 1024}[m.group(2)[0]]
            return None
        pid = c.run_text(["lsof", "-ti", f"tcp:{self.port}",
                          "-sTCP:LISTEN"]).split()
        rss_kb = c.run_text(["ps", "-o", "rss=", "-p", pid[0]]) if pid else ""
        return float(rss_kb) / 1024 if rss_kb else None

    def run(self):
        while not self.stop:
            self.peak = max(self.peak, self.sample() or 0)
            time.sleep(0.3)


def add_queries(m, label, rnd, position, rep, results):
    for q in results:
        if q["error"] or q["client_s"] is None:
            continue
        m.add(label, rnd, position, "query_client", q["client_s"] * 1000, "ms",
              q["name"], rep, q["size"])
        if q["exec_ms"] is not None:
            m.add(label, rnd, position, "query_server_exec", q["exec_ms"], "ms",
                  q["name"], rep, q["size"])
        if q["plan_ms"] is not None:
            m.add(label, rnd, position, "query_server_planning", q["plan_ms"],
                  "ms", q["name"], rep, q["size"])


def run_round(target, rnd, position, args, queries, settings_json, workdir, m):
    label = target.label
    base = workdir / label / f"round{rnd}"
    logs = base.parent / f"logs_round{rnd}"
    logs.mkdir(parents=True, exist_ok=True)
    write_round_dir(base, target, args, settings_json, queries)
    if target.container:  # leftovers of a crashed run
        subprocess.run(["docker", "rm", "-f", f"qlever.server.{DATASET}",
                        f"qlever.index.{DATASET}"], capture_output=True)

    cmd = qlever_command(target, ["index", "--overwrite-existing"], base, args)
    wall, cpu, rss = c.run_measured(cmd, logs / "index.log", cwd=base)
    m.add(label, rnd, position, "build_wall", wall, "s")
    if not target.container:  # in a container these are the `docker` CLI's
        m.add(label, rnd, position, "build_cpu", cpu, "s")
        m.add(label, rnd, position, "build_peak_rss", rss / 2**20, "MiB")
    m.add_sizes(label, rnd, position, c.index_sizes(base / DATASET))

    cmd = qlever_command(target, ["start", "--no-warmup",
                                  "--kill-existing-with-same-port"], base, args)
    start = time.perf_counter()
    c.run_measured(cmd, logs / "start.log", cwd=base)
    c.wait_until_ready(args.port)
    m.add(label, rnd, position, "load_wall", time.perf_counter() - start, "s")
    sampler = MemorySampler(target, args.port)
    sampler.start()
    try:
        for run in range(args.warmup + args.reps):
            results_dir = base / f"results_{run}"
            with open(logs / f"benchmark_{run}.log", "w") as log:
                subprocess.run(
                    ["qlever", "benchmark-queries", "--queries-tsv",
                     "queries.tsv", "--clear-cache", "yes", "--accept",
                     "application/qlever-results+json",
                     "--max-results-output-file", "0", "--result-file",
                     f"{DATASET}.qlever", "--results-dir", str(results_dir)],
                    cwd=base, check=True, stdout=log, stderr=subprocess.STDOUT)
            if run >= args.warmup:
                add_queries(m, label, rnd, position, run - args.warmup,
                            c.read_results_yaml(
                                results_dir / f"{DATASET}.qlever.results.yaml"))
            shutil.rmtree(results_dir)
    finally:
        sampler.stop = True
        sampler.join()
        if sampler.peak:
            m.add(label, rnd, position, "server_peak_rss", sampler.peak, "MiB")
        subprocess.run(["qlever", "stop"], cwd=base, capture_output=True)
        if target.container:
            subprocess.run(["docker", "rm", "-f", f"qlever.server.{DATASET}"],
                           capture_output=True)
        time.sleep(0.3)


# Main

def make_targets(args, parser, workdir):
    targets = []
    for spec in args.checkout:  # usually the baseline, so first
        label, _, ref = spec.partition("=")
        repo = args.repo or next(
            (t.split("=", 1)[1] for t in args.target
             if (Path(t.split("=", 1)[1]) / ".git").is_dir()), None)
        if not args.container or not repo:
            parser.error("--checkout needs --container and a --repo")
        directory = workdir / f"src-{label}"
        if not args.dry_run:
            checkout(repo, ref, directory)
        targets.append(Target(label, directory, True))
    for spec in args.target:
        label, _, path = spec.partition("=")
        if not path or not Path(path).exists():
            parser.error(f"invalid target {spec!r}")
        if not args.container and not (Path(path) / "qlever-server").exists():
            parser.error(f"{path} has no qlever-server and qlever-index")
        targets.append(Target(label, path, args.container))
    if not targets or len({t.label for t in targets}) != len(targets):
        parser.error("give at least one target, labels have to be unique")
    return targets


def dry_run(target, args, settings_json, queries, workdir):
    base = workdir / "dry_run"
    write_round_dir(base, target, args, settings_json, queries)
    for sub in (["index", "--overwrite-existing"], ["start", "--no-warmup"]):
        print(f"\n[{target.label}] qlever {sub[0]}:\n"
              + qlever_command(target, sub, base, args))
    print(f"\nQleverfile and files in {base}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", action="append", default=[],
                        metavar="LABEL=PATH",
                        help="build dir (native) or checkout (--container), "
                        "the first target is the baseline")
    parser.add_argument("--container", action="store_true",
                        help="run in containers built from the Dockerfile")
    parser.add_argument("--checkout", action="append", default=[],
                        metavar="LABEL=GIT_REF",
                        help="container: clone --repo at this ref as a target")
    parser.add_argument("--repo", default=None,
                        help="repository for --checkout (default: the first "
                        "--target that is a git checkout)")
    parser.add_argument("--cpus", default=None, help="container: CPU limit")
    parser.add_argument("--memory", default=None,
                        help="container: memory limit, no swap")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--memory-for-queries", default="2G")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--port", type=int, default=9199)
    parser.add_argument("--max-queries", type=int, default=None)
    parser.add_argument("--nt-file",
                        default=c.BENCHMARKS / "dataset/scientists.nt")
    parser.add_argument("--settings-file",
                        default=c.SCRIPTS / "e2e-build-settings.json")
    parser.add_argument("--queries-json",
                        default=c.SCRIPTS / "queries_no_text.json")
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--workdir", default=None,
                        help="round dirs and checkouts (default: "
                        "<out-dir>/work)")
    parser.add_argument("--build-cpus", type=int, default=2,
                        help="container: CPUs of the image build")
    parser.add_argument("--build-only", action="store_true",
                        help="container: only build the images")
    parser.add_argument("--dry-run", action="store_true",
                        help="only show what would be built and run")
    args = parser.parse_args()

    out_dir = Path(args.out_dir or c.BENCHMARKS / "end-to-end" / "runs" /
                   datetime.now().strftime("qab_%Y%m%d_%H%M%S"))
    workdir = Path(args.workdir) if args.workdir else out_dir / "work"
    workdir.mkdir(parents=True, exist_ok=True)
    targets = make_targets(args, parser, workdir)
    if args.container and not args.dry_run and not c.docker_ok():
        sys.exit("The Docker daemon is not running (start Docker Desktop).")

    queries = json.load(open(args.queries_json))[:args.max_queries]
    settings_json = json.dumps(json.load(open(args.settings_file)))
    logs = workdir / "docker_logs"
    logs.mkdir(exist_ok=True)
    if args.container:
        for target in targets:
            ensure_image(target, args, logs)
    if args.build_only:
        return
    if args.dry_run:
        dry_run(targets[0], args, settings_json, queries, workdir)
        return

    labels = [t.label for t in targets]
    context = c.base_context(args, labels)
    context.update({
        "mode": "container" if args.container else "native",
        "limits": {"cpus": args.cpus, "memory": args.memory,
                   "threads": args.threads},
        "qlever_cli": c.run_text(["qlever", "--version"]),
        "inputs": {"nt_sha256": c.sha256(args.nt_file),
                   "queries_sha256": c.sha256(args.queries_json),
                   "settings_sha256": c.sha256(args.settings_file),
                   "num_queries": len(queries)},
        "targets": {t.label: {"image": t.image} if t.container else
                    {"server_sha256": c.sha256(t.path / "qlever-server")}
                    for t in targets}})
    json.dump(context, open(out_dir / "context.json", "w"), indent=2)

    m = c.Measurements()
    for rnd in range(args.rounds):
        for position, target in enumerate(c.alternating(targets, rnd)):
            c.say(f"round {rnd + 1}/{args.rounds}: {target.label}")
            run_round(target, rnd, position, args, queries, settings_json,
                      workdir, m)
            m.write(out_dir / "measurements.csv")
    c.write_report(out_dir, m.rows, labels, context)


if __name__ == "__main__":
    main()
