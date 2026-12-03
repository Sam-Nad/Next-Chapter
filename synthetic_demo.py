"""Create a small fictional catalog with deterministic reader evidence."""
import csv
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

BOOKS = [
    ("9780000000019", "Harbor of Paper", "Iona Vale", "work:OL1W"),
    ("9780000000026", "Harbor of Paper (second edition)", "Iona Vale", "work:OL1W"),
    ("9780000000033", "Wind over Salt", "Iona Vale", "work:OL2W"),
    ("9780000000040", "A Map of Lanterns", "Tari Sen", "work:OL3W"),
    ("9780000000057", "The Glass Orchard", "Rin Alder", "work:OL4W"),
    ("9780000000064", "Quiet Bearings", "Sol Marr", "isbn:9780000000064"),
    ("9780000000071", "Harbor of Paper", "Eli Quill", "work:OL5W"),
    ("9780000000088", "Night Index", "", "isbn:9780000000088"),
]
TEMP = None


@lru_cache(maxsize=1)
def demo_files():
    global TEMP
    TEMP = TemporaryDirectory(prefix="next-chapter-")
    folder = Path(TEMP.name)
    files = tuple(folder / name for name in ("Books.csv", "Ratings.csv", "isbn_work_ids.csv"))
    ratings = [
        (reader, BOOKS[index][0], rating)
        for reader, values in enumerate([
            [(0, 10), (1, 8), (2, 8), (3, 10), (4, 8), (7, 9)],
            [(0, 8), (2, 7), (3, 9), (4, 4), (5, 0)],
            [(1, 9), (2, 8), (3, 8), (4, 9)],
            [(4, 10), (6, 9)], [(6, 8)], [(5, 0)],
        ], 1)
        for index, rating in values
    ]
    tables = [
        (("ISBN", "Book-Title", "Book-Author"), [book[:3] for book in BOOKS]),
        (("User-ID", "ISBN", "Book-Rating"), ratings),
        (("isbn", "work_key"), [(isbn, key) for isbn, _, _, key in BOOKS]),
    ]
    for path, (header, rows) in zip(files, tables):
        with path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.writer(target)
            writer.writerow(header)
            writer.writerows(rows)
    return files
