"""Evaluate one-book recommendations with held-out readers.

Run with the same Java/Python setup used for the recommendation demo.
See docs/EVALUATION.md for the protocol, metrics, and limits.
"""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from pyspark.sql import Window, functions as F

from spark_runtime import create_spark_session

from recommendations import (
    candidate_evidence_for_seeds,
    item_similarity_for_seeds,
    prepare_work_data,
)

ROOT = Path(__file__).resolve().parent


def public_mapping_report(processed):
    """Keep the dump filename in reports, without a machine-specific folder."""
    report = json.loads((processed / "work_id_coverage.json").read_text(encoding="utf-8"))
    if report.get("source"):
        report["source"] = report["source"].replace("\\", "/").rsplit("/", 1)[-1]
    return report


def query_metrics(predictions, targets, k):
    """Binary relevance: each hidden liked work is a target."""
    if k < 1:
        raise ValueError("k must be positive")
    predictions = list(dict.fromkeys(predictions))[:k]
    hits = [int(work in targets) for work in predictions]
    dcg = sum(hit / math.log2(rank + 2) for rank, hit in enumerate(hits))
    ideal = sum(1 / math.log2(rank + 2) for rank in range(min(k, len(targets))))
    return {
        "hit_rate": int(any(hits)),
        "recall": sum(hits) / len(targets) if targets else 0.0,
        "ndcg": dcg / ideal if ideal else 0.0,
        "query_coverage": int(bool(predictions)),
        "list_fill": len(predictions[:k]) / k,
    }


def rank_scores(scores, candidates, seeds, score_column, count_column, k):
    """Apply the same catalog and author rules before taking top-k."""
    eligible = (
        scores.join(candidates.select("work_key", "author_key"), "work_key")
        .join(seeds, "seed_work_key")
        .where(
            (F.col("work_key") != F.col("seed_work_key"))
            & (F.col("author_key") != F.col("seed_author"))
            & F.col(score_column).isNotNull()
        )
    )
    if score_column in ("weighted_likes", "similarity_score"):
        eligible = eligible.where(F.col(score_column) > 0)
    ordering = Window.partitionBy("seed_work_key").orderBy(
        F.desc(score_column), F.desc(count_column), F.asc("work_key")
    )
    return (
        eligible.withColumn("rank", F.row_number().over(ordering))
        .where(F.col("rank") <= k)
        .select("seed_work_key", "work_key", "rank")
    )


def evaluate(spark, max_queries=200, k=10, random_seed=42, data=ROOT, output=None, bucket=0):
    processed = data / "data_processed"
    output = output or ROOT / "runs" / "evaluation"
    if bucket not in (0, 1):
        raise ValueError("evaluation bucket must be 0 (test) or 1 (validation)")
    books = spark.read.csv(
        str(processed / "Books.csv"),
        header=True, multiLine=True, escape='"',
    )
    raw = spark.read.csv(str(data / "data_raw" / "Ratings.csv"), header=True)
    mapping = spark.read.csv(str(processed / "isbn_work_ids.csv"), header=True)
    catalog, ratings, _ = prepare_work_data(books, raw, mapping)
    catalog = catalog.withColumn(
        "author_key", F.regexp_replace(F.lower("author"), r"[\s.]+", "")
    ).cache()
    ratings = ratings.withColumn(
        "split", F.pmod(F.xxhash64("user_id", F.lit(random_seed)), F.lit(10))
    ).cache()
    train = ratings.where("split >= 2").drop("split").cache()
    explicit_train = train.where("rating > 0")
    popularity = explicit_train.groupBy("work_key").agg(
        F.count("*").alias("explicit_count"),
        F.sum(F.when(F.col("rating") >= 7, 1).otherwise(0)).alias("positive_count"),
    ).cache()

    # Displayable works rated in training form the shared candidate catalog.
    candidates = (
        catalog.where((F.length(F.trim("title")) > 0) & (F.length("author_key") > 0))
        .join(popularity, "work_key")
        .cache()
    )
    test_likes = ratings.where((F.col("split") == bucket) & (F.col("rating") >= 7)).select("user_id", "work_key")
    query_order = Window.partitionBy("user_id").orderBy(
        F.xxhash64("user_id", "work_key", F.lit(random_seed)), "work_key"
    )
    named_test_likes = test_likes.join(
        catalog.where((F.length(F.trim("title")) > 0) & (F.length("author_key") > 0))
        .select("work_key", "author_key"), "work_key"
    )
    query_seeds = (
        named_test_likes.withColumn("seed_rank", F.row_number().over(query_order))
        .where("seed_rank = 1")
        .select("user_id", F.col("work_key").alias("seed_work_key"),
                F.col("author_key").alias("seed_author"))
    )
    all_targets = test_likes.join(query_seeds, "user_id").where(
        F.col("work_key") != F.col("seed_work_key")
    )
    eligible_targets = all_targets.join(
        candidates.select("work_key", "author_key"), "work_key"
    ).where(F.col("author_key") != F.col("seed_author"))
    eligible_queries = eligible_targets.groupBy(
        "user_id", "seed_work_key", "seed_author"
    ).agg(F.sort_array(F.collect_set("work_key")).alias("targets")).cache()
    sampled = eligible_queries.orderBy(
        F.xxhash64("user_id", F.lit(random_seed)), "user_id"
    ).limit(max_queries).join(
        popularity.select(F.col("work_key").alias("seed_work_key"), "positive_count"),
        "seed_work_key", "left",
    ).fillna(0, subset=["positive_count"]).cache()
    queries = sampled.collect()
    if not queries:
        raise ValueError("No eligible test queries.")
    print(f"Evaluating {len(queries)} held-out readers at k={k}.", flush=True)

    seeds = sampled.select("seed_work_key", "seed_author").distinct().cache()
    seed_keys = seeds.select("seed_work_key")
    cohort = candidate_evidence_for_seeds(train, seed_keys).cache()
    similarities = item_similarity_for_seeds(train, seed_keys).cache()

    # A reader-based method gets the same training data and candidate pool.
    methods = [
        ("popularity", seeds.select("seed_work_key").crossJoin(popularity),
         "positive_count", "explicit_count"),
        ("balanced", cohort, "balanced_score", "explicit_count"),
        ("highly_rated", cohort, "highly_rated_score", "explicit_count"),
        ("most_liked", cohort, "weighted_likes", "explicit_count"),
        ("item_similarity", similarities, "similarity_score", "shared_readers"),
    ]
    recommendations = {}
    method_names = []
    for method, scores, score, count in methods:
        ranked = rank_scores(scores, candidates, seeds, score, count, k)
        result = ranked.orderBy("seed_work_key", "rank").collect()
        grouped = defaultdict(list)
        for row in result:
            grouped[row.seed_work_key].append(row.work_key)
        recommendations[method] = grouped
        method_names.append(method)
        print(f"Finished {method}.", flush=True)

    per_query = []
    summaries = []
    catalog_size = candidates.count()
    for method in method_names:
        recommended_works = set()
        for query in queries:
            predictions = recommendations[method].get(query.seed_work_key, [])
            recommended_works.update(predictions)
            metrics = query_metrics(predictions, set(query.targets), k)
            per_query.append({
                "method": method,
                "seed_train_likes": query.positive_count,
                **metrics,
            })
        values = [row for row in per_query if row["method"] == method]
        summary = {"method": method, "queries": len(values)}
        for metric in ("hit_rate", "recall", "ndcg", "query_coverage", "list_fill"):
            summary[f"{metric}@{k}"] = sum(row[metric] for row in values) / len(values)
        summary["catalog_coverage"] = len(recommended_works) / catalog_size
        summary["by_seed_train_likes"] = {}
        for label, low, high in (("0", 0, 0), ("1-4", 1, 4), ("5+", 5, math.inf)):
            group = [row for row in values if low <= row["seed_train_likes"] <= high]
            summary["by_seed_train_likes"][label] = {
                "queries": len(group), "hits": sum(row["hit_rate"] for row in group),
                "nonempty": sum(row["query_coverage"] for row in group),
            }
        summaries.append(summary)

    counts = {str(row.split): row["count"] for row in ratings.groupBy("split").count().collect()}
    split_users = {
        str(row.split): row["count"]
        for row in ratings.select("user_id", "split").distinct().groupBy("split").count().collect()
    }
    retained = eligible_targets.join(sampled.select("user_id"), "user_id").count()
    observed = all_targets.join(sampled.select("user_id"), "user_id").count()
    report = {
        "settings": {
            "random_seed": random_seed, "top_k": k, "max_queries": max_queries,
            "spark_version": spark.version, "like_threshold": 7,
            "balanced_prior": 5, "highly_rated_prior": 0.5, "similarity_shrinkage": 5,
            "similarity_method": "binary_like_cosine",
            "split": "hash users into 10 buckets; test=0, validation=1, train=2..9",
            "mapping": public_mapping_report(processed), "evaluation_bucket": bucket,
            "ranking_policy": "cohort methods require at least one explicit cohort rating",
        },
        "data": {
            "rating_rows_by_bucket": counts, "users_by_bucket": split_users,
            "eligible_heldout_readers": eligible_queries.count(),
            "evaluated_readers": len(queries), "distinct_seed_works": seeds.count(),
            "candidate_works": catalog_size,
            "sampled_readers_other_liked_works": observed,
            "eligible_targets_for_sampled_readers": retained,
        },
        "results": summaries,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    rows = [{key: value for key, value in row.items() if key != "by_seed_train_likes"}
            for row in summaries]
    with (output / "metrics.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(report, indent=2), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-queries", type=int, default=200)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--data-dir", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs" / "evaluation")
    parser.add_argument("--split", choices=("test", "validation"), default="test")
    args = parser.parse_args()
    if args.max_queries < 1 or args.top_k < 1:
        parser.error("max-queries and top-k must be positive")
    spark = create_spark_session("Book recommendation evaluation")
    try:
        evaluate(spark, args.max_queries, args.top_k, args.seed, args.data_dir,
                 args.output_dir, 0 if args.split == "test" else 1)
    finally:
        spark.stop()
