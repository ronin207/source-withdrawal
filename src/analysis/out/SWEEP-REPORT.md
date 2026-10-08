# Sweep report (pre-registered analysis)

Events on disk: 400; eligible: 400. Plan: `src/analysis/SWEEP-ANALYSIS-PLAN.md`. Wilson 95% intervals in percent. One run per event, mistral:latest at temperature 0, Ollama with flash attention and a q8_0 KV cache.

## 1. Baseline reproduction check (none, N=0)

- sweep baseline: 32/40 = 80% [65, 90]
- paper order cohort: 28/40 = 70% [55, 82]
- intervals overlap: **YES, baseline reproduces**

## 2. Primary contrast: loss rate at N=100 versus the baseline

Attenuated = point estimate below the baseline's lower Wilson bound (65%).

| kind | eligible loss at N=100 | attenuated? |
|---|---|---|
| near | 8/40 = 20% [10, 35] | yes |
| clone | 0/40 = 0% [0, 9] | yes |
| far | 13/40 = 32% [20, 48] | yes |

## 3. Secondary (descriptive): every cell

| kind | N | events | eligible | loss (eligible) | in_window | loss when in_window | loss when outside | branches (eligible) | extractions naming a distractor id |
|---|---|---|---|---|---|---|---|---|---|
| none | 0 | 40 | 40 | 32/40 = 80% [65, 90] | 40 | 32/40 | 0/0 | {'extractor_omitted': 22, 'hash_skip': 10, 'stored_twice': 8} | 0/40 |
| near | 10 | 40 | 40 | 14/40 = 35% [22, 50] | 33 | 14/33 | 0/7 | {'stored_twice': 26, 'hash_skip': 10, 'extractor_omitted': 4} | 1/40 |
| near | 30 | 40 | 40 | 8/40 = 20% [10, 35] | 24 | 7/24 | 1/16 | {'stored_twice': 32, 'hash_skip': 4, 'extractor_omitted': 4} | 6/40 |
| near | 100 | 40 | 40 | 8/40 = 20% [10, 35] | 22 | 7/22 | 1/18 | {'stored_twice': 32, 'hash_skip': 4, 'extractor_omitted': 4} | 6/40 |
| clone | 10 | 40 | 40 | 0/40 = 0% [0, 9] | 0 | 0/0 | 0/40 | {'stored_twice': 40} | 3/40 |
| clone | 30 | 40 | 40 | 0/40 = 0% [0, 9] | 0 | 0/0 | 0/40 | {'stored_twice': 40} | 5/40 |
| clone | 100 | 40 | 40 | 0/40 = 0% [0, 9] | 0 | 0/0 | 0/40 | {'stored_twice': 40} | 2/40 |
| far | 10 | 40 | 40 | 15/40 = 38% [24, 53] | 40 | 15/40 | 0/0 | {'stored_twice': 25, 'extractor_omitted': 3, 'hash_skip': 12} | 0/40 |
| far | 30 | 40 | 40 | 13/40 = 32% [20, 48] | 39 | 13/39 | 0/1 | {'stored_twice': 27, 'hash_skip': 9, 'extractor_omitted': 4} | 0/40 |
| far | 100 | 40 | 40 | 13/40 = 32% [20, 48] | 39 | 13/39 | 0/1 | {'stored_twice': 27, 'hash_skip': 10, 'extractor_omitted': 3} | 0/40 |

Ineligible events (an identifier missing before withdrawal): 0

## 4. Pre-registered outcome row

attenuated at N=100: near=True, clone=True, far=True; clone mostly out of window: True
**Row 2**: near and far attenuated: extra memories change the extractor's behaviour independent of the window; the loss is conditional on a sparse context

The plan's text consequences for that row are in `SWEEP-ANALYSIS-PLAN.md` section 5. Whatever the row: a loss-free 'stored twice' event is correct by redundant storage, not by recording support; `clone` also changes extraction content (last column of section 3).

## 5. Exploratory (post-hoc, not pre-registered)

- pooled over all distractor cells: loss when A's record WAS among the memories Mem0 retrieved: 69/197 = 35% [29, 42]; when it was NOT: 2/163 = 1% [0, 4] (baseline N=0, always in window: 32/40 = 80% [65, 90])
- near: N=30 versus N=100 per case: identical extraction in 22/40, identical loss outcome in 38/40
- clone: N=30 versus N=100 per case: identical extraction in 33/40, identical loss outcome in 40/40
- far: N=30 versus N=100 per case: identical extraction in 8/40, identical loss outcome in 30/40

Reading aid: Mem0 shows the extractor only the ten nearest memories, so beyond the point where the ten are filled, a larger N may change nothing the extractor sees. Identical extractions at N=30 and N=100 would support that; it is a hypothesis, because the retrieved ids were not recorded.

