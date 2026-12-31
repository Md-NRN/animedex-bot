import unittest
from unittest.mock import Mock, patch

from src import reviews


class ReviewSourceTests(unittest.TestCase):
    @patch("src.reviews.config.TMDB_API_KEY", "")
    def test_tmdb_fields_are_unavailable_without_an_api_key(self):
        snapshot = reviews.fetch_tmdb_review_snapshot(
            {"title": "Sample Anime"}
        )

        self.assertEqual(snapshot["status"], "TMDB_API_KEY is not configured")
        self.assertIsNone(snapshot["score"])
        self.assertIsNone(snapshot["review_count"])

    @patch("src.reviews.requests.get")
    @patch("src.reviews.config.TMDB_API_KEY", "tmdb-test-key")
    def test_tmdb_uses_exact_title_match_and_review_counts(self, get):
        search_tv = Mock()
        search_tv.json.return_value = {"results": []}
        search_movie = Mock()
        search_movie.json.return_value = {
            "results": [{
                "id": 123,
                "title": "Sample Anime",
                "vote_average": 7.8,
                "vote_count": 45,
            }]
        }
        review_response = Mock()
        review_response.json.return_value = {
            "total_results": 2,
            "results": [
                {"author_details": {"rating": 8}},
                {"author_details": {"rating": 6}},
            ],
        }
        get.side_effect = [search_tv, search_movie, review_response]

        result = reviews.fetch_tmdb_review_snapshot({
            "title": "Sample Anime",
            "titles": {"english": "Sample Anime"},
            "start_date": {"year": 2025},
        })

        self.assertEqual(result["score"], 7.8)
        self.assertEqual(result["review_count"], 2)
        self.assertEqual(result["sample_average"], 7)
        self.assertEqual(result["url"], "https://www.themoviedb.org/movie/123")


if __name__ == "__main__":
    unittest.main()
