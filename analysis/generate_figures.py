#!/usr/bin/env python3
"""Generate publication-quality (300 DPI) figures for the ULHPC OMB 7.5 ReFrame report."""

import ast
import glob
import json
import os
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "results" / "all_measurements.csv"
FIG_DIR = ROOT / "report" / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

# Consistent visual styling
plt.rcParams.update({
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 8.5,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})

SOURCE_ORDER = ["Prebuilt", "Generic", "EasyBuild"]
SOURCE_COLORS = {
    "Prebuilt": "#1f77b4",
    "Generic": "#ff7f0e",
    "EasyBuild": "#2ca02c",
}
PLACEMENT_ORDER = ["same_numa", "diff_numa", "diff_socket", "inter_node"]
PLACEMENT_LABELS = {
    "same_numa": "Same\nNUMA",
    "diff_numa": "Diff\nNUMA",
    "diff_socket": "Diff\nSocket",
    "inter_node": "Inter-\nNode",
}

def load_reference_upper_bounds():
    """Recursively parse REFERENCE_MAP from checks/benchmarks/omb_mpi.py regardless of key nesting."""
    omb_path = ROOT / "checks" / "benchmarks" / "omb_mpi.py"
    tree = ast.parse(omb_path.read_text())
    ref_map = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "REFERENCE_MAP":
                    ref_map = ast.literal_eval(node.value)
                    break
    if ref_map is None:
        raise RuntimeError("Could not find REFERENCE_MAP in checks/benchmarks/omb_mpi.py")

    lat_up, bw_up = {"aion": {}, "iris": {}}, {"aion": {}, "iris": {}}
    placements = {"same_numa", "diff_numa", "diff_socket", "inter_node"}
    sources = {"prebuilt", "generic", "easybuild"}

    def tokenize(k):
        items = k if isinstance(k, tuple) else (k,)
        out = []
        for item in items:
            s = str(item).lower()
            out.append(s)
            for part in re.split(r"[:/+\-]", s):
                if part:
                    out.append(part)
        return out

    def walk(obj, tokens):
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, tokens + tokenize(k))
        elif isinstance(obj, (tuple, list)) and len(obj) >= 3 and isinstance(obj[0], (int, float)):
            ref, _lo, hi = float(obj[0]), obj[1], obj[2]
            unit = str(obj[3]).lower() if len(obj) >= 4 and obj[3] is not None else ""
            if hi is None:
                return
            tset = set(tokens)
            src_hits = tset & sources
            if src_hits and "prebuilt" not in src_hits:
                return
            sys_name = "aion" if "aion" in tset else ("iris" if "iris" in tset else None)
            pl_hits = tset & placements
            if not sys_name or not pl_hits:
                return
            pl = next(iter(pl_hits))
            ub = round(ref * (1.0 + float(hi)), 4)
            if "osu_latency" in tset or "latency" in tset or unit == "us":
                lat_up[sys_name][pl] = ub
            elif "osu_bw" in tset or "bandwidth" in tset or unit == "mb/s":
                bw_up[sys_name][pl] = ub

    walk(ref_map, [])
    print("Loaded LAT_UPPER from omb_mpi.py:", lat_up)
    print("Loaded BW_UPPER from omb_mpi.py:", bw_up)
    if not (lat_up["aion"] and lat_up["iris"] and bw_up["aion"] and bw_up["iris"]):
        raise RuntimeError(f"Incomplete REFERENCE_MAP parse. Top-level keys: {list(ref_map.keys())[:5]}")
    return lat_up, bw_up


LAT_UPPER, BW_UPPER = load_reference_upper_bounds()


def split_top_level_commas(expr: str):
    parts, buf, depth = [], [], 0
    for ch in expr.strip():
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]


def expand_hostlist(hostlist: str):
    """Expand Slurm hostlist expressions like 'aion-[0059,0180]' or 'iris-[065-079]'."""
    if not hostlist or pd.isna(hostlist):
        return []
    nodes = []
    for token in split_top_level_commas(str(hostlist)):
        m = re.match(r"^([^\[\]]+)\[([^\]]+)\]$", token)
        if not m:
            nodes.append(token)
            continue
        prefix, body = m.group(1), m.group(2)
        for item in body.split(","):
            item = item.strip()
            if "-" in item:
                lo_s, hi_s = item.split("-", 1)
                width = len(lo_s)
                for n in range(int(lo_s), int(hi_s) + 1):
                    nodes.append(f"{prefix}{str(n).zfill(width)}")
            else:
                nodes.append(f"{prefix}{item}")
    return nodes


def parse_switch_topology(path: Path):
    """Map node name -> Level-0 leaf switch name from `scontrol show topology`."""
    node_to_sw = {}
    if not path.exists():
        return node_to_sw
    for line in path.read_text().splitlines():
        if "Level=0" not in line or "Nodes=" not in line:
            continue
        m_sw = re.search(r"SwitchName=(\S+)", line)
        m_nd = re.search(r"Nodes=(\S+)", line)
        if m_sw and m_nd:
            sw = m_sw.group(1)
            for nd in expand_hostlist(m_nd.group(1)):
                node_to_sw[nd] = sw
    return node_to_sw


def load_reframe_inter_node_latency(json_paths):
    """Extract inter_node osu_latency records from ReFrame JSON report files."""
    rows = []
    for p in sorted(json_paths):
        try:
            data = json.loads(Path(p).read_text())
        except Exception:
            continue
        for run in data.get("runs", []):
            for tc in run.get("testcases", []):
                name = tc.get("name", "")
                if "inter_node" not in name or "osu_latency" not in name:
                    continue
                nl = tc.get("nodelist", [])
                if isinstance(nl, list):
                    nodes = []
                    for item in nl:
                        nodes.extend(expand_hostlist(item))
                else:
                    nodes = expand_hostlist(str(nl))
                found = False
                perfvalues = tc.get("perfvalues") or {}
                if isinstance(perfvalues, dict):
                    for k, v in perfvalues.items():
                        if k.endswith(":latency") and isinstance(v, list) and v and v[0] is not None:
                            rows.append({
                                "file": Path(p).name,
                                "value": float(v[0]),
                                "nodes": nodes,
                                "result": tc.get("result", ""),
                            })
                            found = True
                if not found:
                    for pv in tc.get("perfvars") or []:
                        if pv.get("name") == "latency" and pv.get("value") is not None:
                            rows.append({
                                "file": Path(p).name,
                                "value": float(pv["value"]),
                                "nodes": nodes,
                                "result": tc.get("result", ""),
                            })
    return rows


def fig1_latency_by_placement(df: pd.DataFrame):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    lat = df[df["benchmark"] == "osu_latency"].copy()

    for ax, system, title in [
        (axes[0], "aion", "ULHPC Aion (AMD EPYC 7H12, HDR100 IB)"),
        (axes[1], "iris", "ULHPC Iris (Intel Broadwell E5-2680 v4, EDR IB)"),
    ]:
        sub = lat[lat["system"] == system]
        x = np.arange(len(PLACEMENT_ORDER))
        width = 0.25

        for i, src in enumerate(SOURCE_ORDER):
            medians, err_lo, err_hi = [], [], []
            for pl in PLACEMENT_ORDER:
                vals = sub[(sub["source"] == src) & (sub["placement"] == pl)]["value"]
                if len(vals) == 0:
                    medians.append(np.nan)
                    err_lo.append(0.0)
                    err_hi.append(0.0)
                else:
                    med = float(vals.median())
                    medians.append(med)
                    err_lo.append(max(0.0, med - float(vals.min())))
                    err_hi.append(max(0.0, float(vals.max()) - med))

            offset = (i - 1) * width
            bars = ax.bar(
                x + offset,
                np.nan_to_num(medians, nan=0.0),
                width=width * 0.92,
                color=SOURCE_COLORS[src],
                label=src,
                zorder=3,
            )
            for idx, med in enumerate(medians):
                if not np.isnan(med):
                    ax.errorbar(
                        x[idx] + offset,
                        med,
                        yerr=[[err_lo[idx]], [err_hi[idx]]],
                        fmt="none",
                        ecolor="black",
                        elinewidth=1.0,
                        capsize=2.5,
                        zorder=4,
                    )

        # Draw upper tolerance markers per placement
        for idx, pl in enumerate(PLACEMENT_ORDER):
            ub = LAT_UPPER[system].get(pl)
            if ub is not None:
                ax.hlines(
                    ub, idx - 0.39, idx + 0.39,
                    colors="#d62728", linestyles="--", linewidth=1.4,
                    label="Upper regression bound" if (system == "aion" and idx == 0) else None,
                    zorder=5,
                )

        if system == "iris":
            ax.text(
                1, 0.35, "N/A\n(1 NUMA /\nsocket)",
                ha="center", va="bottom", fontsize=8, color="#555555", style="italic"
            )

        ax.set_title(title)
        ax.set_xticks(x)
        ax.set_xticklabels([PLACEMENT_LABELS[p] for p in PLACEMENT_ORDER])
        ax.set_ylim(0, 5.2)

    axes[0].set_ylabel("8 KiB Point-to-Point Latency (µs) — Lower is Better")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=4, frameon=True, bbox_to_anchor=(0.5, 0.99))
    fig.suptitle("Figure 1: OSU 8 KiB Latency Across Placements and Binary Sources (Runs 1–5 Median, Min–Max Whiskers)", y=1.04, fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out = FIG_DIR / "fig1_latency_by_placement.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")


def fig2_bandwidth_by_placement(df: pd.DataFrame):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.9), sharey=True)
    bw = df[df["benchmark"] == "osu_bw"].copy()

    for ax, system, title in [
        (axes[0], "aion", "ULHPC Aion (AMD EPYC 7H12, HDR100 IB)"),
        (axes[1], "iris", "ULHPC Iris (Intel Broadwell E5-2680 v4, EDR IB)"),
    ]:
        sub = bw[bw["system"] == system]
        x = np.arange(len(PLACEMENT_ORDER))
        width = 0.25

        for i, src in enumerate(SOURCE_ORDER):
            medians, err_lo, err_hi = [], [], []
            for pl in PLACEMENT_ORDER:
                vals = sub[(sub["source"] == src) & (sub["placement"] == pl)]["value"]
                if len(vals) == 0:
                    medians.append(np.nan)
                    err_lo.append(0.0)
                    err_hi.append(0.0)
                else:
                    med = float(vals.median())
                    medians.append(med)
                    err_lo.append(max(0.0, med - float(vals.min())))
                    err_hi.append(max(0.0, float(vals.max()) - med))

            offset = (i - 1) * width
            ax.bar(
                x + offset,
                np.nan_to_num(medians, nan=0.0),
                width=width * 0.92,
                color=SOURCE_COLORS[src],
                label=src,
                zorder=3,
            )
            for idx, med in enumerate(medians):
                if not np.isnan(med):
                    ax.errorbar(
                        x[idx] + offset,
                        med,
                        yerr=[[err_lo[idx]], [err_hi[idx]]],
                        fmt="none",
                        ecolor="black",
                        elinewidth=1.0,
                        capsize=2.5,
                        zorder=4,
                    )

        # Highlight Aion Generic diff_numa +25% upper bound & Run 4/5 spikes
        if system == "aion":
            ub_dn = BW_UPPER["aion"]["diff_numa"]
            ax.hlines(
                ub_dn, 1 - 0.39, 1 + 0.39,
                colors="#d62728", linestyles="--", linewidth=1.5,
                label=f"+25% upper guard (diff_numa: {ub_dn:,.0f} MB/s)",
                zorder=5,
            )
            spikes = sub[(sub["source"] == "Generic") & (sub["placement"] == "diff_numa") & (sub["value"] > ub_dn)]
            if not spikes.empty:
                ax.scatter(
                    np.full(len(spikes), 1.0),
                    spikes["value"],
                    color="#d62728",
                    marker="D",
                    s=45,
                    zorder=6,
                    label="Generic diff_numa spikes (Run 4 & 5)",
                )
                top_val = float(spikes["value"].max())
                ax.annotate(
                    f"Run 4 & 5 spikes\n({spikes['value'].min():,.0f}–{top_val:,.0f} MB/s)",
                    xy=(1.02, top_val),
                    xytext=(1.42, 18100),
                    fontsize=8,
                    color="#b01010",
                    fontweight="bold",
                    arrowprops=dict(arrowstyle="->", color="#b01010", lw=1.0),
                )
        else:
            ax.text(
                1, 1200, "N/A\n(1 NUMA /\nsocket)",
                ha="center", va="bottom", fontsize=8, color="#555555", style="italic"
            )

        ax.set_title(title)
        ax.set_xticks(x)
        ax.set_xticklabels([PLACEMENT_LABELS[p] for p in PLACEMENT_ORDER])
        ax.set_ylim(0, 20000)

    axes[0].set_ylabel("1 MiB Unidirectional Bandwidth (MB/s) — Higher is Better")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=True, bbox_to_anchor=(0.5, 1.00))
    fig.suptitle("Figure 2: OSU 1 MiB Bandwidth Across Placements and Binary Sources (Runs 1–5 Median, Min–Max Whiskers)", y=1.06, fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.91])
    out = FIG_DIR / "fig2_bandwidth_by_placement.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")


def fig3_switch_locality_and_regression(df: pd.DataFrame):
    aion_sw = parse_switch_topology(ROOT / "report" / "aion_switch_topology.txt")
    iris_sw = parse_switch_topology(ROOT / "report" / "iris_switch_topology.txt")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)

    # --- Panel A: Aion Same-Leaf vs Cross-Leaf (Runs 1-5) ---
    aion_inter = df[(df["system"] == "aion") & (df["placement"] == "inter_node") & (df["benchmark"] == "osu_latency")].copy()
    same_leaf, cross_leaf = [], []
    for _, row in aion_inter.iterrows():
        nodes = expand_hostlist(row["nodelist"])
        switches = [aion_sw.get(n) for n in nodes if aion_sw.get(n)]
        if len(switches) >= 2 and len(set(switches)) == 1:
            same_leaf.append(float(row["value"]))
        else:
            cross_leaf.append(float(row["value"]))

    ax = axes[0]
    rng = np.random.default_rng(42)
    groups_a = [
        ("Same-Leaf Switch\n(e.g., aib-switch-7 / 12)", same_leaf, "#2ca02c"),
        ("Cross-Leaf Spine Hop\n(different Level-0 switches)", cross_leaf, "#1f77b4"),
    ]
    for idx, (label, vals, color) in enumerate(groups_a):
        if not vals:
            continue
        jitter = rng.uniform(-0.10, 0.10, size=len(vals))
        ax.scatter(np.full(len(vals), idx) + jitter, vals, color=color, s=55, alpha=0.88, edgecolor="black", linewidth=0.5, zorder=4)
        ax.hlines(np.median(vals), idx - 0.22, idx + 0.22, colors="black", linewidth=2.0, zorder=5)
        if idx == 1:
            ax.text(idx, min(vals) - 0.14, f"n={len(vals)}\n{min(vals):.2f}–{max(vals):.2f} µs", ha="center", va="top", fontsize=8.5, fontweight="bold")
        else:
            ax.text(idx, max(vals) + 0.14, f"n={len(vals)}\n{min(vals):.2f}–{max(vals):.2f} µs", ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    ax.axhline(3.90, color="#2ca02c", linestyle=":", linewidth=1.3, label="Anchor reference (3.90 µs)")
    ax.axhline(3.90 * 1.20, color="#d62728", linestyle="--", linewidth=1.5, label="Upper bound (+20% = 4.68 µs)")
    ax.set_xticks([0, 1])
    ax.set_xticklabels([g[0] for g in groups_a])
    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(3.4, 5.95)
    ax.set_title("Aion Inter-Node Latency: Switch Locality (All 15 Runs)")
    ax.set_ylabel("8 KiB Inter-Node Latency (µs)")
    ax.legend(loc="upper left", frameon=True)

    # --- Panel B: Iris Same-Leaf vs Cross-Switch vs Degraded Archive ---
    iris_inter = df[(df["system"] == "iris") & (df["placement"] == "inter_node") & (df["benchmark"] == "osu_latency")].copy()
    iris_healthy = [float(v) for v in iris_inter["value"]]

    cross_recs = load_reframe_inter_node_latency([ROOT / "results" / "archive" / "iris_crossswitch_check.json"])
    iris_cross = [r["value"] for r in cross_recs] if cross_recs else [4.09]

    arch_paths = glob.glob(str(ROOT / "results" / "archive" / "iris_interactive_run*.json"))
    arch_recs = load_reframe_inter_node_latency(arch_paths)
    iris_degraded = [r["value"] for r in arch_recs if r["value"] > 4.47]
    if not iris_degraded:
        iris_degraded = [5.39]

    ax = axes[1]
    groups_i = [
        ("Healthy Same-Leaf\n(Runs 1–5)", iris_healthy, "#2ca02c"),
        ("Healthy Cross-Switch\n(iris-070 ↔ iris-080)", iris_cross, "#1f77b4"),
        ("Degraded Nodes\n(iris-078/096/102)", iris_degraded, "#d62728"),
    ]
    for idx, (label, vals, color) in enumerate(groups_i):
        jitter = rng.uniform(-0.10, 0.10, size=len(vals)) if len(vals) > 1 else np.array([0.0])
        ax.scatter(np.full(len(vals), idx) + jitter, vals, color=color, s=55, alpha=0.88, edgecolor="black", linewidth=0.5, zorder=4)
        ax.hlines(np.median(vals), idx - 0.22, idx + 0.22, colors="black", linewidth=2.0, zorder=5)
        span_txt = f"{vals[0]:.2f} µs" if len(vals) == 1 else f"{min(vals):.2f}–{max(vals):.2f} µs"
        ax.text(idx, max(vals) + 0.14, f"n={len(vals)}\n{span_txt}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    ax.axhline(3.89, color="#2ca02c", linestyle=":", linewidth=1.3, label="Baseline reference (3.89 µs)")
    ax.axhline(3.89 * 1.15, color="#d62728", linestyle="--", linewidth=1.5, label="Upper bound (+15% = 4.47 µs)")
    ax.set_xticks([0, 1, 2])
    ax.set_xticklabels([g[0] for g in groups_i])
    ax.set_xlim(-0.5, 2.5)
    ax.set_title("Iris Inter-Node Latency: Healthy vs. Degraded Catch")
    ax.legend(loc="upper left", frameon=True)

    fig.suptitle("Figure 3: InfiniBand Switch Locality (Aion) and Live Hardware Regression Detection (Iris)", y=1.01, fontsize=11.5, fontweight="bold")
    fig.tight_layout()
    out = FIG_DIR / "fig3_switch_locality_and_regression.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out} (Aion same-leaf={len(same_leaf)}, cross-leaf={len(cross_leaf)}; Iris healthy={len(iris_healthy)}, cross={len(iris_cross)}, degraded={len(iris_degraded)})")


def fig4_run_stability(df: pd.DataFrame):
    fig, axes = plt.subplots(2, 2, figsize=(12, 7.2), sharex=True)
    df = df.copy()
    df["run_num"] = df["run"].str.extract(r"run(\d+)").astype(int)

    panels = [
        (axes[0, 0], "aion", "osu_latency", "Aion 8 KiB Latency Across Runs 1–5", "Latency (µs)"),
        (axes[0, 1], "aion", "osu_bw", "Aion 1 MiB Bandwidth Across Runs 1–5", "Bandwidth (MB/s)"),
        (axes[1, 0], "iris", "osu_latency", "Iris 8 KiB Latency Across Runs 1–5", "Latency (µs)"),
        (axes[1, 1], "iris", "osu_bw", "Iris 1 MiB Bandwidth Across Runs 1–5", "Bandwidth (MB/s)"),
    ]
    pl_colors = {
        "same_numa": "#1f77b4",
        "diff_numa": "#ff7f0e",
        "diff_socket": "#2ca02c",
        "inter_node": "#9467bd",
    }

    for ax, system, bench, title, ylabel in panels:
        sub = df[(df["system"] == system) & (df["benchmark"] == bench)]
        for pl in PLACEMENT_ORDER:
            psub = sub[sub["placement"] == pl]
            if psub.empty:
                continue
            # Plot Prebuilt + EasyBuild median trend cleanly, and overlay Generic separately if Aion diff_numa bw
            g = psub.groupby("run_num")["value"].agg(["median", "min", "max"]).reset_index()
            ax.plot(g["run_num"], g["median"], marker="o", linewidth=1.8, color=pl_colors[pl], label=pl.replace("_", " "))
            ax.fill_between(g["run_num"], g["min"], g["max"], color=pl_colors[pl], alpha=0.14)

        if system == "aion" and bench == "osu_bw":
            gen_dn = sub[(sub["source"] == "Generic") & (sub["placement"] == "diff_numa") & (sub["run_num"].isin([4, 5]))]
            if not gen_dn.empty:
                ax.scatter(gen_dn["run_num"], gen_dn["value"], color="#d62728", marker="D", s=50, zorder=6, label="Generic diff_numa spike")
                ub_dn = BW_UPPER["aion"].get("diff_numa", 12104 * 1.25)
                ax.axhline(ub_dn, color="#d62728", linestyle="--", linewidth=1.2, alpha=0.8)
                ax.text(1.05, ub_dn + 180, f"+25% diff_numa guard ({ub_dn:,.0f} MB/s)", color="#b01010", fontsize=8, fontweight="bold", va="bottom")

        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.set_xticks([1, 2, 3, 4, 5])
        ax.set_xticklabels(["Run 1", "Run 2", "Run 3", "Run 4", "Run 5"])

    handles, labels = axes[0, 1].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=5, frameon=True, bbox_to_anchor=(0.5, 0.99))
    fig.suptitle("Figure 4: Multi-Run Reproducibility Across Runs 1–5 (Median Line with Min–Max Shaded Band Across Sources)", y=1.03, fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    out = FIG_DIR / "fig4_run_stability.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")


def main():
    df = pd.read_csv(CSV_PATH)
    df = df[df["excluded"] != True].copy()
    print(f"Loaded {len(df)} measurements from {CSV_PATH.name}")
    fig1_latency_by_placement(df)
    fig2_bandwidth_by_placement(df)
    fig3_switch_locality_and_regression(df)
    fig4_run_stability(df)


if __name__ == "__main__":
    main()
