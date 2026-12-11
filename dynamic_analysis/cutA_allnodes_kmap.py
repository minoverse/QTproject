#!/usr/bin/env python3

from pathlib import Path
import subprocess
import re
import csv
import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "dynamic_analysis/results"

TEST = ROOT / "chaos_sweep/build/test01_multi"

OUT = RESULTS / "cutA_allnodes_kmap"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"

OUT.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)

K_RE = re.compile(r"K \(median\)\s*:\s*([-+0-9.eE]+)")


# Find latest Cut A full K-map result directory
CUT_A = RESULTS / "kmap_cut_A_c3eec1e507"

SERIES = CUT_A / "series"

print("Using Cut A directory:")
print(CUT_A)
print()


def tag(x):
    if abs(x - round(x)) < 1e-12:
        return str(int(round(x)))
    return f"{x:.1f}"


def calc_k(case_dir, col):
    p = subprocess.run(
        [
            str(TEST),
            "5000",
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
            f"{case_dir}\n{p.stderr}"
        )

    m = K_RE.search(p.stdout)

    if not m:
        raise RuntimeError(
            f"Could not parse K:\n{p.stdout}"
        )

    return float(m.group(1))


if not TEST.exists():
    raise SystemExit(
        "test01_multi not built.\n"
        "Run:\n"
        "cd chaos_sweep && bash build_step2_3.sh"
    )


rows = []

for nu_i in range(1, 10):

    nu = round(nu_i / 10, 1)

    for alpha2 in range(-10, 11):

        case = (
            SERIES
            / f"a2_{tag(alpha2)}_nu_{tag(nu)}"
        )

        result = case / "result.dat"

        if not result.exists():
            raise SystemExit(
                f"Missing: {result}"
            )

        row = {
            "alpha2": alpha2,
            "nu": nu,
        }

        values = []

        for col in range(5):

            k = calc_k(case, col)

            row[f"K_y{col+1}"] = k
            values.append(k)

        rows.append(row)

        print(
            f"a2={alpha2:>3} nu={nu:.1f} | "
            + " ".join(
                f"y{i+1}={values[i]:+.6f}"
                for i in range(5)
            )
        )


csv_path = OUT / "cutA_K_allnodes.csv"

with csv_path.open("w", newline="") as f:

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


# -------------------------------------------------
# Summary
# -------------------------------------------------

summary = OUT / "cutA_allnodes_summary.txt"

with summary.open("w") as f:

    f.write("Cut A all-node 0-1 test summary\n")
    f.write("================================\n\n")

    for node in range(1, 6):

        high = [
            r
            for r in rows
            if r[f"K_y{node}"] >= 0.7
        ]

        low = [
            r
            for r in rows
            if r[f"K_y{node}"] <= 0.3
        ]

        mid = [
            r
            for r in rows
            if 0.3 < r[f"K_y{node}"] < 0.7
        ]

        f.write(
            f"y{node}: "
            f"High-K={len(high)}/189, "
            f"Mid={len(mid)}/189, "
            f"Low-K={len(low)}/189\n"
        )

    all_high = [
        r
        for r in rows
        if all(
            r[f"K_y{node}"] >= 0.7
            for node in range(1, 6)
        )
    ]

    f.write("\n")
    f.write(
        f"All five nodes High-K simultaneously: "
        f"{len(all_high)}/189\n"
    )

    not_all = [
        r
        for r in rows
        if not all(
            r[f"K_y{node}"] >= 0.7
            for node in range(1, 6)
        )
    ]

    f.write(
        f"Not all five nodes High-K: "
        f"{len(not_all)}/189\n\n"
    )

    if not_all:

        f.write(
            "Points where at least one node is not High-K:\n"
        )

        for r in not_all:

            f.write(
                f"a2={r['alpha2']}, nu={r['nu']:.1f}: "
                + ", ".join(
                    f"y{n}={r[f'K_y{n}']:.6f}"
                    for n in range(1, 6)
                )
                + "\n"
            )


# -------------------------------------------------
# 5 K maps
# -------------------------------------------------

for node in range(1, 6):

    xs = [r["alpha2"] for r in rows]
    ys = [r["nu"] for r in rows]
    ks = [r[f"K_y{node}"] for r in rows]

    fig, ax = plt.subplots(
        figsize=(11, 6)
    )

    sc = ax.scatter(
        xs,
        ys,
        c=ks,
        vmin=0,
        vmax=1,
        s=120,
    )

    ax.set_xlabel(r"$\alpha_2$")
    ax.set_ylabel(r"$\nu$")

    ax.set_title(
        f"Cut A: 0-1 test K for y{node}"
    )

    ax.set_xlim(-10.5, 10.5)
    ax.set_ylim(0.05, 0.95)

    ax.set_xticks(range(-10, 11))
    ax.set_yticks(
        [i / 10 for i in range(1, 10)]
    )

    ax.grid(True, alpha=0.25)

    cb = fig.colorbar(sc, ax=ax)
    cb.set_label("K")

    fig.tight_layout()

    fig.savefig(
        UPLOAD / f"cutA_K_map_y{node}.png",
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)


print()
print("DONE")
print("CSV:", csv_path)
print("Summary:", summary)
print("Figures:", UPLOAD)
