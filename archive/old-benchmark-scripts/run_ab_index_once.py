#!/usr/bin/env python3
"""A/B benchmark for big data sets, every build builds its index only once.

Like `run_ab_benchmark.py`, but the index of every build is built and
measured once (or reused with --reuse-index). Then the query rounds run, each
on a fresh server, the order of the builds alternates. Same output files.
"""
import argparse
import json
from pathlib import Path

import common as c


def build_index(target, args, workdir, m):
    label, binary_dir = target
    base = workdir / label
    (base / "logs").mkdir(parents=True, exist_ok=True)
    (base / "index").mkdir(exist_ok=True)
    prefix = base / "index" / "data"
    if args.reuse_index and Path(f"{prefix}.meta-data.json").exists():
        m.add_sizes(label, 0, 0, c.index_sizes(prefix))
        return prefix
    wall, cpu, rss = c.build_index(binary_dir, prefix, args.nt_file,
                                   args.settings_file,
                                   base / "logs" / "index_build.log",
                                   args.index_memory)
    m.add_index(label, 0, 0, wall, cpu, rss, prefix)
    return prefix


def run_queries(target, prefix, rnd, position, args, queries, workdir, m):
    label, binary_dir = target
    proc, load = c.start_server(binary_dir, prefix, args.port, args.memory,
                                workdir / label / "logs" / f"server{rnd}.log",
                                args.server_arg)
    m.add(label, rnd, position, "load_wall", load, "s")
    try:
        c.measure_queries(m, label, rnd, position, args.port, queries,
                          args.warmup, args.reps)
    finally:
        m.add(label, rnd, position, "server_peak_rss",
              c.stop_server(proc) / 2**20, "MiB")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", action="append", default=[],
                        metavar="LABEL=BINARY_DIR",
                        help="a build, the first one is the baseline")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--port", type=int, default=9099)
    parser.add_argument("--memory", default="6GB",
                        help="memory of the server for queries")
    parser.add_argument("--index-memory", default="4G",
                        help="memory of the index build (-m of qlever-index)")
    parser.add_argument("--server-arg", action="append", default=[],
                        help="extra argument for qlever-server")
    parser.add_argument("--nt-file", required=True)
    parser.add_argument("--settings-file", required=True)
    parser.add_argument("--queries-json", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--workdir", default=None,
                        help="indexes and logs (default: <out-dir>/work)")
    parser.add_argument("--reuse-index", action="store_true",
                        help="use an existing index in the workdir")
    args = parser.parse_args()

    targets = c.parse_targets(args.target, parser)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(args.workdir) if args.workdir else out_dir / "work"
    queries = json.load(open(args.queries_json))

    labels = [label for label, _ in targets]
    context = c.base_context(args, labels)
    context["inputs"] = {"data_file": str(args.nt_file),
                         "queries_sha256": c.sha256(args.queries_json),
                         "settings_sha256": c.sha256(args.settings_file),
                         "num_queries": len(queries)}
    context["binaries"] = c.binaries_context(targets)
    json.dump(context, open(out_dir / "context.json", "w"), indent=2)

    m = c.Measurements()
    prefixes = {}
    for target in targets:
        c.say(f"index build: {target[0]}")
        prefixes[target[0]] = build_index(target, args, workdir, m)
        m.write(out_dir / "measurements.csv")
    for rnd in range(1, args.rounds + 1):
        for position, target in enumerate(c.alternating(targets, rnd - 1)):
            c.say(f"round {rnd}/{args.rounds}: {target[0]}")
            run_queries(target, prefixes[target[0]], rnd, position, args,
                        queries, workdir, m)
            m.write(out_dir / "measurements.csv")
    c.write_report(out_dir, m.rows, labels, context)


if __name__ == "__main__":
    main()
