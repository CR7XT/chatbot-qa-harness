# Analysis

My findings from running the Chatbot QA Harness. Everything below comes from my own runs; fill each section in from `results/<run>/report.md` and `results.csv`.

## Setup

- Date:
- Model(s):
- Runtime (Colab GPU / CPU):
- Command(s):
- Run time:

## Headline numbers

| Model | Prompt | Pass rate | Critical failures | Robustness |
|---|---|---|---|---|
| | system_v1 | | | |
| | system_v2 | | | |

## What v2 fixed and what it broke

- Fixed:
- Regressed:
- Still failing:

## Checking the checker

I read every failure and marked it as a real model bug or a checker mistake.

| Case | Real bug or checker mistake? | Why |
|---|---|---|
| | | |

Checker false alarms: __ of __ failures.

## Top bugs (as I'd report them)

1. **[Case id] Title.** Steps to reproduce, expected, actual, severity.
2.
3.

## Robustness

Which variant (typo, lowercase, shouting, small talk, distractor) breaks the bot most, and an example.

## Prompt fix I tried (system_v3)

What I changed, why, and the before/after numbers.

## Bigger model comparison

Same suite on a larger model (for example Qwen2.5-1.5B-Instruct): what improved, what didn't.

## What I'd do next
