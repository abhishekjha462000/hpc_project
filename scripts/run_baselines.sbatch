#!/bin/bash -l
#SBATCH -J rfm_omb_ctrl
#SBATCH -p batch
#SBATCH --qos=normal
#SBATCH -N 1
#SBATCH --ntasks=1
#SBATCH --time=04:00:00
#SBATCH -o results/rfm_ctrl_%j.log

# Usage:
#   sbatch scripts/run_baselines.sbatch <cluster> <run_id> [run_id ...]
#   RFM_EXTRA_OPTS="-J exclude=iris-078" sbatch -C broadwell scripts/run_baselines.sbatch iris repro1
# Examples:
#   sbatch scripts/run_baselines.sbatch aion repro1
#   sbatch -C broadwell scripts/run_baselines.sbatch iris repro1

set -uo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: sbatch $0 <cluster> <run_id> [run_id ...]" >&2
  exit 1
fi

CLUSTER="$1"
shift

# Guard against running with the wrong cluster label on the wrong system
HOST="$(hostname -s)"
case "${HOST}" in
  "${CLUSTER}"-*) ;;
  *)
    echo "ERROR: Requested cluster '${CLUSTER}', but controller is running on '${HOST}'" >&2
    exit 1
    ;;
esac

# Prevent child ReFrame sbatch/srun jobs from inheriting controller allocation limits
unset SLURM_CPUS_PER_TASK SLURM_TRES_PER_TASK SLURM_NTASKS SLURM_NTASKS_PER_NODE \
      SLURM_TASKS_PER_NODE SLURM_MEM_PER_CPU SLURM_MEM_PER_NODE \
      SLURM_CPU_BIND SLURM_CPU_BIND_LIST SLURM_CPU_BIND_TYPE

cd "${SLURM_SUBMIT_DIR:-$PWD}" || exit 1
mkdir -p results || exit 1

module load env/testing/2025a devel/ReFrame/4.8.4-GCCcore-14.2.0 || exit 1
export OMB_EB_TOOLCHAIN="${OMB_EB_TOOLCHAIN:-gompi}"
case "$OMB_EB_TOOLCHAIN" in gompi|foss) ;; *) echo "Invalid OMB_EB_TOOLCHAIN" >&2; exit 1;; esac

# Start with required arguments so the array is never empty (Bash 3.2 + nounset).
# Optional flags are whitespace-separated, as in the original RFM_EXTRA_OPTS.
IFS=$' \t\n' read -r -a RFM_ARGS <<< "-C config/ulhpc_settings.py -c checks/ -R ${RFM_EXTRA_OPTS:-}"

# Validate all labels before launching any jobs; avoid overwriting historical data.
for run_id in "$@"; do
  if [[ ! "$run_id" =~ ^[A-Za-z0-9_-]+$ ]]; then
    echo "ERROR: Invalid run label: $run_id" >&2
    exit 1
  fi
  if [[ -e "results/${CLUSTER}_run${run_id}.json" ]]; then
    echo "ERROR: Report already exists for $run_id; choose a fresh label" >&2
    exit 1
  fi
  if [[ "$OMB_EB_TOOLCHAIN" == foss && "$run_id" != foss* ]]; then
    echo "ERROR: Use a run label starting with foss for the uncalibrated foss build" >&2
    exit 1
  fi
done

failed=0
for run_id in "$@"; do
  report="results/${CLUSTER}_run${run_id}.json"
  if [[ -e "$report" ]]; then
    echo "ERROR: Report already exists: $report" >&2
    failed=1
    continue
  fi
  echo "=== Starting ${CLUSTER} Run ${run_id} (EB=$OMB_EB_TOOLCHAIN; $(date)) ==="
  if reframe "${RFM_ARGS[@]}" \
    -r --performance-report \
    --prefix="$PWD/results/evidence/${CLUSTER}_run${run_id}" \
    --report-file="$report"; then
    echo "PASS: ${CLUSTER} Run ${run_id}"
  else
    rc=$?
    echo "WARNING: ${CLUSTER} Run ${run_id} exited with status $rc" >&2
    failed=1
  fi
done

echo "=== All ${CLUSTER} runs completed ($(date)); failure flag=$failed ==="
exit "$failed"
