"""Check CLI preparation with tiny synthetic CSVs and an editions dump."""

import csv
import gzip
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A, B, C = "9780000000019", "9780000000026", "9780000000033"
R = "9780000000040"


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.raw = self.folder / "raw"
        self.raw.mkdir()
        with (self.raw / "Books.csv").open("w", encoding="utf-8", newline="") as target:
            writer = csv.writer(target)
            writer.writerow(["ISBN", "Book-Title", "Book-Author"])
            writer.writerows([
                (A, "Story", "Author"), (B, "Story paperback", "Author"),
                (C, "Ambiguous", "Author"), ("N", "Unknown", "Another Author"),
            ])
        with (self.raw / "Ratings.csv").open("w", encoding="utf-8", newline="") as target:
            writer = csv.writer(target)
            writer.writerow(["User-ID", "ISBN", "Book-Rating"])
            writer.writerows([
                ("1", A, 10), ("1", B, 0), ("2", A, 8),
                ("2", C, 4), ("3", "N", 0), ("4", R, 7),
            ])

    def prepare(self, *args):
        output = self.folder / "processed"
        subprocess.run([
            sys.executable, str(ROOT / "prepare_work_ids.py"),
            "--raw-dir", str(self.raw), "--output-dir", str(output), *args,
        ], check=True, capture_output=True, text=True, encoding="utf-8")
        with (output / "isbn_work_ids.csv").open(encoding="utf-8", newline="") as source:
            mapping = {row["isbn"]: row for row in csv.DictReader(source)}
        report = json.loads((output / "work_id_coverage.json").read_text(encoding="utf-8"))
        return mapping, report

    def test_isbn_only_does_not_claim_dump_coverage(self):
        mapping, report = self.prepare("--isbn-only")
        self.assertEqual(set(mapping), {A, B, C, "N", R})
        self.assertTrue(all(row["work_key"] == "isbn:" + key for key, row in mapping.items()))
        self.assertFalse(report["work_id_lookup_performed"])
        self.assertIsNone(report["rated_isbns_absent_from_dump"])
        self.assertIsNone(report["source"])

    def test_dump_merges_unique_matches_and_preserves_conflicts(self):
        from isbn import canonical_isbn

        self.assertEqual(canonical_isbn("0-00-000001-9"), A)
        self.assertIsNone(canonical_isbn("9780000000010"))
        dump = self.folder / "editions.txt.gz"
        with gzip.open(dump, "wt", encoding="utf-8") as target:
            for isbn, works in [("0-00-000001-9", ["OL1W"]), (B, ["OL1W"]),
                                (C, ["OL2W"]), (C, ["OL3W"]), (R, [])]:
                record = {"isbn_10": [isbn], "works": [{"key": "/works/" + w} for w in works]}
                target.write("/type/edition\t/books/test\t1\tdate\t" + json.dumps(record) + "\n")
            target.write("not a valid dump record\n")
        mapping, report = self.prepare("--editions", str(dump))
        self.assertEqual(mapping[A]["work_key"], "work:OL1W")
        self.assertEqual(mapping[B]["work_key"], "work:OL1W")
        self.assertEqual(mapping[C]["work_key"], f"isbn:{C}")
        self.assertEqual(report["rated_isbns_with_conflicting_work_ids"], 1)
        self.assertEqual(report["rated_isbns_found_without_work_id"], 1)
        self.assertEqual(report["rated_isbns_absent_from_dump"], 1)
        self.assertEqual(report["mapped_explicit_rating_records"], 2)
        self.assertEqual(report["malformed_dump_records"], 1)
        self.assertEqual(report["source"], dump.name)


if __name__ == "__main__":
    unittest.main()
