#!/usr/bin/env bash
# DBLP benchmark of both layouts for another (Linux) machine: builds
# qlever-index and qlever-server from one checkout with and without
# USE_SPLIT_LAYOUT, gets DBLP with the official Qleverfile and runs per layout
# REPETITIONS index builds and runs of the example queries (alternating).
# Everything goes into results.tar.gz.
# Usage: dblp_split_layout_benchmark.sh <qlever-source> [<workdir>]
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <qlever-source> [<workdir>]" >&2
  exit 1
fi

SOURCE=$(realpath "$1")
WORKDIR=$(realpath -m "${2:-dblp-split-benchmark}")
RESULTS=$WORKDIR/results
REPETITIONS=${REPETITIONS:-3}
mkdir -p "$RESULTS"
cd "$WORKDIR"

{ git -C "$SOURCE" rev-parse HEAD; uname -a; nproc; free -g; } > "$RESULTS/machine.txt"

for V in default split; do
  [ "$V" = split ] && FLAG=ON || FLAG=OFF
  cmake -S "$SOURCE" -B "build-$V" -G Ninja -DCMAKE_BUILD_TYPE=Release -DUSE_SPLIT_LAYOUT=$FLAG > "$RESULTS/build-$V.log"
  cmake --build "build-$V" --target qlever-index qlever-server >> "$RESULTS/build-$V.log"
done

[ -f Qleverfile ] || qlever setup-config dblp
ls ./*.gz > /dev/null 2>&1 || qlever get-data

for R in $(seq "$REPETITIONS"); do
  for V in $( ((R % 2)) && echo default split || echo split default ); do
    echo "repetition $R: $V"
    /usr/bin/time -v qlever index --name "dblp-$V" --overwrite-existing \
      --index-binary "$WORKDIR/build-$V/qlever-index" > "$RESULTS/index-$V-$R.log" 2>&1
    qlever index-stats --name "dblp-$V" > "$RESULTS/index-stats-$V-$R.txt"
    qlever start --name "dblp-$V" --server-binary "$WORKDIR/build-$V/qlever-server" > /dev/null
    qlever benchmark-queries --example-queries --clear-cache yes \
      --results-dir "$RESULTS" --result-file "dblp.$V-$R" > "$RESULTS/queries-$V-$R.txt"
    grep VmHWM "/proc/$(pgrep -f "qlever-server.*dblp-$V")/status" > "$RESULTS/server-peak-$V-$R.txt"
    qlever stop --name "dblp-$V" > /dev/null
  done
done

tar -czf results.tar.gz results
echo "Done, please send $WORKDIR/results.tar.gz"
