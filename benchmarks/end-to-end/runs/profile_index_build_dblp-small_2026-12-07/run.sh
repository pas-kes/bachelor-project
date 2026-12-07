#!/bin/bash
# perf profile of the index build of dblp-small (5M triples) per build, in a throwaway container.
set -u
OUT=$1; shift
PERF='P=$(ls /usr/lib/linux-tools/*/perf | head -1); $P'
for spec in "$@"; do
  label=${spec%%=*}; image=${spec#*=}; name=qlprof-idx-$label
  docker rm -f $name >/dev/null 2>&1
  docker run -d --privileged --name $name -e QLEVER_DISABLE_KERNEL_BUG_WORKAROUND=1 --memory 14g \
    -v $HOME/dev-builds/data/dblp-small:/data:ro --entrypoint bash $image -c "sleep infinity" >/dev/null
  docker exec -u 0 $name bash -c 'apt-get update -qq >/dev/null && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq linux-tools-generic binutils >/dev/null 2>&1; echo -1 > /proc/sys/kernel/perf_event_paranoid'
  IDX='mkdir -p /tmp/idx && cd /tmp/idx && echo "{ \"num-triples-per-batch\": 1000000 }" > dblp.settings.json && /qlever/qlever-index -i dblp -s dblp.settings.json --vocabulary-type on-disk-compressed'
  for f in 0_0 0_1 dblp dblp_omids omid_url; do IDX="$IDX -f <(gunzip -c /data/$f.ttl.gz) -g - -F ttl -p false"; done
  IDX="$IDX --stxxl-memory 3G > dblp.index-log.txt 2>&1"
  # one run without perf for the times of the phases, then one under perf
  docker exec -u 0 $name bash -c "$IDX" ; docker exec -u 0 $name cat /tmp/idx/dblp.index-log.txt > $OUT/$label-noperf.index-log.txt
  docker exec -u 0 $name bash -c "rm -rf /tmp/idx; $PERF record -F 999 --call-graph dwarf,8192 -o /tmp/perf.data -- bash -c '$(echo "$IDX" | sed "s/'/'\\\\''/g")' > /tmp/perf.log 2>&1"
  docker exec -u 0 $name cat /tmp/idx/dblp.index-log.txt > $OUT/$label-perf.index-log.txt
  docker exec -u 0 $name bash -c "cd /tmp && $PERF report -i perf.data --stdio --no-children --comm qlever-index --sort symbol --percent-limit 0.3 -g none 2>/dev/null" > $OUT/$label-flat.txt
  docker exec -u 0 $name bash -c "cd /tmp && $PERF report -i perf.data --stdio --children --comm qlever-index --sort symbol --percent-limit 2 -g none 2>/dev/null" > $OUT/$label-inclusive.txt
  docker exec -u 0 $name bash -c "cd /tmp && $PERF report -i perf.data --stdio --no-children --comm qlever-index --sort symbol --percent-limit 2 -g caller,0.5,callee --max-stack 12 2>/dev/null | head -1500" > $OUT/$label-callers.txt
  docker exec -u 0 $name bash -c "cd /tmp && $PERF report -i perf.data --stdio --no-children --sort comm 2>/dev/null | grep -v '^#' | head; tail -3 /tmp/perf.log" > $OUT/$label-summary.txt
  docker rm -f $name >/dev/null
  echo "$label done"
done
