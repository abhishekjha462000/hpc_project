#!/usr/bin/env python3
"""Parse ReFrame 4.8 JSON reports across Aion and Iris, export CSV, and compute baseline stats."""

import csv
import glob
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

NAME_RE = re.compile(r'^(\w+)\s+%placement=(\w+)\s+%benchmark=(\w+)')
SOURCE_MAP = {
    'OsuPrebuiltTest': 'Prebuilt',
    'OsuGenericBuildTest': 'Generic',
    'OsuEasyBuildTest': 'EasyBuild',
}
PLACEMENT_ORDER = ['same_numa', 'diff_numa', 'diff_socket', 'inter_node']


def load_records(pattern='results/*_run*.json'):
    records = []
    for path in sorted(glob.glob(pattern)):
        run_label = Path(path).stem
        sys_name = 'aion' if 'aion' in run_label else 'iris'
        with open(path) as f:
            data = json.load(f)
        for run in data.get('runs', []):
            for tc in run.get('testcases', []):
                if tc.get('result') != 'pass':
                    continue
                m = NAME_RE.match(tc.get('name', ''))
                if not m:
                    continue
                cls_name, placement, benchmark = m.groups()
                source = SOURCE_MAP.get(cls_name, cls_name)
                nodelist = ','.join(tc.get('job_nodelist') or [])
                for pkey, pval in (tc.get('perfvalues') or {}).items():
                    metric = pkey.split(':')[-1]
                    if isinstance(pval, (list, tuple)):
                        val = float(pval[0])
                        unit = pval[4] if len(pval) > 4 else ('us' if metric == 'latency' else 'MB/s')
                    else:
                        val = float(pval['value'])
                        unit = pval.get('unit', 'us' if metric == 'latency' else 'MB/s')
                    records.append({
                        'run': run_label,
                        'system': sys_name,
                        'source': source,
                        'placement': placement,
                        'benchmark': benchmark,
                        'metric': metric,
                        'unit': unit,
                        'value': val,
                        'nodelist': nodelist,
                    })
    return records


def save_csv(records, out_path='results/all_measurements.csv'):
    fields = ['run', 'system', 'source', 'placement', 'benchmark', 'metric', 'unit', 'value', 'nodelist']
    with open(out_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(records)
    print(f"Saved {len(records)} measurements to {out_path}\n")


def print_by_source(records):
    grouped = defaultdict(list)
    for r in records:
        grouped[(r['system'], r['metric'], r['placement'], r['source'])].append(r['value'])

    print("=== SUMMARY BY BINARY SOURCE (N=3 runs each) ===")
    header = f"{'Cluster':<7} {'Metric':<10} {'Placement':<12} {'Source':<10} {'Median':>10} {'Mean':>10} {'Std':>9} {'Min':>10} {'Max':>10}"
    print(header)
    print('-' * len(header))
    for sys_name in ['aion', 'iris']:
        for metric in ['latency', 'bandwidth']:
            for pl in PLACEMENT_ORDER:
                for src in ['Prebuilt', 'Generic', 'EasyBuild']:
                    vals = grouped.get((sys_name, metric, pl, src))
                    if not vals:
                        continue
                    med = statistics.median(vals)
                    mean = statistics.mean(vals)
                    std = statistics.stdev(vals) if len(vals) > 1 else 0.0
                    print(f"{sys_name:<7} {metric:<10} {pl:<12} {src:<10} {med:10.2f} {mean:10.2f} {std:9.2f} {min(vals):10.2f} {max(vals):10.2f}")
    print()


def print_reference_candidates(records):
    grouped = defaultdict(list)
    for r in records:
        grouped[(r['system'], r['metric'], r['placement'])].append(r['value'])

    print("=== AGGREGATED BASELINE FOR REFRAME REFERENCES (N=9 samples) ===")
    header = f"{'Cluster':<7} {'Metric':<10} {'Placement':<12} {'N':>3} {'Median':>10} {'Mean':>10} {'Min':>10} {'Max':>10} {'Min/Med':>9} {'Max/Med':>9}"
    print(header)
    print('-' * len(header))
    for sys_name in ['aion', 'iris']:
        for metric in ['latency', 'bandwidth']:
            for pl in PLACEMENT_ORDER:
                vals = grouped.get((sys_name, metric, pl))
                if not vals:
                    continue
                med = statistics.median(vals)
                mean = statistics.mean(vals)
                lo_ratio = (min(vals) - med) / med
                hi_ratio = (max(vals) - med) / med
                print(f"{sys_name:<7} {metric:<10} {pl:<12} {len(vals):3d} {med:10.2f} {mean:10.2f} {min(vals):10.2f} {max(vals):10.2f} {lo_ratio:+8.1%} {hi_ratio:+8.1%}")
    print()


def print_iris_node_audit(records):
    print("=== IRIS INTRA-NODE & DIFF_SOCKET NODE AUDIT ===")
    header = f"{'Run':<10} {'Metric':<10} {'Placement':<12} {'Source':<10} {'Node':<12} {'Value':>10}"
    print(header)
    print('-' * len(header))
    for r in records:
        if r['system'] == 'iris' and r['placement'] in ('same_numa', 'diff_socket'):
            if (r['metric'] == 'latency' and r['placement'] == 'diff_socket') or r['metric'] == 'bandwidth':
                print(f"{r['run']:<10} {r['metric']:<10} {r['placement']:<12} {r['source']:<10} {r['nodelist']:<12} {r['value']:10.2f}")


if __name__ == '__main__':
    recs = load_records()
    save_csv(recs)
    print_by_source(recs)
    print_reference_candidates(recs)
    print_iris_node_audit(recs)
