#!/usr/bin/env python3
"""Index build and memory of a run of sparqloscope_ab.py, in the rows of
Hannah's table.

Per build: the time of every phase of the index build, the peak memory of
`qlever-index`, the size of the index, the time of all queries and the peak
memory of `qlever-server` in every round, and the memory of the server per
query. Everything comes from the logs that QLever writes into the index
volume (index log, `*.resource-usage-log.tsv` with one sample per second for
the index build and every 2 s for the server, `*.metrics-log.jsonl` with the
start and end of every query) and from the RSS samples every 50 ms that
sparqloscope_ab.py writes since 2026-12-07 (`raw/*.rss.tsv`). For older runs
the memory per query comes from the 2 s samples.

Writes resources.md, resources.json and resources_per_query.csv into the run
directory. The logs are copied to `raw/logs_<label>/` once, after that the
run can be evaluated again without Docker.

Usage: resources.py <run dir> [<run dir> ...] [--output <file.md>]
"""
import argparse
import csv
import io
import json
import re
import statistics
import subprocess
import tarfile
from datetime import datetime
from pathlib import Path

import common as c

# The phases of the index build, each starts with the first line that matches
# (the last one for `PSO + POS`, the internal permutations have the same line)
# and ends where the next one starts.
PHASES = [("Parsing", r"QLever index builder", False),
          ("Vocabulary merge", r"Merging partial vocabularies \.\.\.", False),
          ("Local to global IDs", r"Converting triples from local IDs", False),
          ("SPO + SOP", r"Creating permutations SPO and SOP", False),
          ("OSP + OPS", r"Creating permutations OSP and OPS", False),
          ("Internal PSO + POS", r"to the POS and PSO permutation for the "
           r"internal", False),
          ("PSO + POS", r"Creating permutations PSO and POS", True)]
END = r"Index build completed"
LINE_TIME = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) - ")
GB = 1e9
TOP_QUERIES = 20


# Reading the logs

def fetch_logs(name, volume, dest):
    """The logs of index `name` in `dest` (copied from the volume if they are
    not there yet) and the sizes of all files of the volume."""
    if not (dest / "sizes.txt").exists():
        dest.mkdir(parents=True, exist_ok=True)
        files = [f"{name}.index-log.txt", f"{name}.index.resource-usage-log.tsv",
                 f"{name}.server.resource-usage-log.tsv",
                 f"{name}.metrics-log.jsonl"]
        script = ("mkdir /tmp/out && cd /index && stat -c '%n %s' * > "
                  "/tmp/out/sizes.txt && for f in " + " ".join(files)
                  + "; do [ -f $f ] && cp $f /tmp/out/; done; "
                  "tar -cf - -C /tmp/out .")
        out = subprocess.run(["docker", "run", "--rm", "-v", f"{volume}:/index",
                              "--entrypoint", "sh", "alpine", "-c", script],
                             capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(out)) as tar:
            tar.extractall(dest, filter="data")
    sizes = {}
    for line in (dest / "sizes.txt").read_text().splitlines():
        file, _, size = line.rpartition(" ")
        sizes[file] = int(size)
    return sizes


def index_phases(log_text):
    """Seconds per phase of the last build in the index log, its start, and
    the seconds from the start to the start of every phase."""
    lines = log_text.splitlines()
    starts = [i for i, line in enumerate(lines) if "QLever index builder" in line]
    lines = lines[starts[-1]:] if starts else lines

    def time_of(pattern, last=False):
        hits = [line for line in lines if re.search(pattern, line)]
        if not hits:
            return None
        match = LINE_TIME.match(hits[-1] if last else hits[0])
        return datetime.fromisoformat(match.group(1)) if match else None

    marks = [(name, time_of(pattern, last)) for name, pattern, last in PHASES]
    end = time_of(END)
    phases = {}
    for i, (name, start) in enumerate(marks):
        following = [t for _, t in marks[i + 1:] if t] + [end]
        stop = following[0] if following[0] else None
        phases[name] = (stop - start).total_seconds() if start and stop else None
    first = marks[0][1]
    phases["total"] = (end - first).total_seconds() if first and end else None
    offsets = [(name, (start - first).total_seconds()) for name, start in marks
               if start and first]
    return phases, first, offsets


def peak_phase(rows, offsets):
    """The phase in which the index build had its peak RSS (the resource log
    counts the seconds from the same start as the index log)."""
    if not rows or not offsets:
        return None
    _, _, elapsed = max(rows, key=lambda row: row[1])
    names = [name for name, offset in offsets if offset <= elapsed]
    return names[-1] if names else offsets[0][0]


def resource_rows(path):
    """(timestamp in ms, RSS in bytes, elapsed s) of a resource-usage log."""
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text().splitlines():
        cells = line.split("\t")
        try:
            rows.append((int(cells[1]), int(cells[2]), float(cells[0])))
        except (ValueError, IndexError):
            continue
    return rows


def rss_samples(path):
    """(timestamp in ms, RSS in bytes) of the samples of `sparqloscope_ab.py`
    (microseconds and kB per line)."""
    out = []
    for line in path.read_text().splitlines():
        cells = line.split()
        if len(cells) == 2 and cells[0].isdigit() and cells[1].isdigit():
            out.append((int(cells[0]) // 1000, int(cells[1]) * 1024))
    return out


def metric_queries(path):
    """(start ms, end ms, query, ok) of every query in the metrics log."""
    if not path.exists():
        return []
    starts, out = {}, []
    for line in path.read_text().splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type", "query") != "query" and event["event"] == "start":
            continue
        if event["event"] == "start":
            starts[event["qid"]] = event
        elif event["event"] == "end" and event["qid"] in starts:
            start = starts.pop(event["qid"])
            out.append((start["ts-ms"], event["ts-ms"], start.get("query", ""),
                        event.get("status") == "ok"))
    return sorted(out)


def normalized(query):
    query = re.sub(r"PREFIX\s+\S*:\s*<[^>]*>", " ", query or "")
    return " ".join(query.split())


# One run

def round_windows(run_dir, context, dataset):
    """Label, round, result file and start and end in ms of every round."""
    rounds = []
    for state in context["rounds_state"]:
        file = (run_dir / "raw" /
                f"{dataset}.{state['target']}-r{state['round']}.results.yaml")
        rounds.append({"label": state["target"], "round": state["round"],
                       "file": file, "start_ms": state["start_ms"],
                       "end_ms": state["end_ms"]})
    return rounds


def peak_in(samples, start, end, fallback):
    inside = [rss for ts, rss in samples if start <= ts <= end]
    if inside:
        return max(inside)
    if fallback:
        before = [rss for ts, rss in samples if ts <= end]
        return before[-1] if before else None
    return None


def analyze_run(run_dir):
    context = json.loads((run_dir / "context.json").read_text())
    dataset = Path(context["benchmark"]).name.split(".")[0]
    labels = list(context["targets"])
    rounds = round_windows(run_dir, context, dataset)
    builds = {}
    for label in labels:
        target = context["targets"][label]
        name = f"{dataset}-{label}"
        logs = run_dir / "raw" / f"logs_{label}"
        sizes = fetch_logs(name, target["volume"], logs)
        index_files = re.compile(rf"^{re.escape(name)}\.(index\.|internal\.index"
                                 r"\.|vocabulary\.|meta-data\.json$)")
        log = logs / f"{name}.index-log.txt"
        phases, built, offsets = (index_phases(log.read_text()) if log.exists()
                                  else ({}, None, []))
        index_rows = resource_rows(logs / f"{name}.index.resource-usage-log.tsv")
        server_rows = resource_rows(logs / f"{name}.server.resource-usage-log.tsv")
        queries = metric_queries(logs / f"{name}.metrics-log.jsonl")
        per_round, per_query = [], {}
        for r in [r for r in rounds if r["label"] == label]:
            results = c.read_results_yaml(r["file"])
            rss_file = r["file"].with_name(r["file"].name.replace(
                ".results.yaml", ".rss.tsv"))
            fine = rss_file.exists()
            samples = rss_samples(rss_file) if fine else [
                (ts, rss) for ts, rss, _ in server_rows]
            window = [q for q in queries
                      if r["start_ms"] <= q[0] <= r["end_ms"]]
            by_text = {}
            for q in window:
                by_text.setdefault(normalized(q[2]), []).append(q)
            for i, result in enumerate(results):
                hits = by_text.get(normalized(result.get("query")))
                q = hits.pop(0) if hits else (
                    window[i] if len(window) == len(results) else None)
                if q:
                    per_query.setdefault(result["name"], []).append(
                        peak_in(samples, q[0], q[1], fine))
            ok = [q["client_s"] for q in results if q["client_s"] is not None
                  and q["size"] is not None]
            per_round.append({
                "round": r["round"], "queries_s": sum(ok),
                "failed": len(results) - len(ok),
                "server_peak": peak_in(samples, r["start_ms"], r["end_ms"],
                                       False),
                "fine": fine})
        builds[label] = {
            "build": target.get("build", ""),
            "index_built": f"{built:%Y-%m-%d %H:%M}" if built else None,
            "phases": phases,
            "index_peak": max(r[1] for r in index_rows) if index_rows else None,
            "index_peak_phase": peak_phase(index_rows, offsets),
            "index_size": sum(s for f, s in sizes.items()
                              if index_files.match(f)) or None,
            "rounds": per_round, "per_query": per_query}
    return {"run": run_dir.name, "dataset": dataset, "labels": labels,
            "data_dir": Path(context["data_dir"]).name, "builds": builds}


# Output

def duration(seconds):
    if seconds is None:
        return "?"
    if seconds < 60:
        return f"{seconds:.1f} s"
    seconds = round(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02} h"
    if seconds >= 60:
        return f"{seconds // 60}:{seconds % 60:02} min"
    return f"{seconds} s"


def gigabytes(value):
    return f"{value / GB:.2f} GB" if value else "?"


def ratio(new, old, digits=2):
    return f"{new / old:.{digits}f}" if new and old else ""


def run_table(result):
    labels, builds = result["labels"], result["builds"]
    ref = builds[labels[0]]
    head = ["", *labels, *[f"{label}/{labels[0]}" for label in labels[1:]]]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]

    def row(title, values, show, digits=2):
        cells = [show(v) for v in values]
        cells += [ratio(v, values[0], digits) for v in values[1:]]
        lines.append("| " + " | ".join([title, *cells]) + " |")

    row("Index build, total", [builds[l]["phases"].get("total") for l in labels],
        duration)
    for name, _, _ in PHASES:
        row(name, [builds[l]["phases"].get(name) for l in labels], duration)
    row("Peak memory of qlever-index", [builds[l]["index_peak"] for l in labels],
        gigabytes)
    lines.append("| " + " | ".join(
        ["Phase of the peak", *[builds[l]["index_peak_phase"] or "?"
                                for l in labels], *[""] * (len(labels) - 1)])
        + " |")
    row("Index size", [builds[l]["index_size"] for l in labels], gigabytes, 3)
    totals = [[r["queries_s"] for r in builds[l]["rounds"]] for l in labels]
    cells = [" / ".join(f"{t:.1f}" for t in ts) + " s" for ts in totals]
    sums = [sum(ts) for ts in totals]
    cells += [ratio(s, sums[0]) for s in sums[1:]]
    lines.append("| " + " | ".join(["Queries, total of each round", *cells])
                 + " |")
    peaks = [[r["server_peak"] for r in builds[l]["rounds"]] for l in labels]
    cells = [" / ".join(f"{p / GB:.2f}" if p else "?" for p in ps) + " GB"
             for ps in peaks]
    maxima = [max([p for p in ps if p] or [0]) for ps in peaks]
    cells += [ratio(m, maxima[0]) for m in maxima[1:]]
    lines.append("| " + " | ".join(["Peak memory of qlever-server, each round",
                                    *cells]) + " |")
    notes = [f"{l}: {builds[l]['build']}, index built "
             f"{builds[l]['index_built'] or '?'}" for l in labels]
    failed = [f"{l} {sum(r['failed'] for r in builds[l]['rounds'])}"
              for l in labels if any(r["failed"] for r in builds[l]["rounds"])]
    if failed:
        notes.append("failed queries summed over the rounds, not in the totals: "
                     + ", ".join(failed))
    return "\n".join(lines) + "\n\n" + "; ".join(notes) + "\n"


def per_query_rows(result):
    labels, builds = result["labels"], result["builds"]
    names = list(builds[labels[0]]["per_query"])
    rows = []
    for name in names:
        values = []
        for label in labels:
            peaks = [p for p in builds[label]["per_query"].get(name, []) if p]
            values.append(statistics.median(peaks) if peaks else None)
        rows.append((name, values))
    return rows


def query_table(result):
    labels = result["labels"]
    fine = all(r["fine"] for b in result["builds"].values() for r in b["rounds"])
    rows = [r for r in per_query_rows(result) if all(r[1])]
    if not rows:
        return ("Memory per query: no query took long enough to get a sample "
                "of the resource log of the server (every 2 s) in every "
                "build.\n")
    rows.sort(key=lambda r: -max(r[1]))
    head = ["Query", *labels, *[f"{label}/{labels[0]}" for label in labels[1:]]]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name, values in rows[:TOP_QUERIES]:
        lines.append("| " + " | ".join(
            [name.split(" [")[0], *[f"{v / GB:.2f}" for v in values],
             *[ratio(v, values[0]) for v in values[1:]]]) + " |")
    source = ("RSS every 50 ms" if fine else
              "resource log of the server, one sample every 2 s, only queries "
              "with a sample in every build")
    return (f"Peak memory of qlever-server during the query in GB, median over "
            f"the rounds, the {min(TOP_QUERIES, len(rows))} largest of "
            f"{len(rows)} queries ({source}):\n\n" + "\n".join(lines) + "\n")


def write_run(result, run_dir):
    (run_dir / "resources.json").write_text(json.dumps(result, indent=2,
                                                       default=str))
    labels = result["labels"]
    with open(run_dir / "resources_per_query.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["query", *[f"{l}_peak_rss_bytes" for l in labels]])
        for name, values in per_query_rows(result):
            writer.writerow([name, *[f"{v:.0f}" if v else "" for v in values]])
    text = section(result)
    (run_dir / "resources.md").write_text(text)
    return text


def section(result):
    return (f"## {result['data_dir'] or result['dataset']}, run "
            f"`{result['run']}`\n\n"
            + run_table(result) + "\n" + query_table(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runs", nargs="+", help="run dirs of sparqloscope_ab.py")
    parser.add_argument("--output", help="also write all sections to this file")
    args = parser.parse_args()
    sections = []
    for run in args.runs:
        run_dir = Path(run).expanduser().resolve()
        c.say(f"{run_dir.name} ...")
        sections.append(write_run(analyze_run(run_dir), run_dir))
    if args.output:
        Path(args.output).write_text("\n".join(sections))
    print("\n".join(sections))


if __name__ == "__main__":
    main()
