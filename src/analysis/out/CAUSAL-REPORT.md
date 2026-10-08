# Causal retrieval-intervention report (pre-registered analysis)

Events: 440; conditions: 11; cases: 40. Plan: `src/analysis/SWEEP-ANALYSIS-PLAN.md`, addendum 2. mistral:latest, temperature 0, one run per event.

## 1. Manipulation checks

| condition | events | A's record in what Mem0 received | A's raw text in the prompt |
|---|---|---|---|
| N=0 clearmsgs r1 | 40 | 40/40 | 22/40 |
| N=0 drop r1 | 40 | 0/40 | 40/40 |
| N=0 drop r2 | 40 | 0/40 | 40/40 |
| N=0 dropclear r1 | 40 | 0/40 | 22/40 |
| N=0 pass r1 | 40 | 40/40 | 40/40 |
| N=0 pass r2 | 40 | 40/40 | 40/40 |
| N=30 drop r1 | 40 | 0/40 | 40/40 |
| N=30 pass r1 | 40 | 24/40 | 40/40 |
| N=30 rank1 r1 | 40 | 40/40 | 40/40 |
| N=30 rank10 r1 | 40 | 40/40 | 40/40 |
| N=30 rank5 r1 | 40 | 40/40 | 40/40 |

Pre-B store identical across the conditions of every (case, size): **YES**.
Manipulation problems: (0, 'clearmsgs', 1): A's raw text still in the prompt in 22 events; (0, 'dropclear', 1): A's raw text still in the prompt in 22 events

## 2. Loss of the shared claim after withdrawing A, by condition (eligible events whose base store holds an A record of the claim)

| condition | eligible | loss | branches |
|---|---|---|---|
| N=0 clearmsgs r1 | 40 | 9/40 = 22% (12 to 38%) | {'stored_twice': 31, 'hash_skip': 9} |
| N=0 drop r1 | 40 | 1/40 = 2% (0 to 13%) | {'stored_twice': 39, 'extractor_omitted': 1} |
| N=0 drop r2 | 40 | 1/40 = 2% (0 to 13%) | {'stored_twice': 39, 'extractor_omitted': 1} |
| N=0 dropclear r1 | 40 | 0/40 = 0% (0 to 9%) | {'stored_twice': 40} |
| N=0 pass r1 | 40 | 32/40 = 80% (65 to 90%) | {'extractor_omitted': 22, 'hash_skip': 10, 'stored_twice': 8} |
| N=0 pass r2 | 40 | 32/40 = 80% (65 to 90%) | {'extractor_omitted': 22, 'hash_skip': 10, 'stored_twice': 8} |
| N=30 drop r1 | 40 | 2/40 = 5% (1 to 17%) | {'stored_twice': 38, 'extractor_omitted': 2} |
| N=30 pass r1 | 40 | 9/40 = 22% (12 to 38%) | {'stored_twice': 31, 'hash_skip': 5, 'extractor_omitted': 4} |
| N=30 rank1 r1 | 40 | 12/40 = 30% (18 to 45%) | {'stored_twice': 28, 'hash_skip': 8, 'extractor_omitted': 4} |
| N=30 rank10 r1 | 40 | 10/40 = 25% (14 to 40%) | {'stored_twice': 30, 'hash_skip': 6, 'extractor_omitted': 4} |
| N=30 rank5 r1 | 40 | 14/40 = 35% (22 to 50%) | {'stored_twice': 26, 'hash_skip': 11, 'extractor_omitted': 3} |

## 3. Paired comparisons (first minus second)

| comparison | paired cases | losses (first, second) | only first lost, only second lost | difference | exact sign p |
|---|---|---|---|---|---|
| N=0: drop vs pass | 40 | 1, 32 | 0, 31 | -78 points | 0.0000 |
| N=0: clearmsgs vs pass | 40 | 9, 32 | 2, 25 | -58 points | 0.0000 |
| N=0: dropclear vs pass | 40 | 0, 32 | 0, 32 | -80 points | 0.0000 |
| N=0: dropclear vs drop | 40 | 0, 1 | 0, 1 | -2 points | 1.0000 |
| N=0: dropclear vs clearmsgs | 40 | 0, 9 | 0, 9 | -22 points | 0.0039 |
| noise N=0: pass repeat vs pass | 40 | 32, 32 | 0, 0 | +0 points | 1.0000 |
| noise N=0: drop repeat vs drop | 40 | 1, 1 | 0, 0 | +0 points | 1.0000 |
| N=30: drop vs pass | 40 | 2, 9 | 0, 7 | -18 points | 0.0156 |
| N=30: rank1 vs pass | 40 | 12, 9 | 3, 0 | +8 points | 0.2500 |
| N=30: rank5 vs pass | 40 | 14, 9 | 9, 4 | +12 points | 0.2668 |
| N=30: rank10 vs pass | 40 | 10, 9 | 4, 3 | +2 points | 1.0000 |
| N=30: rank10 vs rank1 | 40 | 10, 12 | 4, 6 | -5 points | 0.7539 |
| N=30: drop vs rank10 | 40 | 2, 10 | 0, 8 | -20 points | 0.0078 |

## 4. Pre-registered decisions

- Retrieval route involved (loss(drop) lower than loss(pass) by at least 20 points, p below 0.05): **True**
- Raw-message route involved (same for clearmsgs): **True**
- Both routes (both above, and dropclear lowest of the four): **True**
- Neither alone explains it (dropclear not lower than pass by 20 points): **False**
- Rank effect (rank10 differs from rank1, p below 0.05): **False**
- Run-to-run noise (pass versus its repeat disagree on more than a quarter of cases): **False**

A `None` means the conditions needed for that decision are not in the data. Read section 3 for the sizes; the decisions apply the rules fixed before the run.

