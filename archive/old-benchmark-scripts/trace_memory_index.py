#!/usr/bin/env python3
"""Memory of an index build per phase (macOS, every 2 ms).

Samples the RSS and the physical footprint of `qlever-index` with
`proc_pid_rusage` (the RSS drops when macOS compresses pages, the footprint
does not) and writes the peak of every phase to `fasttrace.json`.
"""
import argparse
import ctypes
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import common as c

FIELDS = ["user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups",
          "pageins", "wired_size", "resident_size", "phys_footprint",
          "proc_start_abstime", "proc_exit_abstime", "child_user_time",
          "child_system_time", "child_pkg_idle_wkups", "child_interrupt_wkups",
          "child_pageins", "child_elapsed_abstime", "diskio_bytesread",
          "diskio_byteswritten"]


class RUsageInfoV2(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64)
                                                   for n in FIELDS]


LIBPROC = ctypes.CDLL("/usr/lib/libproc.dylib")


def sample(pid):
    """(RSS, physical footprint) in bytes."""
    info = RUsageInfoV2()
    if LIBPROC.proc_pid_rusage(pid, 2, ctypes.byref(info)) != 0:
        return None
    return info.resident_size, info.phys_footprint


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("label")
    parser.add_argument("binary_dir")
    parser.add_argument("out_dir")
    parser.add_argument("input", nargs="?",
                        default=Path.home() / "dev-builds/data/dblp/dblp-100M.ttl")
    parser.add_argument("--settings-file",
                        default=c.SCRIPTS / "dblp-build-settings.json")
    parser.add_argument("--index-memory", default="4G")
    args = parser.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("data*"):
        old.unlink()
    log, samples = out / "index.log", []
    with open(log, "w") as f:
        proc = subprocess.Popen(
            [f"{args.binary_dir}/qlever-index", "-i", str(out / "data"), "-F",
             "ttl", "-f", str(args.input), "-s", str(args.settings_file), "-m",
             args.index_memory], stdout=f, stderr=subprocess.STDOUT)
        while proc.poll() is None:
            s = sample(proc.pid)
            if s:
                samples.append((datetime.now(), *s))
            time.sleep(0.002)

    starts = c.phase_starts(c.log_messages(log))
    result = {}
    for (name, begin), (_, end) in zip(starts, starts[1:]):
        phase = [(rss, fp, t) for t, rss, fp in samples if begin <= t < end]
        if phase:
            top = max(phase)
            result[name] = {"rss": round(top[0] / 2**30, 2),
                            "footprint": round(max(x[1] for x in phase) / 2**30, 2),
                            "at_s_into_phase": round((top[2] - begin)
                                                     .total_seconds(), 2)}
    json.dump(result, open(out / "fasttrace.json", "w"), indent=1)
    print(f"{args.label}: {len(samples)} samples, max RSS "
          f"{max(s[1] for s in samples) / 2**30:.2f} GB, max footprint "
          f"{max(s[2] for s in samples) / 2**30:.2f} GB")
    for name, values in result.items():
        print(f"  {name}: {values}")


if __name__ == "__main__":
    main()
