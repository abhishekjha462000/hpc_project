#!/usr/bin/env python3
"""Parse ReFrame 4.8 JSON reports across Aion and Iris, export CSV, and compute baseline stats."""

import argparse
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


def parse_args():
    parser = argparse.ArgumentParser(
        description='Analyze ReFrame OMB JSON results with optional run/node exclusions.'
    )
    parser.add_argument(
        '--pattern', default='results/*_run[1-5].json',
        help='Glob pattern for ReFrame JSON report files (default: results/*_run[1-5].json)',
    )
    parser.add_argument(
        '--csv', default='results/all_measurements.csv',
        help='Output CSV path (default: results/all_measurements.csv)',
    )
    parser.add_argument(
        '--exclude-runs', nargs='*', default=[],
        help='Run stems to exclude from summary stats (e.g. aion_run1)',
    )
    parser.add_argument(
        '--exclude-nodes', nargs='*', default=[],
        help='Compute nodes to exclude from summary stats (e.g. iris-078 iris-096 iris-102)',
    )
    return parser.parse_args()


def load_records(pattern, excluded_runs, excluded_nodes):
    records = []
    skipped_nulls = 0
    for path in sorted(glob.glob(pattern)):
        run_label = Path(path).stem
        with open(path) as f:
            data = json.load(f)
        for run in data.get('runs', []):
            for tc in run.get('testcases', []):
                perfvalues = tc.get('perfvalues') or {}
                if not perfvalues:
                    continue
                m = NAME_RE.match(tc.get('name', ''))
                if not m:
                    continue
                cls_name, placement, benchmark = m.groups()
                source = SOURCE_MAP.get(cls_name, cls_name)
                raw_sys = tc.get('system') or ''
                sys_name = raw_sys.split(':')[0] if raw_sys else (
                    'aion' if 'aion' in run_label else 'iris'
                )
                nodes = tc.get('job_nodelist') or []
                is_excluded = (
                    run_label in excluded_runs
                    or any(n in excluded_nodes for n in nodes)
                )
                for pkey, pval in perfvalues.items():
                    metric = pkey.split(':')[-1]
                    if isinstance(pval, (list, tuple)):
                        raw_val = pval[0] if len(pval) > 0 else None
                        unit = pval[4] if len(pval) > 4 else ('us' if metric == 'latency' else 'MB/s')
                    elif isinstance(pval, dict):
                        raw_val = pval.get('value')
                        unit = pval.get('unit', 'us' if metric == 'latency' else 'MB/s')
                    else:
                        raw_val = None
                        unit = 'us' if metric == 'latency' else 'MB/s'
                    if raw_val is None:
                        skipped_nulls += 1
                        continue
                    records.append({
                        'run': run_label,
                        'system': sys_name,
                        'source': source,
                        'placement': placement,
                        'benchmark': benchmark,
                        'metric': metric,
                        'unit': unit,
                        'value': float(raw_val),
                        'nodelist': ','.join(nodes),
                        'result': tc.get('result', 'unknown'),
                        'excluded': is_excluded,
                    })
    if skipped_nulls:
        print(f"Note: skipped {skipped_nulls} null performance entry(ies) from failed checks.")
    return records


def save_csv(records, out_path):
    fields = [
        'run', 'system', 'source', 'placement', 'benchmark',
        'metric', 'unit', 'value', 'nodelist', 'result', 'excluded',
    ]
    with open(out_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(records)
    included = sum(1 for r in records if not r['excluded'])
    excluded = len(records) - included
    print(f"Saved {len(records)} measurements to {out_path} ({included} included, {excluded} excluded)\n")


def print_by_source(records):
    grouped = defaultdict(list)
    for r in records:
        if not r['excluded']:
            grouped[(r['system'], r['metric'], r['placement'], r['source'])].append(r['value'])

    print("=== SUMMARY BY BINARY SOURCE (Dynamic N) ===")
    header = f"{'Cluster':<7} {'Metric':<10} {'Placement':<12} {'Source':<10} {'N':>3} {'Median':>10} {'Mean':>10} {'Std':>9} {'Min':>10} {'Max':>10}"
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
                    print(f"{sys_name:<7} {metric:<10} {pl:<12} {src:<10} {len(vals):3d} {med:10.2f} {mean:10.2f} {std:9.2f} {min(vals):10.2f} {max(vals):10.2f}")
    print()


def print_reference_candidates(records):
    grouped = defaultdict(list)
    for r in records:
        if not r['excluded']:
            grouped[(r['system'], r['metric'], r['placement'])].append(r['value'])

    print("=== AGGREGATED BASELINE FOR REFRAME REFERENCES (All Included Samples) ===")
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
    print("=== IRIS NODE AUDIT (inter_node latency + intra-node bandwidth & diff_socket latency) ===")
    header = f"{'Run':<10} {'Metric':<10} {'Placement':<12} {'Source':<10} {'Nodes':<20} {'Value':>10} {'Excl':>5}"
    print(header)
    print('-' * len(header))
    for r in records:
        if r['system'] != 'iris':
            continue
        show = (
            (r['metric'] == 'latency' and r['placement'] in ('diff_socket', 'inter_node'))
            or (r['metric'] == 'bandwidth' and r['placement'] in ('same_numa', 'diff_socket'))
        )
        if show:
            print(f"{r['run']:<10} {r['metric']:<10} {r['placement']:<12} {r['source']:<10} {r['nodelist']:<20} {r['value']:10.2f} {str(r['excluded']):>5}")


if __name__ == '__main__':
    args = parse_args()
    recs = load_records(args.pattern, set(args.exclude_runs), set(args.exclude_nodes))
    save_csv(recs, args.csv)
    print_by_source(recs)
    print_reference_candidates(recs)
    print_iris_node_audit(recs)
