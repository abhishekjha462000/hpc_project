#!/usr/bin/env python3
"""Audit the committed gompi-era reference map against historical runs 1–5."""
import ast
import csv
import statistics as stats
from pathlib import Path
from analyze_results import load_records

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / 'checks/benchmarks/omb_mpi.py').read_text())
refs = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == 'REFERENCE_MAP' for t in n.targets))
records = load_records(str(ROOT / 'results/*_run[1-5].json'), set(), set())
rows = []
for partition, sources in refs.items():
    cluster = partition.split(':')[0]
    for source, benchmarks in sources.items():
        for benchmark, placements in benchmarks.items():
            for placement, (ref, lo, hi, unit) in placements.items():
                selected = [r for r in records if (r['system'], r['source'].lower(), r['benchmark'], r['placement'])
                            == (cluster, source, benchmark, placement)]
                calibration = [r['value'] for r in selected if r['run'] in {f'{cluster}_run{i}' for i in (1, 2, 3)}]
                verification = {r['run']: r['value'] for r in selected if r['run'] in {f'{cluster}_run4', f'{cluster}_run5'}}
                if len(calibration) != 3 or len(verification) != 2:
                    raise ValueError(f'Incomplete historical measurements for {cluster}/{source}/{benchmark}/{placement}')
                low, high = ref * (1 + lo), ref * (1 + hi)
                med = stats.median(calibration)
                cv = 100 * stats.stdev(calibration) / stats.mean(calibration)
                max_dev = 100 * max(abs(x - med) for x in calibration) / med
                v4, v5 = [verification[f'{cluster}_run{i}'] for i in (4, 5)]
                rows.append(dict(cluster=cluster, source=source, benchmark=benchmark, placement=placement, unit=unit,
                                 n_calibration=3, median=med, cv_pct=round(cv, 3), max_abs_dev_pct=round(max_dev, 3),
                                 reference=ref, lower=round(low, 4), upper=round(high, 4), run4=v4, run5=v5,
                                 run4_within_current_bounds=low <= v4 <= high, run5_within_current_bounds=low <= v5 <= high,
                                 note='Run 4 informed reference; not independent' if cluster == 'aion' and placement == 'inter_node' and benchmark == 'osu_latency' else 'Run 4 rechecked retrospectively'))
output = ROOT / 'report/reference_audit.csv'
with output.open('w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
print(f'Wrote {len(rows)} reference audits to {output}')
print('Maximum calibration CV (%):', max(r['cv_pct'] for r in rows))
for i in (4, 5):
    failed = [r for r in rows if not r[f'run{i}_within_current_bounds']]
    print(f'Run {i}: {len(failed)} outside current bounds')
    for r in failed:
        print(r['cluster'], r['source'], r['benchmark'], r['placement'], r[f'run{i}'])
