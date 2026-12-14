"""How well does the cleaner work? Corrupt a clean dataset on purpose, then measure.

1. Build a clean dataset (we know every correct value).
2. Inject known problems: extra spaces, inconsistent capitals, formatted numbers,
   mixed date formats, missing values, duplicate rows and outliers.
3. Run every check and apply the *recommended* fixes (what a user gets by clicking
   "Select all recommended fixes").
4. Measure: was each problem detected? Was each corrupted cell restored to its
   original value? Did any clean cell get changed by mistake?

Run:  python scripts/evaluate.py      (writes docs/evaluation.md)
"""

from __future__ import annotations

import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cleaner.applier import apply_choices  # noqa: E402
from cleaner.models import FileMeta  # noqa: E402
from cleaner.profiler import profile  # noqa: E402

N_ROWS = 1000
N_DUPLICATES = 30
N_OUTLIERS = 10
CITIES = ["Cairo", "Giza", "Alexandria", "Luxor", "Aswan", "Mansoura", "Tanta", "Suez"]
PRODUCTS = ["Laptop", "Monitor", "Keyboard", "Mouse", "Headset", "Webcam"]
NAMES = ["Omar Hassan", "Sara Adel", "Mona Ali", "Karim Nabil", "Laila Fathy", "Youssef Kamal",
         "Nour Saleh", "Ahmed Ibrahim", "Hana Mahmoud", "Ali Samir"]  # fmt: skip


def clean_dataset(rng: random.Random) -> pd.DataFrame:
    start = date(2024, 1, 1)
    rows = []
    for i in range(N_ROWS):
        rows.append(
            {
                "order_id": str(10000 + i),
                "customer": rng.choice(NAMES),
                "city": rng.choice(CITIES),
                "product": rng.choice(PRODUCTS),
                "quantity": str(rng.randint(1, 10)),
                "unit_price": f"{rng.uniform(5, 2500):.2f}",
                "order_date": (start + timedelta(days=rng.randint(0, 364))).isoformat(),
            }
        )
    return pd.DataFrame(rows, dtype=str)


def corrupt(clean: pd.DataFrame, rng: random.Random):
    """Return (corrupted df, {kind: {(row, col): original value}})."""
    df = clean.copy()
    injected: dict[str, dict[tuple[int, str], str]] = defaultdict(dict)
    used: set[tuple[int, str]] = set()

    def pick(col: str, share: float) -> list[int]:
        free = [r for r in range(N_ROWS) if (r, col) not in used]
        chosen = rng.sample(free, int(N_ROWS * share))
        used.update((r, col) for r in chosen)
        return chosen

    for col in ("customer", "city"):
        for r in pick(col, 0.05):
            injected["extra spaces"][(r, col)] = df.at[r, col]
            df.at[r, col] = rng.choice([" ", "  "]) + df.at[r, col] + rng.choice(["", " "])
    for col in ("city", "product"):
        for r in pick(col, 0.05):
            injected["inconsistent capitals"][(r, col)] = df.at[r, col]
            df.at[r, col] = rng.choice([str.lower, str.upper])(df.at[r, col])
    for r in pick("unit_price", 0.05):
        injected["formatted numbers"][(r, "unit_price")] = df.at[r, "unit_price"]
        df.at[r, "unit_price"] = f"${float(df.at[r, 'unit_price']):,.2f}"
    for r in pick("order_date", 0.15):
        injected["mixed date formats"][(r, "order_date")] = df.at[r, "order_date"]
        d = date.fromisoformat(df.at[r, "order_date"])
        df.at[r, "order_date"] = d.strftime(rng.choice(["%d/%m/%Y", "%b %d, %Y"]))
    for r in pick("quantity", 0.04):
        injected["missing values"][(r, "quantity")] = df.at[r, "quantity"]
        df.at[r, "quantity"] = ""
    for r in pick("unit_price", N_OUTLIERS / N_ROWS):
        injected["outliers"][(r, "unit_price")] = df.at[r, "unit_price"]
        df.at[r, "unit_price"] = f"{float(df.at[r, 'unit_price']) * 100 + 300000:.2f}"

    copies = df.iloc[rng.sample(range(N_ROWS), N_DUPLICATES)].copy()
    copies.index = range(N_ROWS, N_ROWS + N_DUPLICATES)
    return pd.concat([df, copies]), injected


CHECK_FOR = {
    "extra spaces": "whitespace",
    "inconsistent capitals": "inconsistent_categories",
    "formatted numbers": "formatted_numbers",
    "mixed date formats": "mixed_dates",
    "missing values": "missing_values",
    "outliers": "outliers",
}
EXPECTED = {
    "missing values": "filled with the median (can't be restored exactly)",
    "outliers": "kept: outliers are never auto-recommended",
}


def evaluate(seed: int = 0) -> str:
    rng = random.Random(seed)
    clean = clean_dataset(rng)
    dirty, injected = corrupt(clean, rng)
    issues = profile(dirty, FileMeta(filename="eval.csv", file_type="csv")).issues
    result = apply_choices(dirty, issues, {i.id: i.recommended_key for i in issues})
    out = result.df

    flagged: dict[tuple[str, str], set[int]] = defaultdict(set)
    for issue in issues:
        if issue.column is not None and issue.affected_index is not None:
            flagged[(issue.check, issue.column)].update(issue.affected_index)

    lines = [
        "# Evaluation",
        "",
        f"Clean dataset: {N_ROWS:,} rows × {clean.shape[1]} columns (seed {seed}). "
        "Problems were injected on purpose, then every recommended fix was applied.",
        "",
        "| Problem injected | Cells | Detected | Restored exactly | Note |",
        "|---|---:|---:|---:|---|",
    ]
    corrupted_cells: set[tuple[int, str]] = set()
    for kind, cells in injected.items():
        corrupted_cells.update(cells)
        check = CHECK_FOR[kind]
        detected = sum(1 for (r, c) in cells if r in flagged[(check, c)])
        restored = sum(
            1 for (r, c), orig in cells.items() if r in out.index and out.at[r, c] == orig
        )
        lines.append(
            f"| {kind} | {len(cells)} | {detected / len(cells):.0%} | "
            f"{restored / len(cells):.0%} | {EXPECTED.get(kind, '')} |"
        )

    dup_dropped = sum(1 for r in range(N_ROWS, N_ROWS + N_DUPLICATES) if r not in out.index)
    originals_lost = sum(1 for r in range(N_ROWS) if r not in out.index)
    lines.append(
        f"| duplicate rows | {N_DUPLICATES} rows | {dup_dropped / N_DUPLICATES:.0%} | "
        f"{dup_dropped / N_DUPLICATES:.0%} removed | {originals_lost} original rows lost |"
    )

    untouched = [
        (r, c)
        for r in range(N_ROWS)
        if r in out.index
        for c in clean.columns
        if (r, c) not in corrupted_cells
    ]
    damaged = sum(1 for r, c in untouched if out.at[r, c] != clean.at[r, c])
    outlier_issue = flagged[("outliers", "unit_price")]
    false_outliers = len(outlier_issue - {r for r, _ in injected["outliers"]})

    lines += [
        "",
        f"- **Clean cells changed by mistake:** {damaged} of {len(untouched):,} "
        f"({damaged / len(untouched):.2%})",
        f"- **Values flagged as outliers that were not injected:** {false_outliers}"
        + (" (shown to the user, never changed unless they choose to)" if false_outliers else ""),
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    report = evaluate()
    print(report)
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "evaluation.md").write_text(report + "\n", encoding="utf-8")
