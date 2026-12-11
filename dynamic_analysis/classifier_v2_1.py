#!/usr/bin/env python3

from pathlib import Path
import argparse
import csv
import re
from collections import Counter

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

OLD_DIR = ROOT / "dynamic_analysis/results/cut_comparison_analysis"

OUT = ROOT / "dynamic_analysis/results/classifier_v2_1"

CASE_RE = re.compile(r"^a2_(.+)_nu_(.+)$")


parser = argparse.ArgumentParser()

parser.add_argument("--skip", type=int, default=5000)
parser.add_argument("--tail", type=int, default=1000)

parser.add_argument("--chaos-k", type=float, default=0.7)
parser.add_argument("--regular-k", type=float, default=0.3)

parser.add_argument("--max-period", type=int, default=64)
parser.add_argument("--period-tol", type=float, default=1e-4)
parser.add_argument("--fixed-tol", type=float, default=1e-5)

args = parser.parse_args()

OUT.mkdir(parents=True, exist_ok=True)


def key(a, n):
    return (
        round(float(a), 8),
        round(float(n), 8),
    )


def load_kmap(path):
    if not path.exists():
        raise SystemExit(f"Missing K-map: {path}")

    data = np.loadtxt(path)

    if data.ndim != 2 or data.shape[1] < 3:
        raise SystemExit(
            f"Expected alpha2 nu K columns: {path}"
        )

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
            raise SystemExit(
                f"Duplicate K coordinate: {k} in {path}"
            )

        out[k] = kval

    return out


def build_series_index(series_root):
    index = {}

    if not series_root.exists():
        print(
            f"WARNING: series folder missing: "
            f"{series_root}"
        )
        return index

    for result in series_root.glob(
        "a2_*_nu_*/result.dat"
    ):
        m = CASE_RE.match(result.parent.name)

        if not m:
            continue

        try:
            a = float(m.group(1))
            n = float(m.group(2))
        except ValueError:
            continue

        k = key(a, n)

        if k in index:
            raise SystemExit(
                f"Duplicate raw-series coordinate: {k}"
            )

        index[k] = result

    return index


def load_series(path):
    if path is None:
        return None, "missing_result_file"

    try:
        x = np.loadtxt(
            path,
            usecols=(0, 1, 2, 3, 4),
            skiprows=args.skip,
        )
    except Exception as exc:
        return None, f"load_error:{exc}"

    x = np.asarray(x, dtype=float)

    if x.ndim == 1:
        if len(x) != 5:
            return None, "wrong_column_count"
        x = x.reshape(1, 5)

    if x.ndim != 2 or x.shape[1] != 5:
        return None, "wrong_shape"

    if len(x) < 100:
        return None, "too_few_samples"

    # Do NOT silently remove bad samples.
    if not np.all(np.isfinite(x)):
        return None, "nonfinite_samples"

    return x, ""


def node_amplitude_relative(y):
    ranges = np.ptp(y, axis=0)

    magnitude = np.maximum(
        1.0,
        np.max(np.abs(y), axis=0)
    )

    return ranges / magnitude


def node_monotone_flags(y):
    flags = []

    for j in range(5):
        z = y[:, j]
        dz = np.diff(z)

        scale = max(
            1.0,
            float(np.max(np.abs(z)))
        )

        tiny = 1e-14 * scale

        nondecreasing = np.all(
            dz >= -tiny
        )

        nonincreasing = np.all(
            dz <= tiny
        )

        flags.append(
            bool(nondecreasing or nonincreasing)
        )

    return np.array(flags, dtype=bool)


def recurrence_errors(y, p, stationary_nodes):
    if len(y) <= p:
        return None

    d = y[p:, :] - y[:-p, :]

    rms = np.sqrt(
        np.mean(d * d, axis=0)
    )

    magnitude = np.maximum(
        1.0,
        np.max(np.abs(y), axis=0)
    )

    # Recurrence error uses amplitude/magnitude normalization.
    # Slow monotonic drift is rejected separately by the
    # monotonic-tail test instead of changing the recurrence scale.
    errors = rms / magnitude

    # A node already judged near-stationary should
    # not prevent another dynamic node from showing
    # a valid recurrence.
    errors = np.asarray(errors, dtype=float)
    errors[stationary_nodes] = 0.0

    return errors


def analyze_recurrence(x):
    tail_len = min(
        args.tail,
        len(x)
    )

    y = np.asarray(
        x[-tail_len:, :],
        dtype=float
    )

    amp = node_amplitude_relative(y)

    stationary_nodes = (
        amp <= args.fixed_tol
    )

    stationary_all = bool(
        np.all(stationary_nodes)
    )

    monotone = node_monotone_flags(y)

    dynamic_nodes = ~stationary_nodes

    if np.any(dynamic_nodes):
        monotone_all_dynamic = bool(
            np.all(monotone[dynamic_nodes])
        )
    else:
        monotone_all_dynamic = True

    lag1_errors = recurrence_errors(
        y,
        1,
        stationary_nodes
    )

    lag1_worst = float(
        np.max(lag1_errors)
    )

    if stationary_all:
        return {
            "recurrence_state": "Near-stationary",
            "period": 1,
            "period_error_worst": lag1_worst,
            "lag1_error_worst": lag1_worst,
            "max_amplitude_relative": float(
                np.max(amp)
            ),
            "monotone_nodes": int(
                np.sum(monotone)
            ),
            "monotone_all_dynamic": True,
        }

    detected_period = None
    detected_error = None

    for p in range(
        2,
        args.max_period + 1
    ):
        if len(y) < 10 * p:
            continue

        errors = recurrence_errors(
            y,
            p,
            stationary_nodes
        )

        worst = float(
            np.max(errors)
        )

        if worst <= args.period_tol:
            detected_period = p
            detected_error = worst
            break

    # A tail monotonic in all dynamic nodes is not
    # accepted as a periodic orbit.
    if (
        detected_period is not None
        and not monotone_all_dynamic
    ):
        recurrence_state = "Periodic"

    elif (
        lag1_worst <= args.period_tol
        or monotone_all_dynamic
    ):
        recurrence_state = "Slow-drift/Unresolved"
        detected_period = None
        detected_error = None

    else:
        recurrence_state = "No-recurrence"
        detected_period = None
        detected_error = None

    return {
        "recurrence_state": recurrence_state,
        "period": detected_period,
        "period_error_worst": detected_error,
        "lag1_error_worst": lag1_worst,
        "max_amplitude_relative": float(
            np.max(amp)
        ),
        "monotone_nodes": int(
            np.sum(monotone)
        ),
        "monotone_all_dynamic": (
            monotone_all_dynamic
        ),
    }


def k_label(kvalue):
    if kvalue >= args.chaos_k:
        return "High-K"

    if kvalue <= args.regular_k:
        return "Low-K"

    return "Intermediate-K"


def combine_state(kvalue, rec):
    kl = k_label(kvalue)
    rs = rec["recurrence_state"]

    if rs == "Near-stationary":
        if kl == "Low-K":
            return "Near-stationary"

        return "Ambiguous"

    if rs == "Periodic":
        if kl == "Low-K":
            return "Periodic"

        return "Ambiguous"

    if rs == "Slow-drift/Unresolved":
        if kl == "Low-K":
            return "Regular/Unresolved"

        return "Ambiguous"

    # No recurrence found in the tested tail.
    if kl == "High-K":
        return "High-K/Chaos-like"

    if kl == "Intermediate-K":
        return "Transitional"

    return "Regular/Unresolved"


def load_old_states(dataset):
    path = (
        OLD_DIR
        / f"classification_{dataset}.csv"
    )

    if not path.exists():
        return {}

    out = {}

    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            k = key(
                row["alpha2"],
                row["nu"]
            )

            out[k] = row["state"]

    return out


datasets = {
    "NoCut": (
        load_kmap(NOCUT_K),
        build_series_index(
            NOCUT_SERIES
        ),
    )
}

for cut, info in CUTS.items():
    datasets[f"Cut_{cut}"] = (
        load_kmap(info["k"]),
        build_series_index(
            info["series"]
        ),
    )


all_records = {}
comparison_rows = []

print("")
print("classifier_v2_1")
print("=============")
print(
    f"skip={args.skip}, tail={args.tail}, "
    f"max_period={args.max_period}"
)
print(
    f"K thresholds: "
    f"regular<={args.regular_k}, "
    f"chaotic>={args.chaos_k}"
)
print(
    f"period_tol={args.period_tol}, "
    f"fixed_tol={args.fixed_tol}"
)
print("")


for dataset, (
    kmap,
    series_index
) in datasets.items():

    old_states = load_old_states(
        dataset
    )

    records = []

    for (a, n), kval in sorted(
        kmap.items(),
        key=lambda z: (
            z[0][1],
            z[0][0]
        )
    ):
        result_file = series_index.get(
            key(a, n)
        )

        x, invalid_reason = load_series(
            result_file
        )

        if x is None:
            new_state = "Invalid/Missing"
            rec = {
                "recurrence_state": "",
                "period": None,
                "period_error_worst": None,
                "lag1_error_worst": None,
                "max_amplitude_relative": None,
                "monotone_nodes": None,
                "monotone_all_dynamic": None,
            }

        else:
            rec = analyze_recurrence(x)

            new_state = combine_state(
                kval,
                rec
            )

        old_state = old_states.get(
            key(a, n),
            ""
        )

        period = rec["period"]

        record = {
            "dataset": dataset,
            "alpha2": a,
            "nu": n,
            "K": kval,
            "K_label": k_label(kval),
            "old_state": old_state,
            "new_state": new_state,
            "recurrence_state": (
                rec["recurrence_state"]
            ),
            "period": (
                ""
                if period is None
                else period
            ),
            "period_error_worst": (
                ""
                if rec[
                    "period_error_worst"
                ] is None
                else rec[
                    "period_error_worst"
                ]
            ),
            "lag1_error_worst": (
                ""
                if rec[
                    "lag1_error_worst"
                ] is None
                else rec[
                    "lag1_error_worst"
                ]
            ),
            "max_amplitude_relative": (
                ""
                if rec[
                    "max_amplitude_relative"
                ] is None
                else rec[
                    "max_amplitude_relative"
                ]
            ),
            "monotone_nodes": (
                ""
                if rec[
                    "monotone_nodes"
                ] is None
                else rec[
                    "monotone_nodes"
                ]
            ),
            "monotone_all_dynamic": (
                ""
                if rec[
                    "monotone_all_dynamic"
                ] is None
                else rec[
                    "monotone_all_dynamic"
                ]
            ),
            "invalid_reason": (
                invalid_reason
            ),
            "result_file": (
                ""
                if result_file is None
                else str(result_file)
            ),
        }

        records.append(record)

        if old_state != "":
            comparison_rows.append(
                {
                    "dataset": dataset,
                    "alpha2": a,
                    "nu": n,
                    "K": kval,
                    "old_state": old_state,
                    "new_state": new_state,
                    "recurrence_state": (
                        rec[
                            "recurrence_state"
                        ]
                    ),
                    "period": (
                        ""
                        if period is None
                        else period
                    ),
                    "changed": (
                        old_state
                        != new_state
                    ),
                }
            )

    all_records[dataset] = records

    csv_path = (
        OUT
        / f"classification_v2_{dataset}.csv"
    )

    with open(
        csv_path,
        "w",
        newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=records[0].keys()
        )

        writer.writeheader()
        writer.writerows(records)

    counts = Counter(
        r["new_state"]
        for r in records
    )

    print(f"[{dataset}]")

    for state, count in sorted(
        counts.items()
    ):
        print(
            f"  {state}: {count}"
        )

    print("")


comparison_path = (
    OUT
    / "v1_vs_v2.csv"
)

if comparison_rows:
    with open(
        comparison_path,
        "w",
        newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=(
                comparison_rows[0].keys()
            )
        )

        writer.writeheader()
        writer.writerows(
            comparison_rows
        )


summary_path = (
    OUT
    / "classifier_v2_summary.txt"
)

with open(summary_path, "w") as f:
    f.write(
        "Classifier v2 summary\n"
    )
    f.write(
        "=====================\n\n"
    )

    f.write(
        f"skip = {args.skip}\n"
    )
    f.write(
        f"tail = {args.tail}\n"
    )
    f.write(
        f"max period = "
        f"{args.max_period}\n"
    )
    f.write(
        f"period tolerance = "
        f"{args.period_tol}\n"
    )
    f.write(
        f"near-stationary tolerance = "
        f"{args.fixed_tol}\n"
    )
    f.write(
        f"K regular threshold = "
        f"{args.regular_k}\n"
    )
    f.write(
        f"K high threshold = "
        f"{args.chaos_k}\n\n"
    )

    for dataset, records in (
        all_records.items()
    ):
        f.write(
            f"[{dataset}]\n"
        )

        counts = Counter(
            r["new_state"]
            for r in records
        )

        for state, count in sorted(
            counts.items()
        ):
            f.write(
                f"{state}: {count}\n"
            )

        periods = Counter(
            int(r["period"])
            for r in records
            if r["period"] != ""
        )

        f.write(
            f"Periods: "
            f"{dict(sorted(periods.items()))}\n"
        )

        monotone = sum(
            1
            for r in records
            if (
                r[
                    "monotone_all_dynamic"
                ]
                is True
            )
        )

        f.write(
            f"Monotone dynamic tails: "
            f"{monotone}\n\n"
        )

    if comparison_rows:
        f.write(
            "V1 -> V2 changes\n"
        )
        f.write(
            "----------------\n"
        )

        transitions = Counter(
            (
                r["old_state"],
                r["new_state"]
            )
            for r in comparison_rows
        )

        for (
            old,
            new
        ), count in sorted(
            transitions.items()
        ):
            f.write(
                f"{old} -> {new}: "
                f"{count}\n"
            )


print(
    "DONE"
)
print(
    f"Results: {OUT}"
)
print(
    f"Summary: {summary_path}"
)
print(
    f"Comparison: {comparison_path}"
)
