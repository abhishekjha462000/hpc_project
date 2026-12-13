# ULHPC OSU Micro-Benchmarks 7.5 — ReFrame regression suite

This suite tests two-rank MPI point-to-point latency (8,192 bytes) and bandwidth (1,048,576 bytes) on ULHPC Aion and Iris Broadwell CPU nodes with ReFrame 4.8.4 and `env/testing/2025a`. It compares three acquisition methods: prebuilt OMB 7.5 (`gompi/2025a`), generic Autotools compilation (`foss/2025a`), and EasyBuild compilation (assignment configuration `foss/2025a`, with `gompi/2025a` retained for historical reproduction).

## Repository layout

- `config/ulhpc_settings.py`: Slurm partitions, programming environments and Iris PMIx configuration.
- `checks/fixtures/omb_build.py`: compilation-only fixtures for Generic and EasyBuild.
- `checks/benchmarks/omb_mpi.py`: parameterized tests, topology map and per-source references.
- `easyconfigs/`: custom OMB 7.5 foss EasyBuild recipe.
- `scripts/`: Slurm controller, CPU-affinity wrapper and topology capture.
- `analysis/`: JSON analysis, historical reference audit and figure generation.
- `results/`: raw ReFrame JSON and separate historical, calibration and validation CSVs.
- `report/`: performance analysis, topology, compact evidence and figures.
- `tests/test_local.sh`: Linux smoke tests (not a substitute for Slurm/MPI execution).
- `index.html`: interactive 23-slide project presentation.

## Run the assignment configuration

From the repository root on the appropriate access node, submit the controller. `foss/2025a` is now the default EasyBuild toolchain, so no environment variable is needed. Use any fresh run label that has not been used before (`results/<cluster>_run<label>.json` must not exist). The `results/` directory must exist before submission.

```bash
mkdir -p results
# Aion
sbatch scripts/run_baselines.sbatch aion "repro_$(date +%Y%m%d_%H%M%S)"
# Iris (Broadwell only); longer controller allowance for queue delays
sbatch -C broadwell --time=12:00:00 scripts/run_baselines.sbatch iris "repro_$(date +%Y%m%d_%H%M%S)"
```

To reproduce the historical `gompi` EasyBuild build:

```bash
OMB_EB_TOOLCHAIN=gompi sbatch scripts/run_baselines.sbatch aion "gompi_repro_$(date +%Y%m%d_%H%M%S)"
```

Expected on healthy nodes: Aion 26 passes (24 performance tests and 2 build fixtures); Iris 20 passes and 6 topology skips (18 performance tests and 2 fixtures). A genuine performance failure should not be suppressed. The full `foss`-selected suite is the intended reproduction command. Full runs with the default `foss` configuration were completed on December 8–9: Aion `results/aion_runrepro1.json` (26/26 passed) and Iris `results/iris_runrepro1.json` (19 passed, 6 skipped, 1 failure on `iris-103`; see below).

Run only EasyBuild with `RFM_EXTRA_OPTS='-t easybuild'`, or prebuilt with `RFM_EXTRA_OPTS='-t prebuilt'`. To reproduce the historical toolchain, explicitly set `OMB_EB_TOOLCHAIN=gompi` and choose a fresh label (e.g. `gompi_repro1`). Never reuse a completed label. The controller passes extra ReFrame options through to the test process and exits nonzero on failures.

Use `squeue -u $USER`, `sacct -j JOBID --format=JobID,State,ExitCode,Elapsed` and `tail -n 80 results/rfm_ctrl_JOBID.log`. A controller can wait for child Slurm jobs; benchmark walltime is five minutes, not the controller walltime. Inspect the final `[PASSED]`/`[FAILED]` line, numeric reference values and actual bounds. Evidence is under `results/evidence/<cluster>_run<label>/`. Preserve compact logs before cleaning stages. Compute nodes need source-download access. The generic download is SHA-256 checked.

### Known slow nodes on Iris (iris-078, iris-103)

`iris-078` was independently caught twice: in the `inter_node` latency regression proof (5.27–5.39 µs vs. the 4.47 µs upper limit; see `report/iris_regression_proof.txt`) and in the December `iris_runrevised1` prebuilt `same_numa` failures below. If Slurm places a test on `iris-078`, failed tests there are the regression suite correctly detecting a known degraded node, not a suite error.

`iris-103` was caught in the December 9 reproduction run (`results/iris_runrepro1.json`): `OsuGenericBuildTest` `diff_socket` `osu_bw` measured 7168.97 MB/s against a 16564 MB/s reference (-57%, below the 14,576 MB/s lower limit) and failed. Rerunning the same test on `iris-076` passed at 16391.49 MB/s (`results/iris_runrecheck1.json`), confirming a node-associated deviation rather than a suite or reference problem. To confirm a clean pass on healthy nodes, exclude both:

```bash
RFM_EXTRA_OPTS="-J exclude=iris-078,iris-103" sbatch -C broadwell --time=12:00:00 scripts/run_baselines.sbatch iris "repro_$(date +%Y%m%d_%H%M%S)"
```

## Placement and validation

| Placement | Aion CPU IDs | Iris Broadwell CPU IDs |
|---|---|---|
| same_numa | 0,1 | 0,2 |
| diff_numa (same socket) | 0,16 | Not applicable |
| diff_socket | 0,64 | 0,1 |
| inter_node | 0 on each node | 0 on each node |

The `verify_affinity.sh` wrapper checks kernel CPU affinity and records rank, host, CPU, socket, NUMA, core and executable path immediately before executing OMB. ReFrame checks the expected topology, positive fixed-size result and execution exit code. This does not measure changes to affinity inside MPI after initialization. Exclusive benchmark allocations reduce interference. `trap_job_errors=False` is intentional: enabling the global trap caused compilation-only fixture sanity failures in ReFrame 4.8.4. The build fixture checks, ReFrame build-job handling and explicit benchmark exit-code assertion remain in place. The Iris partition uses `PMIX_MCA_gds=hash` for the observed PMIx compatibility issue.

## December 2026 verification

| Cluster / run | Checks | Result |
|---|---|---|
| Aion `revised3` (gompi EasyBuild) | 26 | 26 pass |
| Iris `revised1` (gompi EasyBuild) | 26 | 18 pass, 2 performance failures, 6 skip |
| Aion `foss1`, `foss2`, `foss3` | 9 each | 24 calibration measurements |
| Iris `foss1`, `foss2b`, `foss3` | 9 each | 18 calibration measurements, expected skips |
| Aion `foss4` | 9 | 9 pass, active references |
| Iris `foss4b` | 9 | 7 pass, 2 skip, active references |
| Aion `repro1` (foss default, full suite) | 26 | 26 pass |
| Iris `repro1` (foss default, full suite) | 26 | 19 pass, 1 performance failure on iris-103, 6 skip |
| Iris `recheck1` (failed test only) | 2 | 2 pass on iris-076 |

The Iris `revised1` failures were both prebuilt same-NUMA tests on `iris-078`, reinforcing the earlier `inter_node` latency regression observed on the same node (`report/iris_regression_proof.txt`). Prior prebuilt tests passed; the December full run remains a real failed regression run, not an all-green result. The initial CPU placement was correct; the cause is unresolved. The Iris `foss2` and `foss4` attempts were interrupted by controller time limits; the completed retries are `foss2b` and `foss4b`. Preserve failed and interrupted evidence separately.

## Reference values and analysis

There are 42 applicable performance configurations in the assignment (24 Aion + 18 Iris). The historical 42 reference entries remain available for the original sources/toolchains; the 14 new EasyBuild foss references are separate medians from three runs per cluster. The independent validation samples are not used in those medians. Aion historical inter-node latency was anchored using same-leaf observations, including run 4, so that run is not independent for that reference. See `report/performance_analysis.md` for limits and anomalies.

```bash
# Historical reports (runs 1–5 only)
python3 analysis/analyze_results.py
python3 analysis/audit_references.py
# New EasyBuild foss calibration (separate CSVs)
python3 analysis/analyze_results.py --pattern 'results/aion_runfoss[1-3].json' --csv results/aion_foss_measurements.csv
python3 analysis/analyze_results.py --pattern 'results/iris_runfoss[123]*.json' --csv results/iris_foss_measurements.csv
# Use the Iris glob only with the three named successful files present; prefer the exact-file audit below.
python3 analysis/analyze_results.py --pattern 'results/aion_runfoss4.json' --csv results/aion_foss_validation.csv
python3 analysis/analyze_results.py --pattern 'results/iris_runfoss4b.json' --csv results/iris_foss_validation.csv
# New figures and exact-file audit, with matplotlib installed
python3 analysis/final_foss_analysis.py
```

Historical figures can be regenerated with `analysis/generate_figures.py`; the new script reads explicitly named calibration and validation JSON files and does not overwrite historical outputs. Install dependencies in a local virtual environment with `pip install -r analysis/requirements.txt` (Python >= 3.11 for the pinned plotting dependencies).

## Topology and reproducibility

Use `scripts/inspect_topology.sh` inside an exclusive allocation (add `-C broadwell` on Iris), and `scontrol show topology` to capture switch locality. The original captures are retained in `report/`. Run `bash tests/test_local.sh` on Linux for mocked controller and historical audit checks. These tests do not establish live cluster validity. Run `python3 analysis/final_foss_analysis.py --no-plots` to repeat the new reference audit without plotting dependencies. See `report/final_audit.md` for the packaged audit results. Raw logs and JSON retain original cluster paths and usernames; review before publishing publicly.

The engineering bounds are preliminary: three calibration allocations and one held-out validation per cluster do not establish long-term stability or false-alarm probabilities. Keep both unexpectedly high bandwidth and degraded-node results; do not silently exclude them or widen thresholds to obtain a pass.
