#!/usr/bin/env python3

from pathlib import Path
import re
import subprocess
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]

BASE = (
    ROOT
    / "chaos_sweep/results/chaos_grid_a2_-10_10_nu_-0.1_0.9"
)

SOURCE = (
    ROOT
    / "dynamic_analysis/prof_test01_dynamic.c"
)

OUT = (
    ROOT
    / "dynamic_analysis/results/nocut_allnodes_slices"
)

BUILD = OUT / "build"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"

OUT.mkdir(parents=True, exist_ok=True)
BUILD.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)


K_RE = re.compile(
    r"K \(median\)\s*:\s*([-+0-9.eE]+)"
)


def compile_node_test(node):
    src = SOURCE.read_text()

    # COL is zero-based in C
    src = re.sub(
        r"#define\s+COL\s+\d+",
        f"#define COL {node - 1}",
        src,
    )

    temp_c = BUILD / f"test01_y{node}.c"
    binary = BUILD / f"test01_y{node}"

    temp_c.write_text(src)

    subprocess.run(
        [
            "gcc",
            "-O2",
            "-std=c11",
            str(temp_c),
            "-lm",
            "-o",
            str(binary),
        ],
        check=True,
    )

    return binary


print("Compiling y1...y5 0-1 tests...")

BINARIES = {
    node: compile_node_test(node)
    for node in range(1, 6)
}


def parse_case(path):
    text = str(path.parent)

    m = re.search(
        r"a2_([-+0-9.]+)_nu_([-+0-9.]+)",
        text,
    )

    if not m:
        return None

    return (
        float(m.group(1)),
        float(m.group(2)),
    )


cases = {}

for path in BASE.rglob("result.dat"):

    parsed = parse_case(path)

    if parsed is None:
        continue

    a2, nu = parsed

    if nu not in (0.4, 0.9):
        continue

    if a2 < -10 or a2 > 10:
        continue

    cases[
        (
            round(a2, 8),
            round(nu, 8),
        )
    ] = path


print(f"Found {len(cases)} requested trajectories")

if len(cases) != 42:
    print(
        "WARNING: expected 42 cases "
        "(21 alpha2 × 2 nu values)"
    )


def compute_k(binary, result_file):

    p = subprocess.run(
        [
            str(binary),
            "5000",
            str(result_file),
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    if p.returncode != 0:
        raise RuntimeError(
            f"{result_file}\n{p.stderr}"
        )

    m = K_RE.search(p.stdout)

    if not m:
        raise RuntimeError(
            f"Cannot parse K:\n{p.stdout}"
        )

    return float(m.group(1))


rows = []

for nu in [0.4, 0.9]:

    for a2 in range(-10, 11):

        key = (
            float(a2),
            float(nu),
        )

        path = cases.get(key)

        if path is None:
            raise SystemExit(
                f"Missing result.dat for "
                f"a2={a2}, nu={nu}"
            )

        row = {
            "alpha2": a2,
            "nu": nu,
        }

        for node in range(1, 6):

            row[
                f"K_y{node}"
            ] = compute_k(
                BINARIES[node],
                path,
            )

        rows.append(row)

        print(
            f"nu={nu:.1f} "
            f"a2={a2:>3} | "
            + " ".join(
                f"y{node}={row[f'K_y{node}']:+.6f}"
                for node in range(1, 6)
            )
        )


csv_path = (
    OUT
    / "nocut_nu_0.4_0.9_allnodes_K.csv"
)

with open(
    csv_path,
    "w",
    newline="",
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=[
            "alpha2",
            "nu",
            "K_y1",
            "K_y2",
            "K_y3",
            "K_y4",
            "K_y5",
        ],
    )

    writer.writeheader()
    writer.writerows(rows)


# ---------------------------------------------------------
# Make one plot for each requested nu
# ---------------------------------------------------------

for nu in [0.4, 0.9]:

    subset = [
        r
        for r in rows
        if abs(r["nu"] - nu) < 1e-12
    ]

    fig, ax = plt.subplots(
        figsize=(12, 7)
    )

    for node in range(1, 6):

        ax.plot(
            [
                r["alpha2"]
                for r in subset
            ],
            [
                r[f"K_y{node}"]
                for r in subset
            ],
            marker="o",
            linewidth=1.5,
            label=f"y{node}",
        )

    ax.axhline(
        0.7,
        linestyle="--",
        linewidth=1,
        label="K = 0.7",
    )

    ax.axhline(
        0.3,
        linestyle=":",
        linewidth=1,
        label="K = 0.3",
    )

    ax.set_xlabel(
        r"$\alpha_2$"
    )

    ax.set_ylabel(
        "0-1 test K"
    )

    ax.set_title(
        f"No Cut: K for y1-y5 at nu={nu:.1f}"
    )

    ax.set_xlim(
        -10.5,
        10.5,
    )

    ax.set_ylim(
        -0.15,
        1.05,
    )

    ax.set_xticks(
        range(-10, 11)
    )

    ax.grid(
        True,
        alpha=0.3,
    )

    ax.legend(
        ncol=3
    )

    fig.tight_layout()

    png = (
        UPLOAD
        / f"nocut_nu_{nu:.1f}_K_y1_y5_vs_alpha2.png"
    )

    fig.savefig(
        png,
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)


# ---------------------------------------------------------
# High-K counts
# ---------------------------------------------------------

summary = (
    OUT
    / "nocut_allnodes_summary.txt"
)

with open(
    summary,
    "w",
) as f:

    for nu in [0.4, 0.9]:

        f.write(
            f"nu={nu:.1f}\n"
        )

        f.write(
            "=======\n"
        )

        subset = [
            r
            for r in rows
            if abs(
                r["nu"] - nu
            ) < 1e-12
        ]

        for node in range(1, 6):

            high = [
                r["alpha2"]
                for r in subset
                if r[f"K_y{node}"] >= 0.7
            ]

            f.write(
                f"y{node}: "
                f"High-K {len(high)}/21 "
                f"alpha2={high}\n"
            )

        f.write("\n")


print("")
print("DONE")
print(f"CSV: {csv_path}")
print(f"Summary: {summary}")
print(f"Overleaf PNGs: {UPLOAD}")
