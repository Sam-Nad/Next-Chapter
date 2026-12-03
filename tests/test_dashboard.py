"""Test the book selection flow and catalog matching."""
import unittest

from streamlit.testing.v1 import AppTest

from dashboard import load_search_catalog, match_books
from synthetic_demo import demo_files


def dashboard_screen():
    from unittest.mock import patch
    import dashboard

    def score(key, category, version):
        assert key == "work:OL1W"
        return [{
            "title": f"Result for {category}", "author": None,
            "display_isbn": "9780000000033", "explicit_count": 1, "like_count": 1,
            "balanced_score": 8.0, "highly_rated_score": 8.5, "weighted_likes": 0.8,
            "shared_readers": 1, "similarity_score": 0.3,
        }]

    with patch.object(dashboard, "get_recommendations", side_effect=score):
        dashboard.main(demo=True)


class DashboardTests(unittest.TestCase):
    def test_search_deduplicates_editions_and_prioritizes_isbn(self):
        version = tuple((str(path), 0, 0) for path in demo_files())
        catalog = load_search_catalog(version)
        self.assertEqual(len(match_books("harbor of paper", catalog)), 2)
        self.assertEqual(len(match_books("iona vale", catalog)), 2)
        self.assertEqual(match_books("978-0-000-00002-6", catalog)[0][0], "9780000000026")
        self.assertEqual(match_books("unknown work", catalog), [])

    def test_selected_category_reaches_scoring_function(self):
        app = AppTest.from_function(dashboard_screen).run()
        app.text_input[0].set_value("harbor")
        app.button[0].click().run()
        app.selectbox[0].select_index(0).run()
        app.button[1].click().run()
        self.assertFalse(app.exception)
        for category in app.selectbox[1].options:
            app.selectbox[1].select(category).run()
            self.assertFalse(app.exception)
            self.assertIn("Result for " + category, [node.value for node in app.subheader])
            self.assertIn("Limited evidence", [node.value for node in app.caption])
