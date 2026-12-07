#!/usr/bin/env python3
"""Summary of the profiles of profile_sparqloscope.py, one block per query.

Per query: the times of both builds, whether the plan is the same, the
operations with the largest extra time (runtime tree) and the top symbols of
both perf profiles.
"""
import argparse
import json
import re
from pathlib import Path


def operations(node, path=""):
    """(path, description, operation time) of every node of the tree."""
    description = node.get("description", "")
    path = f"{path}/{description[:40]}"
    yield path, description, float(node.get("operation_time", 0) or 0)
    for i, child in enumerate(node.get("children", [])):
        yield from operations(child, f"{path}#{i}")


def short(symbol):
    for _ in range(7):
        symbol = re.sub(r"<[^<>]*>", "<>", symbol)
    return symbol[:110]


def top_symbols(path, n):
    out = []
    for line in path.read_text().splitlines():
        m = re.match(r"\s+([\d.]+)%\s+\[\.\]\s+(.*)", line)
        if m:
            out.append(f"{m.group(1)}% {short(m.group(2).strip())}")
        if len(out) == n:
            break
    return out


def summarize(directory, query, old, new):
    d = directory / query
    try:
        trees = {b: json.loads((d / f"{b}-tree.json").read_text())
                 for b in (old, new)}
    except (OSError, ValueError) as e:
        print(f"## {query}: missing ({e})")
        return
    t_old, t_new = (min(trees[b]["client_times"]) for b in (old, new))
    ops = {b: {p: (desc, t) for p, desc, t in operations(
        trees[b]["runtimeInformation"]["query_execution_tree"])}
        for b in (old, new)}
    print(f"## {query}: {old} {t_old:.3f} s, {new} {t_new:.3f} s, "
          f"x{t_new / t_old:.1f}, same plan: {set(ops[old]) == set(ops[new])}")
    diffs = sorted(((t - ops[old].get(p, (desc, 0.0))[1], desc,
                     ops[old].get(p, (desc, 0.0))[1], t)
                    for p, (desc, t) in ops[new].items()), reverse=True)
    for dt, desc, a, b in diffs[:3]:
        if dt > 0.05 * (t_new - t_old) * 1000:
            print(f"   op {desc[:70]}: {a:.0f} -> {b:.0f} ms")
    for build, n in ((new, 3), (old, 2)):
        for symbol in top_symbols(d / f"{build}-flat.txt", n):
            print(f"   {build} {symbol}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("profile_dir")
    parser.add_argument("--queries", default=None,
                        help="file with query names (default: all subdirs)")
    parser.add_argument("--old", default="legacy")
    parser.add_argument("--new", default="split")
    args = parser.parse_args()

    directory = Path(args.profile_dir)
    queries = (Path(args.queries).read_text().split() if args.queries else
               sorted(p.name for p in directory.iterdir() if p.is_dir()))
    for query in queries:
        summarize(directory, query, args.old, args.new)


if __name__ == "__main__":
    main()
