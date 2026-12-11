#!/usr/bin/env python3

from pathlib import Path
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import argparse
import csv
import os
import re

import numpy as np


ROOT = Path(__file__).resolve().parents[1]

NOCUT_ROOT = (
    ROOT
    / "chaos_sweep/results/chaos_grid_a2_-10_10_nu_-0.1_0.9"
)

NOCUT_K = NOCUT_ROOT / "K_map.dat"
NOCUT_SERIES = NOCUT_ROOT / "series"

CUTS = {
    "A": {
        "k": ROOT / "dynamic_analysis/results/kmap_cut_A_c3eec1e507/K_map_skip_5000.dat",
        "series": ROOT / "dynamic_analysis/results/kmap_cut_A_c3eec1e507/series",
    },
    "B": {
        "k": ROOT / "dynamic_analysis/results/kmap_cut_B_8b68478d99/K_map_skip_5000.dat",
        "series": ROOT / "dynamic_analysis/results/kmap_cut_B_8b68478d99/series",
    },
    "C": {
        "k": ROOT / "dynamic_analysis/results/kmap_cut_C_6e392b4adc/K_map_skip_5000.dat",
        "series": ROOT / "dynamic_analysis/results/kmap_cut_C_6e392b4adc/series",
    },
    "D": {
        "k": ROOT / "dynamic_analysis/results/kmap_cut_D_4329eb2081/K_map_skip_5000.dat",
        "series": ROOT / "dynamic_analysis/results/kmap_cut_D_4329eb2081/series",
    },
    "E": {
        "k": ROOT / "dynamic_analysis/results/kmap_cut_E_739a4dd2da/K_map_skip_5000.dat",
        "series": ROOT / "dynamic_analysis/results/kmap_cut_E_739a4dd2da/series",
    },
}

V21_DIR = ROOT / "dynamic_analysis/results/classifier_v2_1"

OUT = (
    ROOT
    / "dynamic_analysis/results/classifier_v2_sensitivity"
)

CASE_RE = re.compile(r"^a2_(.+)_nu_(.+)$")

TAILS = [500, 1000, 2000]
TOLS = [1e-3, 1e-4, 1e-5]

REFERENCE_TAIL = 1000
REFERENCE_TOL = 1e-4


parser = argparse.ArgumentParser()

parser.add_argument("--skip", type=int, default=5000)
parser.add_argument("--max-period", type=int, default=64)
parser.add_argument("--fixed-tol", type=float, default=1e-5)
parser.add_argument("--regular-k", type=float, default=0.3)
parser.add_argument("--chaos-k", type=float, default=0.7)

parser.add_argument(
    "--workers",
    type=int,
    default=max(1, (os.cpu_count() or 2) - 1),
)

args = parser.parse_args()

OUT.mkdir(parents=True, exist_ok=True)


def key(a, n):
    return (
        round(float(a), 8),
        round(float(n), 8),
    )


def load_kmap(path):
    data = np.loadtxt(path)

    out = {}

    for row in data:
        a = float(row[0])
        n = float(row[1])
        kval = float(row[2])

        if not (
            np.isfinite(a)
            and np.isfinite(n)
            and np.isfinite(kval)
        ):
            continue

        if n < 0.1 - 1e-9 or n > 0.9 + 1e-9:
            continue

        k = key(a, n)

        if k in out:
            raise RuntimeError(
                f"Duplicate K coordinate: {k}"
            )

        out[k] = kval

    return out


def build_series_index(root):
    out = {}

    for result in root.glob(
        "a2_*_nu_*/result.dat"
    ):
        m = CASE_RE.match(
            result.parent.name
        )

        if not m:
            continue

        try:
            a = float(m.group(1))
            n = float(m.group(2))
        except ValueError:
            continue

        k = key(a, n)

        if k in out:
            raise RuntimeError(
                f"Duplicate series: {k}"
            )

        out[k] = result

    return out


def k_label(kvalue):
    if kvalue >= args.chaos_k:
        return "High-K"

    if kvalue <= args.regular_k:
        return "Low-K"

    return "Intermediate-K"


def node_amplitude_relative(y):
    ranges = np.ptp(
        y,
        axis=0,
    )

    magnitude = np.maximum(
        1.0,
        np.max(
            np.abs(y),
            axis=0,
        ),
    )

    return ranges / magnitude


def node_monotone_flags(y):
    flags = []

    for j in range(5):
        z = y[:, j]
        dz = np.diff(z)

        scale = max(
            1.0,
            float(np.max(np.abs(z))),
        )

        tiny = 1e-14 * scale

        nondecreasing = np.all(
            dz >= -tiny
        )

        nonincreasing = np.all(
            dz <= tiny
        )

        flags.append(
            bool(
                nondecreasing
                or nonincreasing
            )
        )

    return np.array(
        flags,
        dtype=bool,
    )


def recurrence_errors(
    y,
    p,
    stationary_nodes,
):
    if len(y) <= p:
        return None

    d = (
        y[p:, :]
        - y[:-p, :]
    )

    rms = np.sqrt(
        np.mean(
            d * d,
            axis=0,
        )
    )

    magnitude = np.maximum(
        1.0,
        np.max(
            np.abs(y),
            axis=0,
        ),
    )

    errors = rms / magnitude

    errors = np.asarray(
        errors,
        dtype=float,
    )

    errors[
        stationary_nodes
    ] = 0.0

    return errors


def analyze_recurrence(
    x,
    tail,
    period_tol,
):
    tail_len = min(
        tail,
        len(x),
    )

    y = np.asarray(
        x[-tail_len:, :],
        dtype=float,
    )

    amp = node_amplitude_relative(
        y
    )

    stationary_nodes = (
        amp <= args.fixed_tol
    )

    stationary_all = bool(
        np.all(
            stationary_nodes
        )
    )

    monotone = (
        node_monotone_flags(y)
    )

    dynamic_nodes = (
        ~stationary_nodes
    )

    if np.any(dynamic_nodes):
        monotone_all_dynamic = bool(
            np.all(
                monotone[
                    dynamic_nodes
                ]
            )
        )
    else:
        monotone_all_dynamic = True

    lag1_errors = (
        recurrence_errors(
            y,
            1,
            stationary_nodes,
        )
    )

    lag1_worst = float(
        np.max(
            lag1_errors
        )
    )

    if stationary_all:
        return {
            "recurrence_state":
                "Near-stationary",
            "period": 1,
            "period_error":
                lag1_worst,
            "lag1_error":
                lag1_worst,
            "monotone":
                True,
        }

    detected_period = None
    detected_error = None

    for p in range(
        2,
        args.max_period + 1,
    ):
        # Same v2.1 rule.
        if len(y) < 10 * p:
            continue

        errors = (
            recurrence_errors(
                y,
                p,
                stationary_nodes,
            )
        )

        worst = float(
            np.max(errors)
        )

        if worst <= period_tol:
            detected_period = p
            detected_error = worst
            break

    if (
        detected_period is not None
        and not monotone_all_dynamic
    ):
        state = "Periodic"

    elif (
        lag1_worst <= period_tol
        or monotone_all_dynamic
    ):
        state = (
            "Slow-drift/Unresolved"
        )

        detected_period = None
        detected_error = None

    else:
        state = "No-recurrence"

        detected_period = None
        detected_error = None

    return {
        "recurrence_state": state,
        "period": detected_period,
        "period_error":
            detected_error,
        "lag1_error":
            lag1_worst,
        "monotone":
            monotone_all_dynamic,
    }


def combine_state(
    kval,
    rec,
):
    kl = k_label(kval)

    rs = rec[
        "recurrence_state"
    ]

    if rs == "Near-stationary":
        if kl == "Low-K":
            return "Near-stationary"

        return "Ambiguous"

    if rs == "Periodic":
        if kl == "Low-K":
            return "Periodic"

        return "Ambiguous"

    if (
        rs
        == "Slow-drift/Unresolved"
    ):
        if kl == "Low-K":
            return "Regular/Unresolved"

        return "Ambiguous"

    if kl == "High-K":
        return "High-K/Chaos-like"

    if kl == "Intermediate-K":
        return "Transitional"

    return "Regular/Unresolved"


def analyze_case(task):
    (
        dataset,
        a,
        n,
        kval,
        result_file,
    ) = task

    rows = []

    if result_file is None:
        for tail in TAILS:
            for tol in TOLS:
                rows.append({
                    "dataset": dataset,
                    "alpha2": a,
                    "nu": n,
                    "K": kval,
                    "tail": tail,
                    "period_tol": tol,
                    "state":
                        "Invalid/Missing",
                    "recurrence_state": "",
                    "period": "",
                    "period_error": "",
                    "lag1_error": "",
                })

        return rows

    try:
        x = np.loadtxt(
            result_file,
            usecols=(0, 1, 2, 3, 4),
            skiprows=args.skip,
        )
    except Exception:
        x = None

    if x is None:
        valid = False
    else:
        x = np.asarray(
            x,
            dtype=float,
        )

        if x.ndim == 1:
            if len(x) == 5:
                x = x.reshape(
                    1,
                    5,
                )

        valid = (
            x.ndim == 2
            and x.shape[1] == 5
            and len(x) >= 100
            and np.all(
                np.isfinite(x)
            )
        )

    for tail in TAILS:
        for tol in TOLS:

            if not valid:
                rows.append({
                    "dataset": dataset,
                    "alpha2": a,
                    "nu": n,
                    "K": kval,
                    "tail": tail,
                    "period_tol": tol,
                    "state":
                        "Invalid/Missing",
                    "recurrence_state": "",
                    "period": "",
                    "period_error": "",
                    "lag1_error": "",
                })

                continue

            rec = analyze_recurrence(
                x,
                tail,
                tol,
            )

            state = combine_state(
                kval,
                rec,
            )

            rows.append({
                "dataset": dataset,
                "alpha2": a,
                "nu": n,
                "K": kval,
                "tail": tail,
                "period_tol": tol,
                "state": state,
                "recurrence_state":
                    rec[
                        "recurrence_state"
                    ],
                "period": (
                    ""
                    if rec["period"]
                    is None
                    else rec["period"]
                ),
                "period_error": (
                    ""
                    if rec[
                        "period_error"
                    ] is None
                    else rec[
                        "period_error"
                    ]
                ),
                "lag1_error":
                    rec[
                        "lag1_error"
                    ],
            })

    return rows


def load_v21_reference():
    refs = {}

    for dataset in [
        "NoCut",
        "Cut_A",
        "Cut_B",
        "Cut_C",
        "Cut_D",
        "Cut_E",
    ]:
        path = (
            V21_DIR
            / (
                "classification_v2_"
                + dataset
                + ".csv"
            )
        )

        if not path.exists():
            continue

        with open(
            path,
            newline="",
        ) as f:
            for row in csv.DictReader(f):
                refs[
                    (
                        dataset,
                        key(
                            row["alpha2"],
                            row["nu"],
                        ),
                    )
                ] = (
                    row["new_state"],
                    row["period"],
                )

    return refs


# ---------------------------------------------------------
# Build task list
# ---------------------------------------------------------

datasets = {
    "NoCut": (
        load_kmap(NOCUT_K),
        build_series_index(
            NOCUT_SERIES
        ),
    )
}

for cut, info in CUTS.items():
    datasets[
        f"Cut_{cut}"
    ] = (
        load_kmap(info["k"]),
        build_series_index(
            info["series"]
        ),
    )


tasks = []

for dataset, (
    kmap,
    series,
) in datasets.items():

    for (
        a,
        n,
    ), kval in sorted(
        kmap.items(),
        key=lambda z: (
            z[0][1],
            z[0][0],
        ),
    ):
        tasks.append(
            (
                dataset,
                a,
                n,
                kval,
                series.get(
                    key(a, n)
                ),
            )
        )


print("")
print(
    "classifier_v2 sensitivity"
)
print(
    "========================="
)
print(
    f"Cases: {len(tasks)}"
)
print(
    f"Tails: {TAILS}"
)
print(
    f"Tolerances: {TOLS}"
)
print(
    f"Settings per case: "
    f"{len(TAILS) * len(TOLS)}"
)
print(
    f"Workers: {args.workers}"
)
print("")


all_rows = []

with ProcessPoolExecutor(
    max_workers=args.workers
) as executor:

    for i, rows in enumerate(
        executor.map(
            analyze_case,
            tasks,
            chunksize=4,
        ),
        start=1,
    ):
        all_rows.extend(rows)

        if (
            i % 100 == 0
            or i == len(tasks)
        ):
            print(
                f"Processed "
                f"{i}/{len(tasks)}"
            )


# ---------------------------------------------------------
# Save all 9-condition results
# ---------------------------------------------------------

all_csv = (
    OUT
    / "sensitivity_all_cases.csv"
)

with open(
    all_csv,
    "w",
    newline="",
) as f:
    writer = csv.DictWriter(
        f,
        fieldnames=all_rows[0].keys(),
    )

    writer.writeheader()
    writer.writerows(
        all_rows
    )


# ---------------------------------------------------------
# Group by physical case
# ---------------------------------------------------------

case_rows = defaultdict(list)

for r in all_rows:
    case_rows[
        (
            r["dataset"],
            float(r["alpha2"]),
            float(r["nu"]),
        )
    ].append(r)


unstable_rows = []

for (
    dataset,
    a,
    n,
), rows in case_rows.items():

    states = [
        r["state"]
        for r in rows
    ]

    state_set = sorted(
        set(states)
    )

    periods = [
        str(r["period"])
        for r in rows
        if r["period"] != ""
    ]

    period_set = sorted(
        set(periods),
        key=lambda x: int(x),
    )

    ref = None

    for r in rows:
        if (
            int(r["tail"])
            == REFERENCE_TAIL
            and abs(
                float(
                    r["period_tol"]
                )
                - REFERENCE_TOL
            ) < 1e-15
        ):
            ref = r
            break

    same_state_count = sum(
        1
        for r in rows
        if (
            ref is not None
            and r["state"]
            == ref["state"]
        )
    )

    if (
        len(state_set) > 1
        or len(period_set) > 1
    ):
        unstable_rows.append({
            "dataset": dataset,
            "alpha2": a,
            "nu": n,
            "K": (
                ""
                if ref is None
                else ref["K"]
            ),
            "reference_state": (
                ""
                if ref is None
                else ref["state"]
            ),
            "reference_period": (
                ""
                if ref is None
                else ref["period"]
            ),
            "distinct_states":
                " | ".join(
                    state_set
                ),
            "distinct_periods":
                " | ".join(
                    period_set
                ),
            "same_state_settings":
                same_state_count,
            "total_settings":
                len(rows),
        })


unstable_csv = (
    OUT
    / "sensitivity_unstable_cases.csv"
)

with open(
    unstable_csv,
    "w",
    newline="",
) as f:

    fields = [
        "dataset",
        "alpha2",
        "nu",
        "K",
        "reference_state",
        "reference_period",
        "distinct_states",
        "distinct_periods",
        "same_state_settings",
        "total_settings",
    ]

    writer = csv.DictWriter(
        f,
        fieldnames=fields,
    )

    writer.writeheader()
    writer.writerows(
        unstable_rows
    )


# ---------------------------------------------------------
# Verify reference setting == v2.1
# ---------------------------------------------------------

v21 = load_v21_reference()

reference_mismatches = []

for r in all_rows:
    if not (
        int(r["tail"])
        == REFERENCE_TAIL
        and abs(
            float(r["period_tol"])
            - REFERENCE_TOL
        ) < 1e-15
    ):
        continue

    k0 = (
        r["dataset"],
        key(
            r["alpha2"],
            r["nu"],
        ),
    )

    if k0 not in v21:
        continue

    old_state, old_period = (
        v21[k0]
    )

    new_period = str(
        r["period"]
    )

    if (
        r["state"] != old_state
        or new_period != old_period
    ):
        reference_mismatches.append({
            "dataset":
                r["dataset"],
            "alpha2":
                r["alpha2"],
            "nu":
                r["nu"],
            "v21_state":
                old_state,
            "sensitivity_state":
                r["state"],
            "v21_period":
                old_period,
            "sensitivity_period":
                new_period,
        })


# ---------------------------------------------------------
# Summary
# ---------------------------------------------------------

summary = (
    OUT
    / "sensitivity_summary.txt"
)

with open(
    summary,
    "w",
) as f:

    f.write(
        "Classifier v2.1 sensitivity\n"
    )
    f.write(
        "===========================\n\n"
    )

    f.write(
        f"Cases = {len(tasks)}\n"
    )

    f.write(
        "tail = 500, 1000, 2000\n"
    )

    f.write(
        "period_tol = "
        "1e-3, 1e-4, 1e-5\n"
    )

    f.write(
        f"max_period = "
        f"{args.max_period}\n"
    )

    f.write(
        f"fixed_tol = "
        f"{args.fixed_tol}\n\n"
    )

    f.write(
        "Reference consistency\n"
    )
    f.write(
        "---------------------\n"
    )

    f.write(
        "Reference setting: "
        "tail=1000, tol=1e-4\n"
    )

    f.write(
        "Mismatch with "
        "classifier_v2_1: "
        f"{len(reference_mismatches)}\n\n"
    )

    for tail in TAILS:
        for tol in TOLS:

            subset = [
                r
                for r in all_rows
                if (
                    int(r["tail"])
                    == tail
                    and abs(
                        float(
                            r[
                                "period_tol"
                            ]
                        )
                        - tol
                    ) < 1e-15
                )
            ]

            f.write(
                f"[tail={tail}, "
                f"tol={tol:g}]\n"
            )

            for dataset in [
                "NoCut",
                "Cut_A",
                "Cut_B",
                "Cut_C",
                "Cut_D",
                "Cut_E",
            ]:
                ds = [
                    r
                    for r in subset
                    if (
                        r["dataset"]
                        == dataset
                    )
                ]

                counts = Counter(
                    r["state"]
                    for r in ds
                )

                periods = Counter(
                    int(r["period"])
                    for r in ds
                    if r["period"]
                    != ""
                )

                f.write(
                    f"{dataset}: "
                    f"{dict(sorted(counts.items()))}"
                    f"\n"
                )

                f.write(
                    f"  periods: "
                    f"{dict(sorted(periods.items()))}"
                    f"\n"
                )

            f.write("\n")

    total_cases = len(
        case_rows
    )

    unstable = len(
        unstable_rows
    )

    f.write(
        "Overall stability\n"
    )

    f.write(
        "-----------------\n"
    )

    f.write(
        f"Cases with state and "
        f"period identical across "
        f"all 9 settings: "
        f"{total_cases - unstable}"
        f"/{total_cases}\n"
    )

    f.write(
        f"Cases changing state "
        f"or period: "
        f"{unstable}"
        f"/{total_cases}\n\n"
    )

    f.write(
        "Most sensitive cases\n"
    )
    f.write(
        "--------------------\n"
    )

    ordered = sorted(
        unstable_rows,
        key=lambda r: (
            int(
                r[
                    "same_state_settings"
                ]
            ),
            r["dataset"],
            float(r["nu"]),
            float(r["alpha2"]),
        ),
    )

    for r in ordered[:50]:
        f.write(
            f"{r['dataset']} "
            f"a2={r['alpha2']:g} "
            f"nu={r['nu']:g} "
            f"K={r['K']} | "
            f"ref={r['reference_state']} "
            f"p={r['reference_period']} | "
            f"states={r['distinct_states']} | "
            f"periods={r['distinct_periods']} | "
            f"same_state="
            f"{r['same_state_settings']}"
            f"/{r['total_settings']}\n"
        )


print("")
print("DONE")
print(
    f"Results: {OUT}"
)
print(
    f"Summary: {summary}"
)
print(
    f"Unstable cases: "
    f"{unstable_csv}"
)
print(
    f"Reference mismatches: "
    f"{len(reference_mismatches)}"
)
