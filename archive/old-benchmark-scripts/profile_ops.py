#!/usr/bin/env python3
"""Time per operation of every query from the runtime information of QLever.

Starts a server on an existing index, runs every query once as warm-up and
then --runs times with an empty cache, and writes per query the median time
of every kind of operation (`Join`, `Sort`, ...) and one runtime tree.
"""
import argparse
import json
import statistics
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

import common as c

KINDS = ["IndexScan", "Index scan", "Join", "Sort", "OrderBy", "ORDER BY",
         "GroupBy", "GROUP BY", "Distinct", "DISTINCT", "OptionalJoin",
         "Optional", "Minus", "MINUS", "Filter", "FILTER", "Bind", "BIND",
         "Union", "UNION", "TransitivePath", "Values", "VALUES", "ExistsJoin",
         "Exists", "MultiColumnJoin", "Limit"]


def kind(description):
    d = description.split("(")[0].split(" on ")[0].strip()
    return next((k for k in KINDS if d.lower().startswith(k.lower())), d[:40])


def time_per_kind(node, acc):
    acc[kind(node.get("description", "?"))].append(node.get("operation_time", 0))
    for child in node.get("children", []):
        time_per_kind(child, acc)


def run_with_tree(port, sparql):
    c.clear_cache(port)
    request = urllib.request.Request(
        f"http://localhost:{port}/?" + urllib.parse.urlencode(
            {"query": sparql, "send": "10"}),
        headers={"Accept": "application/qlever-results+json"})
    data = json.loads(urllib.request.urlopen(request, timeout=120).read())
    return data["runtimeInformation"]["query_execution_tree"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("binary_dir")
    parser.add_argument("index_prefix")
    parser.add_argument("queries_json")
    parser.add_argument("out_json")
    parser.add_argument("only", nargs="*", metavar="NN",
                        help="only the queries with these numbers (00, 01, ...)")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--port", type=int, default=9113)
    parser.add_argument("--memory", default="6GB")
    args = parser.parse_args()

    queries = [(c.query_name(i, q), q) for i, q in
               enumerate(json.load(open(args.queries_json)))
               if not args.only or f"{i:02d}" in args.only]
    log = Path(args.out_json).with_suffix(".server.log")
    proc, _ = c.start_server(args.binary_dir, args.index_prefix, args.port,
                             args.memory, log, timeout="60s")
    result = {}
    try:
        for name, query in queries:
            run_with_tree(args.port, query["sparql"])  # warm-up
            runs = []
            for _ in range(args.runs):
                tree = run_with_tree(args.port, query["sparql"])
                acc = defaultdict(list)
                time_per_kind(tree, acc)
                runs.append({k: sum(v) for k, v in acc.items()}
                            | {"__total": tree.get("total_time", 0)})
            keys = set().union(*runs)
            result[name] = {k: statistics.median(r.get(k, 0) for r in runs)
                            for k in keys}
            result["__tree_" + name] = tree
            c.say(f"{name}: {result[name]['__total']:.0f} ms")
    finally:
        c.stop_server(proc)
    json.dump(result, open(args.out_json, "w"), indent=1)


if __name__ == "__main__":
    main()
