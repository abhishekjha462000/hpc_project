#!/usr/bin/env python3
"""Generate publication-quality (300 DPI) figures for the ULHPC OMB 7.5 ReFrame report."""

import ast
import glob
import json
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


def load_references():
    """Parse REFERENCE_MAP from checks/benchmarks/omb_mpi.py preserving system, source, placement, and benchmark."""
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

    refs = {s: {src: {} for src in ("prebuilt", "generic", "easybuild")} for s in ("aion", "iris")}
    placements = set(PLACEMENT_ORDER)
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
            ref, lo, hi = float(obj[0]), obj[1], obj[2]
            unit = str(obj[3]).lower() if len(obj) >= 4 and obj[3] is not None else ""
            tset = set(tokens)
            sys_name = "aion" if "aion" in tset else ("iris" if "iris" in tset else None)
            pl_hits = tset & placements
            if not sys_name or not pl_hits:
                return
            pl = next(iter(pl_hits))
            if "osu_latency" in tset or "latency" in tset or unit == "us":
                bench = "osu_latency"
            elif "osu_bw" in tset or "bandwidth" in tset or unit == "mb/s":
                bench = "osu_bw"
            else:
                return

            src_hits = tset & sources
            target_sources = src_hits if src_hits else sources
            entry = {
                "ref": ref,
                "lo": round(ref * (1.0 + float(lo)), 4) if lo is not None else None,
                "hi": round(ref * (1.0 + float(hi)), 4) if hi is not None else None,
                "lo_frac": float(lo) if lo is not None else None,
                "hi_frac": float(hi) if hi is not None else None,
            }
            for src in target_sources:
                refs[sys_name][src].setdefault(pl, {})[bench] = entry

    walk(ref_map, [])

    # Sanity-check required entries exist
    for sys_name in ("aion", "iris"):
        if not refs[sys_name]["prebuilt"] or not refs[sys_name]["generic"]:
            raise RuntimeError(f"Incomplete REFERENCE_MAP parse for {sys_name}")

    gen_dn = refs["aion"]["generic"]["diff_numa"]["osu_bw"]
    print(f"Verified Aion Generic diff_numa osu_bw ref={gen_dn['ref']}, upper={gen_dn['hi']}")
    return refs


REFS = load_references()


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


def expand_hostlist(hostlist):
    """Expand Slurm hostlist expressions like 'aion-[0059,0180]' or 'iris-[065-079]'."""
    if not hostlist or (isinstance(hostlist, float) and np.isnan(hostlist)):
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
    if not path.exists():
        raise FileNotFoundError(f"Missing switch topology file: {path}")
    node_to_sw = {}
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
    """Extract inter_node osu_latency records from ReFrame 4.8.4 JSON report files."""
    rows = []
    for p in sorted(json_paths):
        p = Path(p)
        if not p.exists():
            raise FileNotFoundError(f"Missing required ReFrame archive report: {p}")
        data = json.loads(p.read_text())
        for run in data.get("runs", []):
            for tc in run.get("testcases", []):
                name = tc.get("name", "")
                if "inter_node" not in name or "osu_latency" not in name:
                    continue
                nl = tc.get("job_nodelist") or tc.get("nodelist") or []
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
                                "file": p.name,
                                "value": float(v[0]),
                                "nodes": nodes,
                                "result": tc.get("result", ""),
                            })
                            found = True
                if not found:
                    for pv in tc.get("perfvars") or []:
                        if pv.get("name") == "latency" and pv.get("value") is not None:
                            rows.append({
                                "file": p.name,
                                "value": float(pv["value"]),
                                "nodes": nodes,
                                "result": tc.get("result", ""),
                            })
    return rows


def fig1_latency_by_placement(df: pd.DataFrame):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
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

        for idx, pl in enumerate(PLACEMENT_ORDER):
            entry = REFS[system]["prebuilt"].get(pl, {}).get("osu_latency")
            if entry and entry["hi"] is not None:
                ax.hlines(
                    entry["hi"], idx - 0.39, idx + 0.39,
                    colors="#d62728", linestyles="--", linewidth=1.4,
                    label="Upper regression bound (Prebuilt ref)" if (system == "aion" and idx == 0) else None,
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
    fig.suptitle(
        "Figure 1: OSU 8 KiB Latency Across Placements and Binary Sources (Runs 1–5 Median, Min–Max Whiskers)",
        y=0.985, fontsize=11.5, fontweight="bold",
    )
    fig.legend(handles, labels, loc="upper center", ncol=4, frameon=True, bbox_to_anchor=(0.5, 0.935))
    fig.tight_layout(rect=[0, 0, 1, 0.875])
    out = FIG_DIR / "fig1_latency_by_placement.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")


def fig2_bandwidth_by_placement(df: pd.DataFrame):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.9), sharey=True)
    bw = df[df["benchmark"] == "osu_bw"].copy()
    ub_gen_dn = REFS["aion"]["generic"]["diff_numa"]["osu_bw"]["hi"]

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

        # Draw lower regression bounds for every placement (Prebuilt ref)
        for idx, pl in enumerate(PLACEMENT_ORDER):
            entry = REFS[system]["prebuilt"].get(pl, {}).get("osu_bw")
            if entry and entry["lo"] is not None:
                ax.hlines(
                    entry["lo"], idx - 0.39, idx + 0.39,
                    colors="#1a1a1a", linestyles=":", linewidth=1.6,
                    label="Lower regression bound (Prebuilt ref)" if (system == "aion" and idx == 0) else None,
                    zorder=5,
                )

        if system == "aion":
            ax.hlines(
                ub_gen_dn, 1 - 0.39, 1 + 0.39,
                colors="#d62728", linestyles="--", linewidth=1.5,
                label=f"+25% upper guard (Generic diff_numa: {ub_gen_dn:,.0f} MB/s)",
                zorder=5,
            )
            spikes = sub[(sub["source"] == "Generic") & (sub["placement"] == "diff_numa") & (sub["value"] > ub_gen_dn)]
            if spikes.empty:
                raise RuntimeError("Expected Generic diff_numa bandwidth spikes in CSV, found none.")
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
    fig.suptitle(
        "Figure 2: OSU 1 MiB Bandwidth Across Placements and Binary Sources (Runs 1–5 Median, Min–Max Whiskers)",
        y=0.985, fontsize=11.5, fontweight="bold",
    )
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=True, bbox_to_anchor=(0.5, 0.935))
    fig.text(
        0.5, 0.005,
        "Note: High upper whiskers on Aion Generic same_numa (16,382 MB/s) and diff_socket (11,220 MB/s) stem from the same Run 4/5 spikes but stay within their +25% guards.",
        ha="center", va="bottom", fontsize=8.2, color="#444444", style="italic",
    )
    fig.tight_layout(rect=[0, 0.035, 1, 0.855])
    out = FIG_DIR / "fig2_bandwidth_by_placement.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")


def fig3_switch_locality_and_regression(df: pd.DataFrame):
    aion_sw = parse_switch_topology(ROOT / "report" / "aion_switch_topology.txt")
    _iris_sw = parse_switch_topology(ROOT / "report" / "iris_switch_topology.txt")

    aion_ref_entry = REFS["aion"]["prebuilt"]["inter_node"]["osu_latency"]
    iris_ref_entry = REFS["iris"]["prebuilt"]["inter_node"]["osu_latency"]

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.7), sharey=True)

    # --- Panel A: Aion Same-Leaf vs Cross-Leaf (15 measurements, runs 1-5) ---
    aion_inter = df[(df["system"] == "aion") & (df["placement"] == "inter_node") & (df["benchmark"] == "osu_latency")].copy()
    same_leaf, cross_leaf = [], []
    for _, row in aion_inter.iterrows():
        nodes = expand_hostlist(row["nodelist"])
        switches = [aion_sw.get(n) for n in nodes if aion_sw.get(n)]
        if len(switches) >= 2 and len(set(switches)) == 1:
            same_leaf.append(float(row["value"]))
        else:
            cross_leaf.append(float(row["value"]))

    if not same_leaf or not cross_leaf:
        raise RuntimeError(f"Expected both same-leaf and cross-leaf Aion points, got {len(same_leaf)} / {len(cross_leaf)}")

    ax = axes[0]
    rng = np.random.default_rng(42)
    groups_a = [
        ("Same-Leaf Switch\n(e.g., aib-switch-7 / 12)", same_leaf, "#2ca02c"),
        ("Cross-Leaf Spine Hop\n(different Level-0 switches)", cross_leaf, "#1f77b4"),
    ]
    for idx, (_label, vals, color) in enumerate(groups_a):
        jitter = rng.uniform(-0.10, 0.10, size=len(vals))
        ax.scatter(np.full(len(vals), idx) + jitter, vals, color=color, s=55, alpha=0.88, edgecolor="black", linewidth=0.5, zorder=4)
        ax.hlines(np.median(vals), idx - 0.22, idx + 0.22, colors="black", linewidth=2.0, zorder=5)
        if idx == 1:
            ax.text(idx, min(vals) - 0.14, f"n={len(vals)}\n{min(vals):.2f}–{max(vals):.2f} µs", ha="center", va="top", fontsize=8.5, fontweight="bold")
        else:
            ax.text(idx, max(vals) + 0.14, f"n={len(vals)}\n{min(vals):.2f}–{max(vals):.2f} µs", ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    aion_pct = int(round(aion_ref_entry["hi_frac"] * 100))
    ax.axhline(aion_ref_entry["ref"], color="#2ca02c", linestyle=":", linewidth=1.3, label=f"Anchor reference ({aion_ref_entry['ref']:.2f} µs)")
    ax.axhline(aion_ref_entry["hi"], color="#d62728", linestyle="--", linewidth=1.5, label=f"Upper bound (+{aion_pct}% = {aion_ref_entry['hi']:.2f} µs)")
    ax.set_xticks([0, 1])
    ax.set_xticklabels([g[0] for g in groups_a])
    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(3.4, 5.95)
    ax.set_title("Aion Inter-Node Latency: Switch Locality (15 measurements, runs 1–5)")
    ax.set_ylabel("8 KiB Inter-Node Latency (µs)")
    ax.legend(loc="upper left", frameon=True)

    # --- Panel B: Iris Same-Leaf vs Cross-Switch vs Degraded iris-078 ---
    iris_inter = df[(df["system"] == "iris") & (df["placement"] == "inter_node") & (df["benchmark"] == "osu_latency")].copy()
    iris_healthy = [float(v) for v in iris_inter["value"]]
    if not iris_healthy:
        raise RuntimeError("No healthy Iris inter_node latency rows found in CSV.")

    cross_path = ROOT / "results" / "archive" / "iris_crossswitch_check.json"
    cross_recs = load_reframe_inter_node_latency([cross_path])
    iris_cross = [r["value"] for r in cross_recs]
    if not iris_cross:
        raise RuntimeError(f"No inter_node latency records found in {cross_path}")

    arch_paths = sorted(glob.glob(str(ROOT / "results" / "archive" / "iris_interactive_run*.json")))
    if not arch_paths:
        raise FileNotFoundError("Missing archived Iris interactive run JSONs in results/archive/")
    arch_recs = load_reframe_inter_node_latency(arch_paths)
    iris_degraded = [r["value"] for r in arch_recs if "iris-078" in r["nodes"]]
    if not iris_degraded:
        raise RuntimeError("No inter_node latency records containing iris-078 found in results/archive/iris_interactive_run*.json")

    ax = axes[1]
    groups_i = [
        ("Healthy Same-Leaf\n(Runs 1–5)", iris_healthy, "#2ca02c"),
        ("Healthy Cross-Switch\n(iris-070 ↔ iris-080)", iris_cross, "#1f77b4"),
        ("Degraded node\niris-078 (archived)", iris_degraded, "#d62728"),
    ]
    for idx, (_label, vals, color) in enumerate(groups_i):
        jitter = rng.uniform(-0.10, 0.10, size=len(vals)) if len(vals) > 1 else np.array([0.0])
        ax.scatter(np.full(len(vals), idx) + jitter, vals, color=color, s=55, alpha=0.88, edgecolor="black", linewidth=0.5, zorder=4)
        ax.hlines(np.median(vals), idx - 0.22, idx + 0.22, colors="black", linewidth=2.0, zorder=5)
        span_txt = f"{vals[0]:.2f} µs" if len(vals) == 1 else f"{min(vals):.2f}–{max(vals):.2f} µs"
        ax.text(idx, max(vals) + 0.14, f"n={len(vals)}\n{span_txt}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    iris_pct = int(round(iris_ref_entry["hi_frac"] * 100))
    ax.axhline(iris_ref_entry["ref"], color="#2ca02c", linestyle=":", linewidth=1.3, label=f"Baseline reference ({iris_ref_entry['ref']:.2f} µs)")
    ax.axhline(iris_ref_entry["hi"], color="#d62728", linestyle="--", linewidth=1.5, label=f"Upper bound (+{iris_pct}% = {iris_ref_entry['hi']:.2f} µs)")
    ax.set_xticks([0, 1, 2])
    ax.set_xticklabels([g[0] for g in groups_i])
    ax.set_xlim(-0.5, 2.5)
    ax.set_title("Iris Inter-Node Latency: Healthy vs. Degraded Catch")
    ax.legend(loc="upper left", frameon=True)

    fig.suptitle(
        "Figure 3: InfiniBand Switch Locality (Aion) and Live Hardware Regression Detection (Iris)",
        y=0.99, fontsize=11.5, fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    out = FIG_DIR / "fig3_switch_locality_and_regression.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(
        f"Saved {out} (Aion same-leaf={len(same_leaf)}, cross-leaf={len(cross_leaf)}; "
        f"Iris healthy={len(iris_healthy)}, cross={len(iris_cross)}, iris-078 degraded={len(iris_degraded)})"
    )


def fig4_run_stability(df: pd.DataFrame):
    fig, axes = plt.subplots(2, 2, figsize=(12, 6.9), sharex=True)
    df = df.copy()
    df["run_num"] = df["run"].str.extract(r"run(\d+)").astype(int)
    ub_gen_dn = REFS["aion"]["generic"]["diff_numa"]["osu_bw"]["hi"]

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
            g = psub.groupby("run_num")["value"].agg(["median", "min", "max"]).reset_index()
            ax.plot(g["run_num"], g["median"], marker="o", linewidth=1.8, color=pl_colors[pl], label=pl.replace("_", " "))
            ax.fill_between(g["run_num"], g["min"], g["max"], color=pl_colors[pl], alpha=0.14)

        if system == "aion" and bench == "osu_latency":
            r4_med = float(sub[(sub["placement"] == "inter_node") & (sub["run_num"] == 4)]["value"].median())
            ax.annotate(
                "Run 4: same-switch pairs",
                xy=(4.0, r4_med),
                xytext=(2.55, 3.12),
                fontsize=8.2,
                color="#4b2c7a",
                fontweight="bold",
                arrowprops=dict(arrowstyle="->", color="#4b2c7a", lw=1.0),
            )

        if system == "aion" and bench == "osu_bw":
            gen_dn = sub[(sub["source"] == "Generic") & (sub["placement"] == "diff_numa") & (sub["value"] > ub_gen_dn)]
            if gen_dn.empty:
                raise RuntimeError("Expected Generic diff_numa bandwidth spikes for Figure 4.")
            ax.scatter(
                gen_dn["run_num"], gen_dn["value"],
                color="#d62728", marker="D", s=50, zorder=6,
                label=f"Generic diff_numa spike (> {ub_gen_dn:,.0f} MB/s guard)",
            )

        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.set_xticks([1, 2, 3, 4, 5])
        ax.set_xticklabels(["Run 1", "Run 2", "Run 3", "Run 4", "Run 5"])

    handles, labels = axes[0, 1].get_legend_handles_labels()
    fig.suptitle(
        "Figure 4: Multi-Run Reproducibility Across Runs 1–5 (Median Line with Min–Max Shaded Band Across Sources)",
        y=0.99, fontsize=11.5, fontweight="bold",
    )
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=True, bbox_to_anchor=(0.5, 0.955))
    fig.tight_layout(rect=[0, 0, 1, 0.89])
    out = FIG_DIR / "fig4_run_stability.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")


def main():
    df = pd.read_csv(CSV_PATH)
    df = df[(df["excluded"] != True) & df["run"].str.fullmatch(r"(?:aion|iris)_run[1-5]")].copy()
    if len(df) != 210:
        raise ValueError("Historical figures require the 210 measurements from runs 1–5; regenerate the historical CSV.")
    print(f"Loaded {len(df)} measurements from {CSV_PATH.name}")
    fig1_latency_by_placement(df)
    fig2_bandwidth_by_placement(df)
    fig3_switch_locality_and_regression(df)
    fig4_run_stability(df)


if __name__ == "__main__":
    main()
