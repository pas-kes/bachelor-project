#!/usr/bin/env python3
"""A/B benchmark of QLever builds on a small data set.

Every round and every build (the order alternates A B, B A, ...): a fresh
index (time, CPU, peak memory, sizes), a fresh server without cache (load
time, peak memory) and all queries (client and server time). The report has
the ratios to the first build. Output: measurements.csv, summary.csv,
report.txt and context.json.
"""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

import common as c


def run_round(target, rnd, position, args, queries, workdir, m):
    label, binary_dir = target
    base = workdir / label / f"round{rnd}"
    (base / "logs").mkdir(parents=True, exist_ok=True)
    (base / "index").mkdir(exist_ok=True)
    prefix = base / "index" / "data"

    wall, cpu, rss = c.build_index(binary_dir, prefix, args.nt_file,
                                   args.settings_file,
                                   base / "logs" / "index_build.log")
    m.add_index(label, rnd, position, wall, cpu, rss, prefix)

    proc, load = c.start_server(binary_dir, prefix, args.port, args.memory,
                                base / "logs" / "server.log", args.server_arg)
    m.add(label, rnd, position, "load_wall", load, "s")
    try:
        c.measure_queries(m, label, rnd, position, args.port, queries,
                          args.warmup, args.reps)
    finally:
        m.add(label, rnd, position, "server_peak_rss",
              c.stop_server(proc) / 2**20, "MiB")


def summarize_only(out_dir):
    context = json.load(open(out_dir / "context.json"))
    with open(out_dir / "measurements.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    labels = context["labels"]
    print(c.format_report(c.summarize(rows, labels), labels, context))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", action="append", default=[],
                        metavar="LABEL=BINARY_DIR",
                        help="a build, the first one is the baseline")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--port", type=int, default=9099)
    parser.add_argument("--memory", default="2GB",
                        help="memory of the server for queries")
    parser.add_argument("--server-arg", action="append", default=[],
                        help="extra argument for qlever-server")
    parser.add_argument("--nt-file",
                        default=c.BENCHMARKS / "dataset/scientists.nt")
    parser.add_argument("--settings-file",
                        default=c.SCRIPTS / "e2e-build-settings.json")
    parser.add_argument("--queries-json",
                        default=c.SCRIPTS / "queries_no_text.json")
    parser.add_argument("--max-queries", type=int, default=None)
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--workdir", default=None,
                        help="indexes and logs (default: <out-dir>/work)")
    parser.add_argument("--summarize-only", metavar="OUT_DIR", default=None,
                        help="print the report of an old run again")
    args = parser.parse_args()

    if args.summarize_only:
        summarize_only(Path(args.summarize_only))
        return
    targets = c.parse_targets(args.target, parser)
    out_dir = Path(args.out_dir or c.BENCHMARKS / "end-to-end" / "runs" /
                   datetime.now().strftime("ab_%Y%m%d_%H%M%S"))
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(args.workdir) if args.workdir else out_dir / "work"
    queries = json.load(open(args.queries_json))[:args.max_queries]

    labels = [label for label, _ in targets]
    context = c.base_context(args, labels)
    context["inputs"] = {"nt_sha256": c.sha256(args.nt_file),
                         "queries_sha256": c.sha256(args.queries_json),
                         "settings_sha256": c.sha256(args.settings_file),
                         "num_queries": len(queries)}
    context["binaries"] = c.binaries_context(targets)
    json.dump(context, open(out_dir / "context.json", "w"), indent=2)

    m = c.Measurements()
    for rnd in range(args.rounds):
        for position, target in enumerate(c.alternating(targets, rnd)):
            c.say(f"round {rnd + 1}/{args.rounds}: {target[0]}")
            run_round(target, rnd, position, args, queries, workdir, m)
            m.write(out_dir / "measurements.csv")
    c.write_report(out_dir, m.rows, labels, context)


if __name__ == "__main__":
    main()
