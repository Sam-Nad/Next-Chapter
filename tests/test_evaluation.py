"""Check metric arithmetic and batch/single-seed agreement."""
import math
import unittest

from evaluate import query_metrics
from spark_runtime import create_spark_session
from recommendations import (
    candidate_evidence_for_seeds,
    item_similarity_for_seeds,
    prepare_work_data,
)


class MetricTests(unittest.TestCase):
    def test_rank_and_recall(self):
        result = query_metrics(["a", "unknown", "b"], {"a", "b", "c"}, 3)
        self.assertEqual(result["hit_rate"], 1)
        self.assertAlmostEqual(result["recall"], 2 / 3)
        self.assertAlmostEqual(result["ndcg"], 1.5 / (1 + 1 / math.log2(3) + 0.5))

    def test_empty_results_stay_in_evaluation(self):
        result = query_metrics([], {"a"}, 10)
        self.assertTrue(all(value == 0 for value in result.values()))

    def test_perfect_ranking(self):
        result = query_metrics(["a", "b"], {"a", "b"}, 10)
        self.assertEqual(result["ndcg"], 1)
        self.assertEqual(result["recall"], 1)
        self.assertEqual(result["list_fill"], 0.2)


class BatchScoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = create_spark_session("Recommendation tests", shuffle_partitions=2)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_editions_have_one_explicit_opinion_per_reader(self):
        books = self.spark.sql("""
            SELECT * FROM VALUES ('A','Story','Author'),('B','Story paperback','Author')
            AS b(ISBN,`Book-Title`,`Book-Author`)
        """)
        mapping = self.spark.sql("""
            SELECT * FROM VALUES ('A','work:story'),('B','work:story') AS m(isbn,work_key)
        """)
        raw = self.spark.sql("""
            SELECT * FROM VALUES ('1','A','10'),('1','B','8'),('2','A','0'),
            ('2','B','5'),('3','A','0'),('4','unmapped','7'),
            ('1','A','10'),('1','A','bad'),('','A','9')
            AS r(`User-ID`,ISBN,`Book-Rating`)
        """)
        catalog, ratings, _ = prepare_work_data(books, raw, mapping)
        opinions = {(r.user_id, r.work_key): r.rating for r in ratings.collect()}
        self.assertEqual(opinions['1', 'work:story'], 9)
        self.assertEqual(opinions['2', 'work:story'], 5)
        self.assertEqual(opinions['3', 'work:story'], 0)
        self.assertEqual(opinions['4', 'isbn:unmapped'], 7)
        self.assertEqual(catalog.count(), 1)
        self.assertEqual(len(opinions), 4)

    def test_seeds_keep_separate_cohorts_and_cosines(self):
        ratings = self.spark.sql("""
            SELECT * FROM VALUES
            ('1','S',10),('1','A',9),('1','B',3),('1','C',9),('1','extra1',2),('1','extra2',3),('1','implicit-only',0),
            ('2','S',8),('2','A',8),('2','B',4),('2','extra3',4),
            ('3','S',3),('3','A',4),('3','B',9),('3','extra4',8),
            ('4','B',10),('4','extra5',2)
            AS r(user_id,work_key,rating)
        """)
        seeds = self.spark.sql("SELECT * FROM VALUES ('S'),('A') AS s(seed_work_key)")
        cohort = {
            (r.seed_work_key, r.work_key): r
            for r in candidate_evidence_for_seeds(ratings, seeds).collect()
        }
        self.assertNotIn(("S", "implicit-only"), cohort)
        self.assertAlmostEqual(cohort["S", "A"].weighted_average, 13 / 1.5)
        self.assertAlmostEqual(cohort["A", "S"].weighted_average, 11.5 / 1.25)
        self.assertEqual(cohort["S", "A"].explicit_count, 2)
        similarity = {
            (r.seed_work_key, r.work_key): r
            for r in item_similarity_for_seeds(ratings, seeds).collect()
        }
        expected = 1.0
        self.assertAlmostEqual(similarity["S", "A"].similarity, expected)
        self.assertAlmostEqual(similarity["A", "S"].similarity, expected)
        self.assertAlmostEqual(similarity["S", "A"].similarity_score, expected * 2 / 7)
        self.assertNotIn(("S", "S"), similarity)
        self.assertNotIn(("S", "B"), similarity)  # No reader liked both.
        self.assertAlmostEqual(similarity["S", "C"].similarity, 1 / math.sqrt(2))
        self.assertAlmostEqual(similarity["S", "C"].similarity_score, 1 / math.sqrt(2) / 6)

    def test_popularity_and_ignored_ratings(self):
        ratings = self.spark.sql("""
            SELECT * FROM VALUES
            ('1','S',10),('2','S',7),('1','A',7),('1','A',7),
            ('2','A',0),('3','A',10),('4','A',8),('5','A',9),
            ('1','B',6),('2','B',1),('3','S',0),('4','S',6)
            AS r(user_id,work_key,rating)
        """)
        seeds = self.spark.sql("SELECT * FROM VALUES ('S'),('S') AS s(seed_work_key)")
        result = item_similarity_for_seeds(ratings, seeds).collect()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].shared_readers, 1)
        self.assertAlmostEqual(result[0].similarity, 1 / math.sqrt(2 * 4))
        self.assertAlmostEqual(result[0].similarity_score, 1 / math.sqrt(8) / 6)
        self.assertAlmostEqual(
            item_similarity_for_seeds(ratings, seeds, shrinkage=0).first().similarity_score,
            1 / math.sqrt(8),
        )
        for value in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                item_similarity_for_seeds(ratings, seeds, shrinkage=value)


if __name__ == "__main__":
    unittest.main()
