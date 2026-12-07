#!/usr/bin/env python3
"""Memory over time of an index build (per phase) and of the server (per query).

Builds the index and samples its RSS every 50 ms, then starts a server on it
and runs every query once, with the peak RSS during the query and the RSS
after it. Output: `memtrace.json`.
"""
import argparse
import json
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import common as c


def rss(pid):
    out = c.run_text(["ps", "-o", "rss=", "-p", str(pid)])
    return int(out) * 1024 if out else 0


class Sampler(threading.Thread):
    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.samples, self.stop = pid, [], False

    def run(self):
        while not self.stop:
            self.samples.append((datetime.now(), rss(self.pid)))
            time.sleep(0.05)

    def peak(self, begin, end):
        return max([r for t, r in self.samples if begin <= t <= end] or [0])


def trace_index(args, out, prefix):
    log = out / "index.log"
    with open(log, "w") as f:
        proc = subprocess.Popen(
            [f"{args.binary_dir}/qlever-index", "-i", str(prefix), "-F", "ttl",
             "-f", str(args.input), "-s", str(args.settings_file), "-m",
             args.index_memory], stdout=f, stderr=subprocess.STDOUT)
        sampler = Sampler(proc.pid)
        sampler.start()
        proc.wait()
        sampler.stop = True
        sampler.join()
    starts = c.phase_starts(c.log_messages(log))
    peaks = {name: sampler.peak(begin, end) / 2**30
             for (name, begin), (_, end) in zip(starts, starts[1:])}
    return {"index_peak_by_phase_GB": peaks,
            "index_peak_GB": max(r for _, r in sampler.samples) / 2**30}


def trace_queries(args, out, prefix):
    queries = json.load(open(args.queries_json))
    proc, _ = c.start_server(args.binary_dir, prefix, args.port, args.memory,
                             out / "server.log")
    sampler = Sampler(proc.pid)
    sampler.start()
    time.sleep(0.3)
    result = {"server_after_load_GB": rss(proc.pid) / 2**30}
    per_query = {}
    try:
        for i, query in enumerate(queries):
            begin = datetime.now()
            r = c.run_query(args.port, query["sparql"])
            time.sleep(0.1)
            per_query[c.query_name(i, query)] = {
                "peak_GB": sampler.peak(begin, datetime.now()) / 2**30,
                "after_GB": rss(proc.pid) / 2**30, "ok": r.ok, "rows": r.rows}
    finally:
        sampler.stop = True
        sampler.join()
        c.stop_server(proc)
    result["server_per_query"] = per_query
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("label")
    parser.add_argument("binary_dir")
    parser.add_argument("out_dir")
    parser.add_argument("--input",
                        default=Path.home() / "dev-builds/data/dblp/dblp-100M.ttl")
    parser.add_argument("--settings-file",
                        default=c.SCRIPTS / "dblp-build-settings.json")
    parser.add_argument("--queries-json",
                        default=c.SCRIPTS / "queries_dblp_extended.json")
    parser.add_argument("--index-memory", default="4G")
    parser.add_argument("--memory", default="6GB")
    parser.add_argument("--port", type=int, default=9099)
    args = parser.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("data*"):
        old.unlink()
    prefix = out / "data"
    result = trace_index(args, out, prefix)
    result.update(trace_queries(args, out, prefix))
    json.dump(result, open(out / "memtrace.json", "w"), indent=1)

    print(f"{args.label}: index peak {result['index_peak_GB']:.2f} GB",
          {k: round(v, 2) for k, v in result["index_peak_by_phase_GB"].items()})
    print(f"{args.label}: server after load "
          f"{result['server_after_load_GB']:.2f} GB")
    top = sorted(result["server_per_query"].items(),
                 key=lambda kv: -kv[1]["peak_GB"])[:6]
    print(f"{args.label}: highest peaks",
          [(k, round(v["peak_GB"], 2), round(v["after_GB"], 2)) for k, v in top])


if __name__ == "__main__":
    main()
