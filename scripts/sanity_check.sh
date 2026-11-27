#!/usr/bin/env bash
#SBATCH -p batch
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH -t 0:05:00
#SBATCH -J omb_sanity
#SBATCH -o results_sanity_%j.out

module load env/testing/2025a
module load perf/OSU-Micro-Benchmarks/7.5-gompi-2025a

echo "=== Node: $(hostname) ==="
echo "--- Same NUMA (0,1) Latency ---"
srun -n 2 --cpu-bind=map_cpu:0,1 osu_latency -m 8192:8192

echo "--- Same Socket, Diff NUMA (0,16) Latency ---"
srun -n 2 --cpu-bind=map_cpu:0,16 osu_latency -m 8192:8192

echo "--- Diff Socket (0,64) Latency ---"
srun -n 2 --cpu-bind=map_cpu:0,64 osu_latency -m 8192:8192

echo "--- Same NUMA (0,1) Bandwidth ---"
srun -n 2 --cpu-bind=map_cpu:0,1 osu_bw -m 1048576:1048576
