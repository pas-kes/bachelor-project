"""Helpers that more than one of the benchmark scripts needs."""
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def say(message):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def run_text(cmd):
    """Output of a command, or "" if it fails."""
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def image_tag(label, checkout):
    """Tag of the Docker image of a checkout. It is a hash of the files that
    the image is built from, so a change in tests or docs reuses the image."""
    sources = ["src", "CMakeLists.txt", "CompilationInfo.cmake",
               "GitVersion.cmake", "Dockerfile", "docker-entrypoint.sh"]
    files = run_text(["git", "-C", str(checkout), "ls-files", "-co",
                      "--exclude-standard", "--", *sources]).splitlines()
    digest = hashlib.sha1()
    for name in sorted(files):
        path = Path(checkout) / name
        if path.is_file():
            digest.update(name.encode() + sha256(path).encode())
    return f"qlever-bench-{label}:{digest.hexdigest()[:12]}"


# The result file of `qlever benchmark-queries` is YAML. PyYAML is not in the
# standard library, but the Python of the `qlever` tool has it, so the file is
# read with that Python.
READ_YAML = r"""
import json, sys, yaml
out = []
for q in yaml.safe_load(open(sys.argv[1]))["queries"]:
    info = q.get("runtime_info") or {}
    out.append({"name": q["name"], "query": q.get("query"),
                "client_s": info.get("client_time"),
                "size": q.get("result_size"), "error": q.get("error")})
print(json.dumps(out))
"""


def read_results_yaml(path):
    """name, query, client_s, size and error of every query of a result file.
    A failed query has `size` None."""
    qlever = shutil.which("qlever")
    if not qlever:
        sys.exit("The `qlever` tool is needed (pip install qlever).")
    first_line = open(qlever).readline().strip()
    python = first_line[2:] if first_line.startswith("#!") else sys.executable
    out = subprocess.check_output([python, "-c", READ_YAML, str(path)],
                                  text=True)
    return json.loads(out)
