import json, sys, types, statistics
from pathlib import Path
SUITE = "/Users/pascalkessler/Library/Mobile Documents/com~apple~CloudDocs/files/studium/module/semester_7/bachelor_project/documentation/bachelor-project/qlever-perf-testsuite/scripts"
sys.path.insert(0, SUITE)
import run_layout_eval as ev
B = Path("/Users/pascalkessler/dev-builds/qlever/bench-builds")
E = B / "eval-dblp-full-2026-11-27"
out = B / "eval-dblp-full-queries-2026-11-28"
out.mkdir(exist_ok=True)
targets = [("A-master-folded", B / "G-d1fmaster-legacy"), ("B-master-split", B / "J-d1fmaster-split"), ("D-d1f-split", B / "H-d1f-split")]
args = types.SimpleNamespace(port=9099, memory="6GB", server_arg=[])
queries = json.load(open(f"{SUITE}/queries_dblp_full.json"))
runs = {l: [] for l, _ in targets}
for run in range(1, 4):
    order = targets if run % 2 else list(reversed(targets))
    for label, d in order:
        print(f"query run {run}/3: {label}", flush=True)
        (out / label / "logs").mkdir(parents=True, exist_ok=True)
        runs[label].append(ev.run_queries(label, d, str(E / "work" / label / "index" / "data"), args, queries, out, run))
        json.dump(runs, open(out / "runs.json", "w"), indent=2)
names = [f"{i:02d}_{q['name']}" for i, q in enumerate(queries)]
failed = sorted({n for l in runs for r in runs[l] for n in names if r["times"][n] is None})
common = [n for n in names if n not in failed]
med = statistics.median
tot = {l: [sum(r["times"][n] for n in common) / 1000 for r in runs[l]] for l in runs}
peak = {l: med(r["peak_rss"] for r in runs[l]) / 2**30 for l in runs}
a = "A-master-folded"
print(f"{len(common)} queries, failed: {failed}")
for l in runs:
    print(l, " / ".join(f"{t:.2f}" for t in tot[l]), f"ratio {med(tot[l]) / med(tot[a]):.2f}", f"peak {peak[l]:.2f} GB ratio {peak[l] / peak[a]:.2f}")
sizes = {l: [tuple(r["rows"][n] for n in common) for r in runs[l]] for l in runs}
ref = sizes[a][0]
print("different result sizes:", [n for i, n in enumerate(common) if any(s[i] != ref[i] for l in runs for s in sizes[l])])
