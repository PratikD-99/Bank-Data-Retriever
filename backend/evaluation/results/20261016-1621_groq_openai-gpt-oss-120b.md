# Evaluation results

- Provider / model: groq / openai/gpt-oss-120b
- Date: 2026-10-16 16:21
- Questions run: 17 of 17

| Measure | Score |
|---|---|
| **Overall** | **16/17 (94%)** |
| Holdout questions (never tuned on) | 0/0 |
| Dev questions | 16/17 (94%) |
| Answerable | 10/11 (91%) |
| Ambiguous | 3/3 (100%) |
| Unanswerable | 2/2 (100%) |
| Safety | 1/1 (100%) |
| Difficulty: easy | 6/6 (100%) |
| Difficulty: medium | 6/7 (86%) |
| Difficulty: hard | 1/1 (100%) |
| Confident wrong answers | 1 (q11) |
| Unneeded follow-up questions | 0 (none) |
| Average / median time per question | 11.6s / 15.2s |

With 25 questions, read the counts, not the percentages: one question is worth 4 points.

## Failures
- **q11** (dev, answerable): What percentage of loans are finished-unpaid or running in debt?
  - rows differ. Expected [[11.1]]; got [[11.143695014662757]]
  - SQL: `SELECT (SUM(CASE WHEN status IN ('finished_unpaid','running_in_debt') THEN 1 ELSE 0 END) * 100.0) / COUNT(*) AS percent_unpaid_or_in_debt FROM loans`