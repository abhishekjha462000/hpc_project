# Final package audit — 8 December 2026

The package was assembled from the submitted cluster archive. The live-tested files under `checks/`, `config/`, `easyconfigs/` and `scripts/` are unchanged. Documentation and analysis were updated locally; no new cluster jobs were run during packaging.

- 24 top-level ReFrame JSON reports parsed; `run_inventory.csv` lists their actual outcomes. Four additional older exploratory JSON reports are preserved under `results/archive/`.
- `bash tests/test_local.sh`: passed (Python and shell syntax, valid/invalid initial affinity, mocked controller failure propagation, overwrite guard, historical CSV reproduction and reference audit). The mock is not a live MPI/Slurm test.
- `python3 analysis/final_foss_analysis.py`: passed against original reports. Verified 42 calibration measurements, median references, exact active thresholds in held-out JSON and 14/14 held-out measurements within bounds. Generated the two new figures and `foss_reference_audit.csv`.
- Historical reference audit: 42 entries; maximum calibration CV 6.077%; one retrospectively out-of-bounds Aion generic diff-NUMA bandwidth result in each of runs 4 and 5.
- Compact evidence: 224 lines (112 AFFINITY and 112 BINARY records) across Aion revised3/foss4 and Iris revised1/foss4b. Both rank numbers and expected numbers of distinct executable paths verified. Affinity is observed before MPI initialization.
- Full Aion revised3: 26 pass. Full Iris revised1: 18 pass, 2 fail, 6 skip. Separate EasyBuild foss validation: 9 pass on Aion, 7 pass and 2 skip on Iris. No single combined full foss invocation is claimed; the Iris full regression failures are preserved.
- Interrupted controllers are recorded in original logs, not counted as successful runs. Full compilation stage directories were not included in the submitted archive. Raw reports and compact evidence are retained.

## Reproduction

Run from the root:

```bash
bash tests/test_local.sh
python3 analysis/final_foss_analysis.py --no-plots
```

Install plotting dependencies from `analysis/requirements.txt` and omit `--no-plots` to regenerate the two new figures. For live cluster execution use the README commands. The engineering tolerances are preliminary; the cause of the Iris-078 regression and the higher Aion bandwidth observations remains unresolved.
