# ULHPC OSU Micro-Benchmarks (OMB 7.5) ReFrame Regression Suite

ReFrame (`4.8.4`) performance regression test suite for **OSU Micro-Benchmarks v7.5** (`osu_latency` at 8 KiB and `osu_bw` at 1 MiB) across **ULHPC Aion** (AMD EPYC 7H12, HDR100 IB) and **ULHPC Iris** (Intel Xeon Broadwell E5-2680 v4, EDR IB).

The suite compares three binary sources—**Prebuilt** (`perf/OSU-Micro-Benchmarks/7.5-gompi-2025a`), **Generic** (Autotools build from upstream source with `toolchain/foss/2025a`), and **EasyBuild** (`OSU-Micro-Benchmarks-7.5-gompi-2025a.eb` via `tools/EasyBuild/5.4.1`)—across topology-aware MPI rank placements (`same_numa`, `diff_numa`, `diff_socket`, `inter_node`).

## Repository Structure

```text
├── config/ulhpc_settings.py          # ReFrame site config (aion:batch, iris:batch, foss-2025a, ulhpc-2025a)
├── checks/
│   ├── fixtures/omb_build.py         # Compile-only fixtures (OsuBuildGeneric, OsuBuildEasyBuild)
│   └── benchmarks/omb_mpi.py         # Parameterized latency & bandwidth checks + per-source REFERENCE_MAP
├── scripts/
│   ├── run_baselines.sbatch          # Portable Slurm controller for standardized runs
│   └── inspect_topology.sh           # Exclusive-node lscpu, hwloc, and IB HCA NUMA capture
├── analysis/analyze_results.py       # None-safe JSON parser, CSV exporter, and summary statistics
├── results/
│   ├── aion_run{1..4}.json           # Standardized Aion runs (run 4 = verification run on final code)
│   ├── iris_run{1..4}.json           # Standardized Iris runs (run 4 = verification run on final code)
│   ├── all_measurements.csv          # Flat CSV export of all 168 standardized measurements
│   └── archive/                      # Archived earlier Iris runs documenting degraded nodes (iris-078/096/102)
└── report/
    ├── aion_topology.txt             # Exclusive Aion node topology (128 cores, 8 NUMA nodes)
    ├── iris_broadwell_topology.txt   # Exclusive Iris Broadwell topology (28 cores, 2 NUMA nodes)
    └── iris_regression_proof.txt     # Live ReFrame regression catch on degraded node iris-078
```

## Prerequisites

All runs execute under the ULHPC `env/testing/2025a` software stack (`devel/ReFrame/4.8.4-GCCcore-14.2.0`). On Iris, `config/ulhpc_settings.py` automatically sets `PMIX_MCA_gds=hash` to avoid shared-memory PMIx GDS initialization failures under Slurm `srun` with OpenMPI 5.

## Running the Regression Suite

Submit the portable Slurm controller from the repository root on the target cluster's access node (the script guards against running with the wrong cluster label via `hostname`):

```bash
# On Aion (access-aion.uni.lu)
sbatch scripts/run_baselines.sbatch aion 1

# On Iris (access-iris.uni.lu)
sbatch -C broadwell scripts/run_baselines.sbatch iris 1
```

You can pass multiple run IDs in one submission (e.g., `sbatch scripts/run_baselines.sbatch aion 1 2 3`).

### Expected Results

* **Aion:** `26/26` test cases run and pass (`0` skipped): 2 build fixtures + 3 binary sources × 4 placements × 2 benchmarks.
* **Iris:** `20/26` test cases run and pass (`6` skipped): Iris Broadwell nodes have 1 NUMA node per socket, so `diff_numa` is automatically skipped.

### Known Hardware Note on Iris (`iris-078`)

Compute node **`iris-078`** remains in the Iris `batch` partition and exhibits degraded inter-node InfiniBand latency (`~5.39 µs` vs. the healthy `3.89 µs` baseline and `4.47 µs` upper bound, even against same-leaf peers on `ib-switch-12`).

If Slurm schedules `iris-078` during a reproduction run, ReFrame will **correctly fail** the `inter_node` latency check (see `report/iris_regression_proof.txt`). To confirm the suite passes cleanly on healthy nodes, re-run from an allocated Broadwell node while excluding `iris-078`:

```bash
srun -p batch --qos=normal -C broadwell -N 1 --ntasks=1 -t 00:15:00 bash -lc '
  unset SLURM_CPUS_PER_TASK SLURM_TRES_PER_TASK SLURM_NTASKS SLURM_NTASKS_PER_NODE \
        SLURM_TASKS_PER_NODE SLURM_MEM_PER_CPU SLURM_MEM_PER_NODE \
        SLURM_CPU_BIND SLURM_CPU_BIND_LIST SLURM_CPU_BIND_TYPE
  module load env/testing/2025a devel/ReFrame/4.8.4-GCCcore-14.2.0
  reframe -C config/ulhpc_settings.py -c checks/ -R -t prebuilt -J "--exclude=iris-078" -r --performance-report
'
```

## Capturing Hardware Topology

Run `scripts/inspect_topology.sh` inside an `--exclusive` allocation so `hwloc` sees all physical cores and NUMA domains:

```bash
# On Aion
srun -p batch --qos=normal -N 1 --exclusive -t 00:05:00 scripts/inspect_topology.sh > report/aion_topology.txt

# On Iris
srun -p batch --qos=normal -C broadwell -N 1 --exclusive -t 00:05:00 scripts/inspect_topology.sh > report/iris_broadwell_topology.txt
```

## Analyzing Results

```bash
# Analyze all 4 standardized runs per cluster (168 measurements) and regenerate results/all_measurements.csv
python3 analysis/analyze_results.py

# Reproduce the exact runs 1-3 baseline medians used to set REFERENCE_MAP
python3 analysis/analyze_results.py --exclude-runs aion_run4 iris_run4 --csv /tmp/baselines_r1_r3.csv

# Inspect the archived slow-node Iris runs (iris-078, iris-096, iris-102)
python3 analysis/analyze_results.py --pattern 'results/archive/iris_interactive_run*.json' --csv /tmp/iris_archive.csv
```
