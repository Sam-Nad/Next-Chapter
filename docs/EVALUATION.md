# Offline evaluation

The task is to recover known likes for a held-out reader given one seed work. A rating of at least 7 counts as a like. Unrated works have unknown relevance. This retrospective task measures recovery of recorded preferences.

## Protocol

1. Group edition interactions by work before splitting. Assign readers to ten buckets using Spark's xxhash64 on reader ID and seed 42. Train on buckets 2–9. Catalog metadata and edition identity are shared reference inputs. Test ratings never enter training aggregates. Bucket 1 is for validation and bucket 0 is the historical test.
2. Build cohorts, global mean, cosine norms, and popularity counts from training interactions only. Popularity ranks by positive reader count, then explicit reader count. It can return titles with training explicit ratings and zero positive votes if stronger candidates are exhausted.
3. Choose one liked, named seed per reader by stable hash. Permit cold seeds. Keep other liked works with nonblank catalog title and author and at least one training explicit rating. Exclude the seed author for every method. Retain readers with at least one eligible target, then take up to 200 by a second stable ordering.
4. Rank over the eligible catalog. Collaborative methods generate candidates where they have evidence. Empty lists stay in the denominator. The live dashboard uses the same scoring functions with all local ratings, a limit of five, and can display a missing author. Same-author retrieval is outside this evaluation.
5. Average Hit Rate, Recall, binary NDCG, query coverage and list fill across readers. Catalog coverage divides distinct returned works by the shared candidate catalog size. The updated evaluator also reports hits and nonempty lists by training seed support (0, 1–4, 5+ positive readers).

```sh
python evaluate.py --split test --max-queries 200 --top-k 10 --seed 42
```

The command creates aggregate JSON and CSV in `runs/evaluation/`. Use `--output-dir` to keep multiple runs and `--data-dir` to point to a separate local folder containing `data_raw/` and `data_processed/`. Reproducing the exact historical inputs requires the saved exact-string mapping or its original editions snapshot and original resolver. Current preparation normalizes valid ISBN aliases and can change the matching results.

## Historical evidence

Both historical runs used the same 200 readers, 197 seed works, and 109,415 candidate works. Of 10,486 test readers, 2,117 passed eligibility. Of 1,640 other likes for the sampled readers, 1,093 met the target restrictions. Recomputing hit counts from the original local query and prediction artifacts gave 13 for popularity, 8 balanced, 7 most liked, 6 highly rated, 3 shared-like cosine, and 1 earlier centered similarity. Aggregate files are in [evaluation_results](../evaluation_results).

The earlier implementation subtracts each reader's mean explicit rating from their observed ratings. It computes the dot product over shared raters and the two norms over all explicit raters of the respective books. It excludes zero-norm pairs, discounts sparse overlap by multiplying by the shared count divided by that count plus five, and ranks positive scores. Code inspection and recomputation of hits from saved rankings verified the approach and recorded results. The move to binary likes followed inspection of test examples. The gain from one hit to three on the same queries is exploratory.

## Regression rerun

The updated evaluator reproduced the historical shared-like run's aggregate metrics on the same saved mapping and historical test bucket. No settings were tuned. The synthetic demo played no part in this run.

| Training likes for seed | Queries | Popularity hits | Balanced hits | Shared-like hits | Collaborative queries with results |
|---|---:|---:|---:|---:|---:|
| 0 | 50 | 2 | 0 | 0 | 0 |
| 1–4 | 38 | 6 | 1 | 2 | 35 |
| 5+ | 112 | 5 | 7 | 1 | 112 |

Fifty of 53 empty collaborative lists came from seeds with zero training likes. The remaining three had low positive support. The bucket counts are descriptive and too small to support tuning decisions. [Regression aggregates](../evaluation_results/regression/summary.json)

## Validation cross-check

With the same fixed settings, 200 separate validation readers yielded 11.0% Hit Rate@10 for popularity, 7.5% for most liked, 6.0% for balanced ratings, 5.0% for highly rated, and 3.0% for shared-like cosine. Collaborative coverage was 85.0%, versus 100% for popularity. The sample had more eligible targets (1,862 versus 1,093) and fewer zero-support seeds (29 versus 50) than the test sample. These differences make a direct comparison of absolute hit rates across the two buckets difficult. [Validation aggregates](../evaluation_results/validation/summary.json)

## Interpretation

The evaluation is conditional on having a usable target. It selects a seed before checking whether the reader has a remaining eligible target, so even some readers with multiple likes can be excluded. There are no rating timestamps. Related queries can share seeds, and the number of successes is too small for strong conclusions about relative ranking. A missing hit may reflect sparse overlap, selective exposure, or unobserved relevance. The popularity baseline is an important reference because frequent books have many recorded opportunities to match.

Treat any additional run on bucket 0 as a regression comparison. Use validation or a new untouched holdout for future model decisions.
