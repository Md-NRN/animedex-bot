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
        self.assertEqual(state["upcoming_sheet_records"]["123"]["id"], "sheet-1")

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
