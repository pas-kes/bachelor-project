"""Shared helpers of my benchmark runners.

Sections: small helpers, running and measuring commands, a QLever server and
its queries, the log of `qlever-index`, measurements and report, the `qlever`
tool and Docker images.
"""
import csv
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, namedtuple
from datetime import datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
BENCHMARKS = SCRIPTS.parent
QUERY_TIMEOUT_S = 60


# Small helpers

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run_text(cmd):
    """Output of a command, empty if it fails."""
    try:
        return subprocess.check_output(cmd, stderr=subprocess.STDOUT,
                                       text=True).strip()
    except Exception:  # pylint: disable=broad-except
        return ""


def ansi_free(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def say(message):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def machine_context():
    context = {"platform": platform.platform(), "machine": platform.machine(),
               "python": platform.python_version(), "cpu_count": os.cpu_count()}
    if sys.platform == "darwin":
        context["cpu"] = run_text(["sysctl", "-n", "machdep.cpu.brand_string"])
        context["memory_bytes"] = run_text(["sysctl", "-n", "hw.memsize"])
        context["power"] = run_text(["pmset", "-g", "batt"]).splitlines()[0:1]
    return context


def parse_ms(text):
    """Time strings of the server like `17ms`, `1.5s` or `300us` in ms."""
    match = re.fullmatch(r"\s*([0-9.]+)\s*(us|ms|s)\s*", str(text))
    if not match:
        return None
    return float(match.group(1)) * {"us": 0.001, "ms": 1.0,
                                    "s": 1000.0}[match.group(2)]


def parse_targets(specs, parser):
    """`LABEL=DIR` with `qlever-index` and `qlever-server` in DIR."""
    targets = []
    for spec in specs:
        label, _, directory = spec.partition("=")
        if not directory or not (Path(directory) / "qlever-server").exists():
            parser.error(f"invalid target {spec!r}: needs LABEL=DIR with "
                         "qlever-index and qlever-server in DIR")
        targets.append((label, directory))
    if not targets or len({label for label, _ in targets}) != len(targets):
        parser.error("give at least one --target, labels have to be unique")
    return targets


def alternating(items, rnd):
    """The order of round `rnd` (counted from 0), rotated: A B, B A, ... and
    A B C, B C A, C A B, ..., so every item is at every position."""
    items = list(items)
    shift = rnd % len(items)
    return items[shift:] + items[:shift]


# Running and measuring commands

def max_rss_bytes(rusage):
    # `ru_maxrss` is in bytes on macOS and in kilobytes on Linux.
    return rusage.ru_maxrss if sys.platform == "darwin" else rusage.ru_maxrss * 1024


def run_measured(cmd, log_path, cwd=None):
    """Run a command (list, or string for bash) to the end. Returns wall
    seconds, CPU seconds and the peak RSS in bytes (with children)."""
    if isinstance(cmd, str):
        cmd = ["bash", "-c", cmd]
    with open(log_path, "w") as log:
        start = time.perf_counter()
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=log,
                                stderr=subprocess.STDOUT)
        _, status, rusage = os.wait4(proc.pid, 0)
        wall = time.perf_counter() - start
    code = os.waitstatus_to_exitcode(status)
    if code != 0:
        raise RuntimeError(f"{' '.join(map(str, cmd))} failed ({code}), "
                           f"see {log_path}")
    return wall, rusage.ru_utime + rusage.ru_stime, max_rss_bytes(rusage)


def index_sizes(prefix):
    """Sizes of the index files with this prefix in bytes, per kind."""
    sizes = {"total": 0, "permutations": 0, "patterns": 0, "vocabulary": 0}
    prefix = Path(prefix)
    for path in prefix.parent.glob(prefix.name + ".*"):
        if path.is_dir() or path.suffix in (".txt", ".tsv", ".nt", ".ttl",
                                            ".json", ".yaml"):
            continue
        size = path.stat().st_size
        sizes["total"] += size
        if re.search(r"\.index\.(pso|pos|spo|sop|osp|ops)$", path.name):
            sizes["permutations"] += size
        elif path.name.endswith(".index.patterns"):
            sizes["patterns"] += size
        elif ".vocabulary" in path.name:
            sizes["vocabulary"] += size
    return sizes


def build_index(binary_dir, prefix, input_file, settings_file, log_path,
                memory=None):
    """`qlever-index` on a Turtle file, returns `run_measured`."""
    cmd = [str(Path(binary_dir) / "qlever-index"), "-i", str(prefix), "-F",
           "ttl", "-f", str(input_file), "-s", str(settings_file)]
    if memory:
        cmd += ["-m", memory]
    return run_measured(cmd, log_path)


# A QLever server and its queries

QueryResult = namedtuple("QueryResult", "ok client_ms rows total_ms compute_ms")


def wait_until_ready(port, timeout=180, proc=None):
    """Wait until the server answers. Any HTTP answer (also a 4xx for the
    root URL) means that it has loaded the index."""
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError("server exited early")
        try:
            urllib.request.urlopen(f"http://localhost:{port}/", timeout=1).read()
            return time.perf_counter() - start
        except urllib.error.HTTPError:
            return time.perf_counter() - start
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.02)
    raise RuntimeError("server did not become ready")


def start_server(binary_dir, prefix, port, memory, log_path, extra_args=(),
                 timeout="30s"):
    """Start `qlever-server` without cache. Returns the process and the
    seconds until it answers."""
    cmd = [str(Path(binary_dir) / "qlever-server"), "-i", str(prefix),
           "-p", str(port), "-m", memory, "--cache-max-size", "0B",
           "--default-query-timeout", timeout, *extra_args]
    log = open(log_path, "w")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    try:
        return proc, wait_until_ready(port, timeout=120, proc=proc)
    except RuntimeError as e:
        proc.kill()
        raise RuntimeError(f"{e}, see {log_path}") from e


def stop_server(proc):
    """Stop the server, return its peak RSS in bytes."""
    proc.terminate()
    _, status, rusage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    time.sleep(0.2)
    return max_rss_bytes(rusage)


def clear_cache(port):
    # Small results count as 0 bytes, so they are cached even with
    # `--cache-max-size 0B`.
    urllib.request.urlopen(f"http://localhost:{port}/?cmd=clear-cache",
                           timeout=QUERY_TIMEOUT_S).read()


def run_query(port, sparql):
    """One query with an empty cache before it."""
    clear_cache(port)
    params = urllib.parse.urlencode({"query": sparql,
                                     "action": "qlever_json_export"})
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(f"http://localhost:{port}/?{params}",
                                    timeout=QUERY_TIMEOUT_S) as conn:
            body, status = conn.read(), conn.status
    except urllib.error.HTTPError as e:
        body, status = e.read(), e.code
    client_ms = (time.perf_counter() - start) * 1000.0
    if status != 200:
        return QueryResult(False, client_ms, None, None, None)
    try:
        data = json.loads(body)
    except ValueError:
        return QueryResult(True, client_ms, None, None, None)
    times = data.get("time", {})
    return QueryResult(True, client_ms, data.get("resultsize"),
                       parse_ms(times.get("total")),
                       parse_ms(times.get("computeResult")))


def query_name(number, query):
    return f"{number:02d}_{query['name']}"


def measure_queries(m, label, rnd, position, port, queries, warmup, reps):
    """All queries on a running server, `warmup` unmeasured runs and `reps`
    measured runs each."""
    for number, query in enumerate(queries):
        name = query_name(number, query)
        for _ in range(warmup):
            run_query(port, query["sparql"])
        for rep in range(reps):
            r = run_query(port, query["sparql"])
            if not r.ok:
                continue
            m.add(label, rnd, position, "query_client", r.client_ms, "ms", name,
                  rep, r.rows)
            if r.total_ms is not None:
                m.add(label, rnd, position, "query_server_total", r.total_ms,
                      "ms", name, rep, r.rows)
            if r.compute_ms is not None:
                m.add(label, rnd, position, "query_server_compute",
                      r.compute_ms, "ms", name, rep, r.rows)


# The log of `qlever-index`

# Each phase goes from the first message that matches its pattern to the
# start of the next phase. The internal PSO and POS (for `ql:has-pattern`) and
# the normal ones have the same message, so the n-th match is used.
PHASES = [
    ("Parsing", r"Parsing input triples", 0),
    ("Vocabulary merge", r"Merging partial vocabularies", 0),
    ("Local to global IDs", r"Converting triples from local IDs", 0),
    ("SPO + SOP", r"Creating permutations SPO and SOP", 0),
    ("OSP + OPS", r"Creating permutations OSP and OPS", 0),
    ("Internal PSO + POS", r"Creating permutations PSO and POS", 0),
    ("PSO + POS", r"Creating permutations PSO and POS", 1),
    ("end", r"Index build completed", 0),
]
LOG_LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) - \w+: "
                      r"(.*?)(?=\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} - |\n|$)")


def log_messages(path):
    return [(datetime.strptime(t, "%Y-%m-%d %H:%M:%S.%f"), msg)
            for t, msg in LOG_LINE.findall(Path(path).read_text())]


def phase_starts(messages):
    """(name, start time) of every phase of `PHASES`."""
    starts = []
    for name, pattern, nth in PHASES:
        hits = [t for t, msg in messages if re.search(pattern, msg)]
        starts.append((name, hits[nth]))
    return starts


def parse_build_log(path):
    """Seconds of every phase and the number of triples."""
    messages = log_messages(path)
    starts = phase_starts(messages)
    phases = {starts[i][0]: (starts[i + 1][1] - starts[i][1]).total_seconds()
              for i in range(len(starts) - 1)}
    triples = [int(m.group(1).replace(",", "")) for _, msg in messages
               if (m := re.search(r"Statistics for SPO: .*#triples = ([\d,]+)",
                                  msg))]
    return phases, triples[-1]


# Measurements and report

class Measurements:
    """One row per measured value, written as `measurements.csv`."""
    FIELDS = ["label", "round", "position", "metric", "query", "rep", "value",
              "unit", "rows"]

    def __init__(self):
        self.rows = []

    def add(self, label, rnd, position, metric, value, unit, query="", rep="",
            rows=""):
        self.rows.append(dict(label=label, round=rnd, position=position,
                              metric=metric, query=query, rep=rep, value=value,
                              unit=unit, rows=rows))

    def add_index(self, label, rnd, position, wall, cpu, rss, prefix):
        self.add(label, rnd, position, "build_wall", wall, "s")
        self.add(label, rnd, position, "build_cpu", cpu, "s")
        self.add(label, rnd, position, "build_peak_rss", rss / 2**20, "MiB")
        self.add_sizes(label, rnd, position, index_sizes(prefix))

    def add_sizes(self, label, rnd, position, sizes):
        for kind, size in sizes.items():
            self.add(label, rnd, position, f"index_size_{kind}", size / 2**20,
                     "MiB")

    def write(self, path):
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=self.FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)


def summarize(rows, labels):
    """Per (metric, query): the median per label (median over the rounds of
    the median over the repetitions) and the ratio to the first label."""
    per_round = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    units, row_counts = {}, defaultdict(lambda: defaultdict(set))
    for r in rows:
        key = (r["metric"], r["query"])
        per_round[key][r["label"]][int(r["round"])].append(float(r["value"]))
        units[r["metric"]] = r["unit"]
        if r["rows"] not in ("", None):
            row_counts[key][r["label"]].add(str(r["rows"]))

    base = labels[0]
    summary = []
    for key, by_label in per_round.items():
        round_medians = {label: {k: statistics.median(v) for k, v in
                                 by_label.get(label, {}).items()}
                         for label in labels}
        medians = {label: statistics.median(values.values())
                   for label, values in round_medians.items() if values}
        entry = {"metric": key[0], "query": key[1], "unit": units[key[0]]}
        for label in labels:
            entry[label] = medians.get(label)
        for label in labels[1:]:
            b, v = medians.get(base), medians.get(label)
            entry[f"ratio_{label}"] = v / b if b and v else None
            ratios = [value / round_medians[base][k]
                      for k, value in round_medians[label].items()
                      if round_medians[base].get(k)]
            entry[f"ratio_min_{label}"] = min(ratios) if ratios else None
            entry[f"ratio_max_{label}"] = max(ratios) if ratios else None
        entry["rows_differ"] = len({tuple(sorted(v)) for v in
                                    row_counts[key].values()}) > 1
        summary.append(entry)
    return summary


def format_report(summary, labels, context):
    others = labels[1:]

    def fmt(x):
        return "-" if x is None else f"{x:10.3f}"

    def row(entry, name):
        cells = [f"{name:<34}", f"{entry['unit']:>4}"]
        cells += [fmt(entry[label]) for label in labels]
        for label in others:
            ratio = entry[f"ratio_{label}"]
            lo, hi = entry[f"ratio_min_{label}"], entry[f"ratio_max_{label}"]
            cells.append("   -" if ratio is None
                         else f"  x{ratio:.3f} [{lo:.2f}..{hi:.2f}]")
        return " ".join(cells)

    header = (f"{'metric':<34} {'unit':>4} "
              + " ".join(f"{label:>10}" for label in labels)
              + "".join(f"  ratio {label}/{labels[0]} [per-round range]"
                        for label in others))
    lines = [f"Targets (baseline first): {', '.join(labels)}", "",
             "Index and server", header]
    single = sorted((e for e in summary if e["query"] == ""),
                    key=lambda e: e["metric"])
    lines += [row(e, e["metric"]) for e in single]

    for metric in sorted({e["metric"] for e in summary if e["query"] != ""}):
        queries = [e for e in summary if e["metric"] == metric]
        lines += ["", f"Queries, {metric} (sorted by ratio, worst first)",
                  header]
        for label in others:
            ratios = [e[f"ratio_{label}"] for e in queries
                      if e[f"ratio_{label}"]]
            if ratios:
                lines.append(
                    f"-- {label}: geometric mean ratio "
                    f"{statistics.geometric_mean(ratios):.3f}, slower in "
                    f"{sum(r > 1.0 for r in ratios)} of {len(ratios)} queries")
        if others:
            queries.sort(key=lambda e: -(e[f"ratio_{others[0]}"] or 0))
        lines += [row(e, e["query"] + (" (ROWS DIFFER)" if e["rows_differ"]
                                       else "")) for e in queries]
    lines += ["", "Context: " + json.dumps(context["machine"])]
    return "\n".join(lines)


def write_report(out_dir, rows, labels, context):
    """`summary.csv` and `report.txt` of a finished run, prints the report."""
    summary = summarize(rows, labels)
    with open(out_dir / "summary.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)
    report = format_report(summary, labels, context)
    (out_dir / "report.txt").write_text(report + "\n")
    print(f"\n{report}\n\nResults in {out_dir}")


def base_context(args, labels):
    return {"started": datetime.now().isoformat(timespec="seconds"),
            "labels": labels, "machine": machine_context(),
            "parameters": {k: str(v) for k, v in vars(args).items()}}


def binaries_context(targets):
    return {label: {"server_sha256": sha256(Path(d) / "qlever-server"),
                    "index_sha256": sha256(Path(d) / "qlever-index")}
            for label, d in targets}


# The `qlever` tool and Docker images

def qlever_python():
    """The interpreter of the `qlever` tool, it has PyYAML."""
    exe = shutil.which("qlever")
    if not exe:
        sys.exit("The `qlever` tool is needed (brew install qlever-control).")
    first = open(exe).readline().strip()
    return first[2:] if first.startswith("#!") else sys.executable


READ_RESULTS_YAML = r"""
import json, sys, yaml
out = []
for q in yaml.safe_load(open(sys.argv[1]))["queries"]:
    info = q.get("runtime_info") or {}
    out.append({"name": q["name"], "query": q.get("query"),
                "client_s": info.get("client_time"),
                "size": q.get("result_size"), "error": q.get("error"),
                "exec_ms": (info.get("query_execution_tree") or {}).get("total_time"),
                "plan_ms": (info.get("meta") or {}).get("time_query_planning")})
print(json.dumps(out))
"""


def read_results_yaml(path):
    """The queries of a result file of `qlever benchmark-queries`."""
    out = subprocess.check_output([qlever_python(), "-c", READ_RESULTS_YAML,
                                   str(path)], text=True)
    return json.loads(out)


def git_version(source):
    """Short commit of a checkout, with `+dirty` for uncommitted changes."""
    sha = run_text(["git", "-C", str(source), "rev-parse", "--short", "HEAD"])
    dirty = run_text(["git", "-C", str(source), "status", "--porcelain",
                      "--untracked-files=no"])
    return f"{sha}{'+dirty' if dirty else ''}"


def docker_ok():
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


# The files that the binaries of the image are built from (see `Dockerfile`).
IMAGE_SOURCE_PATHS = ["src", "CMakeLists.txt", "CompilationInfo.cmake",
                      "GitVersion.cmake", "Dockerfile", "docker-entrypoint.sh"]
BUILDER = "qlever-bench-builder"


def image_tag(label, checkout):
    """Tag from the content of the source files (tracked and untracked), not
    from the commit. So a change of tests, benchmarks or `.git` reuses the
    image."""
    checkout = Path(checkout)
    files = run_text(["git", "-C", str(checkout), "ls-files", "-co",
                      "--exclude-standard", "--", *IMAGE_SOURCE_PATHS])
    digest = hashlib.sha1()
    for name in sorted(files.splitlines()):
        if (checkout / name).is_file():
            digest.update(name.encode() + sha256(checkout / name).encode())
    return f"qlever-bench-{label}:{digest.hexdigest()[:12]}"


def ensure_builder(build_cpus):
    """A buildx builder on `build_cpus` CPUs. The `Dockerfile` builds without
    `-j`, on all CPUs of the Docker VM that runs out of memory."""
    if subprocess.run(["docker", "buildx", "inspect", BUILDER],
                      capture_output=True).returncode == 0:
        return
    subprocess.run(["docker", "buildx", "create", "--name", BUILDER, "--driver",
                    "docker-container", "--driver-opt",
                    f"cpuset-cpus=0-{build_cpus - 1}"],
                   check=True, capture_output=True)


def image_exists(image):
    return subprocess.run(["docker", "image", "inspect", image],
                          capture_output=True).returncode == 0


def check_checkout(path):
    if not (Path(path) / "Dockerfile").exists():
        sys.exit(f"{path} has no Dockerfile (is it a QLever checkout?)")
    if not (Path(path) / ".git").is_dir():
        sys.exit(f"{path}/.git is not a directory (a git worktree?). The "
                 "Dockerfile copies `.git`, use a full checkout.")
