# Next Chapter

**I enjoyed this book. What should I read next?**

Next Chapter is an explainable book recommendation system built with Python, PySpark and Streamlit. Given a favorite book, it suggests other titles using historical reader ratings and author information, without requiring the visitor to create a profile or provide a reading history.

![Next Chapter dashboard showing recommendations on a synthetic catalog](docs/images/demo.png)

*Interactive dashboard using fictional demonstration data. Recommendations include reader evidence and warnings when support is limited.*

## Project highlights

- **Data quality:** Increased ISBN-to-work mapping coverage from **29.62% to 77.55%** by investigating and replacing the original metadata input.
- **Recommendation design:** Implemented five interpretable ranking approaches, including collaborative filtering and weighted ratings with shrinkage.
- **Evaluation:** Compared the collaborative rankings against a popularity baseline using held-out readers, investigating the effects of sparse rating evidence.
- **Engineering:** Built a PySpark data preparation and scoring pipeline, a Streamlit interface, a synthetic demo and automated tests.

## 1. Understanding the data

The project combines BookCrossing ratings with Open Library catalog metadata. The historical BookCrossing dataset contains:

| Measure | Count |
|---|---:|
| Reader–ISBN interactions | 1,149,780 |
| Explicit ratings (1–10) | 433,671 |
| Interactions without an explicit rating (0) | 716,109 |
| Distinct readers with interactions | 105,283 |
| Distinct rated ISBN strings | 340,556 |

A zero represents an implicit interaction, not a negative rating. These records are retained as interaction evidence but do not contribute to rating-based scores.

### Resolving book editions

Different editions of the same book often have different ISBNs. Treating them as unrelated items fragments the available reader evidence. I used Open Library edition records to connect ISBNs to canonical works before aggregating ratings.

The initial mapping covered fewer than one third of the rated ISBNs. After investigating the input and reprocessing a compressed Open Library snapshot, the historical coverage increased substantially:

| | Initial mapping | Improved mapping |
|---|---:|---:|
| Unambiguous work matches | 100,866 | 264,089 |
| Coverage | 29.62% | 77.55% |

**163,223 additional ISBNs** could be assigned to a unique work. The original input was reported to be incomplete, but its bytes are no longer available to verify that explanation. Coverage measures match availability, not independently validated match accuracy.

The updated resolver validates ISBN checksums, handles ISBN-10/ISBN-13 aliases, and preserves unresolved or conflicting identifiers rather than forcing uncertain matches. Explicit ratings are consolidated at reader–work level after resolving duplicate edition ratings.

[Data investigation and mapping audit](docs/DATA.md) · [Exploratory analysis](quick_eda/)

## 2. Recommendation approaches

The application offers five ways to discover books. Rather than hiding them behind one score, it lets the reader choose the type of recommendation they want.

| Recommendation list | Ranking approach |
|---|---|
| More from this author | Rating average with shrinkage toward the global mean |
| Readers also enjoyed | Cosine similarity of shared likes, discounted for small overlaps |
| Balanced ratings | Weighted cohort rating average with stronger shrinkage |
| Highly rated | Weighted cohort rating average with lighter shrinkage |
| Most liked | Weighted positive ratings from readers who liked the seed book |

In the cohort methods, readers who rated the seed more highly receive more weight. Shrinkage reduces the influence of small samples, and the shared-like method discounts pairs with little overlapping evidence. A like is defined as a prepared rating of at least 7.

The application displays supporting reader counts alongside rankings. These scores are not probabilities of enjoying a book.

[Scoring formulas and implementation details](docs/METHODS.md)

## 3. Evaluation and findings

To evaluate the cross-author recommendations, I held out entire readers, supplied one known liked book per query and measured whether the recommendations recovered other recorded likes. All compared methods used the same candidate restrictions; empty lists counted as misses. Same-author browsing was treated as a separate task.

| Method | Historical test Hit Rate@10 | Query coverage |
|---|---:|---:|
| Popularity baseline | 6.5% | 100.0% |
| Balanced ratings | 4.0% | 73.5% |
| Most liked | 3.5% | 73.5% |
| Highly rated | 3.0% | 73.5% |
| Shared-like cosine | 1.5% | 73.5% |
| Earlier reader-centered similarity | 0.5% | 74.5% |

The popularity baseline performed best on Hit Rate and NDCG in both the historical test and a separate fixed-settings validation run. Balanced ratings achieved slightly higher mean recall on the historical test. Popularity exposed only 13 distinct works across the 200 historical queries, while collaborative methods offered more seed-specific discovery but often lacked sufficient evidence.

A key finding was that 50 of the 200 historical seed books had no training likes, accounting for 50 of the 53 empty collaborative lists. This illustrates why sparse evidence is a central limitation, rather than a problem that can necessarily be solved by a more complex similarity function.

The updated evaluator reproduced the historical shared-like metrics using the saved mapping. The earlier similarity change was informed by inspection of historical test examples, so its improvement is exploratory, not an independent test result.

[Evaluation protocol, validation results and limitations](docs/EVALUATION.md) · [Aggregate results](evaluation_results/)

## 4. Architecture

```mermaid
flowchart LR
    A[BookCrossing CSVs] --> C[ISBN-to-work mapping]
    B[Open Library edition dump] --> C
    C --> D[PySpark reader-work aggregation]
    D --> E[Streamlit rankings]
    D --> F[Reader-held-out evaluation]
```

PySpark handles work-level aggregation and candidate scoring. Streamlit provides work-aware search and caches completed recommendations. The application uses local metadata and does not require live cover or metadata requests.

This is a local analytical prototype, not a deployed recommendation service. Spark startup and uncached full-data queries can take tens of seconds; repeated queries benefit from in-process caching.

## 5. Try the application locally

Requires **Python 3.12** and **Java 17**. Make Java available on your PATH or set `JAVA_HOME` to the JDK directory.

```sh
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell. Then run:

```sh
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run dashboard.py -- --demo
```

Open the local address printed by Streamlit, search for **Harbor**, choose a book and click **Find recommendations**. The synthetic demo requires no external dataset and illustrates ambiguous titles, multiple editions, missing metadata and sparse evidence.

### Run with historical data

Obtain authorized copies of `Books.csv` and `Ratings.csv` in the documented format and place them in `data_raw/`. For a quick ISBN-level run:

```sh
python prepare_work_ids.py --isbn-only
python -m streamlit run dashboard.py
```

For full work-level preparation, follow the [data setup instructions](data_processed/README.md). Scanning an Open Library editions snapshot can take hours. The dashboard reads trusted local files and serves on loopback; restart it after replacing prepared data.

### Analysis and tests

```sh
python quick_eda/eda.py
python evaluate.py --split validation --max-queries 200 --top-k 10 --seed 42
python -m unittest discover -s tests -v
```

Evaluation writes aggregate reports to `runs/evaluation/`. Exact reproduction of the historical metrics requires the original mapping inputs; the updated ISBN resolver may produce different coverage.

## 6. Limitations and future work

- Historical ratings are sparse and lack timestamps. Unrated books have unknown relevance, so offline hit rates cannot establish real user satisfaction.
- The evaluation uses small samples of eligible readers; differences between methods should not be overinterpreted.
- ISBN matching and author normalization do not fully resolve conflicting records, translations or author aliases.
- Future experiments could evaluate a content-based fallback, select support thresholds on validation readers and use an untouched holdout for final comparison.
- Offline precomputation could reduce the latency of uncached recommendations.

## 7. AI-assisted development

This project also served as an exploration of AI-assisted software development. I used large language models and coding agents extensively for implementation, debugging, testing and documentation.

My primary contribution was the analytical direction: defining the problem, investigating data quality, shaping the recommendation strategy, making methodological decisions and interpreting results. AI tools contributed substantially to writing and refining the code; not every component was independently authored or reviewed by me in detail.

The project illustrates how statistical knowledge and analytical judgment can be combined with AI-assisted development to build a working data science prototype. It was an exploratory development experience, not a controlled study of AI productivity.

## Credits and data sources

Next Chapter uses the BookCrossing dataset collected by Cai-Nicolas Ziegler and Open Library catalog metadata. The repository includes aggregate analyses and fictional demo records, not the original reader data, metadata dumps or book covers.

[BookCrossing source](https://dbis.informatik.uni-freiburg.de/forschung/projekte/2nd-Gen-RS/index.html) · [Kaggle mirror](https://www.kaggle.com/datasets/arashnic/book-recommendation-dataset) · [Open Library data dumps](https://openlibrary.org/developers/dumps) · [Third-party notices](THIRD_PARTY_NOTICES.md)
