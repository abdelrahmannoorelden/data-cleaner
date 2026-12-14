# Evaluation

Clean dataset: 1,000 rows × 7 columns (seed 0). Problems were injected on purpose, then every recommended fix was applied.

| Problem injected | Cells | Detected | Restored exactly | Note |
|---|---:|---:|---:|---|
| extra spaces | 100 | 100% | 100% |  |
| inconsistent capitals | 100 | 100% | 100% |  |
| formatted numbers | 50 | 100% | 100% |  |
| mixed date formats | 150 | 100% | 100% |  |
| missing values | 40 | 100% | 8% | filled with the median (can't be restored exactly) |
| outliers | 10 | 100% | 0% | kept: outliers are never auto-recommended |
| duplicate rows | 30 rows | 100% | 100% removed | 0 original rows lost |

- **Clean cells changed by mistake:** 0 of 6,550 (0.00%)
- **Values flagged as outliers that were not injected:** 0

