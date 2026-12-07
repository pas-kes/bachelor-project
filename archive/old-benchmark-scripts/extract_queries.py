#!/usr/bin/env python3
"""Queries of QLever's `e2e/scientists_queries.yaml` as JSON.

Not a general YAML parser, it only knows the structure of this file
(`- query: <name>`, `type: <type>`, `sparql: |` block), so no PyYAML is
needed. Optionally only the queries of one type.
"""
import argparse
import json
import sys


def read_block(lines, i):
    """The indented block that starts at line i, and the next line after it."""
    body, indent = [], None
    while i < len(lines):
        line = lines[i]
        if line.strip():
            current = len(line) - len(line.lstrip(" "))
            indent = current if indent is None else indent
            if current < indent:
                break
            body.append(line[indent:].rstrip("\n"))
        else:
            body.append("")
        i += 1
    return "\n".join(body).strip(), i


def extract_queries(path):
    lines = open(path, encoding="utf-8").readlines()
    queries, name, qtype, i = [], None, None, 0
    while i < len(lines):
        stripped = lines[i].strip()
        i += 1
        if stripped.startswith("- query:"):
            name, qtype = stripped[len("- query:"):].strip(), None
        elif stripped.startswith("type:"):
            qtype = stripped[len("type:"):].strip()
        elif stripped.startswith("sparql:") and name is not None:
            sparql, i = read_block(lines, i)
            queries.append({"name": name, "type": qtype, "sparql": sparql})
            name = None
    return queries


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("yaml_file")
    parser.add_argument("type", nargs="?", help="only queries of this type")
    args = parser.parse_args()

    queries = extract_queries(args.yaml_file)
    if args.type:
        queries = [q for q in queries if q["type"] == args.type]
    print(json.dumps(queries, indent=2))
    print(f"# {len(queries)} queries", file=sys.stderr)


if __name__ == "__main__":
    main()
