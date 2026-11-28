#!/bin/bash -l
#SBATCH -J rfm_aion_ctrl
#SBATCH -p batch
#SBATCH --qos=normal
#SBATCH -N 1
#SBATCH --ntasks=1
#SBATCH --time=04:00:00
#SBATCH -o results/aion_ctrl_%j.log

# Prevent child ReFrame sbatch/srun jobs from inheriting controller allocation limits
unset SLURM_CPUS_PER_TASK SLURM_TRES_PER_TASK SLURM_NTASKS SLURM_NTASKS_PER_NODE \
      SLURM_TASKS_PER_NODE SLURM_MEM_PER_CPU SLURM_MEM_PER_NODE \
      SLURM_CPU_BIND SLURM_CPU_BIND_LIST SLURM_CPU_BIND_TYPE

cd ~/ulhpc-omb-reframe
module load env/testing/2025a devel/ReFrame/4.8.4-GCCcore-14.2.0

for i in 2 3; do
  echo "=== Starting Aion Run $i ($(date)) ==="
  reframe -C config/ulhpc_settings.py \
    -c checks/ -R \
    -r --performance-report \
    --report-file=results/aion_run${i}.json
done
echo "=== All Aion runs completed ($(date)) ==="
