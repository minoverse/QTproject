#!/usr/bin/env python3

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse
import csv
import json
import re
import subprocess

import numpy as np


ROOT = Path(__file__).resolve().parents[1]

CASE_BIN = (
    ROOT
    / "dynamic_analysis/build/dynamic_case"
)

TEST_BIN = (
    ROOT
    / "dynamic_analysis/build/test01_dynamic"
)

OUT = (
    ROOT
    / "dynamic_analysis/results/selected_40k_v21"
)

CASES_DIR = OUT / "cases"

OUT.mkdir(parents=True, exist_ok=True)
CASES_DIR.mkdir(parents=True, exist_ok=True)


# Selected cases:
# sensitivity + long-period + K/recurrence conflict
CASES = [
    ("NoCut", -1, 0.3, []),          # p22 finite-window candidate
    ("NoCut", 2, 0.5, []),           # High-K vs p2 conflict

    ("Cut_B", -7, 0.4, ["s25", "s52"]),  # p16
    ("Cut_B", 3, 0.2, ["s25", "s52"]),   # p8

    ("Cut_C", -1, 0.7, ["s13", "s31"]),  # High-K vs p7

    ("Cut_D", 5, 0.6, ["s23", "s32"]),   # p30 candidate
    ("Cut_D", -5, 0.9, ["s23", "s32"]),  # p48

    ("Cut_E", -4, 0.6, ["s12", "s21"]),  # p44
    ("Cut_E", -1, 0.8, ["s12", "s21"]),  # near-stationary / p2
]


parser = argparse.ArgumentParser()

parser.add_argument(
    "--workers",
    type=int,
    default=2,
)

args = parser.parse_args()


K_RE = re.compile(
    r"K \(median\)\s*:\s*([-+0-9.eE]+)"
)


def fmt(x):
    if abs(x - round(x)) < 1e-12:
        return str(int(round(x)))

    return f"{x:g}"


def case_name(
    dataset,
    a,
    n,
):
    return (
        f"{dataset}_"
        f"a2_{fmt(a)}_"
        f"nu_{fmt(n)}"
    )


def run_case(
    dataset,
    a,
    n,
    cuts,
):
    case = (
        CASES_DIR
        / case_name(
            dataset,
            a,
            n,
        )
    )

    case.mkdir(
        parents=True,
        exist_ok=True,
    )

    result = (
        case / "result_40000.dat"
    )

    done = (
        case / "done.json"
    )

    metadata = {
        "dataset": dataset,
        "alpha2": a,
        "nu": n,
        "tmax": 40000,
        "cuts": cuts,
    }

    if (
        result.exists()
        and done.exists()
    ):
        try:
            old = json.loads(
                done.read_text()
            )

            if (
                old == metadata
                and result.stat().st_size > 0
            ):
                line_count = sum(
                    1
                    for _ in result.open()
                )

                if line_count == 40000:
                    return (
                        dataset,
                        a,
                        n,
                        case,
                        "EXISTING",
                    )

        except Exception:
            pass

    cmd = [
        str(CASE_BIN),
        fmt(a),
        fmt(n),
        "40000",
        str(result),
        (
            ","
            .join(cuts)
            if cuts
            else "-"
        ),
    ]

    p = subprocess.run(
        cmd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    if p.returncode != 0:
        raise RuntimeError(
            f"{dataset} a2={a} nu={n}\n"
            + p.stderr
        )

    done.write_text(
        json.dumps(
            metadata,
            indent=2,
            sort_keys=True,
        )
    )

    return (
        dataset,
        a,
        n,
        case,
        "OK",
    )


def make_window(
    source,
    output,
    end,
):
    with source.open() as f:
        lines = f.readlines()

    if len(lines) < end:
        raise RuntimeError(
            f"{source}: only "
            f"{len(lines)} lines"
        )

    start = end - 10000

    selected = lines[
        start:end
    ]

    if len(selected) != 10000:
        raise RuntimeError(
            "Window is not 10000 rows"
        )

    output.write_text(
        "".join(selected)
    )


def run_k(window):
    p = subprocess.run(
        [
            str(TEST_BIN),
            "5000",
            str(window),
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    if p.returncode != 0:
        raise RuntimeError(
            p.stderr
        )

    m = K_RE.search(
        p.stdout
    )

    if not m:
        raise RuntimeError(
            "Cannot parse K:\n"
            + p.stdout
        )

    return float(
        m.group(1)
    )


def recurrence_errors(
    y,
    p,
    stationary_nodes,
):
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

    errors[
        stationary_nodes
    ] = 0.0

    return errors


def node_monotone_flags(y):
    flags = []

    for j in range(5):

        z = y[:, j]
        dz = np.diff(z)

        scale = max(
            1.0,
            float(
                np.max(
                    np.abs(z)
                )
            ),
        )

        tiny = (
            1e-14 * scale
        )

        flags.append(
            bool(
                np.all(
                    dz >= -tiny
                )
                or np.all(
                    dz <= tiny
                )
            )
        )

    return np.array(
        flags,
        dtype=bool,
    )


def analyze_recurrence(
    data,
    end,
    tol,
):
    tail = np.asarray(
        data[
            end - 1000:end,
            :
        ],
        dtype=float,
    )

    ranges = np.ptp(
        tail,
        axis=0,
    )

    magnitude = np.maximum(
        1.0,
        np.max(
            np.abs(tail),
            axis=0,
        ),
    )

    amp = (
        ranges
        / magnitude
    )

    stationary_nodes = (
        amp <= 1e-5
    )

    if np.all(
        stationary_nodes
    ):
        return (
            "Near-stationary",
            1,
            float(
                np.max(
                    recurrence_errors(
                        tail,
                        1,
                        stationary_nodes,
                    )
                )
            ),
        )

    monotone = (
        node_monotone_flags(
            tail
        )
    )

    dynamic_nodes = (
        ~stationary_nodes
    )

    monotone_all_dynamic = bool(
        np.all(
            monotone[
                dynamic_nodes
            ]
        )
    )

    lag1 = float(
        np.max(
            recurrence_errors(
                tail,
                1,
                stationary_nodes,
            )
        )
    )

    found_p = None
    found_err = None

    for p in range(
        2,
        65,
    ):

        if len(tail) < 10 * p:
            continue

        err = float(
            np.max(
                recurrence_errors(
                    tail,
                    p,
                    stationary_nodes,
                )
            )
        )

        if err <= tol:
            found_p = p
            found_err = err
            break

    if (
        found_p is not None
        and not monotone_all_dynamic
    ):
        return (
            "Periodic",
            found_p,
            found_err,
        )

    if (
        lag1 <= tol
        or monotone_all_dynamic
    ):
        return (
            "Slow-drift/Unresolved",
            None,
            lag1,
        )

    return (
        "No-recurrence",
        None,
        None,
    )


def combined_state(
    K,
    recurrence_state,
):
    if K >= 0.7:
        klabel = "High-K"
    elif K <= 0.3:
        klabel = "Low-K"
    else:
        klabel = "Intermediate-K"

    if (
        recurrence_state
        == "Near-stationary"
    ):
        if klabel == "Low-K":
            return "Near-stationary"

        return "Ambiguous"

    if (
        recurrence_state
        == "Periodic"
    ):
        if klabel == "Low-K":
            return "Periodic"

        return "Ambiguous"

    if (
        recurrence_state
        == "Slow-drift/Unresolved"
    ):
        if klabel == "Low-K":
            return "Regular/Unresolved"

        return "Ambiguous"

    if klabel == "High-K":
        return "High-K/Chaos-like"

    if klabel == "Intermediate-K":
        return "Transitional"

    return "Regular/Unresolved"


if not CASE_BIN.exists():
    raise SystemExit(
        "Missing dynamic_case.\n"
        "Run:\n"
        "./dynamic_analysis/build_dynamic.sh"
    )

if not TEST_BIN.exists():
    raise SystemExit(
        "Missing test01_dynamic.\n"
        "Run:\n"
        "./dynamic_analysis/build_dynamic.sh"
    )


print("")
print("Selected 40k validation")
print("=======================")
print(
    f"Cases: {len(CASES)}"
)
print(
    f"Workers: {args.workers}"
)
print("")


completed = []

with ThreadPoolExecutor(
    max_workers=args.workers
) as executor:

    futures = {
        executor.submit(
            run_case,
            *case,
        ): case
        for case in CASES
    }

    for i, future in enumerate(
        as_completed(futures),
        start=1,
    ):

        result = future.result()

        completed.append(
            result
        )

        dataset, a, n, _, status = (
            result
        )

        print(
            f"[{i}/{len(CASES)}] "
            f"{dataset} "
            f"a2={a:g} "
            f"nu={n:g} "
            f"{status}",
            flush=True,
        )


rows = []


for (
    dataset,
    a,
    n,
    case,
    status,
) in sorted(
    completed,
    key=lambda x:
        (
            x[0],
            x[2],
            x[1],
        ),
):

    source = (
        case
        / "result_40000.dat"
    )

    data = np.loadtxt(
        source,
        usecols=(0, 1, 2, 3, 4),
    )

    if (
        data.shape
        != (40000, 5)
    ):
        raise RuntimeError(
            f"Unexpected shape: "
            f"{source}: "
            f"{data.shape}"
        )

    for end in [
        10000,
        20000,
        40000,
    ]:

        window = (
            case
            / f"window_end_{end}.dat"
        )

        make_window(
            source,
            window,
            end,
        )

        K = run_k(
            window
        )

        for tol in [
            1e-4,
            1e-5,
        ]:

            (
                rec_state,
                period,
                error,
            ) = analyze_recurrence(
                data,
                end,
                tol,
            )

            state = combined_state(
                K,
                rec_state,
            )

            rows.append({
                "dataset": dataset,
                "alpha2": a,
                "nu": n,
                "end_step": end,
                "K": K,
                "period_tol": tol,
                "state": state,
                "recurrence_state":
                    rec_state,
                "period": (
                    ""
                    if period is None
                    else period
                ),
                "period_error": (
                    ""
                    if error is None
                    else error
                ),
                "result_file":
                    str(source),
            })


csv_path = (
    OUT
    / "selected_40k_validation.csv"
)

with open(
    csv_path,
    "w",
    newline="",
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=rows[0].keys(),
    )

    writer.writeheader()
    writer.writerows(rows)


summary = (
    OUT
    / "selected_40k_summary.txt"
)

with open(
    summary,
    "w",
) as f:

    f.write(
        "Selected 40k validation\n"
    )

    f.write(
        "=======================\n\n"
    )

    for (
        dataset,
        a,
        n,
        _,
    ) in CASES:

        f.write(
            f"[{dataset} "
            f"a2={a:g} "
            f"nu={n:g}]\n"
        )

        subset = [
            r
            for r in rows
            if (
                r["dataset"]
                == dataset
                and abs(
                    r["alpha2"] - a
                ) < 1e-12
                and abs(
                    r["nu"] - n
                ) < 1e-12
            )
        ]

        for r in subset:

            f.write(
                f"end={r['end_step']:5d} "
                f"tol={r['period_tol']:.0e} "
                f"K={r['K']:+.6f} "
                f"state={r['state']} "
                f"rec={r['recurrence_state']} "
                f"p={r['period']} "
                f"err={r['period_error']}\n"
            )

        f.write("\n")


print("")
print("DONE")
print(
    f"CSV: {csv_path}"
)
print(
    f"Summary: {summary}"
)
