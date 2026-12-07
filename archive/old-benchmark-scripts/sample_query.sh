#!/bin/zsh
# Samples a QLever server with the macOS profiler `sample` (8 s) while it runs
# one query in a loop with an empty cache. Sum up the result with
# sample_topstack.py.
# Usage: sample_query.sh <binary-dir> <index-prefix> <queries.json> <query-number> <out-file>
set -u
BIN=$1 INDEX=$2 QUERIES=$3 NUMBER=$4 OUT=$5 PORT=9114

$BIN/qlever-server -i $INDEX -p $PORT -m 6GB --cache-max-size 0B > /dev/null 2>&1 &
SERVER=$!
for i in $(seq 1 60); do curl -s localhost:$PORT/ > /dev/null && break; sleep 0.5; done

SPARQL=$(python3 -c "import json, sys; print(json.load(open(sys.argv[1]))[int(sys.argv[2])]['sparql'])" $QUERIES $NUMBER)
(
  for k in $(seq 1 40); do
    curl -s -G localhost:$PORT/ --data-urlencode "cmd=clear-cache" > /dev/null
    curl -s -G localhost:$PORT/ --data-urlencode "query=$SPARQL" --data-urlencode "send=10" \
      -H "Accept: application/qlever-results+json" > /dev/null
  done
) &
LOOP=$!

sleep 1
sample $SERVER 8 -mayDie -file $OUT > /dev/null 2>&1
kill $LOOP 2>/dev/null
kill $SERVER
wait $SERVER 2>/dev/null
