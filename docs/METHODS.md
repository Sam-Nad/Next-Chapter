# Recommendation formulas

## Shared preparation

`prepare_work_data` maps each ISBN to a unique Open Library work when available.
Unresolved ISBNs keep separate keys. Each reader has one rating per work: the
average of their explicit ratings across editions, after exact rating duplicates are removed and conflicting explicit ratings within each edition are averaged. If they have only zero
interactions, that reader/work pair has rating zero. Catalog metadata is
chosen from the lowest ISBN with a nonblank title, to keep the output stable.
This is a display rule, not a claim that this edition is best or in English.

The code accepts integer ratings from 0 to 10 and drops blank reader IDs and edition keys. Zero means no explicit opinion.
For the formulas below, a like means a prepared rating from 7 to 10.

## Readers also enjoyed

For seed A and candidate B, count distinct readers:

- `nA`: readers who liked A.
- `nB`: readers who liked B, across the full scoring dataset.
- `nAB`: readers who liked both.

```text
similarity = nAB / sqrt(nA * nB)
score = similarity * nAB / (nAB + 5)
```

The first term is cosine similarity of binary like vectors. It adjusts overlap
for popularity. The second discounts small overlaps. A rating of 7 and a rating
of 10 contribute equally here. Ratings below 7 and zero interactions do not
contribute. A shared dislike is not evidence of a shared like.

The returned `shared_readers` column counts readers who liked both books.
The score is not a probability of liking the candidate. It can still favor a
small group with unusual reading habits. The overlap adjustment is configurable
through `shrinkage`; its default of 5 has not been optimized on validation data.

## Rating-based lists

Find readers who gave the seed at least 7. Reader u gets weight:

```text
w_u = (seed_rating_u - 6) / 4
```

Seed ratings of 7, 8, 9, and 10 get weights 0.25, 0.5, 0.75, and 1. Edition averages can give intermediate weights.
For candidate B, use every explicit candidate rating from these readers,
including low ratings:

```text
T = sum(w_u * candidate_rating_u)
W = sum(w_u)
weighted_average = T / W
adjusted_average = (T + prior_strength * global_mean) / (W + prior_strength)
```

`global_mean` averages all prepared explicit ratings in the scoring dataset.
Balanced ratings uses prior strength 5; Highly rated uses 0.5. The latter gives
high averages more influence when support is small. The former pulls small
samples more strongly toward the global mean. Neither score directly measures
how specific a connection is to the seed.

Cohort lists require at least one explicit rating from seed fans for each ranked work. Most liked instead ranks by `sum(w_u)` over readers who gave B at least 7.
This rewards positive votes but does not correct for B's general popularity.
The zero count is reported separately and does not increase any ranking score.

## More from this author

Normalize the author by removing spaces and periods and converting to lowercase.
Rank other works by that author using all explicit readers, not only seed fans:

```text
score = (sum(ratings) + 5 * global_mean) / (rating_count + 5)
```

Exclude the seed work and its exact normalized title. Keep one result per exact
normalized candidate title as a fallback for unresolved editions. This does not
resolve translations, subtitles, author aliases, or wrong metadata universally.

## Ranking and evaluation

The dashboard requires a catalog title and excludes the known seed author from the four other lists before ranking. A missing author displays a placeholder.
It returns five results. Ties use evidence count, then work key, for stable output.
No title-specific rules or genre filters are applied.

Evaluation uses these same scoring functions, using training readers only.
See [EVALUATION.md](EVALUATION.md) for the split, candidate restrictions,
metrics, historical results, and limits.
