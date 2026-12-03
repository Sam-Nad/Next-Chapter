"""Prepare work-level ratings and rank book recommendations."""

import math

from pyspark.sql import Window, functions as F


def author_key(column):
    return F.regexp_replace(F.lower(column), r"[\s.]+", "")


def prepare_work_data(books, ratings, work_ids):
    """Return a catalog, ratings, and edition lookup keyed by work."""
    editions = work_ids.groupBy("isbn").agg(
        F.when(F.countDistinct("work_key") == 1, F.min("work_key")).alias("work_key")
    ).where(F.col("work_key").isNotNull())

    def with_work_key(frame):
        return frame.withColumn("ISBN", F.trim("ISBN")).where(F.length("ISBN") > 0).join(editions.withColumnRenamed("isbn", "ISBN"), "ISBN", "left").withColumn(
            "work_key", F.coalesce("work_key", F.concat(F.lit("isbn:"), F.col("ISBN")))
        )

    catalog = with_work_key(books).groupBy("work_key").agg(
        F.min(F.struct(
            (F.coalesce(F.length(F.trim("Book-Title")), F.lit(0)) == 0).alias("missing_title"),
            F.col("ISBN").alias("display_isbn"),
            F.col("Book-Title").alias("title"),
            F.col("Book-Author").alias("author"),
        )).alias("edition")
    ).select(
        "work_key", "edition.display_isbn",
        F.col("edition.title").alias("title"),
        F.col("edition.author").alias("author"),
    )

    opinions = with_work_key(ratings).select(
        F.trim("User-ID").alias("user_id"), "ISBN", "work_key",
        F.trim("Book-Rating").alias("raw_rating"),
    ).where(
        (F.length("user_id") > 0) & F.col("raw_rating").rlike(r"^[0-9]$|^10$")
    ).withColumn("rating", F.col("raw_rating").cast("double")).drop("raw_rating").distinct()
    edition_ratings = opinions.groupBy("user_id", "ISBN", "work_key").agg(
        F.coalesce(F.avg(F.when(F.col("rating") > 0, F.col("rating"))),
                   F.lit(0.0)).alias("rating")
    )
    work_ratings = edition_ratings.groupBy("user_id", "work_key").agg(
        F.coalesce(F.avg(F.when(F.col("rating") > 0, F.col("rating"))),
                   F.lit(0.0)).alias("rating")
    )

    display_isbns = editions.groupBy("work_key").agg(F.min("isbn").alias("fallback_isbn"))
    return catalog, work_ratings, display_isbns


def candidate_evidence(ratings, seed_work_key, prior_strength=5.0):
    """Score works using one prepared rating per reader and work."""
    seeds = ratings.sparkSession.range(1).select(F.lit(seed_work_key).alias("seed_work_key"))
    return candidate_evidence_for_seeds(ratings, seeds, prior_strength).drop("seed_work_key")


def candidate_evidence_for_seeds(ratings, seeds, prior_strength=5.0):
    """Use the same cohort formula for a batch of distinct seed_work_key rows."""
    if not math.isfinite(prior_strength) or prior_strength <= 0:
        raise ValueError("prior_strength must be finite and positive")
    readers = (
        ratings.join(seeds.select("seed_work_key").distinct(), ratings.work_key == seeds.seed_work_key)
        .where(F.col("rating").between(7, 10))
        .select("seed_work_key", "user_id", F.col("rating").alias("seed_rating"))
        .withColumn("weight", (F.col("seed_rating") - 6) / 4)
    )
    candidates = ratings.join(readers, "user_id").where(
        (F.col("work_key") != F.col("seed_work_key")) & F.col("rating").between(0, 10)
    )
    explicit = F.col("rating").between(1, 10)
    prior = ratings.where(explicit).agg(F.avg("rating").alias("prior_mean"))
    evidence = candidates.groupBy("seed_work_key", "work_key").agg(
        F.count(F.when(F.col("rating").between(1, 10), 1)).alias("explicit_count"),
        F.count(F.when(F.col("rating") == 0, 1)).alias("zero_count"),
        F.count(F.when(F.col("rating").between(7, 10), 1)).alias("like_count"),
        F.sum(F.when(F.col("rating").between(7, 10), F.col("weight"))
              .otherwise(0.0)).alias("weighted_likes"),
        F.sum(F.when(explicit, F.col("rating") * F.col("weight"))).alias("weighted_total"),
        F.sum(F.when(explicit, F.col("weight")).otherwise(0.0)).alias("explicit_weight"),
    )
    return (
        evidence.where(F.col("explicit_count") > 0).crossJoin(prior)
        .withColumn("weighted_average", F.try_divide("weighted_total", "explicit_weight"))
        .withColumn(
            "highly_rated_score",
            (F.col("weighted_total") + 0.5 * F.col("prior_mean"))
            / (F.col("explicit_weight") + 0.5),
        )
        .withColumn(
            "balanced_score",
            (F.col("weighted_total") + prior_strength * F.col("prior_mean"))
            / (F.col("explicit_weight") + prior_strength),
        )
        .drop("weighted_total")
    )


def item_similarity(work_ratings, seed_work_key, shrinkage=5.0):
    """Compare works using shared likes (ratings 7–10), not rating deviations.

    Input has one row per reader/work. Cosine adjusts shared likes for each
    work's popularity. Shrinkage discounts small overlaps. Zeros and ratings
    below 7 do not count as likes. Use training data for evaluation.
    """
    seeds = work_ratings.sparkSession.range(1).select(
        F.lit(seed_work_key).alias("seed_work_key")
    )
    return item_similarity_for_seeds(work_ratings, seeds, shrinkage).drop("seed_work_key")


def item_similarity_for_seeds(work_ratings, seeds, shrinkage=5.0):
    """Score distinct seeds with binary cosine times overlap / (overlap + shrinkage)."""
    if not math.isfinite(shrinkage) or shrinkage < 0:
        raise ValueError("shrinkage must be finite and nonnegative")

    likes = work_ratings.where(F.col("rating").between(7, 10)).select(
        "user_id", "work_key"
    ).distinct()
    popularity = likes.groupBy("work_key").agg(F.count("*").alias("like_readers"))
    seed_readers = likes.join(
        seeds.select("seed_work_key").distinct(),
        likes.work_key == seeds.seed_work_key,
    ).select("seed_work_key", "user_id")
    shared = likes.join(seed_readers, "user_id").where(
        F.col("work_key") != F.col("seed_work_key")
    )
    pairs = shared.groupBy("seed_work_key", "work_key").agg(
        F.count("*").alias("shared_readers")
    )
    seed_popularity = popularity.select(
        F.col("work_key").alias("seed_work_key"),
        F.col("like_readers").alias("seed_like_readers"),
    )
    scores = pairs.join(popularity, "work_key").join(
        seed_popularity, "seed_work_key"
    ).withColumn(
        "similarity",
        F.col("shared_readers") / F.sqrt(
            F.col("like_readers").cast("double") * F.col("seed_like_readers")
        ),
    )
    return scores.withColumn(
        "similarity_score",
        F.col("similarity") * F.col("shared_readers")
        / (F.col("shared_readers") + shrinkage),
    ).select("seed_work_key", "work_key", "shared_readers", "similarity", "similarity_score")


def select_recommendations(candidates, top_k=10, rank_by="balanced_score"):
    """Return top works with stable ordering for ties."""
    if rank_by not in (
        "balanced_score", "weighted_likes", "highly_rated_score", "similarity_score"
    ):
        raise ValueError(f"Unknown ranking: {rank_by}")

    if rank_by == "weighted_likes":
        candidates = candidates.where(F.col("weighted_likes") > 0)
    if rank_by == "similarity_score":
        candidates = candidates.where(F.col("similarity_score") > 0)
    count_column = "shared_readers" if rank_by == "similarity_score" else "explicit_count"

    return (
        candidates.where(F.col(rank_by).isNotNull())
        .orderBy(F.desc(rank_by), F.desc(count_column), F.asc("work_key"))
        .limit(top_k)
    )


def same_author_books(books, seed_work_key):
    """Find other prepared works by the seed author."""
    catalog = books.withColumn(
        "author_key", author_key("author")
    ).withColumn(
        "title_key", F.lower(F.trim(F.regexp_replace("title", r"\s+", " ")))
    )
    seed = catalog.where(
        (F.col("work_key") == seed_work_key) & (F.col("author_key") != "")
    ).select("author_key", F.col("title_key").alias("seed_title"))

    return (
        catalog.join(seed, "author_key")
        .where((F.col("work_key") != seed_work_key)
               & (F.length("title_key") > 0)
               & (F.col("title_key") != F.col("seed_title")))
        .drop("author_key", "seed_title")
    )


def recommend_same_author(books, ratings, seed_work_key, top_k=5, prior_strength=5.0):
    """Rank other works by the author using all readers' explicit ratings."""
    explicit = ratings.where(F.col("rating").between(1, 10))
    prior = explicit.agg(F.avg("rating").alias("prior_mean"))
    author_books = same_author_books(books, seed_work_key)
    scores = (
        explicit.join(author_books.select("work_key"), "work_key")
        .groupBy("work_key")
        .agg(
            F.count("*").alias("explicit_count"),
            F.avg("rating").alias("average_rating"),
            F.sum("rating").alias("rating_total"),
        )
    )
    candidates = scores.crossJoin(prior).withColumn(
        "balanced_score",
        (F.col("rating_total") + prior_strength * F.col("prior_mean"))
        / (F.col("explicit_count") + prior_strength),
    ).drop("rating_total", "prior_mean")

    # Keep the title fallback for editions without a shared work ID.
    edition_order = Window.partitionBy("title_key").orderBy(
        F.desc("balanced_score"), F.desc("explicit_count"), F.asc("work_key")
    )
    ranked = candidates.join(author_books, "work_key").withColumn(
        "edition_rank", F.row_number().over(edition_order)
    )
    unique_titles = ranked.where(F.col("edition_rank") == 1).drop(
        "title_key", "edition_rank"
    )
    return select_recommendations(unique_titles, top_k)
