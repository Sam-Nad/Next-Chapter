"""Enrich the book catalog from an Open Library editions dump."""
import argparse
import csv
import gzip
import json
import re
import shutil
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

from isbn import canonical_isbn

ROOT = Path(__file__).resolve().parent
DUMP_URL = "https://openlibrary.org/data/ol_dump_editions_latest.txt.gz"


def download_editions(destination):
    """Cache the bulk dump and publish it only after the download completes."""
    if destination.is_file():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(".gz.part")
    print(f"Downloading Open Library editions to {destination}", flush=True)
    with urlopen(DUMP_URL, timeout=60) as response, partial.open("wb") as target:
        shutil.copyfileobj(response, target, length=1024 * 1024)
        size = response.headers.get("Content-Length")
        if size is not None and target.tell() != int(size):
            raise OSError("Editions download size did not match Content-Length")
    partial.replace(destination)
    return destination


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        yield from csv.DictReader(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--editions", type=Path, help="Use an existing editions dump")
    source.add_argument("--download", action="store_true", help="Download or reuse the bulk dump")
    source.add_argument("--isbn-only", action="store_true", help="Prepare quickly without merging editions")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data_raw")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data_processed")
    parser.add_argument(
        "--cache-dir", type=Path, default=Path(tempfile.gettempdir()) / "open_library",
        help="Where --download stores the large editions dump",
    )
    args = parser.parse_args()
    raw, output = args.raw_dir, args.output_dir
    for name in ("Books.csv", "Ratings.csv"):
        if not (raw / name).is_file():
            parser.error(f"Missing {raw / name}. Download the Kaggle CSV files first.")
    if args.editions and args.editions.is_dir():
        files = list(args.editions.glob("*.txt")) + list(args.editions.glob("*.txt.gz"))
        if len(files) != 1:
            parser.error("The dump folder must contain exactly one .txt or .txt.gz file")
        args.editions = files[0]
    if args.download:
        args.editions = download_editions(args.cache_dir / "ol_dump_editions_latest.txt.gz")
    output.mkdir(parents=True, exist_ok=True)
    rated = {row["ISBN"].strip() for row in rows(raw / "Ratings.csv") if row["ISBN"]}
    wanted = (rated | {row["ISBN"].strip() for row in rows(raw / "Books.csv") if row["ISBN"]}) - {""}
    rated.discard("")
    aliases = defaultdict(set)
    for isbn in wanted:
        normalized = canonical_isbn(isbn)
        if normalized:
            aliases[normalized].add(isbn)
    matches = defaultdict(set)
    found_isbns = set()

    malformed = 0
    if args.editions:
        opener = gzip.open if args.editions.suffix == ".gz" else open
        started = last_update = time.monotonic()
        scanned = 0
        total_bytes = args.editions.stat().st_size
        with opener(args.editions, "rb") as source:
            for record_number, line in enumerate(source, 1):
                scanned += len(line)
                try:
                    edition = json.loads(line.split(b"\t", 4)[4])
                except (IndexError, ValueError):
                    malformed += 1
                    continue
                if not isinstance(edition, dict):
                    malformed += 1
                    continue
                isbns = set()
                for field in ("isbn_10", "isbn_13"):
                    values = edition.get(field)
                    if isinstance(values, list):
                        for value in values:
                            if isinstance(value, str):
                                normalized = canonical_isbn(value)
                                if normalized in aliases:
                                    isbns.update(aliases[normalized])
                if isbns:
                    found_isbns.update(isbns)
                    works = edition.get("works")
                    if isinstance(works, list):
                        for work in works:
                            key = work.get("key") if isinstance(work, dict) else None
                            if isinstance(key, str) and re.fullmatch(r"/works/OL[0-9]+W", key):
                                for isbn in isbns:
                                    matches[isbn].add(key.rsplit("/", 1)[-1])
                if record_number % 10000 == 0 and time.monotonic() - last_update >= 20:
                    last_update = time.monotonic()
                    elapsed = last_update - started
                    bytes_read = source.fileobj.tell() if opener is gzip.open else scanned
                    progress = bytes_read / total_bytes
                    status = f"{progress:.1%}, ETA {elapsed*(1-progress)/progress/60:.1f} min"
                    print(f"{record_number:,} editions scanned; {len(matches):,} matched ISBNs; {status}", flush=True)

    mapped = {isbn: next(iter(ids)) for isbn, ids in matches.items() if len(ids) == 1}
    with (output / "isbn_work_ids.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["isbn", "work_id", "work_key"])
        for isbn in sorted(wanted):
            work = mapped.get(isbn)
            writer.writerow([isbn, work, f"work:{work}" if work else f"isbn:{isbn}"])

    with (raw / "Books.csv").open(encoding="utf-8-sig", newline="") as source, (
        output / "Books.csv"
    ).open("w", encoding="utf-8", newline="") as target:
        books = csv.DictReader(source)
        writer = csv.DictWriter(target, fieldnames=[*books.fieldnames, "work_id"])
        writer.writeheader()
        for book in books:
            writer.writerow({**book, "work_id": mapped.get((book["ISBN"] or "").strip())})

    explicit = covered = malformed_ratings = 0
    for row in rows(raw / "Ratings.csv"):
        value = (row["Book-Rating"] or "").strip()
        isbn = (row["ISBN"] or "").strip()
        if not isbn or not (row["User-ID"] or "").strip() or not re.fullmatch(r"[0-9]|10", value):
            malformed_ratings += 1
        elif int(value) > 0:
            explicit += 1
            covered += isbn in mapped
    report = {
        "source": args.editions.name if args.editions else None,
        "work_id_lookup_performed": bool(args.editions),
        "distinct_isbns": len(wanted),
        "rated_isbns": len(rated),
        "mapped_rated_isbns": len(rated.intersection(mapped)),
        "rated_isbns_absent_from_dump": len(rated - found_isbns) if args.editions else None,
        "rated_isbns_found_without_work_id": len((rated & found_isbns) - matches.keys()) if args.editions else None,
        "rated_isbns_with_conflicting_work_ids": sum(
            len(ids) > 1 for isbn, ids in matches.items() if isbn in rated
        ),
        "explicit_rating_records": explicit,
        "mapped_explicit_rating_records": covered,
        "conflicting_isbns": sum(len(matches[isbn]) > 1 for isbn in wanted),
        "malformed_dump_records": malformed,
        "malformed_rating_records": malformed_ratings,
        "rated_identifiers_with_valid_isbn_checksum": sum(canonical_isbn(isbn) is not None for isbn in rated),
    }
    (output / "work_id_coverage.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
