#!/usr/bin/env python3
"""Layout evaluation in the form of Hannah's Wikidata table.

Every build builds its index --builds times (the order alternates), the time
of every phase comes from the log of `qlever-index`. Then every build runs
all queries --runs times, each time on a fresh server, each query once. The
report has the median per build, the ratio to the first build and a check of
the result sizes and the number of triples. Output: builds.json, runs.json,
report.md and context.json.
"""
import argparse
import json
import statistics
from pathlib import Path

import common as c


def build_index(label, binary_dir, args, workdir, build):
    base = workdir / label
    (base / "logs").mkdir(parents=True, exist_ok=True)
    (base / "index").mkdir(exist_ok=True)
    for old in (base / "index").glob("data*"):
        old.unlink()
    prefix = base / "index" / "data"
    log = base / "logs" / f"index_build{build}.log"
    wall, cpu, rss = c.build_index(binary_dir, prefix, args.nt_file,
                                   args.settings_file, log, args.index_memory)
    phases, triples = c.parse_build_log(log)
    return {"wall": wall, "cpu": cpu, "peak_rss": rss, "phases": phases,
            "triples": triples,
            "index_size": c.index_sizes(prefix)["total"]}, prefix


def run_queries(label, binary_dir, prefix, args, queries, workdir, run):
    proc, load = c.start_server(binary_dir, prefix, args.port, args.memory,
                                workdir / label / "logs" / f"server{run}.log",
                                args.server_arg)
    times, rows = {}, {}
    try:
        for number, query in enumerate(queries):
            name = c.query_name(number, query)
            r = c.run_query(args.port, query["sparql"])
            times[name] = r.client_ms if r.ok else None
            rows[name] = r.rows if r.ok else None
    finally:
        rss = c.stop_server(proc)
    return {"load": load, "times": times, "rows": rows, "peak_rss": rss}


def fmt_seconds(s):
    return f"{int(s // 60)}:{s % 60:04.1f} min" if s >= 60 else f"{s:.2f} s"


def fmt_gb(digits):
    return lambda v: f"{v:.{digits}f} GB"


def make_report(builds, runs, labels, queries):
    med = statistics.median
    names = [c.query_name(i, q) for i, q in enumerate(queries)]
    # A query that failed anywhere is left out of the totals of all builds.
    failed = sorted({n for l in labels for r in runs[l] for n in names
                     if r["times"][n] is None})
    common = [n for n in names if n not in failed]
    first_ten = [n for n in names[:10] if n not in failed]

    rows = [("Index build, total",
             {l: med(b["wall"] for b in builds[l]) for l in labels},
             fmt_seconds)]
    for phase, _, _ in c.PHASES[:-1]:
        rows.append((phase, {l: med(b["phases"][phase] for b in builds[l])
                             for l in labels}, fmt_seconds))
    rows.append(("Peak memory of qlever-index",
                 {l: med(b["peak_rss"] for b in builds[l]) / 2**30
                  for l in labels}, fmt_gb(2)))
    rows.append(("Index size",
                 {l: builds[l][-1]["index_size"] / 2**30 for l in labels},
                 fmt_gb(3)))
    for title, subset in [(f"{len(common)} queries, total of each run", common),
                          ("First ten queries, total of each run", first_ten)]:
        rows.append((title, {l: [sum(r["times"][n] for n in subset) / 1000
                                 for r in runs[l]] for l in labels}, None))
    rows.append(("Peak memory of qlever-server",
                 {l: med(r["peak_rss"] for r in runs[l]) / 2**30
                  for l in labels}, fmt_gb(2)))

    base = labels[0]
    lines = ["| | " + " | ".join(labels) + " | "
             + " | ".join(f"{l}/{base}" for l in labels[1:]) + " |",
             "|" + "---|" * (2 * len(labels))]
    for name, values, formatter in rows:
        if formatter is None:  # totals per run, ratio of the medians
            cells = [" / ".join(f"{v:.2f}" for v in values[l]) + " s"
                     for l in labels]
            values = {l: med(values[l]) for l in labels}
        else:
            cells = [formatter(values[l]) for l in labels]
        ratios = [f"{values[l] / values[base]:.2f}" for l in labels[1:]]
        lines.append(f"| {name} | " + " | ".join(cells + ratios) + " |")

    triples = {l: sorted({b["triples"] for b in builds[l]}) for l in labels}
    sizes = {l: [[r["rows"][n] for n in common] for r in runs[l]]
             for l in labels}
    reference = sizes[base][0]
    differing = [n for i, n in enumerate(common)
                 if any(s[i] != reference[i] for l in labels for s in sizes[l])]
    failed_by = [f"{n} ({', '.join(l for l in labels if any(r['times'][n] is None for r in runs[l]))})"
                 for n in failed]
    lines += ["",
              "Triples (SPO): " + ", ".join(f"{l} {t}" for l, t in triples.items()),
              "Queries with different result sizes: "
              + (", ".join(differing) or "none"),
              "Queries left out because they failed: "
              + (", ".join(failed_by) or "none")]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", action="append", default=[],
                        metavar="LABEL=BINARY_DIR",
                        help="a build, the first one is the baseline")
    parser.add_argument("--builds", type=int, default=3)
    parser.add_argument("--runs", type=int, default=3)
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
    args = parser.parse_args()

    targets = c.parse_targets(args.target, parser)
    labels = [label for label, _ in targets]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(args.workdir) if args.workdir else out_dir / "work"
    queries = json.load(open(args.queries_json))
    context = c.base_context(args, labels)
    context["binaries"] = c.binaries_context(targets)
    json.dump(context, open(out_dir / "context.json", "w"), indent=2)

    builds, prefixes = {l: [] for l in labels}, {}
    for build in range(1, args.builds + 1):
        for label, directory in c.alternating(targets, build - 1):
            c.say(f"index build {build}/{args.builds}: {label}")
            result, prefixes[label] = build_index(label, directory, args,
                                                  workdir, build)
            builds[label].append(result)
            json.dump(builds, open(out_dir / "builds.json", "w"), indent=2)

    runs = {l: [] for l in labels}
    for run in range(1, args.runs + 1):
        for label, directory in c.alternating(targets, run - 1):
            c.say(f"query run {run}/{args.runs}: {label}")
            runs[label].append(run_queries(label, directory, prefixes[label],
                                           args, queries, workdir, run))
            json.dump(runs, open(out_dir / "runs.json", "w"), indent=2)

    report = make_report(builds, runs, labels, queries)
    (out_dir / "report.md").write_text(report + "\n")
    print(f"\n{report}")


if __name__ == "__main__":
    main()
