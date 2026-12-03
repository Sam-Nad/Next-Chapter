# Prepared data

Generated files are excluded from Git. Run commands from the project root.

For a quick local run, without an Open Library download:

```sh
python prepare_work_ids.py --isbn-only
```

This keeps each ISBN separate. It does not reproduce the published evaluation.
Different editions may appear as separate books.

For work-level matching, download the editions file from
[Open Library Data Dumps](https://openlibrary.org/developers/dumps), then run:

```sh
python prepare_work_ids.py --editions "/path/to/ol_dump_editions_DATE.txt.gz"
```

The compressed file is streamed directly. There is no need to extract it.
Keep it outside this repository. The scan reports progress and can take hours.
Do not use individual API calls for a full catalog lookup.

Outputs:

- `Books.csv`: original metadata plus a nullable `work_id`.
- `isbn_work_ids.csv`: every ISBN in Books or Ratings, with its work key.
- `work_id_coverage.json`: matching and ambiguity counts.

The resolver removes ISBN spaces and hyphens, validates the checksum, and converts valid ISBN-10 identifiers to equivalent ISBN-13 values for matching. All matching edition records contribute candidate work IDs. A unique work match uses `work:OL...W`. Absent, unmatched, or conflicting ISBNs
keep an `isbn:...` key. Conflicts are not resolved by guessing. The quick and
full preparation commands replace these outputs, so restart the dashboard
after switching between them.

The historical aggregate reports used an exact-string resolver with `ol_dump_editions_2026-10-31.txt.gz`. A different
snapshot or the current resolver can change work matches and recommendations.
