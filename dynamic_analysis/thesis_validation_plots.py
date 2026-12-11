#!/usr/bin/env python3

from pathlib import Path
import re
import subprocess
import numpy as np
import matplotlib.pyplot as plt


# ============================================================
# Paths / settings
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

OUT = ROOT / "dynamic_analysis/results/thesis_validation_plots"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"

OUT.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)

SKIP = 5000
TAIL = 1000

MIN_PERIOD = 2
MAX_PERIOD = 64
PERIOD_TOL = 1e-4

# Same illustrative c as the Gottwald-Melbourne review example.
# IMPORTANT: final K is NOT calculated from this one c.
# Final K is the median over 100 c values in test01_multi.c.
C_SHOW = 0.9


# ============================================================
# Helpers
# ============================================================

def fmt_num(x):
    x = float(x)

    if abs(x - round(x)) < 1e-10:
        return str(int(round(x)))

    return f"{x:g}"


def case_dir_name(alpha2, nu):
    return (
        f"a2_{fmt_num(alpha2)}_"
        f"nu_{fmt_num(nu)}"
    )


def find_result(config, alpha2, nu):
    """
    Find the existing 10k result.dat for:
        NoCut, A, B, C, D, E

    No new simulation is performed.
    """

    case = case_dir_name(alpha2, nu)

    candidates = []

    if config == "NoCut":

        preferred = (
            ROOT
            / "chaos_sweep/results/"
              "chaos_grid_a2_-10_10_nu_-0.1_0.9/"
              "series"
            / case
            / "result.dat"
        )

        if preferred.exists():
            return preferred

        candidates.extend(
            ROOT.glob(
                f"chaos_sweep/results/**/series/"
                f"{case}/result.dat"
            )
        )

    else:

        candidates.extend(
            ROOT.glob(
                f"dynamic_analysis/results/"
                f"kmap_cut_{config}_*/series/"
                f"{case}/result.dat"
            )
        )

    candidates = [
        p for p in candidates
        if p.exists()
    ]

    if not candidates:
        raise FileNotFoundError(
            f"Could not find result.dat for "
            f"{config}, alpha2={alpha2}, nu={nu}"
        )

    # Prefer newest available result if several exist.
    candidates.sort(
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    if len(candidates) > 1:
        print(
            f"WARNING: multiple files for "
            f"{config} ({alpha2}, {nu})"
        )
        print(f"Using: {candidates[0]}")

    return candidates[0]


def load_result(path):
    data = np.loadtxt(path)

    if data.ndim != 2 or data.shape[1] < 5:
        raise ValueError(
            f"Expected at least 5 columns: {path}"
        )

    return np.asarray(data[:, :5], dtype=float)


def analysis_window(data):
    if len(data) < SKIP + 1:
        raise ValueError(
            f"Trajectory too short: {len(data)} rows"
        )

    return data[SKIP:]


# ============================================================
# Compile the actual production 0-1 test
# ============================================================

def compile_test01():
    src = ROOT / "chaos_sweep/test01_multi.c"
    binary = OUT / "test01_multi_thesis"

    if not src.exists():
        raise FileNotFoundError(src)

    subprocess.run(
        [
            "gcc",
            "-O2",
            "-std=gnu11",
            str(src),
            "-o",
            str(binary),
            "-lm",
        ],
        check=True
    )

    return binary


TEST01_BIN = compile_test01()


def get_production_K(path, col=0):
    """
    Uses the actual test01_multi.c:
        skip = 5000
        100 c values
        srand(1)
        mean-centered observable
        N0 = N/10
        median K
    """

    proc = subprocess.run(
        [
            str(TEST01_BIN),
            str(SKIP),
            str(col),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True
    )

    m = re.search(
        r"K \(median\)\s*:\s*([-+0-9.eE]+)",
        proc.stdout
    )

    if not m:
        raise RuntimeError(
            "Could not parse K from test01_multi output:\n"
            + proc.stdout
        )

    return float(m.group(1))


# ============================================================
# Five-node recurrence error
# ============================================================

def node_scale(y):
    return max(
        1.0,
        float(np.max(np.abs(y)))
    )


def recurrence_errors(data, max_period=MAX_PERIOD):
    """
    Uses the last 1000 samples.

    For each candidate period p:
      - normalized RMS error is calculated for each node
      - the largest error across the 5 nodes is retained

    This matches the validated 'worst-node' recurrence concept.
    """

    tail = np.asarray(
        data[-TAIL:, :5],
        dtype=float
    )

    periods = np.arange(
        MIN_PERIOD,
        max_period + 1
    )

    worst_errors = []
    all_node_errors = []

    for p in periods:

        node_errors = []

        for node in range(5):

            y = tail[:, node]

            scale = node_scale(y)

            d = y[p:] - y[:-p]

            rmse = np.sqrt(
                np.mean(d * d)
            )

            err = float(rmse / scale)

            node_errors.append(err)

        all_node_errors.append(node_errors)

        worst_errors.append(
            max(node_errors)
        )

    return (
        periods,
        np.asarray(worst_errors),
        np.asarray(all_node_errors)
    )


def make_period_figures(
    config,
    alpha2,
    nu,
    expected_period
):

    path = find_result(
        config,
        alpha2,
        nu
    )

    data = load_result(path)

    periods, worst, node_errors = (
        recurrence_errors(data)
    )

    idx = int(
        np.where(
            periods == expected_period
        )[0][0]
    )

    expected_error = worst[idx]

    worst_node = int(
        np.argmax(
            node_errors[idx]
        )
    )

    # --------------------------------------------------------
    # Period-error plot
    # --------------------------------------------------------

    fig, ax = plt.subplots(
        figsize=(10, 5)
    )

    plot_errors = np.maximum(
        worst,
        1e-16
    )

    ax.plot(
        periods,
        plot_errors,
        marker="o",
        markersize=3
    )

    ax.axhline(
        PERIOD_TOL,
        linestyle="--",
        label=(
            f"tolerance = "
            f"{PERIOD_TOL:g}"
        )
    )

    ax.axvline(
        expected_period,
        linestyle=":",
        label=(
            f"validated p = "
            f"{expected_period}"
        )
    )

    ax.set_yscale("log")

    ax.set_xlabel(
        "Candidate period p"
    )

    ax.set_ylabel(
        "Worst-node normalized RMSE"
    )

    ax.set_title(
        f"{config}: "
        f"alpha2={fmt_num(alpha2)}, "
        f"nu={fmt_num(nu)}, "
        f"validated p={expected_period}"
    )

    ax.grid(
        True,
        alpha=0.3
    )

    ax.legend()

    fig.tight_layout()

    base = (
        f"{config}_"
        f"a2_{fmt_num(alpha2)}_"
        f"nu_{fmt_num(nu)}_"
        f"p{expected_period}"
    )

    period_png = (
        UPLOAD
        / f"{base}_period_error.png"
    )

    fig.savefig(
        period_png,
        dpi=220,
        bbox_inches="tight"
    )

    plt.close(fig)

    # --------------------------------------------------------
    # Overlay for worst node at the validated period
    # --------------------------------------------------------

    tail = data[-TAIL:, :5]

    y = tail[:, worst_node]

    p = expected_period

    show_n = min(
        250,
        len(y) - p
    )

    n = np.arange(show_n)

    fig, ax = plt.subplots(
        figsize=(10, 4.5)
    )

    ax.plot(
        n,
        y[:show_n],
        label=fr"$y_{worst_node + 1}(n)$"
    )

    ax.plot(
        n,
        y[p:p + show_n],
        linestyle="--",
        label=(
            fr"$y_{worst_node + 1}"
            fr"(n+{p})$"
        )
    )

    ax.set_xlabel("Sample n")

    ax.set_ylabel(
        fr"$y_{worst_node + 1}$"
    )

    ax.set_title(
        f"{config}: recurrence overlay, "
        f"p={p}, "
        f"worst node y{worst_node + 1}"
    )

    ax.grid(
        True,
        alpha=0.3
    )

    ax.legend()

    fig.tight_layout()

    overlay_png = (
        UPLOAD
        / f"{base}_overlay.png"
    )

    fig.savefig(
        overlay_png,
        dpi=220,
        bbox_inches="tight"
    )

    plt.close(fig)

    return {
        "config": config,
        "alpha2": alpha2,
        "nu": nu,
        "period": expected_period,
        "error": expected_error,
        "worst_node": worst_node + 1,
        "file": path,
        "period_png": period_png,
        "overlay_png": overlay_png,
    }


# ============================================================
# 0-1 translation variables
# ============================================================

def compute_pq(phi, c):
    phi = np.asarray(
        phi,
        dtype=float
    )

    j = np.arange(
        1,
        len(phi) + 1,
        dtype=float
    )

    p = np.cumsum(
        phi * np.cos(j * c)
    )

    q = np.cumsum(
        phi * np.sin(j * c)
    )

    return p, q


def compute_MD(phi, c, n0=500):
    """
    Finite-record M_c and D_c.

    Used here with an UNCENTERED observable so that the
    oscillatory correction is visible, like the review figure.

    Production K maps use mean-centered observables.
    """

    phi = np.asarray(
        phi,
        dtype=float
    )

    p, q = compute_pq(
        phi,
        c
    )

    mean_phi = float(
        np.mean(phi)
    )

    M = []
    D = []

    for n in range(
        1,
        n0 + 1
    ):

        dp = p[n:] - p[:-n]
        dq = q[n:] - q[:-n]

        mc = float(
            np.mean(
                dp * dp
                + dq * dq
            )
        )

        vosc = (
            mean_phi ** 2
            * (
                1.0
                - np.cos(n * c)
            )
            / (
                1.0
                - np.cos(c)
            )
        )

        dc = mc - vosc

        M.append(mc)
        D.append(dc)

    return (
        np.arange(1, n0 + 1),
        np.asarray(M),
        np.asarray(D)
    )


# ============================================================
# NoCut vs Cut C at the same coordinate (8, 0.8)
# ============================================================

def make_nocut_cutC_comparison():

    alpha2 = 8
    nu = 0.8

    no_path = find_result(
        "NoCut",
        alpha2,
        nu
    )

    c_path = find_result(
        "C",
        alpha2,
        nu
    )

    no_data = load_result(no_path)
    c_data = load_result(c_path)

    K_no = get_production_K(
        no_path,
        0
    )

    K_c = get_production_K(
        c_path,
        0
    )

    no_window = analysis_window(
        no_data
    )

    c_window = analysis_window(
        c_data
    )

    # --------------------------------------------------------
    # Time-series comparison
    # --------------------------------------------------------

    show_n = 500

    y_no = no_window[-show_n:, 0]
    y_c = c_window[-show_n:, 0]

    n = np.arange(show_n)

    fig, axes = plt.subplots(
        2,
        1,
        figsize=(11, 7),
        sharex=True
    )

    axes[0].plot(
        n,
        y_no,
        linewidth=0.9
    )

    axes[0].set_title(
        f"NoCut: alpha2=8, nu=0.8, "
        f"K_y1={K_no:.6f}"
    )

    axes[0].set_ylabel(r"$y_1$")

    axes[0].grid(
        True,
        alpha=0.25
    )

    axes[1].plot(
        n,
        y_c,
        linewidth=0.9
    )

    axes[1].set_title(
        f"Cut C: alpha2=8, nu=0.8, "
        f"K_y1={K_c:.6f}, period 10"
    )

    axes[1].set_xlabel(
        "Sample in late analysis window"
    )

    axes[1].set_ylabel(r"$y_1$")

    axes[1].grid(
        True,
        alpha=0.25
    )

    fig.tight_layout()

    time_png = (
        UPLOAD
        / "NoCut_vs_C_a2_8_nu_0.8_timeseries.png"
    )

    fig.savefig(
        time_png,
        dpi=220,
        bbox_inches="tight"
    )

    plt.close(fig)

    # --------------------------------------------------------
    # P-Q comparison
    #
    # Mean-centered, matching production preprocessing.
    # c=0.9 is illustrative only.
    # Final K remains the median over 100 c.
    # --------------------------------------------------------

    x_no = no_window[:, 0]
    x_c = c_window[:, 0]

    phi_no = (
        x_no
        - np.mean(x_no)
    )

    phi_c = (
        x_c
        - np.mean(x_c)
    )

    p_no, q_no = compute_pq(
        phi_no,
        C_SHOW
    )

    p_c, q_c = compute_pq(
        phi_c,
        C_SHOW
    )

    fig, axes = plt.subplots(
        1,
        2,
        figsize=(12, 5)
    )

    axes[0].scatter(
        p_no,
        q_no,
        s=2
    )

    axes[0].set_title(
        f"NoCut: High-K / chaos-like\n"
        f"alpha2=8, nu=0.8, "
        f"K_y1={K_no:.6f}"
    )

    axes[0].set_xlabel(r"$p_c$")
    axes[0].set_ylabel(r"$q_c$")

    axes[1].scatter(
        p_c,
        q_c,
        s=2
    )

    axes[1].set_title(
        f"Cut C: periodic p=10\n"
        f"alpha2=8, nu=0.8, "
        f"K_y1={K_c:.6f}"
    )

    axes[1].set_xlabel(r"$p_c$")
    axes[1].set_ylabel(r"$q_c$")

    fig.suptitle(
        rf"0--1 translation variables, "
        rf"representative $c={C_SHOW}$"
    )

    fig.tight_layout()

    pq_png = (
        UPLOAD
        / "NoCut_vs_C_a2_8_nu_0.8_PQ.png"
    )

    fig.savefig(
        pq_png,
        dpi=220,
        bbox_inches="tight"
    )

    plt.close(fig)

    # --------------------------------------------------------
    # M_c and D_c illustration
    #
    # Use uncentered NoCut y1 so the correction is visible.
    # This is an illustration of Eq. D=M-Vosc.
    # --------------------------------------------------------

    nlag, M, D = compute_MD(
        x_no,
        C_SHOW,
        n0=500
    )

    fig, ax = plt.subplots(
        figsize=(9, 5)
    )

    ax.plot(
        nlag,
        M,
        label=r"$M_c(n)$"
    )

    ax.plot(
        nlag,
        D,
        label=r"$D_c(n)$"
    )

    ax.set_xlabel(r"Lag $n$")

    ax.set_ylabel(
        r"$M_c(n),\,D_c(n)$"
    )

    ax.set_title(
        "NoCut (alpha2=8, nu=0.8): "
        "mean-square displacement\n"
        f"uncentered illustration, c={C_SHOW}"
    )

    ax.grid(
        True,
        alpha=0.25
    )

    ax.legend()

    fig.tight_layout()

    md_png = (
        UPLOAD
        / "NoCut_a2_8_nu_0.8_Mc_Dc.png"
    )

    fig.savefig(
        md_png,
        dpi=220,
        bbox_inches="tight"
    )

    plt.close(fig)

    return {
        "no_path": no_path,
        "cut_path": c_path,
        "K_no": K_no,
        "K_cut": K_c,
        "time_png": time_png,
        "pq_png": pq_png,
        "md_png": md_png,
    }


# ============================================================
# Main
# ============================================================

print("")
print("==============================================")
print("THESIS VALIDATION PLOTS")
print("==============================================")
print("")

# Strong validated recurrence examples.
PERIOD_CASES = [
    ("C",      8,    0.8, 10),
    ("D",     -5,    0.9, 48),
    ("NoCut", -5,    0.9,  2),
    ("E",      3,    0.9, 14),
    ("B",      7,    0.3,  8),
]

period_results = []

for case in PERIOD_CASES:

    config, alpha2, nu, period = case

    print(
        f"Recurrence plot: "
        f"{config} "
        f"(alpha2={alpha2}, nu={nu}), "
        f"p={period}"
    )

    result = make_period_figures(
        config,
        alpha2,
        nu,
        period
    )

    period_results.append(result)

    print(
        f"  worst-node error = "
        f"{result['error']:.6e}"
    )

    print(
        f"  worst node = "
        f"y{result['worst_node']}"
    )

print("")

comparison = (
    make_nocut_cutC_comparison()
)

print(
    "NoCut (8,0.8) K_y1 = "
    f"{comparison['K_no']:.6f}"
)

print(
    "Cut C  (8,0.8) K_y1 = "
    f"{comparison['K_cut']:.6f}"
)

# ============================================================
# Summary
# ============================================================

summary = OUT / "THESIS_PLOT_SUMMARY.txt"

with open(summary, "w") as f:

    f.write(
        "Thesis validation plots\n"
        "=======================\n\n"
    )

    f.write(
        "Recurrence settings:\n"
        f"  tail = {TAIL}\n"
        f"  period range = "
        f"{MIN_PERIOD}..{MAX_PERIOD}\n"
        f"  tolerance = {PERIOD_TOL:g}\n"
        "  metric = largest normalized RMS "
        "error across all five nodes\n\n"
    )

    f.write(
        "0-1 illustration:\n"
        f"  c = {C_SHOW}\n"
        "  P-Q input = mean-centered y1\n"
        "  final K = actual test01_multi.c "
        "median over 100 c values\n"
        "  M/D illustration = uncentered y1 "
        "to show Vosc correction\n\n"
    )

    f.write(
        "Periodic examples\n"
        "-----------------\n"
    )

    for r in period_results:

        f.write(
            f"{r['config']} "
            f"(alpha2={r['alpha2']}, "
            f"nu={r['nu']}): "
            f"p={r['period']}, "
            f"worst-node error="
            f"{r['error']:.8e}, "
            f"worst node="
            f"y{r['worst_node']}\n"
        )

        f.write(
            f"  raw: {r['file']}\n"
        )

        f.write(
            f"  plot: "
            f"{r['period_png'].name}\n"
        )

        f.write(
            f"  overlay: "
            f"{r['overlay_png'].name}\n"
        )

    f.write("\n")

    f.write(
        "NoCut vs Cut C at (8,0.8)\n"
        "---------------------------\n"
    )

    f.write(
        f"NoCut K_y1 = "
        f"{comparison['K_no']:.6f}\n"
    )

    f.write(
        f"Cut C K_y1 = "
        f"{comparison['K_cut']:.6f}\n"
    )

    f.write(
        f"NoCut raw = "
        f"{comparison['no_path']}\n"
    )

    f.write(
        f"Cut C raw = "
        f"{comparison['cut_path']}\n"
    )


print("")
print("DONE")
print("")
print(f"Output:")
print(f"  {OUT}")
print("")
print("PNG files:")
print(f"  {UPLOAD}")
print("")
print(f"Summary:")
print(f"  {summary}")
print("")
