import unittest
from unittest.mock import Mock, patch

from src import anilist


class AniListTests(unittest.TestCase):
    @patch("src.anilist.requests.post")
    def test_upcoming_query_fetches_future_not_yet_released_anime(self, post):
        response = Mock()
        response.json.return_value = {
            "data": {
                "Page": {
                    "pageInfo": {"hasNextPage": False},
                    "media": [{"id": 123, "status": "NOT_YET_RELEASED"}],
                }
            }
        }
        post.return_value = response

        result = anilist.fetch_upcoming(max_pages=1)

        self.assertEqual(result[0]["id"], 123)
        payload = post.call_args.kwargs["json"]
        self.assertIn("status: NOT_YET_RELEASED", payload["query"])
        self.assertIn("sort: START_DATE", payload["query"])

    @patch("src.anilist.requests.post")
    def test_ongoing_query_fetches_releasing_anime(self, post):
        response = Mock()
        response.json.return_value = {
            "data": {
                "Page": {
                    "pageInfo": {"hasNextPage": False},
                    "media": [{"id": 456, "status": "RELEASING"}],
                }
            }
        }
        post.return_value = response

        result = anilist.fetch_ongoing(max_pages=1)

        self.assertEqual(result[0]["id"], 456)
        payload = post.call_args.kwargs["json"]
        self.assertIn("status: RELEASING", payload["query"])
        self.assertIn("sort: START_DATE_DESC", payload["query"])

    @patch("src.anilist.requests.post")
    def test_fetch_by_ids_loads_saved_anime_details(self, post):
        response = Mock()
        response.json.return_value = {
            "data": {
                "Page": {
                    "media": [{"id": 789, "status": "NOT_YET_RELEASED"}],
                }
            }
        }
        post.return_value = response

        result = anilist.fetch_by_ids(["789"])

        self.assertEqual(result[0]["id"], 789)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["variables"]["ids"], [789])
        self.assertIn("id_in: $ids", payload["query"])

    @patch("src.anilist.requests.post")
    def test_article_details_include_seasons_staff_and_characters(self, post):
        response = Mock()
        response.json.return_value = {
            "data": {
                "Media": {
                    "id": 789,
                    "relations": {"edges": []},
                    "characters": {"edges": []},
                }
            }
        }
        post.return_value = response

        result = anilist.fetch_article_details(789)

        self.assertEqual(result["id"], 789)
        query = post.call_args.kwargs["json"]["query"]
        self.assertIn("relations", query)
        self.assertIn("characters", query)
        self.assertIn("voiceActors(language:JAPANESE", query)

    @patch("src.anilist.requests.post")
    def test_review_snapshot_uses_verified_score_and_review_counts(self, post):
        response = Mock()
        response.json.return_value = {
            "data": {
                "Media": {
                    "averageScore": 82,
                    "meanScore": 80,
                    "siteUrl": "https://anilist.co/anime/789",
                    "reviews": {
                        "pageInfo": {"total": 12},
                        "nodes": [
                            {"rating": 80},
                            {"rating": 90},
                        ],
                    },
                }
            }
        }
        post.return_value = response

        snapshot = anilist.fetch_review_snapshot(789)

        self.assertEqual(snapshot["score"], 82)
        self.assertEqual(snapshot["review_count"], 12)
        self.assertEqual(snapshot["sample_count"], 2)
        self.assertEqual(snapshot["sample_average"], 85)


if __name__ == "__main__":
    unittest.main()
