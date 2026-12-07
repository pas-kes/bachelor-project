#!/usr/bin/env python3
"""Compare the top of the stacks of two `sample` outputs (sample_query.sh).

Prints the functions of `qlever-server` with the most samples on top of the
stack, without template arguments, for both files side by side.
"""
import argparse
import re
from collections import Counter


def simplify(name):
    """Function name without template arguments and parameters."""
    out, depth = [], 0
    for ch in name:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return re.sub(r"\(.*", "", "".join(out)).strip()


def top_of_stack(path):
    counts, on = Counter(), False
    for line in open(path):
        if "Sort by top of stack" in line:
            on = True
            continue
        m = re.match(r"\s+(.*?)\s+\(in ([^)]*)\)\s+(\d+)\s*$", line) if on else None
        if m and m.group(2) == "qlever-server":
            counts[simplify(m.group(1))] += int(m.group(3))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--top", type=int, default=14)
    args = parser.parse_args()

    old, new = top_of_stack(args.old), top_of_stack(args.new)
    print(f"samples in qlever-server: old {sum(old.values())}, "
          f"new {sum(new.values())}")
    for name in sorted(set(old) | set(new),
                       key=lambda k: -(old[k] + new[k]))[:args.top]:
        print(f"  {old[name]:6d} {new[name]:6d}  {name[:110]}")


if __name__ == "__main__":
    main()
