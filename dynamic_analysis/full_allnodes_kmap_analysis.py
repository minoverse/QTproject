#!/usr/bin/env python3

from pathlib import Path
import subprocess
import re
import csv
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "dynamic_analysis/results"
CHAOS_RESULTS = ROOT / "chaos_sweep/results"
TEST = ROOT / "chaos_sweep/build/test01_multi"

OUT = RESULTS / "full_allnodes_kmap_analysis"
KMAP_OUT = OUT / "KMAPS"
DELTA_OUT = OUT / "DELTA_K_MAPS"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"

for d in [OUT, KMAP_OUT, DELTA_OUT, UPLOAD]:
    d.mkdir(parents=True, exist_ok=True)

ALPHAS = list(range(-10, 11))
NUS = [round(i / 10, 1) for i in range(1, 10)]
CONFIGS = ["NoCut", "A", "B", "C", "D", "E"]
SKIP = 5000

K_RE = re.compile(r"K \(median\)\s*:\s*([-+0-9.eE]+)")


# Existing CSVs from previous analysis, if available.
KNOWN_CSV = {
    "A": RESULTS / "cutA_allnodes_kmap/cutA_K_allnodes.csv",
    "B": RESULTS / "cutBCDE_allnodes_kmap/cutB_K_allnodes.csv",
    "C": RESULTS / "cutBCDE_allnodes_kmap/cutC_K_allnodes.csv",
    "D": RESULTS / "cutBCDE_allnodes_kmap/cutD_K_allnodes.csv",
    "E": RESULTS / "cutBCDE_allnodes_kmap/cutE_K_allnodes.csv",
}


def tag(x):
    if abs(x - round(x)) < 1e-12:
        return str(int(round(x)))
    return f"{x:.1f}"


def count_cases(base):
    count = 0

    for nu in NUS:
        for a2 in ALPHAS:
            p = (
                base
                / f"a2_{tag(a2)}_nu_{tag(nu)}"
                / "result.dat"
            )
            if p.exists():
                count += 1

    return count


def find_case_base(config):
    candidates = []

    if config == "NoCut":
        candidates.extend(
            CHAOS_RESULTS.glob("chaos_grid_a2_-10_10_nu_*")
        )
    else:
        candidates.extend(
            RESULTS.glob(f"kmap_cut_{config}_*")
        )

    scored = []

    for d in candidates:
        for base in [d / "series", d]:
            if base.exists():
                n = count_cases(base)
                if n > 0:
                    scored.append((n, base))

    if not scored:
        raise RuntimeError(
            f"No raw trajectory directory found for {config}"
        )

    scored.sort(
        key=lambda x: (
            x[0],
            x[1].stat().st_mtime
        ),
        reverse=True
    )

    n, base = scored[0]

    print(f"{config}: using {base} ({n}/189 cases)")

    if n != 189:
        print("\nCandidates:")
        for c, b in scored:
            print(c, b)

        raise RuntimeError(
            f"{config}: expected 189 valid cases, found {n}"
        )

    return base


def calc_k(case_dir, col):
    p = subprocess.run(
        [
            str(TEST),
            str(SKIP),
            str(col),
            "result.dat",
        ],
        cwd=case_dir,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    if p.returncode != 0:
        raise RuntimeError(
            f"0-1 test failed:\n{case_dir}\n{p.stderr}"
        )

    m = K_RE.search(p.stdout)

    if not m:
        raise RuntimeError(
            f"Could not parse K:\n{p.stdout}"
        )

    return float(m.group(1))


def load_csv(path):
    rows = []

    with path.open() as f:
        reader = csv.DictReader(f)

        for r in reader:
            row = {
                "alpha2": int(float(r["alpha2"])),
                "nu": float(r["nu"]),
            }

            for node in range(1, 6):
                row[f"K_y{node}"] = float(r[f"K_y{node}"])

            rows.append(row)

    rows.sort(key=lambda r: (r["nu"], r["alpha2"]))
    return rows


def save_csv(path, rows):
    fields = [
        "alpha2",
        "nu",
        "K_y1",
        "K_y2",
        "K_y3",
        "K_y4",
        "K_y5",
    ]

    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def compute_config(config):
    canonical = OUT / f"{config}_K_allnodes.csv"

    # Reuse canonical output if already complete.
    if canonical.exists():
        rows = load_csv(canonical)

        if len(rows) == 189:
            print(f"{config}: reusing {canonical}")
            return rows

    # Reuse earlier analysis CSV where available.
    old = KNOWN_CSV.get(config)

    if old is not None and old.exists():
        rows = load_csv(old)

        if len(rows) == 189:
            print(f"{config}: reusing previous CSV {old}")
            save_csv(canonical, rows)
            return rows

    # Otherwise calculate from raw trajectories.
    base = find_case_base(config)
    rows = []

    for nu in NUS:
        for a2 in ALPHAS:
            case = (
                base
                / f"a2_{tag(a2)}_nu_{tag(nu)}"
            )

            row = {
                "alpha2": a2,
                "nu": nu,
            }

            for col in range(5):
                row[f"K_y{col+1}"] = calc_k(case, col)

            rows.append(row)

            print(
                f"{config:5s} "
                f"a2={a2:>3} "
                f"nu={nu:.1f} | "
                + " ".join(
                    f"y{i}={row[f'K_y{i}']:+.5f}"
                    for i in range(1, 6)
                )
            )

    save_csv(canonical, rows)
    return rows


def make_kmap(config, node, rows):
    xs = [r["alpha2"] for r in rows]
    ys = [r["nu"] for r in rows]
    ks = [r[f"K_y{node}"] for r in rows]

    fig, ax = plt.subplots(figsize=(11, 6))

    sc = ax.scatter(
        xs,
        ys,
        c=ks,
        vmin=0,
        vmax=1,
        s=135,
        marker="s",
        cmap="viridis",
    )

    ax.set_xlabel(r"$\alpha_2$")
    ax.set_ylabel(r"$\nu$")
    ax.set_title(
        f"{config}: 0–1 test K map for $y_{node}$"
    )

    ax.set_xticks(ALPHAS)
    ax.set_yticks(NUS)
    ax.set_xlim(-10.5, 10.5)
    ax.set_ylim(0.05, 0.95)
    ax.grid(True, alpha=0.20)

    cb = fig.colorbar(sc, ax=ax)
    cb.set_label("K")

    fig.tight_layout()

    name = f"{config}_K_map_y{node}.png"

    fig.savefig(
        KMAP_OUT / name,
        dpi=200,
        bbox_inches="tight"
    )

    fig.savefig(
        UPLOAD / name,
        dpi=200,
        bbox_inches="tight"
    )

    plt.close(fig)


def build_lookup(rows):
    return {
        (r["alpha2"], round(r["nu"], 1)): r
        for r in rows
    }


if not TEST.exists():
    raise SystemExit(
        "Missing chaos_sweep/build/test01_multi"
    )


# ============================================================
# 1. Calculate/load K for NoCut + A-E, y1-y5
# ============================================================

data = {}

for config in CONFIGS:
    print()
    print("=" * 72)
    print(config)
    print("=" * 72)

    data[config] = compute_config(config)


# ============================================================
# 2. K summary
# ============================================================

k_summary_rows = []

for config in CONFIGS:
    rows = data[config]

    for node in range(1, 6):
        values = [
            r[f"K_y{node}"]
            for r in rows
        ]

        high = sum(k >= 0.7 for k in values)
        mid = sum(0.3 < k < 0.7 for k in values)
        low = sum(k <= 0.3 for k in values)

        k_summary_rows.append({
            "config": config,
            "node": f"y{node}",
            "high_K": high,
            "mid_K": mid,
            "low_K": low,
            "total": len(values),
            "mean_K": sum(values) / len(values),
            "min_K": min(values),
            "max_K": max(values),
        })


with (OUT / "K_summary.csv").open("w", newline="") as f:
    fields = [
        "config",
        "node",
        "high_K",
        "mid_K",
        "low_K",
        "total",
        "mean_K",
        "min_K",
        "max_K",
    ]

    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(k_summary_rows)


# ============================================================
# 3. Make all 30 K maps
# ============================================================

for config in CONFIGS:
    for node in range(1, 6):
        make_kmap(
            config,
            node,
            data[config]
        )


# ============================================================
# 4. Calculate all Delta-K values
# ============================================================

nocut_lookup = build_lookup(data["NoCut"])

delta_rows = []

for cut in ["A", "B", "C", "D", "E"]:
    cut_lookup = build_lookup(data[cut])

    for nu in NUS:
        for a2 in ALPHAS:
            key = (a2, round(nu, 1))

            no = nocut_lookup[key]
            cu = cut_lookup[key]

            row = {
                "cut": cut,
                "alpha2": a2,
                "nu": nu,
            }

            for node in range(1, 6):
                row[f"deltaK_y{node}"] = (
                    cu[f"K_y{node}"]
                    - no[f"K_y{node}"]
                )

            delta_rows.append(row)


with (OUT / "all_deltaK_y1_y5.csv").open(
    "w",
    newline=""
) as f:

    fields = [
        "cut",
        "alpha2",
        "nu",
        "deltaK_y1",
        "deltaK_y2",
        "deltaK_y3",
        "deltaK_y4",
        "deltaK_y5",
    ]

    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(delta_rows)


# Same scale for every Delta-K map.
all_delta_values = []

for r in delta_rows:
    for node in range(1, 6):
        all_delta_values.append(
            r[f"deltaK_y{node}"]
        )

global_abs = max(
    abs(v)
    for v in all_delta_values
)

norm = TwoSlopeNorm(
    vmin=-global_abs,
    vcenter=0,
    vmax=global_abs,
)


# ============================================================
# 5. Make all 25 Delta-K maps
# ============================================================

for cut in ["A", "B", "C", "D", "E"]:
    cut_rows = [
        r for r in delta_rows
        if r["cut"] == cut
    ]

    for node in range(1, 6):
        xs = [r["alpha2"] for r in cut_rows]
        ys = [r["nu"] for r in cut_rows]
        ds = [
            r[f"deltaK_y{node}"]
            for r in cut_rows
        ]

        fig, ax = plt.subplots(
            figsize=(11, 6)
        )

        sc = ax.scatter(
            xs,
            ys,
            c=ds,
            norm=norm,
            cmap="coolwarm",
            s=135,
            marker="s",
        )

        ax.set_xlabel(r"$\alpha_2$")
        ax.set_ylabel(r"$\nu$")

        ax.set_title(
            rf"Cut {cut} vs NoCut: "
            rf"$\Delta K_{{y_{node}}}$"
        )

        ax.set_xticks(ALPHAS)
        ax.set_yticks(NUS)
        ax.set_xlim(-10.5, 10.5)
        ax.set_ylim(0.05, 0.95)
        ax.grid(True, alpha=0.20)

        cb = fig.colorbar(sc, ax=ax)
        cb.set_label(
            r"$\Delta K = K_{\mathrm{Cut}} - K_{\mathrm{NoCut}}$"
        )

        fig.tight_layout()

        name = (
            f"deltaK_cut_{cut}"
            f"_vs_NoCut_y{node}.png"
        )

        fig.savefig(
            DELTA_OUT / name,
            dpi=200,
            bbox_inches="tight"
        )

        fig.savefig(
            UPLOAD / name,
            dpi=200,
            bbox_inches="tight"
        )

        plt.close(fig)


# ============================================================
# 6. Delta-K summary for thesis analysis
# ============================================================

delta_summary = []

for cut in ["A", "B", "C", "D", "E"]:
    rows = [
        r for r in delta_rows
        if r["cut"] == cut
    ]

    for node in range(1, 6):
        vals = [
            r[f"deltaK_y{node}"]
            for r in rows
        ]

        positive = sum(v > 0 for v in vals)
        negative = sum(v < 0 for v in vals)

        strong_positive = sum(
            v >= 0.3
            for v in vals
        )

        strong_negative = sum(
            v <= -0.3
            for v in vals
        )

        mean_delta = sum(vals) / len(vals)
        mean_abs = (
            sum(abs(v) for v in vals)
            / len(vals)
        )

        delta_summary.append({
            "cut": cut,
            "node": f"y{node}",
            "positive_delta": positive,
            "negative_delta": negative,
            "delta_ge_0.3": strong_positive,
            "delta_le_-0.3": strong_negative,
            "mean_deltaK": mean_delta,
            "mean_abs_deltaK": mean_abs,
            "min_deltaK": min(vals),
            "max_deltaK": max(vals),
        })


with (OUT / "deltaK_summary.csv").open(
    "w",
    newline=""
) as f:

    fields = [
        "cut",
        "node",
        "positive_delta",
        "negative_delta",
        "delta_ge_0.3",
        "delta_le_-0.3",
        "mean_deltaK",
        "mean_abs_deltaK",
        "min_deltaK",
        "max_deltaK",
    ]

    writer = csv.DictWriter(
        f,
        fieldnames=fields
    )

    writer.writeheader()
    writer.writerows(delta_summary)


# ============================================================
# 7. Simple text summary
# ============================================================

lines = []

lines.append(
    "FULL ALL-NODE K-MAP ANALYSIS"
)
lines.append(
    "=" * 60
)
lines.append("")

for config in CONFIGS:
    lines.append(config)

    for node in range(1, 6):
        s = next(
            x for x in k_summary_rows
            if x["config"] == config
            and x["node"] == f"y{node}"
        )

        lines.append(
            f"  y{node}: "
            f"High={s['high_K']:3d}/189, "
            f"Mid={s['mid_K']:3d}/189, "
            f"Low={s['low_K']:3d}/189, "
            f"meanK={s['mean_K']:+.4f}"
        )

    lines.append("")

lines.append("")
lines.append(
    "DELTA-K SUMMARY"
)
lines.append(
    "=" * 60
)
lines.append("")

for cut in ["A", "B", "C", "D", "E"]:
    lines.append(f"Cut {cut}")

    for node in range(1, 6):
        s = next(
            x for x in delta_summary
            if x["cut"] == cut
            and x["node"] == f"y{node}"
        )

        lines.append(
            f"  y{node}: "
            f"mean ΔK={s['mean_deltaK']:+.4f}, "
            f"mean |ΔK|={s['mean_abs_deltaK']:.4f}, "
            f"ΔK>=0.3: {s['delta_ge_0.3']:3d}, "
            f"ΔK<=-0.3: {s['delta_le_-0.3']:3d}"
        )

    lines.append("")


summary_file = OUT / "FULL_SUMMARY.txt"
summary_file.write_text(
    "\n".join(lines) + "\n"
)


print()
print("=" * 72)
print("DONE")
print("=" * 72)

print()
print("Main summary:")
print(summary_file)

print()
print("K summary:")
print(OUT / "K_summary.csv")

print()
print("Delta summary:")
print(OUT / "deltaK_summary.csv")

print()
print("All K maps:")
print(KMAP_OUT)

print()
print("All Delta-K maps:")
print(DELTA_OUT)

print()
print("Overleaf:")
print(UPLOAD)
