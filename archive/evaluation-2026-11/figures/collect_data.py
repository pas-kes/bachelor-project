#!/usr/bin/env python3
"""Collect the numbers of the figures into small CSV files in `data/`.

The figures only read these CSV files, so every number in a figure goes back
to a file here and every file to a run directory in `benchmarks/`. Run it
after a new measurement, then `make_figures.py`. The runs of 2026-11-19 and
2026-11-20 are not in `benchmarks/` any more, so for now the CSV files in
`data/` are the source of the figures. `data/prs.csv` is written by hand.
"""
import csv
import json
import math
import re
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
BENCHMARKS = HERE.parents[1] / "benchmarks"
TARGETS = {"A": "A-master-legacy", "B": "B-master-split",
           "C": "C-integration-legacy", "D": "D-integration-split"}


def run_dir(name):
    """Micro benchmarks are in `micro/runs/`, the rest in `end-to-end/runs/`."""
    kind = "micro" if name.startswith("micro_") else "end-to-end"
    return BENCHMARKS / kind / "runs" / name


def geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def write(name, header, rows):
    with open(DATA / name, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def micro_layout():
    """Geometric mean per benchmark of the 16 layout benchmarks."""
    text = (run_dir("micro_layout_2026-11-20") / "analysis-layout.md").read_text()
    rows = []
    for name, body in re.findall(r"## (\w+)Benchmark \(n=15\)(.*?)(?=\n## |\Z)",
                                 text, re.S):
        m = re.search(r"B/A=([\d.]+)\s+C/A=([\d.]+)\s+D/A=([\d.]+)\s+D/B=([\d.]+)",
                      body)
        rows.append([name, *m.groups()])
    write("micro_layout_geomean.csv", ["benchmark", "B/A", "C/A", "D/A", "D/B"],
          rows)


def end_to_end():
    """Geometric mean of the server time and the peak memory per data set."""
    runs = [("scientists", "ab_layout_nocache_2026-11-20"),
            ("Olympics", "ab_layout_olympics_nocache_2026-11-20"),
            ("DBLP part", "ab_layout_dblp_extended_2026-11-20")]
    rows = []
    for dataset, run in runs:
        summary = list(csv.DictReader(open(run_dir(run) / "summary.csv")))
        for key in "BCD":
            target = TARGETS[key]
            ratios = [float(r[target]) / float(r[TARGETS["A"]]) for r in summary
                      if r["metric"] == "query_server_compute"
                      and r[target] and r[TARGETS["A"]]
                      and float(r[TARGETS["A"]]) >= 1 and float(r[target]) > 0]
            rss = [float(r["ratio_" + target]) for r in summary
                   if r["metric"] == "server_peak_rss"][0]
            build_rss = [float(r["ratio_" + target]) for r in summary
                         if r["metric"] == "build_peak_rss"]
            rows.append([dataset, key, f"{geomean(ratios):.3f}", len(ratios),
                         f"{rss:.3f}",
                         f"{build_rss[0]:.3f}" if build_rss else ""])
    write("end_to_end.csv", ["dataset", "build", "compute_geomean", "queries",
                             "server_rss_ratio", "build_rss_ratio"], rows)


def dblp_per_query():
    """Server time per DBLP query relative to A (50 queries, no cache)."""
    summary = list(csv.DictReader(
        open(run_dir("ab_layout_dblp_extended_2026-11-20") / "summary.csv")))
    rows = []
    for r in summary:
        if r["metric"] != "query_server_compute" or not r[TARGETS["A"]]:
            continue
        a = float(r[TARGETS["A"]])
        if a < 1:
            continue

        def ratio(key):
            v = r[TARGETS[key]]
            return f"{float(v) / a:.3f}" if v and float(v) > 0 else ""
        rows.append([r["query"], f"{a:.1f}", ratio("B"), ratio("D")])
    write("dblp_per_query.csv", ["query", "A_ms", "B/A", "D/A"], rows)


def operations():
    """Time per operation summed over the DBLP queries (runtime information)."""
    profile = {k: json.load(open(run_dir("profile_ops_dblp_2026-11-20")
                                 / f"{TARGETS[k]}.json")) for k in "ABD"}
    queries = [q for q in profile["A"] if not q.startswith("__")]
    common = [q for q in queries if q in profile["B"]]
    ops = sorted({op for k in "ABD" for q in common for op in profile[k][q]
                  if not op.startswith("__")})
    rows = []
    total_diff = sum(profile["D"][q]["__total"] - profile["A"][q]["__total"]
                     for q in queries)
    for op in ops:
        sums = {k: sum(profile[k][q].get(op, 0) for q in common) for k in "ABD"}
        diff_all = sum(profile["D"][q].get(op, 0) - profile["A"][q].get(op, 0)
                       for q in queries)
        rows.append([op, sums["A"], sums["B"], sums["D"], round(diff_all, 1),
                     f"{diff_all / total_diff:.3f}"])
    rows.sort(key=lambda r: -float(r[4]))
    write("dblp_operations.csv",
          ["operation", "A_ms_49q", "B_ms_49q", "D_ms_49q", "D_minus_A_ms_50q",
           "share_of_difference"], rows)


def index_build():
    """Phases of the index build (median of three builds) and the peak
    footprint per phase (one traced build of A and D)."""
    builds = json.load(open(run_dir("eval_dblp_2026-11-20") / "builds.json"))
    phases = list(builds[TARGETS["A"]][0]["phases"])
    rows = [[phase] + [f"{statistics.median(b['phases'][phase] for b in builds[TARGETS[k]]):.2f}"
                       for k in "ABCD"] for phase in phases]
    write("index_build_phases.csv", ["phase", "A_s", "B_s", "C_s", "D_s"], rows)

    trace = {k: json.load(open(run_dir("memtrace_dblp_2026-11-20")
                               / f"fast-{TARGETS[k]}" / "fasttrace.json"))
             for k in "AD"}
    rows = [[phase, trace["A"][phase]["footprint"], trace["D"][phase]["footprint"]]
            for phase in phases]
    write("index_build_memory.csv", ["phase", "A_GB", "D_GB"], rows)


def memory():
    """Memory of B and D relative to A: the entry of a column, the peak of the
    server and the peak of the index build on the three data sets."""
    e2e = {(r["dataset"], r["build"]): r
           for r in csv.DictReader(open(DATA / "end_to_end.csv"))}
    builds = json.load(open(run_dir("eval_dblp_2026-11-20") / "builds.json"))

    def median_ratio(data, key, field):
        value = statistics.median(x[field] for x in data[TARGETS[key]])
        return value / statistics.median(x[field] for x in data[TARGETS["A"]])
    rows = [["IdTable column entry", 16 / 8, 9 / 8]]
    for dataset in ["scientists", "Olympics", "DBLP part"]:
        rows.append([f"server peak, {dataset}",
                     *(float(e2e[(dataset, k)]["server_rss_ratio"]) for k in "BD")])
    for dataset in ["scientists", "Olympics"]:
        rows.append([f"index build peak, {dataset}",
                     *(float(e2e[(dataset, k)]["build_rss_ratio"]) for k in "BD")])
    rows.append(["index build peak, DBLP part",
                 *(median_ratio(builds, k, "peak_rss") for k in "BD")])
    rows = [[r[0], f"{r[1]:.3f}", f"{r[2]:.3f}"] for r in rows]
    write("memory_ratios.csv", ["what", "B/A", "D/A"], rows)


def main():
    DATA.mkdir(exist_ok=True)
    micro_layout()
    end_to_end()
    dblp_per_query()
    operations()
    index_build()
    memory()


if __name__ == "__main__":
    main()
