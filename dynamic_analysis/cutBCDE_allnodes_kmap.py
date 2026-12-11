#!/usr/bin/env python3

from pathlib import Path
import subprocess
import re
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "dynamic_analysis/results"
TEST = ROOT / "chaos_sweep/build/test01_multi"

OUT = RESULTS / "cutBCDE_allnodes_kmap"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"

OUT.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)

K_RE = re.compile(r"K \(median\)\s*:\s*([-+0-9.eE]+)")

CUTS = ["B", "C", "D", "E"]

ALPHAS = list(range(-10, 11))
NUS = [round(i / 10, 1) for i in range(1, 10)]

SKIP = 5000


def tag(x):
    if abs(x - round(x)) < 1e-12:
        return str(int(round(x)))
    return f"{x:.1f}"


def find_full_cut_dir(cut):
    candidates = list(
        RESULTS.glob(f"kmap_cut_{cut}_*")
    )

    if not candidates:
        raise RuntimeError(
            f"No Cut {cut} directories found"
        )

    scored = []

    for d in candidates:
        series = d / "series"

        count = 0

        for nu in NUS:
            for a2 in ALPHAS:
                p = (
                    series
                    / f"a2_{tag(a2)}_nu_{tag(nu)}"
                    / "result.dat"
                )

                if p.exists():
                    count += 1

        scored.append((count, d))

    scored.sort(
        key=lambda x: (
            x[0],
            x[1].stat().st_mtime
        ),
        reverse=True
    )

    count, chosen = scored[0]

    if count != 189:
        print()
        print(f"Cut {cut} candidates:")

        for c, d in scored:
            print(c, d)

        raise RuntimeError(
            f"Cut {cut}: expected 189 files, "
            f"best directory has {count}"
        )

    return chosen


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
        "test01_multi not found.\n"
        "Run first:\n"
        "cd ~/buttonnetwork/chaos_sweep\n"
        "bash build_step2_3.sh"
    )


all_summary = []


for cut in CUTS:

    CUT_DIR = find_full_cut_dir(cut)
    SERIES = CUT_DIR / "series"

    print()
    print("=" * 70)
    print(f"CUT {cut}")
    print("Using:", CUT_DIR)
    print("=" * 70)

    rows = []

    for nu in NUS:

        for a2 in ALPHAS:

            case = (
                SERIES
                / f"a2_{tag(a2)}_nu_{tag(nu)}"
            )

            values = []

            row = {
                "alpha2": a2,
                "nu": nu,
            }

            for col in range(5):

                k = calc_k(
                    case,
                    col
                )

                row[f"K_y{col+1}"] = k
                values.append(k)

            rows.append(row)

            print(
                f"Cut {cut} "
                f"a2={a2:>3} "
                f"nu={nu:.1f} | "
                + " ".join(
                    f"y{i+1}={values[i]:+.6f}"
                    for i in range(5)
                )
            )


    # -------------------------------------------------
    # CSV
    # -------------------------------------------------

    csv_path = (
        OUT
        / f"cut{cut}_K_allnodes.csv"
    )

    with csv_path.open(
        "w",
        newline=""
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


    # -------------------------------------------------
    # Summary
    # -------------------------------------------------

    lines = []

    lines.append(
        f"Cut {cut} all-node 0-1 test summary"
    )

    lines.append(
        "=" * 40
    )

    lines.append("")

    for node in range(1, 6):

        high = sum(
            r[f"K_y{node}"] >= 0.7
            for r in rows
        )

        mid = sum(
            0.3 < r[f"K_y{node}"] < 0.7
            for r in rows
        )

        low = sum(
            r[f"K_y{node}"] <= 0.3
            for r in rows
        )

        line = (
            f"y{node}: "
            f"High-K={high}/189, "
            f"Mid={mid}/189, "
            f"Low-K={low}/189"
        )

        lines.append(line)

    all_high = sum(
        all(
            r[f"K_y{node}"] >= 0.7
            for node in range(1, 6)
        )
        for r in rows
    )

    lines.append("")
    lines.append(
        "All five nodes High-K simultaneously: "
        f"{all_high}/189"
    )

    lines.append(
        "Not all five nodes High-K: "
        f"{189 - all_high}/189"
    )

    lines.append("")

    summary_path = (
        OUT
        / f"cut{cut}_allnodes_summary.txt"
    )

    summary_path.write_text(
        "\n".join(lines) + "\n"
    )

    all_summary.extend(lines)


    # -------------------------------------------------
    # K maps y1-y5
    # -------------------------------------------------

    for node in range(1, 6):

        xs = [
            r["alpha2"]
            for r in rows
        ]

        ys = [
            r["nu"]
            for r in rows
        ]

        ks = [
            r[f"K_y{node}"]
            for r in rows
        ]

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

        ax.set_xlabel(
            r"$\alpha_2$"
        )

        ax.set_ylabel(
            r"$\nu$"
        )

        ax.set_title(
            f"Cut {cut}: 0-1 test K for y{node}"
        )

        ax.set_xlim(
            -10.5,
            10.5
        )

        ax.set_ylim(
            0.05,
            0.95
        )

        ax.set_xticks(
            range(-10, 11)
        )

        ax.set_yticks(
            NUS
        )

        ax.grid(
            True,
            alpha=0.25
        )

        cb = fig.colorbar(
            sc,
            ax=ax
        )

        cb.set_label("K")

        fig.tight_layout()

        fig.savefig(
            UPLOAD
            / f"cut{cut}_K_map_y{node}.png",
            dpi=180,
            bbox_inches="tight",
        )

        plt.close(fig)


(OUT / "all_cuts_allnodes_summary.txt").write_text(
    "\n".join(all_summary) + "\n"
)

print()
print("DONE")
print("Summary:")
print(
    OUT
    / "all_cuts_allnodes_summary.txt"
)
print("Figures:")
print(UPLOAD)
