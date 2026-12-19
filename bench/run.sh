#!/bin/zsh
# Honeyguide (Python) against Raven, interpreted and compiled (`crow build`, opt 3),
# the workloads of docs/performance.md. Needs a Honeyguide checkout (HONEYGUIDE,
# default ../honeyguide) installed in the Python that PY names, and a Magpie
# checkout beside this one (../magpie). Usage: bench/run.sh [crow]
C=${1:-crow}
PY=${PY:-python3}
HERE=${0:A:h}
ROOT=${HERE:h}
HG=${HONEYGUIDE:-$ROOT/../honeyguide}
cd $HERE
mkdir -p crow_modules
for p in flow journal llm routing mcp context actions evals; do ln -sfn ../../packages/$p crow_modules/$p; done
ln -sfn ../../../magpie/packages/magpie crow_modules/magpie
for w in w1_steps w3_routing w4_memory; do $C build $w.co > /dev/null || exit 1; done
(cd $ROOT/examples/lead-assignment && $C build main.co > /dev/null) || exit 1
$PY w1_steps.py 200; HG_DURABLE=full $PY w1_steps.py 100
$C run -i w1_steps.co 100; ./w1_steps 200
$PY w3_routing.py 2000; $C run -i w3_routing.co 2000; ./w3_routing 2000
$PY w4_memory.py 500 100; $C run -i w4_memory.co 500 100; ./w4_memory 500 100
echo "lead-assignment, python:"; (cd $HG/examples/lead-assignment && /usr/bin/time -p $PY -m lead_assignment 2>&1 >/dev/null | grep real)
echo "lead-assignment, raven interpreted:"; (cd $ROOT/examples/lead-assignment && rm -rf lead-assignment-data && /usr/bin/time -p $C run -i main.co 2>&1 >/dev/null | grep real)
echo "lead-assignment, raven compiled:"; (cd $ROOT/examples/lead-assignment && rm -rf lead-assignment-data && /usr/bin/time -p ./main 2>&1 >/dev/null | grep real)
