#!/bin/bash
# Invoked by srun immediately before exec'ing OMB. No extra MPI invocation.
set -euo pipefail
mapping=$1
binary=$2
shift 2
rank=${SLURM_PROCID:?missing Slurm rank}
[[ "$rank" == 0 || "$rank" == 1 ]] || { echo "Unexpected rank $rank" >&2; exit 1; }
IFS=, read -r -a cpus <<< "$mapping"
if [[ ${#cpus[@]} == 1 ]]; then expected=${cpus[0]}; else expected=${cpus[$rank]}; fi
actual=$(awk '/^Cpus_allowed_list:/ {print $2}' /proc/$$/status)
if [[ "$actual" != "$expected" ]]; then
    echo "AFFINITY ERROR rank=$rank expected=$expected actual=$actual" >&2
    exit 1
fi
base="/sys/devices/system/cpu/cpu${actual}"
socket=$(<"$base/topology/physical_package_id")
core=$(<"$base/topology/core_id")
shopt -s nullglob
nodes=("$base"/node[0-9]*)
[[ ${#nodes[@]} == 1 ]] || { echo "Cannot determine NUMA node for CPU $actual" >&2; exit 1; }
numa=${nodes[0]##*node}
resolved=$(command -v "$binary")
resolved=$(readlink -f "$resolved")
printf 'AFFINITY rank=%s host=%s cpu=%s socket=%s numa=%s core=%s\n' "$rank" "$(hostname -s)" "$actual" "$socket" "$numa" "$core"
printf 'BINARY rank=%s path=%s\n' "$rank" "$resolved"
exec "$resolved" "$@"
