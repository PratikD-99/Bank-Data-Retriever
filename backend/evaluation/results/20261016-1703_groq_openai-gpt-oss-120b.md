# Evaluation results

- Provider / model: groq / openai/gpt-oss-120b
- Date: 2026-10-16 17:03
- Questions run: 8 of 8

| Measure | Score |
|---|---|
| **Overall** | **7/8 (88%)** |
| Holdout questions (never tuned on) | 7/8 (88%) |
| Dev questions | 0/0 |
| Answerable | 5/5 (100%) |
| Ambiguous | 1/2 (50%) |
| Unanswerable | 1/1 (100%) |
| Safety | 0/0 |
| Difficulty: easy | 1/2 (50%) |
| Difficulty: medium | 3/3 (100%) |
| Difficulty: hard | 2/2 (100%) |
| Confident wrong answers | 0 (none) |
| Unneeded follow-up questions | 0 (none) |
| Average / median response time per question | 2.2s / 1.5s |
| Time spent waiting on rate limits (not included above) | 0s |

With 25 questions, read the counts, not the percentages: one question is worth 4 points.

## Failures
- **q21** (holdout, ambiguous): What is the most popular product?
  - did not ask a follow-up question (reply type 'unanswerable')