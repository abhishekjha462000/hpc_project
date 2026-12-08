#!/usr/bin/env python3
"""Audit the exact December calibration/validation JSON files and plot held-out results."""
import argparse
import ast
import csv
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = {'aion': ('foss1', 'foss2', 'foss3', 'foss4'),
        'iris': ('foss1', 'foss2b', 'foss3', 'foss4b')}
PLACEMENTS = ['same_numa', 'diff_numa', 'diff_socket', 'inter_node']
METRICS = {'osu_latency': 'latency', 'osu_bw': 'bandwidth'}
FIELDS = ['cluster','placement','metric','reference','minimum','maximum','validation','lower','upper','cv_pct','deviation_pct','within_bounds']


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit():
    import json
    import re
    tree = ast.parse((ROOT / 'checks/benchmarks/omb_mpi.py').read_text())
    refs = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                for cluster in RUNS:
                    if ast.unparse(target) == f"REFERENCE_MAP['{cluster}:batch']['easybuild_foss']":
                        refs[cluster] = ast.literal_eval(node.value)
    require(set(refs) == set(RUNS), 'Missing foss reference map')
    rows = []
    for cluster, labels in RUNS.items():
        expected = {(b, p) for b in METRICS for p in PLACEMENTS if not (cluster == 'iris' and p == 'diff_numa')}
        require({(b,p) for b, placements in refs[cluster].items() for p in placements} == expected, 'Reference coverage mismatch')
        values = {}
        for label in labels:
            path = ROOT / 'results' / f'{cluster}_run{label}.json'
            report = json.loads(path.read_text())
            require(len(report['runs']) == 1, f'{path.name}: expected one ReFrame run')
            run = report['runs'][0]
            require(run['num_failures'] == 0 and run['num_aborted'] == 0 and run['num_skipped'] == (2 if cluster == 'iris' else 0), f'{path.name}: unsuccessful run')
            selected = {}
            for tc in run['testcases']:
                if tc['result'] != 'pass':
                    continue
                m = re.match(r'^OsuEasyBuildTest\s+%placement=(\w+)\s+%benchmark=(\w+)', tc['name'])
                if not m:
                    continue
                placement, bench = m.groups()
                metric = METRICS[bench]
                key = bench, placement
                require(key not in selected, f'{path.name}: duplicate {key}')
                perf = tc['perfvalues'][f'{cluster}:batch:{metric}']
                value = float(perf[0])
                require(math.isfinite(value) and value > 0, f'{path.name}: invalid value')
                if label == labels[-1]:
                    ref, lo, hi, unit = refs[cluster][bench][placement]
                    require(tuple(perf[1:5]) == (ref,lo,hi,unit), f'{path.name}: active reference mismatch for {key}')
                selected[key] = value
            require(set(selected) == expected, f'{path.name}: incomplete coverage')
            values[label] = selected
        for bench in METRICS:
            for placement in PLACEMENTS:
                key = bench, placement
                if key not in expected:
                    continue
                ref, lo, hi, _ = refs[cluster][bench][placement]
                samples = [values[label][key] for label in labels[:3]]
                med = statistics.median(samples)
                require(abs(ref-med) <= 0.005001, f'{cluster}/{key}: reference is not rounded median')
                val = values[labels[-1]][key]
                passed = ref*(1+lo) <= val <= ref*(1+hi)
                require(passed, f'{cluster}/{key}: held-out value outside bounds')
                rows.append(dict(cluster=cluster, placement=placement, metric=METRICS[bench], reference=ref, minimum=min(samples), maximum=max(samples), validation=val, lower=lo, upper=hi, cv_pct=100*statistics.stdev(samples)/statistics.mean(samples), deviation_pct=100*(val/ref-1), within_bounds=passed))
    require(len(rows) == 14, 'Expected 14 distinct foss configurations')
    dest = ROOT / 'report/foss_reference_audit.csv'
    with dest.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    print(f'Audited 42 calibration and 14 held-out measurements; wrote {dest}')
    return rows


def plot(rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import StrMethodFormatter
    out = ROOT / 'report/figures'
    out.mkdir(parents=True, exist_ok=True)
    labels = ['Same NUMA', 'Different NUMA', 'Different socket', 'Inter-node']
    colors = {'aion':'#215B88','iris':'#C27632'}
    fig, axes = plt.subplots(1,2,figsize=(11,4.5),layout='constrained')
    for ax, metric, unit in zip(axes, ['latency','bandwidth'], ['µs','MB/s']):
        for i,p in enumerate(PLACEMENTS):
            for cluster,offset in [('aion',-.18),('iris',.18)]:
                r = next((r for r in rows if (r['cluster'],r['metric'],r['placement'])==(cluster,metric,p)),None)
                if r is not None:
                    ax.bar(i+offset,float(r['validation']),width=.33,color=colors[cluster],label=cluster.title() if i==0 else None)
                elif cluster=='iris':
                    ax.text(i+offset,0,'N/A',ha='center',va='bottom',fontsize=8,color='#555555')
        ax.set_xticks(range(4),labels,rotation=20,ha='right')
        ax.set_ylabel(unit); ax.set_title(metric.title() + (' · 8 KiB' if metric=='latency' else ' · 1 MiB'))
        ax.grid(axis='y',alpha=.2); ax.set_axisbelow(True); ax.legend(frameon=False)
        if metric=='bandwidth': ax.yaxis.set_major_formatter(StrMethodFormatter('{x:,.0f}'))
    fig.suptitle('EasyBuild foss/2025a — independent validation\nAion foss4 and Iris foss4b',fontsize=14)
    fig.savefig(out/'foss_validation_comparison.png',dpi=180); plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,7),layout='constrained')
    for i,r in enumerate(rows):
        lo,hi=float(r['lower'])*100,float(r['upper'])*100
        dev=float(r['deviation_pct'])
        ax.hlines(i,lo,hi,color='#C9D9CF',lw=9)
        ax.plot(dev,i,'o',color=colors[r['cluster']],markersize=7)
        ax.text(27,i,f'{dev:+.2f}%',va='center',fontsize=9)
    ax.set_yticks(range(len(rows)),[f"{r['cluster'].title()} · {r['metric']} · {r['placement'].replace('_',' ')}" for r in rows],fontsize=9)
    ax.invert_yaxis(); ax.axvline(0,color='#666666',lw=.8); ax.set_xlim(-28,35)
    ax.set_xlabel('Deviation from calibrated reference (%)'); ax.set_title('Held-out validation against active engineering bounds\nShaded line: permitted range; dot: measurement')
    ax.grid(axis='x',alpha=.2); ax.set_axisbelow(True)
    fig.savefig(out/'foss_validation_bounds.png',dpi=180); plt.close(fig)
    print('Wrote both validation figures')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-plots',action='store_true',help='Audit only; no matplotlib needed')
    args=parser.parse_args()
    rows=audit()
    if not args.no_plots: plot(rows)

if __name__=='__main__': main()
