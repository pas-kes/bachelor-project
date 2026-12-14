#!/usr/bin/env python3
"""Sparqloscope benchmark of QLever builds in Docker, one row per build.

The first --target is the reference, every other target gets a row against
it. The steps:

1. Build a Docker image from the Dockerfile of every checkout, if it does not
   exist yet. --split-layout LABEL builds that target with USE_SPLIT_LAYOUT=ON.
2. Build the index of every target in the Docker volume
   `qlsq-<data dir>-<dataset>-<label>`, if it does not exist yet.
3. Rounds: for every target (the order is rotated in every round) empty the
   page cache of the Docker VM, start a server and run
   `qlever benchmark-queries`, which clears the cache before every query.
   Meanwhile the RSS of the server is sampled every 50 ms.
4. A query gets the median time over the rounds, a failed query counts with
   twice the timeout. The run goes to ../sparqloscope/runs/<dataset>_<time>/,
   one row per target to ../sparqloscope/history.csv, and the tables of
   ../sparqloscope/RESULTS_sparqloscope.md are written again. At the end
   resources.py writes resources.md into the run directory.
"""
import argparse
import csv
import json
import math
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import common as c
import resources

RESULTS = Path(__file__).resolve().parent.parent / "sparqloscope"
COLUMNS = ["date", "dataset", "setup", "power", "old", "new", "rounds",
           "queries", "failed_old", "failed_new", "geomean_old_s",
           "geomean_new_s", "ratio_geomean", "geomean_ratios", "median_ratio",
           "min_ratio", "max_ratio", "over_2", "over_1_5", "index_old_s",
           "index_new_s", "run", "note"]
# A row of RESULTS_sparqloscope.md that differs from this says so in its note.
STANDARD_SETUP = "docker 14g, queries 12G, purge VM, no workaround"
STANDARD_ROUNDS = 3
STANDARD_QUERIES = 105
# One query per group of causes (point 1.10 of TODO_id_refactor_performance.md).
REPRESENTATIVE = [("A", "join-2-large-large"),
                  ("B", "minus-join-3-chain-2"),
                  ("C", "join-3-chain-largest-sum-of-join-sizes"),
                  ("D", "filter-few-results"),
                  ("E", "distinct-count-object-low-multiplicity"),
                  ("F", "transitive-path-plus"),
                  ("G", "multicolumn-join-large")]
BUILDER = "qlever-bench-builder"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# Runs inside the server container: finds `qlever-server` and prints the time
# in microseconds and its RSS in kB every 50 ms until it ends.
RSS_LOOP = r"""
for i in $(seq 100); do
  for p in /proc/[0-9]*; do
    read -r name < $p/comm 2>/dev/null && [ "$name" = qlever-server ] && pid=${p#/proc/}
  done
  [ -n "$pid" ] && break; sleep 0.1
done
while [ -r /proc/$pid/status ]; do
  while read -r key value unit; do
    [ "$key" = VmRSS: ] && echo "${EPOCHREALTIME/./} $value"
  done < /proc/$pid/status
  sleep 0.05
done
"""


def run_logged(cmd, log, check=True, show=None):
    """Run a command (a string runs in bash) and append its output to `log`.
    Lines that match the regex `show` are also printed."""
    if isinstance(cmd, str):
        cmd = ["bash", "-c", cmd]
    with open(log, "a") as f:
        f.write("$ " + " ".join(cmd) + "\n")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                env={**os.environ, "PYTHONUNBUFFERED": "1"})
        for line in proc.stdout:
            line = ANSI.sub("", line)
            f.write(line)
            f.flush()
            if show and re.search(show, line):
                print("  " + line.strip()[:160], flush=True)
        proc.wait()
    if check and proc.returncode != 0:
        sys.exit(f"command failed, see {log}")
    return proc.returncode


def replace_once(text, old, new):
    if old not in text:
        sys.exit(f"the Dockerfile has changed, `{old}` not found")
    return text.replace(old, new, 1)


def geomean(values):
    return math.exp(sum(math.log(max(v, 1e-6)) for v in values) / len(values))


def seconds_of(timeout):
    """`180s`, `5min` or `180` in seconds."""
    for unit, factor in (("min", 60), ("ms", 0.001), ("s", 1), ("h", 3600)):
        if timeout.endswith(unit):
            return float(timeout[:-len(unit)]) * factor
    return float(timeout)


def qleverfile_value(data_dir, key):
    for line in (data_dir / "Qleverfile").read_text().splitlines():
        if line.split("=")[0].strip() == key:
            return line.split("=", 1)[1].strip()
    return None


# One build: its image, its index volume and its server container

class Target:
    def __init__(self, spec, args, dataset, data_dir, log):
        self.label, _, path = spec.partition("=")
        self.checkout = Path(path).expanduser().resolve()
        if not (self.checkout / "Dockerfile").exists():
            sys.exit(f"{self.checkout} has no Dockerfile")
        if not (self.checkout / ".git").is_dir():
            sys.exit(f"{self.checkout}/.git is not a directory, the Dockerfile "
                     "copies `.git`, so use a full checkout, not a worktree")
        self.args, self.data_dir, self.log = args, data_dir, log
        self.split = self.label in args.split_layout
        self.layout = "split" if self.split else "legacy"
        self.image = f"{c.image_tag(self.label, self.checkout)}-{self.layout}"
        # With --index-from the target uses the index of another target.
        self.index_from = dict(spec.split("=", 1)
                               for spec in args.index_from).get(self.label)
        self.name = f"{dataset}-{self.index_from or self.label}"
        self.volume = "qlsq-" + re.sub(r"[^A-Za-z0-9_.-]", "_",
                                       f"{data_dir.name}-{self.name}")
        self.server = None

    def info(self):
        sha = c.run_text(["git", "-C", str(self.checkout), "rev-parse",
                          "--short", "HEAD"])
        dirty = c.run_text(["git", "-C", str(self.checkout), "status",
                            "--porcelain", "--untracked-files=no"])
        return {"dir": str(self.checkout), "image": self.image,
                "volume": self.volume,
                "build": f"{self.layout} {sha}{'+dirty' if dirty else ''}"}

    def build_image(self, run_dir):
        dockerfile = (self.checkout / "Dockerfile").read_text()
        # Without `-j` ninja uses all CPUs of the Docker VM and runs out of
        # memory.
        dockerfile = replace_once(
            dockerfile, "cmake --build . --target qlever-index",
            f"cmake --build . -j {self.args.build_jobs} --target qlever-index")
        if self.split:
            dockerfile = replace_once(dockerfile, " -GNinja ..",
                                      " -DUSE_SPLIT_LAYOUT=ON -GNinja ..")
            # The split layout needs `libatomic` (16-byte atomics) at runtime.
            dockerfile = replace_once(dockerfile, " libjemalloc2 ",
                                      " libjemalloc2 libatomic1 ")
        variant = run_dir / f"Dockerfile.{self.label}"
        variant.write_text(dockerfile)
        # A builder with only --build-cpus CPUs, again because of the memory.
        if subprocess.run(["docker", "buildx", "inspect", BUILDER],
                          capture_output=True).returncode != 0:
            subprocess.run(["docker", "buildx", "create", "--name", BUILDER,
                            "--driver", "docker-container", "--driver-opt",
                            f"cpuset-cpus=0-{self.args.build_cpus - 1}"],
                           check=True, capture_output=True)
        build_log = run_dir / f"docker_build_{self.label}.log"
        c.say(f"building image {self.image} (about an hour, log "
              f"{build_log.name})")
        run_logged(["docker", "buildx", "build", "--builder", BUILDER, "--load",
                    "--progress", "plain", "--build-arg", "RUN_TESTS=false",
                    "-t", self.image, "-f", str(variant), str(self.checkout)],
                   build_log, show=r"ERROR|error:")

    def helper(self, script, *docker_args):
        """A throwaway container on the volume, as root."""
        return ["docker", "run", "--rm", "-u", "0", "-v",
                f"{self.volume}:/index", "--mount",
                f"type=bind,src={self.data_dir},target=/data,readonly",
                "-w", "/index", *docker_args, "--entrypoint", "bash",
                self.image, "-c", script]

    def qlever_commands(self, qlever_args, memory):
        """The commands that `qlever <qlever_args>` would run in Docker
        (`--show` only prints them). The `docker run` line gets the volume
        instead of the data dir and the limits of memory and CPUs."""
        out = subprocess.run(["qlever", *qlever_args, "--system", "docker",
                              "--image", self.image, "--show"],
                             cwd=self.data_dir, capture_output=True, text=True)
        limits = (f"--memory={memory} --memory-swap={memory} " if memory else "")
        limits += (f"--cpus={self.args.cpus} -e "
                   "QLEVER_DISABLE_KERNEL_BUG_WORKAROUND=1")
        bind_mount = '--mount type=bind,src="$(pwd)",target=/index'
        commands = []
        for line in ANSI.sub("", out.stdout + out.stderr).splitlines():
            if (not line.strip() or line.startswith("Command:")
                    or "You passed the argument" in line):
                continue
            if line.startswith("docker run"):
                if bind_mount not in line:
                    sys.exit(f"unexpected command of `qlever`: {line}")
                line = line.replace(
                    bind_mount, f"-v {self.volume}:/index --mount type=bind,"
                    f"src={self.data_dir},target=/data,readonly")
                line = line.replace("--restart=unless-stopped ", "")
                line = line.replace("docker run", f"docker run {limits}", 1)
            commands.append(line)
        return commands

    def has_index(self):
        if subprocess.run(["docker", "volume", "inspect", self.volume],
                          capture_output=True).returncode != 0:
            return False
        # A killed build leaves index files behind, only the log says that
        # the build finished.
        check = f"grep -q 'Index build completed' {self.name}.index-log.txt"
        return subprocess.run(self.helper(check),
                              capture_output=True).returncode == 0

    def build_index(self):
        subprocess.run(["docker", "volume", "rm", "-f", self.volume],
                       capture_output=True)
        stxxl = ["--stxxl-memory", self.args.stxxl_memory] \
            if self.args.stxxl_memory else []
        commands = self.qlever_commands(
            ["index", "--name", self.name, "--overwrite-existing", *stxxl],
            self.args.index_memory)
        build = [line for line in commands if line.startswith("docker run")]
        prepare = [line for line in commands if not line.startswith("docker run")]
        if len(build) != 1:
            sys.exit(f"expected one `docker run` from `qlever index`: {commands}")
        # In the volume: link the input files from /data (the data dir), run
        # the other commands of `qlever` (they write the settings file) and
        # give the files to the user.
        patterns = (qleverfile_value(self.data_dir, "INPUT_FILES") or "").split()
        inputs = sorted({p.name for pattern in patterns
                         for p in self.data_dir.glob(pattern)})
        script = [f"for f in {' '.join(inputs)}; do ln -sfn /data/$f $f; "
                  "test -r $f || exit 1; done", *prepare,
                  f"chown -R {os.getuid()}:{os.getgid()} /index"]
        run_logged(self.helper(" && ".join(script)), self.log)
        container = re.search(r"--name (\S+)", build[0]).group(1)
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)
        # Without `--rm` the container stays after the build, so we can ask
        # whether it was killed for lack of memory.
        run_logged(build[0].replace(" --rm ", " ", 1), self.log, check=False,
                   show=r"Merging partial|Converting triples|Creating "
                   r"permutations|Index build completed|ERROR")
        oom = c.run_text(["docker", "inspect", "-f", "{{.State.OOMKilled}}",
                          container])
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)
        if not self.has_index():
            reason = "killed for lack of memory" if oom == "true" else "failed"
            sys.exit(f"index build of {self.name} {reason}, see {self.log}")

    def start_server(self, timeout):
        mfq = ["--memory-for-queries", self.args.memory_for_queries] \
            if self.args.memory_for_queries else []
        (command,) = self.qlever_commands(
            ["start", "--name", self.name, "--port", str(self.args.port),
             "--timeout", timeout, *mfq], self.args.memory)
        self.server = re.search(r"--name (\S+)", command).group(1)
        subprocess.run(["docker", "rm", "-f", self.server], capture_output=True)
        run_logged(command, self.log)
        # Any HTTP answer means that the server has loaded the index.
        for _ in range(900):
            try:
                urllib.request.urlopen(f"http://localhost:{self.args.port}/",
                                       timeout=1)
                return
            except urllib.error.HTTPError:
                return
            except OSError:
                pass
            if not self.state().startswith("running"):
                break
            time.sleep(1)
        logs = c.run_text(["docker", "logs", "--tail", "15", self.server])
        sys.exit(f"server {self.label} did not start ({self.state()}):\n{logs}")

    def state(self):
        return c.run_text(["docker", "inspect", "-f",
                           "{{.State.Status}} {{.State.OOMKilled}}",
                           self.server])

    def stop_server(self):
        status, _, oom = self.state().partition(" ")
        run_logged(["docker", "rm", "-f", self.server], self.log)
        return {"status_after_queries": status, "oom_killed": oom == "true"}

    def drop_caches(self):
        """Empty the page cache of the Docker VM."""
        run_logged(self.helper("sync && echo 3 > /proc/sys/vm/drop_caches",
                               "--privileged"), self.log, check=False)


class RssSampler(threading.Thread):
    """Writes the output of RSS_LOOP in the server container to `path`."""

    def __init__(self, server, path):
        super().__init__(daemon=True)
        self.server, self.path, self.proc = server, path, None

    def run(self):
        with open(self.path, "w") as out:
            self.proc = subprocess.Popen(
                ["docker", "exec", self.server, "bash", "-c", RSS_LOOP],
                stdout=out, stderr=subprocess.DEVNULL)
            self.proc.wait()

    def stop(self):
        if self.proc:
            self.proc.terminate()
        self.join(timeout=10)


# The run

def run_rounds(targets, args, benchmark, dataset, timeout, run_dir, log,
               context, save_context):
    """All rounds. Returns the results per label and round and the problems
    for the note."""
    times = {t.label: [] for t in targets}
    problems = []
    for rnd in range(1, args.rounds + 1):
        shift = (rnd - 1) % len(targets)
        for t in targets[shift:] + targets[:shift]:
            c.say(f"round {rnd}/{args.rounds}: {t.label}")
            t.drop_caches()
            start_ms = time.time_ns() // 10**6
            t.start_server(timeout)
            sampler = RssSampler(t.server, run_dir / "raw" /
                                 f"{dataset}.{t.label}-r{rnd}.rss.tsv")
            sampler.start()
            try:
                run_logged(["qlever", "benchmark-queries", "--queries-tsv",
                            str(benchmark), "--clear-cache", "yes",
                            "--host-name", "localhost", "--port",
                            str(args.port), "--timeout", timeout,
                            "--results-dir", str(run_dir / "raw"),
                            "--result-file", f"{dataset}.{t.label}-r{rnd}"],
                           log, show=r"\s{2,}(\d[\d.,]* s|FAILED)\b")
            finally:
                end_ms = time.time_ns() // 10**6
                sampler.stop()
                state = t.stop_server()
            context["rounds_state"].append({"round": rnd, "target": t.label,
                                            "start_ms": start_ms,
                                            "end_ms": end_ms, **state})
            save_context()
            # If the server died, all later queries of the round failed.
            if state["oom_killed"] or state["status_after_queries"] != "running":
                why = "OOM" if state["oom_killed"] else \
                    state["status_after_queries"]
                problems.append(f"{t.label} server died in round {rnd} ({why})")
                c.say(f"WARNING: server {t.label} died in round {rnd} ({why})")
            times[t.label].append(c.read_results_yaml(
                run_dir / "raw" / f"{dataset}.{t.label}-r{rnd}.results.yaml"))
    return times, problems


def evaluate(times, labels, penalty):
    """Median time per query and label (a failed round counts as `penalty`),
    the failed queries and the queries with different result sizes."""
    names = [q["name"] for q in times[labels[0]][0]]
    size_mismatch = [name for i, name in enumerate(names) if len({
        rounds[i]["size"] for label in labels for rounds in times[label]
        if rounds[i]["size"] is not None}) > 1]
    median, failed = {}, {}
    for label in labels:
        median[label], failed[label] = [], set()
        for i, name in enumerate(names):
            values = []
            for rounds in times[label]:
                q = rounds[i]
                if q["size"] is None or q["client_s"] is None:
                    values.append(penalty)
                    failed[label].add(name)
                else:
                    values.append(q["client_s"])
            median[label].append(statistics.median(values))
    return names, median, failed, size_mismatch


def write_per_query(path, names, median, failed, size_mismatch, old, new):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["query", f"{old}_s", f"{new}_s", "ratio",
                         "failed_old", "failed_new", "size_mismatch"])
        for i, n in enumerate(names):
            ratio = median[new][i] / max(median[old][i], 1e-6)
            writer.writerow([n, f"{median[old][i]:.4f}", f"{median[new][i]:.4f}",
                             f"{ratio:.3f}", n in failed[old], n in failed[new],
                             n in size_mismatch])


def make_row(stamp, data_dir, setup, context, args, labels, names, median,
             failed, problems, run_dir):
    """The row of `labels[-1]` against `labels[0]` (a run of one build has
    only the old columns)."""
    old, new = labels[0], labels[-1]
    two = len(labels) == 2
    ok = [i for i, n in enumerate(names)
          if n not in failed[old] and n not in failed[new]]
    ratios = [median[new][i] / max(median[old][i], 1e-6) for i in ok]
    has_ratios = two and bool(ratios)
    t = context["targets"]
    return {
        "date": stamp[:10], "dataset": data_dir.name, "setup": setup,
        "power": "AC" if "AC Power" in str(context["machine"].get("power"))
        else "battery",
        "old": f"{old}: {t[old]['build']}",
        "new": f"{new}: {t[new]['build']}" if two else "",
        "rounds": args.rounds, "queries": len(names),
        "failed_old": len(failed[old]),
        "failed_new": len(failed[new]) if two else "",
        "geomean_old_s": f"{geomean(median[old]):.3f}",
        "geomean_new_s": f"{geomean(median[new]):.3f}" if two else "",
        "ratio_geomean": f"{geomean(median[new]) / geomean(median[old]):.3f}"
        if two else "",
        "geomean_ratios": f"{geomean(ratios):.3f}" if has_ratios else "",
        "median_ratio": f"{statistics.median(ratios):.3f}" if has_ratios else "",
        "min_ratio": f"{min(ratios):.2f}" if has_ratios else "",
        "max_ratio": f"{max(ratios):.2f}" if has_ratios else "",
        "over_2": sum(r > 2 for r in ratios) if has_ratios else "",
        "over_1_5": sum(r > 1.5 for r in ratios) if has_ratios else "",
        "index_old_s": f"{t[old]['index_s']:.0f}" if "index_s" in t[old] else "",
        "index_new_s": f"{t[new]['index_s']:.0f}"
        if two and "index_s" in t[new] else "",
        "run": run_dir.name,
        "note": "; ".join([args.note, *problems]).strip("; "),
    }


# The tables of RESULTS_sparqloscope.md, between the markers
# `<!-- runs:begin -->` ... `<!-- runs:end -->` and the same for `queries`

def runs_table(rows):
    lines = ["| Date | Commit | Dataset | Power | Failed old/new | Geomean old "
             "(s) | Geomean new (s) | Ratio | Median ratio | Min/max ratio | "
             "Queries > 2 | Queries > 1.5 | Index old/new (min) | Run | Note |",
             "|" + "---|" * 15]
    for r in rows:
        old = r["old"].split()[-1] if r["old"] else ""
        new = r["new"].split()[-1] if r["new"] else ""
        commit = f"`{old}`" if old == new or not new else f"`{old}` / `{new}`"
        note = [r["note"]] if r["note"] else []
        if r["setup"] != STANDARD_SETUP:
            note.append(f"setup: {r['setup']}")
        if str(r["rounds"]) != str(STANDARD_ROUNDS):
            note.append(f"{r['rounds']} rounds")
        if str(r["queries"]) != str(STANDARD_QUERIES):
            note.append(f"{r['queries']} queries")
        if r["index_old_s"] or r["index_new_s"]:
            index = " / ".join(f"{float(s) / 60:.0f}" if s else "?"
                               for s in (r["index_old_s"], r["index_new_s"]))
        else:
            index = "reused"
        cells = [r["date"], commit, r["dataset"], r["power"],
                 f"{r['failed_old']}/{r['failed_new']}", r["geomean_old_s"],
                 r["geomean_new_s"], r["ratio_geomean"], r["median_ratio"],
                 f"{r['min_ratio']} / {r['max_ratio']}", r["over_2"],
                 r["over_1_5"], index, f"`{r['run']}`",
                 "; ".join(note).replace("|", "/")]
        lines.append("| " + " | ".join(str(x) for x in cells) + " |")
    return "\n".join(lines)


def queries_table(rows, results):
    lines = ["| Date | Dataset | New | "
             + " | ".join(g for g, _ in REPRESENTATIVE) + " | Run |",
             "|" + "---|" * (len(REPRESENTATIVE) + 4)]
    for r in rows:
        new = r["new"].split(":")[0]
        run_dir = results / "runs" / r["run"]
        path = run_dir / f"per_query_{new}.csv"
        if not path.exists():
            path = run_dir / "per_query.csv"
        if not path.exists():
            continue
        ratios = {}
        with open(path, newline="") as f:
            for q in csv.DictReader(f):
                failed = q["failed_old"] == "True" or q["failed_new"] == "True"
                ratios[q["query"].split(" [")[0]] = \
                    "failed" if failed else f"{float(q['ratio']):.2f}"
        lines.append("| " + " | ".join(
            [r["date"], r["dataset"], new]
            + [ratios.get(q, "") for _, q in REPRESENTATIVE]
            + [f"`{r['run']}`"]) + " |")
    return "\n".join(lines)


def render_results(results):
    with open(results / "history.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    tables = {"runs": runs_table(rows), "queries": queries_table(rows, results)}
    path = results / "RESULTS_sparqloscope.md"
    text = path.read_text()
    for key, table in tables.items():
        begin, end = f"<!-- {key}:begin -->", f"<!-- {key}:end -->"
        if begin not in text or end not in text:
            sys.exit(f"{path} has no markers {begin} ... {end}")
        head, rest = text.split(begin, 1)
        _, tail = rest.split(end, 1)
        text = f"{head}{begin}\n{table}\n{end}{tail}"
    path.write_text(text)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir",
                        help="directory with the Qleverfile and the input files")
    parser.add_argument("--benchmark",
                        help="Sparqloscope benchmark (`<dataset>.benchmark.tsv`)")
    parser.add_argument("--target", action="append", default=[],
                        help="LABEL=<QLever checkout>, the first one is the "
                        "reference")
    parser.add_argument("--split-layout", action="append", default=[],
                        metavar="LABEL",
                        help="build this target with USE_SPLIT_LAYOUT=ON")
    parser.add_argument("--index-from", action="append", default=[],
                        metavar="LABEL=OTHER",
                        help="use the index of the target OTHER (same index "
                        "format, e.g. two builds of the same layout)")
    parser.add_argument("--dataset",
                        help="name of the dataset (default: from --benchmark)")
    parser.add_argument("--rounds", type=int, default=STANDARD_ROUNDS)
    parser.add_argument("--timeout",
                        help="query timeout like 180s (default: Qleverfile)")
    parser.add_argument("--port", type=int, default=7099)
    parser.add_argument("--note", default="", help="text for the column Note")
    parser.add_argument("--rebuild-index", action="store_true",
                        help="build the indexes even if they exist")
    parser.add_argument("--memory", default="14g",
                        help="memory limit of the server container")
    parser.add_argument("--memory-for-queries", default="12G",
                        help="memory of the server for queries")
    parser.add_argument("--cpus", default="4", help="CPU limit of the containers")
    parser.add_argument("--index-memory",
                        help="memory limit of the index build container")
    parser.add_argument("--stxxl-memory",
                        help="memory of the index build (default: Qleverfile)")
    parser.add_argument("--build-cpus", type=int, default=2,
                        help="CPUs of the image build")
    parser.add_argument("--build-jobs", type=int, default=2,
                        help="compile jobs of the image build")
    parser.add_argument("--results-dir", default=str(RESULTS),
                        help="directory with RESULTS_sparqloscope.md and "
                        "history.csv, the runs go to runs/ in it")
    parser.add_argument("--render-only", action="store_true",
                        help="only write the tables of RESULTS_sparqloscope.md")
    args = parser.parse_args()
    if not args.render_only and not (args.data_dir and args.benchmark
                                     and args.target):
        parser.error("give --data-dir, --benchmark and at least one --target")
    return args


def main():
    args = parse_args()
    results = Path(args.results_dir).expanduser().resolve()
    if args.render_only:
        render_results(results)
        return

    data_dir = Path(args.data_dir).expanduser().resolve()
    benchmark = Path(args.benchmark).expanduser().resolve()
    if not (data_dir / "Qleverfile").exists():
        sys.exit(f"No Qleverfile in {data_dir}.")
    dataset = args.dataset or benchmark.name.split(".")[0]
    timeout = args.timeout or qleverfile_value(data_dir, "TIMEOUT")
    if not timeout:
        sys.exit("Set TIMEOUT in the Qleverfile or pass --timeout.")
    setup = f"docker {args.memory}"
    if args.memory_for_queries:
        setup += f", queries {args.memory_for_queries}"
    setup += ", purge VM, no workaround"

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    run_dir = results / "runs" / f"{dataset}_{stamp}"
    (run_dir / "raw").mkdir(parents=True)
    log = run_dir / "qlever.log"
    targets = [Target(spec, args, dataset, data_dir, log) for spec in args.target]
    labels = [t.label for t in targets]
    if len(set(labels)) != len(labels):
        sys.exit("the labels of --target have to be unique")

    context = {"machine": {
                   "cpu": c.run_text(["sysctl", "-n", "machdep.cpu.brand_string"]),
                   "memory_bytes": c.run_text(["sysctl", "-n", "hw.memsize"]),
                   "power": c.run_text(["pmset", "-g", "batt"]).splitlines()[:1]},
               "load_average": c.run_text(["sysctl", "-n", "vm.loadavg"]),
               "benchmark": str(benchmark), "data_dir": str(data_dir),
               "benchmark_sha256": c.sha256(benchmark), "timeout": timeout,
               "rounds": args.rounds, "setup": setup, "note": args.note,
               "cpus": args.cpus, "index_memory": args.index_memory,
               "stxxl_memory": args.stxxl_memory,
               "memory_for_queries": args.memory_for_queries,
               "targets": {t.label: t.info() for t in targets},
               "rounds_state": []}

    def save_context():
        (run_dir / "context.json").write_text(json.dumps(context, indent=2))
    save_context()
    print(f"Run directory: {run_dir}")

    for t in targets:
        if subprocess.run(["docker", "image", "inspect", t.image],
                          capture_output=True).returncode != 0:
            t.build_image(run_dir)
        if t.index_from:
            if not t.has_index():
                sys.exit(f"{t.label}: the index of {t.index_from} does not exist")
            c.say(f"{t.label} uses the index {t.name}")
            continue
        if t.has_index() and not args.rebuild_index:
            c.say(f"index {t.name} exists, reusing it")
            continue
        c.say(f"building index {t.name}")
        start = time.perf_counter()
        t.build_index()
        context["targets"][t.label]["index_s"] = time.perf_counter() - start
        save_context()

    times, problems = run_rounds(targets, args, benchmark, dataset, timeout,
                                 run_dir, log, context, save_context)
    names, median, failed, size_mismatch = evaluate(
        times, labels, 2 * seconds_of(timeout))
    if size_mismatch:
        problems.append(f"result sizes differ for {len(size_mismatch)} queries")
        c.say("WARNING: result sizes differ for " + ", ".join(size_mismatch))

    history = results / "history.csv"
    if not history.exists():
        history.write_text(",".join(COLUMNS) + "\n")
    for new in labels[1:] or labels:
        pair = [labels[0], new] if new != labels[0] else [new]
        suffix = f"_{new}" if len(labels) > 2 else ""
        write_per_query(run_dir / f"per_query{suffix}.csv", names, median,
                        failed, size_mismatch, pair[0], pair[-1])
        row = make_row(stamp, data_dir, setup, context, args, pair, names,
                       median, failed, problems, run_dir)
        (run_dir / f"summary{suffix}.json").write_text(json.dumps(row, indent=2))
        with open(history, "a", newline="") as f:
            csv.DictWriter(f, COLUMNS).writerow(row)
        print(json.dumps(row, indent=2))
    if (results / "RESULTS_sparqloscope.md").exists():
        render_results(results)
    # The run is saved at this point. If resources.py fails, it can be run
    # again on the run directory.
    try:
        print(resources.write_run(resources.analyze_run(run_dir), run_dir))
    except Exception as error:
        c.say(f"WARNING: resources.py failed ({error}), run "
              f"`resources.py {run_dir}` again")


if __name__ == "__main__":
    main()
