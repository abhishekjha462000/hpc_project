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
# Examples:
#   sbatch scripts/run_baselines.sbatch aion 1
#   sbatch -C broadwell scripts/run_baselines.sbatch iris 1 2 3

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

cd "${SLURM_SUBMIT_DIR:-$PWD}"
mkdir -p results

module load env/testing/2025a devel/ReFrame/4.8.4-GCCcore-14.2.0

for run_id in "$@"; do
  echo "=== Starting ${CLUSTER} Run ${run_id} ($(date)) ==="
  reframe -C config/ulhpc_settings.py \
    -c checks/ -R \
    -r --performance-report \
    --report-file="results/${CLUSTER}_run${run_id}.json" || \
    echo "WARNING: ${CLUSTER} Run ${run_id} exited with status $?"
done

echo "=== All ${CLUSTER} runs completed ($(date)) ==="
