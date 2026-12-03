# Next Chapter

**I enjoyed this book. What should I read next?**

Next Chapter is a book-to-book recommender built with PySpark and Streamlit. It connects BookCrossing editions to Open Library works, explains suggestions with reader evidence, and compares its rankings with popularity on held-out readers.

- **Data investigation.** Verified that unique work coverage rose from 100,866 to 264,089 of the same 340,556 rated ISBN strings (29.62% to 77.55%) after switching editions inputs.
- **Ranking.** Compare same-author results, shared likes, and three weighted cohort rankings. Each list shows the evidence behind the ranking.
- **Evaluation.** In the original 200-reader comparison, popularity recovered a known like for 13 readers. The best cohort ranking recovered a like for eight. Sparse overlap limited both the reach and hit rate of the collaborative lists.

## Try it locally

Use Python 3.12 and Java 17. Make Java available on your PATH or set `JAVA_HOME` to the JDK directory.

```sh
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell. Then run:

```sh
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run dashboard.py -- --demo
```

Open the loopback address printed by Streamlit. Search for **Harbor**, choose an edition, and click **Find recommendations**. The fictional catalog covers ambiguous titles, multiple editions, sparse evidence, and missing metadata. The first recommendation starts Spark and may take tens of seconds. Repeat queries reuse finished results.

![Next Chapter dashboard showing synthetic book recommendations](docs/images/demo.png)

## Use the historical dataset

Obtain the BookCrossing CSVs in the documented format and put `Books.csv` and `Ratings.csv` in `data_raw/`. Start with ISBN-level data or prepare work-level data using a local Open Library editions snapshot.

```sh
python prepare_work_ids.py --isbn-only
python -m streamlit run dashboard.py
```

The [data setup](data_processed/README.md) covers the full dump scan. That scan can take hours. The dashboard reads trusted local files and serves on loopback. Restart after replacing the prepared dataset, especially if preparation was interrupted.

## From ISBNs to works

The BookCrossing mirror contains **1,149,780 interaction records**. Of these, **433,671** have explicit ratings and **716,109** record interactions without a rating. The ratings table has **105,283** readers with an interaction. The optional demographics table has **278,858** profiles and is unnecessary for recommendations.

![Counts of explicit ratings and implicit interactions](quick_eda/plots/interaction_types.svg)

Raw edition identifiers fragment reader evidence across copies of the same book. The preparation script matches checksum-valid ISBN-10 and ISBN-13 aliases against Open Library editions and accepts a work only when the matching records agree. An unresolved identifier keeps its own edition key. Reader–edition duplicates are reduced first, then explicit ratings are averaged across the reader's editions of each work.

The original investigation compared two exact-string mappings against the same ratings file. The first input was a local text dump, which the project identified as incomplete. Reprocessing the compressed editions snapshot added 163,223 unique work matches. Both mapping outputs were checked against raw ratings. The earlier dump is unavailable for a byte-level comparison. The current checksum-aware resolver can produce different coverage. [Mapping audit](docs/DATA.md)

## Data flow

```mermaid
flowchart LR
    A[BookCrossing CSVs] --> C[ISBN-to-work mapping]
    B[Open Library edition dump] --> C
    C --> D[PySpark reader-work aggregation]
    D --> E[Streamlit rankings]
    D --> F[Reader-held-out evaluation]
```

## How rankings work

| List | What determines rank |
|---|---|
| More from this author | Other titles by the author, ranked by rating average shrunk toward the global mean |
| Readers also enjoyed | Binary cosine on shared likes, discounted for small overlaps |
| Highly rated | Weighted cohort rating average with light shrinkage |
| Most liked | Weighted count of cohort ratings of 7 or higher |
| Balanced ratings | Weighted cohort rating average with stronger shrinkage |

PySpark prepares the work-level interaction table and scores candidates. Streamlit caches search results and completed work/method queries. Search uses local CSV metadata, groups matching editions by work, and prioritizes an exact ISBN. Rating scores are ranking signals; small overlaps and missing records limit their interpretation. [Scoring formulas](docs/METHODS.md)

## Evaluate and inspect

In the historical evaluation, every query supplied one liked work from a held-out reader. The target set consisted of that reader's other recorded likes that met the catalog rules. All compared methods used the same candidate restrictions and training readers. Empty lists counted as misses. Same-author retrieval serves a separate browsing intent.

| Historical ranking | Hit Rate@10 | Query coverage |
|---|---:|---:|
| Popularity | 6.5% | 100.0% |
| Balanced ratings | 4.0% | 73.5% |
| Most liked | 3.5% | 73.5% |
| Highly rated | 3.0% | 73.5% |
| Shared-like cosine | 1.5% | 73.5% |
| Earlier reader-centered similarity | 0.5% | 74.5% |

The updated evaluator reproduced the shared-like run on the historical test bucket. Fifty of the 200 seeds had no training likes, and all four collaborative methods returned empty lists for those seeds. Popularity led hit rate and NDCG. Balanced ratings had slightly higher mean recall. Popularity exposed only 13 distinct works in the sample. The earlier and later similarity runs reused the same held-out queries, so the change is exploratory. Selective rating exposure, missing timestamps, and small hit counts limit what this experiment can establish. [Evaluation protocol and results](docs/EVALUATION.md)

```sh
python quick_eda/eda.py
python evaluate.py --split validation --max-queries 200 --top-k 10 --seed 42
python -m unittest discover -s tests -v
```

Evaluation writes aggregate reports to `runs/evaluation/`. For a future comparison, choose model settings on validation readers, freeze them, and use an untouched holdout. Useful next experiments include a preregistered support threshold and a content-driven fallback for books with little reader evidence.

## Credits

The project uses BookCrossing by Cai-Nicolas Ziegler and Open Library catalog metadata. The checked-in data consists of aggregates; the demo generates fictional records locally. [Sources and third-party notices](THIRD_PARTY_NOTICES.md)
