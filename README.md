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
│   ├── run_baselines.sbatch          # Portable Slurm controller (supports RFM_EXTRA_OPTS)
│   └── inspect_topology.sh           # Exclusive-node lscpu, hwloc, and IB HCA NUMA capture
├── analysis/analyze_results.py       # None-safe JSON parser, CSV exporter, and summary statistics
├── results/
│   ├── aion_run{1..3}.json           # Standardized Aion baseline runs
│   ├── aion_run4.json                # Earlier verification run (one-sided references; see note below)
│   ├── aion_run5.json                # Final verification run on committed two-sided references
│   ├── iris_run{1..3}.json           # Standardized Iris baseline runs
│   ├── iris_run4.json                # Earlier verification run (one-sided references)
│   ├── iris_run5.json                # Final verification run on committed two-sided references
│   ├── all_measurements.csv          # Flat CSV export of standardized measurements
│   └── archive/                      # Archived earlier Iris runs documenting degraded nodes (iris-078/096/102)
└── report/
    ├── aion_topology.txt             # Exclusive Aion node topology (128 cores, 8 NUMA nodes)
    ├── iris_broadwell_topology.txt   # Exclusive Iris Broadwell topology (28 cores, 2 NUMA nodes)
    ├── aion_switch_topology.txt      # Slurm Level-0 InfiniBand switch layout on Aion
    ├── iris_switch_topology.txt      # Slurm Level-0 InfiniBand switch layout on Iris
    ├── aion_swap_test.txt            # Manual binary/env swap test on aion-0159 (job 16377808)
    └── iris_regression_proof.txt     # Live ReFrame regression catch on degraded node iris-078
```

## Prerequisites

* **Software stack:** ULHPC `env/testing/2025a` (`devel/ReFrame/4.8.4-GCCcore-14.2.0`). On Iris, `config/ulhpc_settings.py` sets `PMIX_MCA_gds=hash` to avoid shared-memory PMIx GDS initialization failures under Slurm `srun` with OpenMPI 5.
* **Internet access & build time:** Compute nodes require outbound internet access because `OsuBuildGeneric` downloads the OMB 7.5 tarball via `curl` from `mvapich.cse.ohio-state.edu` and `OsuBuildEasyBuild` fetches the source tarball via EasyBuild. Each full run rebuilds both fixtures; the EasyBuild stage takes ~5 minutes.

## Running the Regression Suite

Submit the portable Slurm controller from the repository root on the target cluster's access node. **Use a new run label (such as `repro1`)** so you do not overwrite the committed baseline files (`results/aion_run1..3.json` and `results/iris_run1..3.json`):

```bash
# On Aion (access-aion.uni.lu)
sbatch scripts/run_baselines.sbatch aion repro1

# On Iris (access-iris.uni.lu)
sbatch -C broadwell scripts/run_baselines.sbatch iris repro1
```

You can pass extra ReFrame options through `RFM_EXTRA_OPTS`, for example to exclude a known degraded node or run a single tag:

```bash
RFM_EXTRA_OPTS="-J exclude=iris-078" sbatch -C broadwell scripts/run_baselines.sbatch iris repro1
```

### Expected Results

* **Aion:** `26` test cases run (`0` skipped): 2 build fixtures + 3 binary sources × 4 placements × 2 benchmarks. In Run 5, `25/26` passed; `OsuGenericBuildTest` `diff_numa` `osu_bw` tripped the `+25%` upper bound (`16,696 MB/s`), a repeatable finding documented below rather than a suite error.
* **Iris:** `20/26` test cases run and pass (`6` skipped): Iris Broadwell nodes have 1 NUMA node per socket, so `diff_numa` is automatically skipped.

### Known Hardware Note on Iris (`iris-078`)

Compute node **`iris-078`** remains in the Iris `batch` partition and exhibits degraded inter-node InfiniBand latency (`~5.39 µs` vs. the healthy `3.89 µs` baseline and `4.47 µs` upper bound, even against same-leaf peers on `ib-switch-12`; see `report/iris_switch_topology.txt`).

If Slurm schedules `iris-078` during a reproduction run, ReFrame will **correctly fail** the `inter_node` latency check (see `report/iris_regression_proof.txt`). To confirm the suite passes cleanly on healthy nodes, exclude `iris-078` via `RFM_EXTRA_OPTS` above, or run the `prebuilt` subset directly:

```bash
srun -p batch --qos=normal -C broadwell -N 1 --ntasks=1 -t 01:00:00 bash -lc '
  unset SLURM_CPUS_PER_TASK SLURM_TRES_PER_TASK SLURM_NTASKS SLURM_NTASKS_PER_NODE \
        SLURM_TASKS_PER_NODE SLURM_MEM_PER_CPU SLURM_MEM_PER_NODE \
        SLURM_CPU_BIND SLURM_CPU_BIND_LIST SLURM_CPU_BIND_TYPE
  module load env/testing/2025a devel/ReFrame/4.8.4-GCCcore-14.2.0
  reframe -C config/ulhpc_settings.py -c checks/ -R -t prebuilt -J exclude=iris-078 -r --performance-report
'
```

### Reference & Verification Notes

* **Runs 1–3 vs. Aion `inter_node` latency:** All per-source references equal the runs 1–3 medians *except* Aion `inter_node` latency (`3.90 µs`, `+20%` = `4.68 µs`). The runs 1–3 medians (`4.32–4.36 µs`) reflect cross-leaf spine hops; anchoring to the same-leaf level (`3.89–4.03 µs` observed in runs 1 and 4, documented in `report/aion_switch_topology.txt`) still passes spine-hop pairs while closing the blind spot on same-leaf pairs. Because run 4 informed this value, run 4 is not an independent check for Aion `inter_node` latency.
* **Run 4 vs. Run 5 & Diagnostic Checks:** `aion_run4.json` and `iris_run4.json` ran under the earlier one-sided references. Under the committed two-sided `REFERENCE_MAP`, `iris_run5.json` passed `20/26` (and an explicit cross-switch check on `iris-070,iris-080` across `ib-switch-11`/`ib-switch-12` passed at `4.09 µs`, well inside `+15%`; archived in `results/archive/iris_crossswitch_check.json`). On Aion, `aion_run5.json` passed `25/26`, with the `+25%` upper bandwidth guard catching a `16,696 MB/s` `OsuGenericBuildTest` `diff_numa` spike (repeating the `17,408 MB/s` spike in run 4). A manual exclusive-node swap test on `aion-0159` (`report/aion_swap_test.txt`) could not reproduce the spike: all four binary/environment combinations (`Prebuilt`/`Generic` × `gompi`/`foss-2025a`) returned normal values (`11,969–12,126 MB/s`). The spike has so far appeared only in ReFrame runs 4 and 5, and its root cause remains open.

## Capturing Hardware & Switch Topology

Run `scripts/inspect_topology.sh` inside an `--exclusive` allocation so `hwloc` sees all physical cores and NUMA domains, and capture Slurm's Level-0 switch layout with `scontrol show topology`:

```bash
# On Aion
srun -p batch --qos=normal -N 1 --exclusive -t 00:05:00 scripts/inspect_topology.sh > report/aion_topology.txt
scontrol show topology > report/aion_switch_topology.txt

# On Iris
srun -p batch --qos=normal -C broadwell -N 1 --exclusive -t 00:05:00 scripts/inspect_topology.sh > report/iris_broadwell_topology.txt
scontrol show topology > report/iris_switch_topology.txt
```

## Analyzing Results

```bash
# Analyze all standardized runs and regenerate results/all_measurements.csv
python3 analysis/analyze_results.py

# Reproduce the runs 1-3 baseline medians (note: Aion inter_node latency is anchored to 3.90 us; see above)
python3 analysis/analyze_results.py --exclude-runs aion_run4 iris_run4 aion_run5 iris_run5 --csv /tmp/baselines_r1_r3.csv

# Inspect the archived slow-node Iris runs (iris-078, iris-096, iris-102)
python3 analysis/analyze_results.py --pattern 'results/archive/iris_interactive_run*.json' --csv /tmp/iris_archive.csv
```
