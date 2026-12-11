#!/usr/bin/env python3

from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]

OUT = ROOT / "dynamic_analysis/results/cutA_validation"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"
UPLOAD.mkdir(parents=True, exist_ok=True)

BASE = (
    ROOT
    / "chaos_sweep/results/chaos_grid_a2_-10_10_nu_-0.1_0.9/series"
)


def tag(x):
    if abs(x - round(x)) < 1e-12:
        return str(int(round(x)))
    return f"{x:.1f}"


def nocut_file(alpha2, nu):
    return (
        BASE
        / f"a2_{tag(alpha2)}_nu_{tag(nu)}"
        / "result.dat"
    )


def cutA_file(alpha2, nu):
    pattern = (
        f"kmap_cut_A_*/series/"
        f"a2_{tag(alpha2)}_nu_{tag(nu)}/result.dat"
    )

    files = list(
        (ROOT / "dynamic_analysis/results").glob(pattern)
    )

    if not files:
        raise FileNotFoundError(
            f"Cut A result not found: "
            f"alpha2={alpha2}, nu={nu}"
        )

    # If several old runs exist, use newest one.
    return max(files, key=lambda p: p.stat().st_mtime)


def load(path):
    data = np.loadtxt(path)

    if data.ndim != 2 or data.shape[1] < 5:
        raise RuntimeError(f"Invalid data: {path}")

    return data[:, :5]


POINTS = [
    (0, 0.4),
    (0, 0.1),
]

TAIL = 2000

summary = []


for alpha2, nu in POINTS:

    no_path = nocut_file(alpha2, nu)
    cut_path = cutA_file(alpha2, nu)

    print()
    print(f"alpha2={alpha2}, nu={nu}")
    print("NoCut:", no_path)
    print("Cut A:", cut_path)

    no = load(no_path)
    cut = load(cut_path)

    n = min(len(no), len(cut), TAIL)

    no_tail = no[-n:]
    cut_tail = cut[-n:]

    x = np.arange(
        len(no) - n + 1,
        len(no) + 1
    )

    fig, axes = plt.subplots(
        5,
        1,
        figsize=(12, 12),
        sharex=True,
    )

    for node in range(5):

        ax = axes[node]

        ax.plot(
            x,
            no_tail[:, node],
            linewidth=1.0,
            label="NoCut",
        )

        ax.plot(
            x,
            cut_tail[:, node],
            linewidth=1.0,
            label="Cut A",
        )

        ax.set_ylabel(f"y{node + 1}")
        ax.grid(True, alpha=0.25)

        if node == 0:
            ax.legend()

        no_range = np.ptp(no_tail[:, node])
        cut_range = np.ptp(cut_tail[:, node])

        no_std = np.std(no_tail[:, node])
        cut_std = np.std(cut_tail[:, node])

        summary.append(
            f"a2={alpha2}, nu={nu}, y{node+1}: "
            f"NoCut range={no_range:.8g}, std={no_std:.8g}; "
            f"CutA range={cut_range:.8g}, std={cut_std:.8g}"
        )

    axes[-1].set_xlabel("Sample index")

    fig.suptitle(
        f"NoCut vs Cut A: "
        f"alpha2={alpha2}, nu={nu}"
    )

    fig.tight_layout()

    name = (
        f"cutA_compare_a2_{tag(alpha2)}_"
        f"nu_{tag(nu)}_y1_y5.png"
    )

    fig.savefig(
        UPLOAD / name,
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)


summary_file = OUT / "cutA_validation_stats.txt"
summary_file.write_text(
    "\n".join(summary) + "\n"
)

print()
print("DONE")
print("Figures:", UPLOAD)
print("Stats:", summary_file)
