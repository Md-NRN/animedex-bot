import unittest
from unittest.mock import Mock, patch

from src import upcoming_sync


class UpcomingSyncTests(unittest.TestCase):
    @patch("src.upcoming_sync.add_anime")
    @patch("src.upcoming_sync.authenticate")
    @patch("src.upcoming_sync.list_active_anime", return_value=[])
    @patch("src.upcoming_sync.config.DRY_RUN", False)
    @patch("src.upcoming_sync.config.PANEL_API_URL", "https://panel.example/api")
    def test_not_yet_released_anime_is_added(
        self,
        _list_active,
        authenticate,
        add_anime,
    ):
        add_anime.return_value = {"data": {"id": "sheet-1"}}
        state = {}
        save_state = Mock()
        anime = {
            "id": 123,
            "status": "NOT_YET_RELEASED",
            "title": {"english": "Upcoming Sample"},
            "coverImage": {"large": "https://img.example/cover.jpg"},
            "siteUrl": "https://anilist.co/anime/123",
        }

        upcoming_sync.sync_upcoming([anime], state, save_state)

        authenticate.assert_called_once_with()
        self.assertEqual(add_anime.call_count, 1)
        self.assertEqual(add_anime.call_args.args[0]["title"], "Upcoming Sample")
        self.assertEqual(
            add_anime.call_args.args[0]["poster"],
            "https://img.example/cover.jpg",
        )
        self.assertEqual(add_anime.call_args.args[0]["releaseDate"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["releaseMonth"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["releaseSeason"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["studio"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["source"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["episodes"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["duration"], "TBA")
        self.assertEqual(add_anime.call_args.args[0]["ageRating"], "TBA")
        self.assertEqual(state["upcoming_sheet_records"]["123"]["id"], "sheet-1")

    @patch("src.upcoming_sync.fetch_by_ids")
    @patch("src.upcoming_sync.update_anime")
    @patch("src.upcoming_sync.authenticate")
    @patch(
        "src.upcoming_sync.list_active_anime",
        return_value=[
            {
                "id": "sheet-3",
                "title": "Sample Anime",
                "anilistUrl": "https://anilist.co/anime/789",
                "releaseDate": "TBA",
                "releaseMonth": "TBA",
                "releaseYear": "TBA",
                "releaseSeason": "TBA",
                "studio": "TBA",
                "source": "TBA",
                "episodes": "TBA",
                "status": "Upcoming",
                "active": True,
            }
        ],
    )
    @patch("src.upcoming_sync.config.DRY_RUN", False)
    @patch("src.upcoming_sync.config.PANEL_API_URL", "https://panel.example/api")
    def test_existing_record_is_enriched_and_updated(
        self,
        _list_active,
        authenticate,
        update_anime,
        _fetch_by_ids,
    ):
        update_anime.return_value = {"data": {"id": "sheet-3"}}
        _fetch_by_ids.return_value = [
            {
                "id": 789,
                "status": "NOT_YET_RELEASED",
                "title": {"english": "Sample Anime"},
                "startDate": {"year": 2027, "month": 4, "day": 10},
                "season": "SPRING",
                "seasonYear": 2027,
                "episodes": 12,
                "source": "MANGA",
                "studios": {"nodes": [{"name": "Sample Studio"}]},
                "genres": ["Drama"],
                "siteUrl": "https://anilist.co/anime/789",
            }
        ]
        state = {}
        save_state = Mock()

        upcoming_sync.sync_upcoming([], state, save_state)

        updated = update_anime.call_args.args[0]
        self.assertEqual(updated["releaseDate"], "2027-04-10")
        self.assertEqual(updated["releaseMonth"], "April")
        self.assertEqual(updated["releaseYear"], "2027")
        self.assertEqual(updated["releaseSeason"], "Spring 2027")
        self.assertEqual(updated["studio"], "Sample Studio")
        self.assertEqual(updated["episodes"], "12")
        self.assertEqual(updated["source"], "Manga")
        _fetch_by_ids.assert_called_once_with(["789"])
        authenticate.assert_called_once_with()

    @patch("src.upcoming_sync.update_anime")
    @patch("src.upcoming_sync.authenticate")
    @patch(
        "src.upcoming_sync.list_active_anime",
        return_value=[
            {
                "id": "sheet-2",
                "title": "Finished Sample",
                "anilistUrl": "https://anilist.co/anime/456",
                "status": "Ongoing",
                "active": True,
            }
        ],
    )
    @patch("src.upcoming_sync.config.DRY_RUN", False)
    @patch("src.upcoming_sync.config.PANEL_API_URL", "https://panel.example/api")
    def test_finished_anime_updates_panel_status(
        self,
        _list_active,
        authenticate,
        update_anime,
    ):
        update_anime.return_value = {"data": {"id": "sheet-2"}}
        state = {}
        save_state = Mock()
        anime = {
            "id": 456,
            "status": "FINISHED",
            "episodes": 12,
            "title": {"english": "Finished Sample"},
        }

        upcoming_sync.sync_upcoming([anime], state, save_state)

        authenticate.assert_called_once_with()
        self.assertEqual(update_anime.call_args.args[0]["status"], "Completed")
        self.assertFalse(update_anime.call_args.args[0]["active"])


if __name__ == "__main__":
    unittest.main()
