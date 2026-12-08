#!/bin/bash
# Local smoke tests, no Slurm/MPI/ReFrame required. Requires Linux and taskset.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
python3 -m compileall -q checks config analysis
for script in scripts/*.sh scripts/*.sbatch; do bash -n "$script"; done
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
SLURM_PROCID=0 taskset -c "$cpu" bash scripts/verify_affinity.sh "$cpu" /bin/echo OK
if SLURM_PROCID=0 taskset -c "$cpu" bash scripts/verify_affinity.sh "$((cpu+1))" /bin/true; then
  echo 'ERROR: invalid affinity passed' >&2; exit 1
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/results"
cat > "$tmp/bin/hostname" <<'MOCK'
#!/bin/bash
echo aion-test
MOCK
cat > "$tmp/bin/module" <<'MOCK'
#!/bin/bash
exit 0
MOCK
cat > "$tmp/bin/reframe" <<'MOCK'
#!/bin/bash
for arg in "$@"; do
  case "$arg" in
    --report-file=*) report=${arg#*=};;
  esac
done
printf '{}\n' > "$report"
[[ "$report" != *runbad.json ]] || exit 7
MOCK
chmod +x "$tmp/bin/"*
# HPC shells can export Lmod/module or ReFrame functions that override PATH.
# Explicitly export mock functions into the child Bash, and disable startup hooks.
unset BASH_ENV
export MOCK_BIN="$tmp/bin"
module() { "$MOCK_BIN/module" "$@"; }
reframe() { "$MOCK_BIN/reframe" "$@"; }
hostname() { "$MOCK_BIN/hostname" "$@"; }
export -f module reframe hostname
export PATH="$tmp/bin:$PATH" SLURM_SUBMIT_DIR="$tmp" OMB_EB_TOOLCHAIN=gompi
unset RFM_EXTRA_OPTS
bash scripts/run_baselines.sbatch aion good
if bash scripts/run_baselines.sbatch aion bad after; then
  echo 'ERROR: controller lost failure status' >&2; exit 1
fi
[[ -f "$tmp/results/aion_runafter.json" ]]
if bash scripts/run_baselines.sbatch aion good; then
  echo 'ERROR: controller overwrote existing report' >&2; exit 1
fi
if OMB_EB_TOOLCHAIN=foss bash scripts/run_baselines.sbatch aion wronglabel; then
  echo 'ERROR: uncalibrated foss mode accepted ambiguous label' >&2; exit 1
fi
python3 analysis/analyze_results.py --csv "$tmp/historical.csv" >/dev/null
cmp "$tmp/historical.csv" results/all_measurements.csv
python3 analysis/audit_references.py
printf '\nLocal smoke tests passed. Real Slurm/MPI/ReFrame integration remains untested.\n'
