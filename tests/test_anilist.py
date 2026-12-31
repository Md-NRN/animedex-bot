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


if __name__ == "__main__":
    unittest.main()
