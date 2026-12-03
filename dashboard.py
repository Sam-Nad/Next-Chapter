"""Run with python -m streamlit run dashboard.py."""
import argparse
import csv
import logging
import re
import threading
from collections import Counter
from pathlib import Path

import streamlit as st
from pyspark.sql import functions as F

from isbn import canonical_isbn
from recommendations import (
    author_key, candidate_evidence, item_similarity, prepare_work_data,
    recommend_same_author, select_recommendations,
)
from spark_runtime import create_spark_session

ROOT = Path(__file__).resolve().parent
CATEGORIES = {
    "More from this author": "Other titles by this author, ranked by ratings with a small-sample adjustment.",
    "Readers also enjoyed": "Shared likes, adjusted for popularity and overlap size.",
    "Highly rated": "Weighted ratings from fans of your book, with a light adjustment for limited evidence.",
    "Most liked": "Positive votes from fans of your book. Stronger seed ratings carry more weight.",
    "Balanced ratings": "Weighted ratings from fans of your book, with a stronger adjustment for limited evidence.",
}
SCORES = {
    "Highly rated": "highly_rated_score", "Most liked": "weighted_likes",
    "Balanced ratings": "balanced_score", "Readers also enjoyed": "similarity_score",
}


def dataset_files(demo):
    if demo:
        from synthetic_demo import demo_files
        return demo_files()
    return (ROOT / "data_processed" / "Books.csv", ROOT / "data_raw" / "Ratings.csv",
            ROOT / "data_processed" / "isbn_work_ids.csv")


def dataset_version(demo):
    return tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size)
                 for path in dataset_files(demo))


def csv_rows(file):
    with open(file, encoding="utf-8-sig", newline="") as source:
        yield from csv.DictReader(source)


def isbn_search(value):
    return re.sub(r"[\s-]", "", value).upper()


@st.cache_resource(max_entries=2, show_spinner=False)
def load_search_catalog(version):
    books_file, ratings_file, mapping_file = (entry[0] for entry in version)
    mapping = {row["isbn"]: row["work_key"] for row in csv_rows(mapping_file)}
    counts = Counter()
    seen = set()
    for row in csv_rows(ratings_file):
        raw_rating = (row["Book-Rating"] or "").strip()
        isbn, reader = (row["ISBN"] or "").strip(), (row["User-ID"] or "").strip()
        if raw_rating in {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"} and isbn and reader:
            key = mapping.get(isbn, f"isbn:{isbn}")
            if (reader, key) not in seen:
                seen.add((reader, key))
                counts[key] += 1
    entries = []
    for row in csv_rows(books_file):
        isbn, title, author = ((row[column] or "").strip()
                               for column in ("ISBN", "Book-Title", "Book-Author"))
        if isbn:
            key = mapping.get(isbn, f"isbn:{isbn}")
            entries.append((isbn, title, author, key, counts[key], isbn_search(isbn), canonical_isbn(isbn),
                            f"{title} {author} {isbn}".casefold()))
    return entries


def match_books(query, entries):
    query = query.strip().casefold()
    if not query:
        return []
    needle = isbn_search(query)
    alias = canonical_isbn(needle)
    terms = query.split()
    matches = {}
    for isbn, title, author, key, count, normalized_isbn, canonical, text in entries:
        exact_isbn = needle == normalized_isbn
        alias_match = alias is not None and canonical == alias
        if exact_isbn or alias_match or all(token in text for token in terms):
            order = (not exact_isbn, query != title.casefold(), -count, title, author, isbn)
            if key not in matches or order < matches[key][0]:
                matches[key] = (order, (isbn, title, author, key, count))
    return [book for _, book in sorted(matches.values())[:40]]


@st.cache_data(max_entries=100, show_spinner=False)
def search_books(query, version):
    return match_books(query, load_search_catalog(version))


@st.cache_resource(show_spinner=False)
def spark_resource():
    return create_spark_session("Next Chapter"), threading.Lock()


def load_data(version):
    books_file, ratings_file, mapping_file = (entry[0] for entry in version)
    spark, _ = spark_resource()
    books = spark.read.csv(books_file, header=True, multiLine=True, escape='"')
    ratings = spark.read.csv(ratings_file, header=True)
    mapping = spark.read.csv(mapping_file, header=True)
    catalog, ratings, _ = prepare_work_data(books, ratings, mapping)
    return catalog.cache(), ratings.cache()


@st.cache_resource(show_spinner=False)
def prepared_data():
    # Keep one materialized dataset per process. Changes invalidate query keys.
    return {}


@st.cache_data(max_entries=100, show_spinner=False)
def get_recommendations(seed_key, category, version):
    _, lock = spark_resource()
    with lock:
        prepared = prepared_data()
        if version not in prepared:
            for catalog, ratings in prepared.values():
                catalog.unpersist()
                ratings.unpersist()
            prepared.clear()
            prepared[version] = load_data(version)
        catalog, ratings = prepared[version]
        if category == "More from this author":
            return [row.asDict() for row in recommend_same_author(catalog, ratings, seed_key).collect()]
        score = SCORES[category]
        if category == "Readers also enjoyed":
            candidates = item_similarity(ratings, seed_key)
            count = "shared_readers"
        else:
            candidates = candidate_evidence(ratings, seed_key)
            count = "explicit_count"
        named = catalog.where(F.length(F.trim("title")) > 0).withColumn(
            "author_key", author_key("author")
        )
        seed_author = named.where(F.col("work_key") == seed_key).where(
            F.col("author_key") != ""
        ).select("author_key")
        eligible = named.join(seed_author, "author_key", "left_anti").drop("author_key")
        picks = select_recommendations(candidates.join(eligible, "work_key"), 5, score)
        return [row.asDict() for row in picks.orderBy(F.desc(score), F.desc(count), "work_key").collect()]


def safe_heading(value):
    return re.sub(r"([\\`*_{}\[\]<>#!|~$])", r"\\\1", value)


def book_card(book, category):
    with st.container(border=True):
        st.subheader(safe_heading(book["title"]))
        st.text(book.get("author") or "Author unavailable")
        if category == "Readers also enjoyed":
            support = book["shared_readers"]
            st.caption(f"Readers who liked both books · {support}")
        else:
            support = book["explicit_count"]
            st.caption(f"Reader ratings used · {support}")
        if support < 3:
            st.caption("Limited evidence")
        with st.expander("Rating details"):
            average = book.get("weighted_average", book.get("average_rating"))
            if average is not None:
                st.text(f"Average used in ranking · {average:.2f} / 10")
            if category == "Most liked":
                st.text(f"Positive ratings · {book['like_count']}")
            score = SCORES.get(category, "balanced_score")
            st.text(f"Ranking score · {book[score]:.3f}")
            st.text(f"Edition ISBN · {book['display_isbn']}")


def main(demo=False):
    st.set_page_config(page_title="Next Chapter", layout="centered")
    st.title("Next Chapter")
    st.write("Find your next read from a book you enjoyed.")
    if demo:
        st.caption("Synthetic demo · Try searching for Harbor.")
    try:
        version = dataset_version(demo)
    except OSError:
        st.error("Catalog files are missing. Run the synthetic demo or follow the data setup in the README.")
        return
    with st.form("search"):
        query = st.text_input("Title, author, or ISBN", max_chars=120)
        if st.form_submit_button("Search"):
            st.session_state["query"] = query
    query = st.session_state.get("query", "")
    if not query.strip():
        return
    try:
        with st.spinner("Searching the catalog…"):
            options = search_books(query, version)
    except (OSError, ValueError, KeyError, csv.Error):
        logging.exception("Could not read the catalog")
        st.error("The catalog could not be read. Check the prepared files and try again.")
        return
    if not options:
        st.info("No matching books. Try a shorter title, an author, or an ISBN.")
        return
    labeled = {}
    for book in options:
        isbn, title, author, _, _ = book
        label = f"{title or 'Untitled'} · {author or 'Unknown author'} · {isbn}"
        labeled[label] = book
    selected = st.selectbox("Choose a book", tuple(labeled), index=None)
    if selected is None:
        return
    isbn, title, author, key, count = labeled[selected]
    if st.button("Find recommendations", type="primary"):
        st.session_state["active"] = (version, key)
    if st.session_state.get("active") != (version, key):
        return
    st.divider()
    st.subheader(safe_heading(title or isbn))
    st.text(author or "Author unavailable")
    if count < 3:
        st.caption("Few readers rated this book. Some lists may be empty.")
    if key.startswith("isbn:"):
        st.caption("Reader evidence is grouped by edition for this book.")
    category = st.selectbox("Recommendation method", tuple(CATEGORIES))
    st.caption(CATEGORIES[category])
    try:
        with st.spinner("Finding recommendations…"):
            books = get_recommendations(key, category, version)
    except Exception:
        logging.exception("Could not score recommendations")
        st.error("Recommendations could not load. Check the local Spark setup and try again.")
        return
    if not books:
        st.info("No books met the evidence and catalog requirements. Try another method or book.")
    for book in books:
        book_card(book, category)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    main(parser.parse_args().demo)
