#!/usr/bin/env python3

from pathlib import Path
from collections import Counter, defaultdict
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]

CLASS_DIR = ROOT / "dynamic_analysis/results/classifier_v2_1"
SENS_DIR = ROOT / "dynamic_analysis/results/classifier_v2_sensitivity"

OUT = ROOT / "dynamic_analysis/results/v21_final_analysis"
UPLOAD = OUT / "UPLOAD_TO_OVERLEAF"

OUT.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)


DATASETS = [
    "NoCut",
    "Cut_A",
    "Cut_B",
    "Cut_C",
    "Cut_D",
    "Cut_E",
]

CUTS = ["A", "B", "C", "D", "E"]


CORE_STATES = [
    "Near-stationary",
    "Periodic",
    "High-K/Chaos-like",
]


STATE_COLORS = {
    "Near-stationary": "tab:blue",
    "Periodic": "tab:green",
    "High-K/Chaos-like": "tab:red",
    "Regular/Unresolved": "tab:gray",
    "Transitional": "tab:orange",
    "Ambiguous": "tab:purple",
    "Invalid/Missing": "black",
}


TRANSITION_STYLE = {
    "Near-stationary -> Near-stationary":
        ("tab:blue", "o"),

    "Near-stationary -> Periodic":
        ("tab:cyan", "o"),

    "Near-stationary -> High-K/Chaos-like":
        ("tab:purple", "o"),

    "Periodic -> Near-stationary":
        ("tab:olive", "s"),

    "Periodic -> Periodic":
        ("tab:green", "s"),

    "Periodic -> High-K/Chaos-like":
        ("tab:red", "s"),

    "High-K/Chaos-like -> Near-stationary":
        ("tab:brown", "^"),

    "High-K/Chaos-like -> Periodic":
        ("tab:pink", "^"),

    "High-K/Chaos-like -> High-K/Chaos-like":
        ("tab:orange", "^"),

    "Other":
        ("tab:gray", "x"),
}


def key(a, n):
    return (
        round(float(a), 8),
        round(float(n), 8),
    )


def load_reference(dataset):
    path = (
        CLASS_DIR
        / f"classification_v2_{dataset}.csv"
    )

    if not path.exists():
        raise SystemExit(
            f"Missing reference CSV: {path}"
        )

    out = {}

    with open(path, newline="") as f:
        for row in csv.DictReader(f):

            k = key(
                row["alpha2"],
                row["nu"],
            )

            out[k] = {
                "dataset": dataset,
                "alpha2": float(row["alpha2"]),
                "nu": float(row["nu"]),
                "K": float(row["K"]),
                "state": row["new_state"],
                "period": row["period"],
                "recurrence_state":
                    row["recurrence_state"],
            }

    return out


def load_sensitivity():
    path = (
        SENS_DIR
        / "sensitivity_all_cases.csv"
    )

    if not path.exists():
        raise SystemExit(
            f"Missing sensitivity CSV: {path}"
        )

    grouped = defaultdict(list)

    with open(path, newline="") as f:
        for row in csv.DictReader(f):

            k = (
                row["dataset"],
                key(
                    row["alpha2"],
                    row["nu"],
                ),
            )

            grouped[k].append(row)

    out = {}

    for k, rows in grouped.items():

        states = {
            r["state"]
            for r in rows
        }

        periods = {
            r["period"]
            for r in rows
        }

        out[k] = {
            "state_robust":
                len(states) == 1,

            "period_robust":
                len(periods) == 1,

            "fully_robust":
                (
                    len(states) == 1
                    and len(periods) == 1
                ),

            "states":
                " | ".join(
                    sorted(states)
                ),

            "periods":
                " | ".join(
                    sorted(
                        periods,
                        key=lambda x:
                            (
                                x == "",
                                int(x)
                                if x != ""
                                else 9999,
                            ),
                    )
                ),
        }

    return out


reference = {
    dataset:
        load_reference(dataset)
    for dataset in DATASETS
}

sensitivity = load_sensitivity()


# =========================================================
# Robustness CSV
# =========================================================

robustness_csv = (
    OUT / "classification_robustness.csv"
)

robustness_rows = []

for dataset in DATASETS:

    for point, r in reference[
        dataset
    ].items():

        s = sensitivity.get(
            (dataset, point),
            {
                "state_robust": False,
                "period_robust": False,
                "fully_robust": False,
                "states": "",
                "periods": "",
            },
        )

        robustness_rows.append({
            "dataset": dataset,
            "alpha2": r["alpha2"],
            "nu": r["nu"],
            "K": r["K"],
            "reference_state":
                r["state"],
            "reference_period":
                r["period"],
            "state_robust":
                s["state_robust"],
            "period_robust":
                s["period_robust"],
            "fully_robust":
                s["fully_robust"],
            "sensitivity_states":
                s["states"],
            "sensitivity_periods":
                s["periods"],
        })


with open(
    robustness_csv,
    "w",
    newline="",
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=
            robustness_rows[0].keys(),
    )

    writer.writeheader()
    writer.writerows(
        robustness_rows
    )


# =========================================================
# Classification maps
# =========================================================

classification_summary = []

for dataset in DATASETS:

    records = list(
        reference[dataset].values()
    )

    fig, ax = plt.subplots(
        figsize=(14, 8)
    )

    for state, color in (
        STATE_COLORS.items()
    ):

        subset = [
            r
            for r in records
            if r["state"] == state
        ]

        if not subset:
            continue

        ax.scatter(
            [r["alpha2"] for r in subset],
            [r["nu"] for r in subset],
            s=85,
            color=color,
            label=state,
        )

    # X = state-sensitive under sensitivity sweep
    sensitive_points = []

    for r in records:

        point = key(
            r["alpha2"],
            r["nu"],
        )

        s = sensitivity.get(
            (dataset, point)
        )

        if (
            s is not None
            and not s["state_robust"]
        ):
            sensitive_points.append(r)

    if sensitive_points:

        ax.scatter(
            [
                r["alpha2"]
                for r in sensitive_points
            ],
            [
                r["nu"]
                for r in sensitive_points
            ],
            marker="x",
            s=130,
            linewidths=2.0,
            color="black",
            label="State-sensitive",
        )

    ax.set_title(
        f"{dataset}: v2.1 Classification"
    )

    ax.set_xlabel(
        r"$\alpha_2$"
    )

    ax.set_ylabel(
        r"$\nu$"
    )

    ax.set_xlim(-10.5, 10.5)
    ax.set_ylim(0.05, 0.95)

    ax.set_xticks(
        range(-10, 11)
    )

    ax.set_yticks(
        [
            0.1, 0.2, 0.3,
            0.4, 0.5, 0.6,
            0.7, 0.8, 0.9,
        ]
    )

    ax.grid(
        True,
        alpha=0.25,
    )

    ax.legend(
        bbox_to_anchor=(1.02, 1),
        loc="upper left",
    )

    fig.tight_layout()

    png = (
        UPLOAD
        / f"classification_v21_{dataset}.png"
    )

    fig.savefig(
        png,
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)

    state_counts = Counter(
        r["state"]
        for r in records
    )

    state_sensitive = sum(
        1
        for r in records
        if not sensitivity[
            (
                dataset,
                key(
                    r["alpha2"],
                    r["nu"],
                ),
            )
        ]["state_robust"]
    )

    period_sensitive = sum(
        1
        for r in records
        if not sensitivity[
            (
                dataset,
                key(
                    r["alpha2"],
                    r["nu"],
                ),
            )
        ]["period_robust"]
    )

    classification_summary.append({
        "dataset": dataset,
        "state_counts":
            dict(state_counts),
        "state_sensitive":
            state_sensitive,
        "period_sensitive":
            period_sensitive,
    })


# =========================================================
# Transition analysis
# =========================================================

all_transition_summary = []


def transition_name(
    from_state,
    to_state,
):
    if (
        from_state in CORE_STATES
        and to_state in CORE_STATES
    ):
        return (
            f"{from_state} -> {to_state}"
        )

    return "Other"


for cut in CUTS:

    no = reference["NoCut"]
    cu = reference[f"Cut_{cut}"]

    common = sorted(
        set(no.keys())
        & set(cu.keys()),
        key=lambda z: (
            z[1],
            z[0],
        ),
    )

    records = []

    for point in common:

        r0 = no[point]
        rc = cu[point]

        s0 = sensitivity[
            ("NoCut", point)
        ]

        sc = sensitivity[
            (f"Cut_{cut}", point)
        ]

        state_robust_transition = (
            s0["state_robust"]
            and sc["state_robust"]
        )

        fully_robust_transition = (
            s0["fully_robust"]
            and sc["fully_robust"]
        )

        trans = transition_name(
            r0["state"],
            rc["state"],
        )

        records.append({
            "alpha2": r0["alpha2"],
            "nu": r0["nu"],
            "K_nocut": r0["K"],
            "K_cut": rc["K"],
            "state_nocut":
                r0["state"],
            "state_cut":
                rc["state"],
            "period_nocut":
                r0["period"],
            "period_cut":
                rc["period"],
            "transition":
                trans,
            "nocut_state_robust":
                s0["state_robust"],
            "cut_state_robust":
                sc["state_robust"],
            "robust_transition":
                state_robust_transition,
            "fully_robust_transition":
                fully_robust_transition,
        })

    # ---------------------------------------------
    # Point-by-point CSV
    # ---------------------------------------------

    csv_path = (
        OUT
        / f"state_transitions_v21_cut_{cut}.csv"
    )

    with open(
        csv_path,
        "w",
        newline="",
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=records[0].keys(),
        )

        writer.writeheader()
        writer.writerows(records)

    # ---------------------------------------------
    # Full map + sensitive X
    # ---------------------------------------------

    fig, ax = plt.subplots(
        figsize=(15, 8)
    )

    for transition, style in (
        TRANSITION_STYLE.items()
    ):

        subset = [
            r
            for r in records
            if r["transition"]
            == transition
        ]

        if not subset:
            continue

        color, marker = style

        ax.scatter(
            [r["alpha2"] for r in subset],
            [r["nu"] for r in subset],
            s=85,
            color=color,
            marker=marker,
            label=transition,
        )

    not_robust = [
        r
        for r in records
        if not r["robust_transition"]
    ]

    if not_robust:

        ax.scatter(
            [r["alpha2"] for r in not_robust],
            [r["nu"] for r in not_robust],
            marker="x",
            s=135,
            linewidths=2,
            color="black",
            label="State-sensitive",
        )

    ax.set_title(
        f"No Cut -> Cut {cut}: "
        f"v2.1 Transition Map"
    )

    ax.set_xlabel(
        r"$\alpha_2$"
    )

    ax.set_ylabel(
        r"$\nu$"
    )

    ax.set_xlim(-10.5, 10.5)
    ax.set_ylim(0.05, 0.95)

    ax.set_xticks(
        range(-10, 11)
    )

    ax.set_yticks(
        [
            0.1, 0.2, 0.3,
            0.4, 0.5, 0.6,
            0.7, 0.8, 0.9,
        ]
    )

    ax.grid(
        True,
        alpha=0.25,
    )

    ax.legend(
        bbox_to_anchor=(1.02, 1),
        loc="upper left",
        fontsize=8,
    )

    fig.tight_layout()

    fig.savefig(
        UPLOAD
        / (
            f"transition_v21_cut_"
            f"{cut}.png"
        ),
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)

    # ---------------------------------------------
    # ROBUST-only map
    # ---------------------------------------------

    robust_records = [
        r
        for r in records
        if r["robust_transition"]
    ]

    fig, ax = plt.subplots(
        figsize=(15, 8)
    )

    for transition, style in (
        TRANSITION_STYLE.items()
    ):

        subset = [
            r
            for r in robust_records
            if r["transition"]
            == transition
        ]

        if not subset:
            continue

        color, marker = style

        ax.scatter(
            [r["alpha2"] for r in subset],
            [r["nu"] for r in subset],
            s=85,
            color=color,
            marker=marker,
            label=transition,
        )

    ax.set_title(
        f"No Cut -> Cut {cut}: "
        f"Robust State Transitions"
    )

    ax.set_xlabel(
        r"$\alpha_2$"
    )

    ax.set_ylabel(
        r"$\nu$"
    )

    ax.set_xlim(-10.5, 10.5)
    ax.set_ylim(0.05, 0.95)

    ax.set_xticks(
        range(-10, 11)
    )

    ax.set_yticks(
        [
            0.1, 0.2, 0.3,
            0.4, 0.5, 0.6,
            0.7, 0.8, 0.9,
        ]
    )

    ax.grid(
        True,
        alpha=0.25,
    )

    ax.legend(
        bbox_to_anchor=(1.02, 1),
        loc="upper left",
        fontsize=8,
    )

    fig.tight_layout()

    fig.savefig(
        UPLOAD
        / (
            f"transition_v21_cut_"
            f"{cut}_ROBUST_ONLY.png"
        ),
        dpi=180,
        bbox_inches="tight",
    )

    plt.close(fig)

    # ---------------------------------------------
    # Core 3x3 matrices
    # ---------------------------------------------

    for mode, subset in [
        ("all", records),
        ("robust", robust_records),
    ]:

        matrix = np.zeros(
            (3, 3),
            dtype=int,
        )

        for i, s_from in enumerate(
            CORE_STATES
        ):
            for j, s_to in enumerate(
                CORE_STATES
            ):

                matrix[i, j] = sum(
                    1
                    for r in subset
                    if (
                        r["state_nocut"]
                        == s_from
                        and r["state_cut"]
                        == s_to
                    )
                )

        with open(
            OUT
            / (
                f"transition_matrix_v21_"
                f"cut_{cut}_{mode}.csv"
            ),
            "w",
            newline="",
        ) as f:

            writer = csv.writer(f)

            writer.writerow(
                [
                    "NoCut state",
                    *CORE_STATES,
                ]
            )

            for i, state in enumerate(
                CORE_STATES
            ):
                writer.writerow(
                    [
                        state,
                        *matrix[i, :],
                    ]
                )

        fig, ax = plt.subplots(
            figsize=(8, 6)
        )

        im = ax.imshow(
            matrix,
            cmap="Blues",
        )

        ax.set_xticks(
            range(3)
        )

        ax.set_yticks(
            range(3)
        )

        ax.set_xticklabels(
            [
                "Near-stationary",
                "Periodic",
                "High-K",
            ]
        )

        ax.set_yticklabels(
            [
                "Near-stationary",
                "Periodic",
                "High-K",
            ]
        )

        ax.set_xlabel(
            f"After Cut {cut}"
        )

        ax.set_ylabel(
            "No Cut"
        )

        ax.set_title(
            f"No Cut -> Cut {cut}: "
            f"{mode.capitalize()} Matrix"
        )

        for i in range(3):
            for j in range(3):
                ax.text(
                    j,
                    i,
                    str(matrix[i, j]),
                    ha="center",
                    va="center",
                    fontsize=14,
                )

        fig.colorbar(
            im,
            ax=ax,
            label="Parameter points",
        )

        fig.tight_layout()

        fig.savefig(
            UPLOAD
            / (
                f"transition_matrix_v21_"
                f"cut_{cut}_{mode}.png"
            ),
            dpi=180,
            bbox_inches="tight",
        )

        plt.close(fig)

    # ---------------------------------------------
    # Summary counts
    # ---------------------------------------------

    all_counts = Counter(
        r["transition"]
        for r in records
    )

    robust_counts = Counter(
        r["transition"]
        for r in robust_records
    )

    summary_txt = (
        OUT
        / f"transition_summary_v21_cut_{cut}.txt"
    )

    with open(
        summary_txt,
        "w",
    ) as f:

        f.write(
            f"No Cut -> Cut {cut}, v2.1\n"
        )

        f.write(
            "============================\n\n"
        )

        f.write(
            f"All points: {len(records)}\n"
        )

        f.write(
            "State-robust transition points: "
            f"{len(robust_records)}\n"
        )

        f.write(
            "State-sensitive/excluded: "
            f"{len(records) - len(robust_records)}\n\n"
        )

        f.write("ALL TRANSITIONS\n")
        f.write("---------------\n")

        for transition, count in sorted(
            all_counts.items()
        ):
            f.write(
                f"{transition}: {count}\n"
            )

        f.write("\nROBUST TRANSITIONS\n")
        f.write("------------------\n")

        for transition, count in sorted(
            robust_counts.items()
        ):
            f.write(
                f"{transition}: {count}\n"
            )

    for transition in sorted(
        set(all_counts)
        | set(robust_counts)
    ):

        all_transition_summary.append({
            "cut": cut,
            "transition": transition,
            "all_count":
                all_counts[transition],
            "robust_count":
                robust_counts[transition],
        })


# =========================================================
# Combined summary
# =========================================================

with open(
    OUT
    / "all_cut_transition_summary_v21.csv",
    "w",
    newline="",
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=[
            "cut",
            "transition",
            "all_count",
            "robust_count",
        ],
    )

    writer.writeheader()
    writer.writerows(
        all_transition_summary
    )


# =========================================================
# Final evidence text
# =========================================================

evidence = (
    OUT / "final_v21_evidence_summary.txt"
)

with open(
    evidence,
    "w",
) as f:

    f.write(
        "V2.1 FINAL ANALYSIS EVIDENCE\n"
    )

    f.write(
        "============================\n\n"
    )

    f.write(
        "Sensitivity definition:\n"
    )

    f.write(
        "state_robust = same state "
        "across all 9 tail/tolerance settings\n"
    )

    f.write(
        "period_robust = same detected period "
        "across all 9 settings\n\n"
    )

    f.write(
        "CLASSIFICATION COUNTS\n"
    )

    f.write(
        "---------------------\n"
    )

    for item in classification_summary:

        f.write(
            f"\n[{item['dataset']}]\n"
        )

        for state, count in sorted(
            item["state_counts"].items()
        ):
            f.write(
                f"{state}: {count}\n"
            )

        f.write(
            "State-sensitive: "
            f"{item['state_sensitive']}\n"
        )

        f.write(
            "Period-sensitive: "
            f"{item['period_sensitive']}\n"
        )

    f.write(
        "\nROBUST TRANSITION COUNTS\n"
    )

    f.write(
        "------------------------\n"
    )

    for cut in CUTS:

        f.write(
            f"\n[Cut {cut}]\n"
        )

        rows = [
            r
            for r in all_transition_summary
            if r["cut"] == cut
        ]

        for r in sorted(
            rows,
            key=lambda x:
                x["transition"],
        ):
            f.write(
                f"{r['transition']}: "
                f"all={r['all_count']}, "
                f"robust={r['robust_count']}\n"
            )


print("")
print("DONE")
print(f"Results: {OUT}")
print(f"PNGs: {UPLOAD}")
print(f"Evidence summary: {evidence}")
