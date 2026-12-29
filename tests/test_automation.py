import unittest

from src.automation import (
    add_seo_details,
    ensure_episode_tracker,
    format_section_breaks,
    labels_for,
    update_episode_block,
)


class AutomationFormatTests(unittest.TestCase):
    def test_section_breaks_skip_only_anime_overview(self):
        content = (
            "<h2>Anime Overview</h2><ul></ul>"
            "<h2>Introduction</h2><p>Story</p>"
            "<p><!--more--></p><h2>Final Thoughts</h2>"
        )

        result = format_section_breaks(content)

        self.assertNotIn(
            "<p><!--more--></p><h2>Anime Overview</h2>",
            result,
        )
        self.assertEqual(result.count("<p><!--more--></p>"), 2)

    def test_episode_tracker_marks_previous_episode_and_adds_next(self):
        content = (
            "<h2>Episode Release Schedule</h2>"
            "<!-- ADW:EPISODE_TRACKER_START -->"
            "<table><tr><th>Episode</th><th>Date</th><th>Status</th></tr>"
            "<tr><td>Episode 11</td><td>October 1, 2026</td>"
            "<td>Upcoming</td></tr></table>"
            "<!-- ADW:EPISODE_TRACKER_END -->"
            "<h2>Screenshot / Visual Gallery</h2>"
        )
        anime = {
            "status": "RELEASING",
            "next_episode": {"episode": 12, "airingAt": 1790000000},
        }

        result = update_episode_block(content, anime)

        self.assertLess(
            result.index("Episode Release Schedule"),
            result.index("Screenshot / Visual Gallery"),
        )
        self.assertIn("<td>Episode 11</td><td>October 1, 2026</td><td>Released</td>", result)
        self.assertIn("<td>Episode 12</td>", result)
        self.assertIn("<td>Upcoming</td>", result)

    def test_episode_tracker_is_added_before_gallery_when_missing(self):
        result = ensure_episode_tracker(
            "<h2>Screenshot / Visual Gallery</h2>",
        )

        self.assertLess(
            result.index("Episode Release Schedule"),
            result.index("Screenshot / Visual Gallery"),
        )
        self.assertIn("ADW:EPISODE_TRACKER_START", result)

    def test_live_post_without_tracker_is_not_rewritten(self):
        content = "<h2>Screenshot / Visual Gallery</h2>"

        self.assertEqual(
            update_episode_block(content, {"status": "RELEASING"}),
            content,
        )

    def test_existing_episode_section_is_moved_before_gallery(self):
        content = (
            "<h2>Screenshot / Visual Gallery</h2><p>Gallery</p>"
            "<h2>Episode Release Schedule</h2>"
            "<!-- ADW:EPISODE_TRACKER_START -->"
            "<p>Tracker</p><!-- ADW:EPISODE_TRACKER_END -->"
            "<h2>Dub Status</h2>"
        )

        result = ensure_episode_tracker(content)

        self.assertLess(
            result.index("Episode Release Schedule"),
            result.index("Screenshot / Visual Gallery"),
        )

    def test_labels_follow_anime_status_and_titles(self):
        labels = labels_for(
            "FINISHED",
            anime={
                "title": "Sample Anime",
                "titles": {"native": "サンプル"},
                "genres": ["Fantasy"],
            },
        )

        self.assertIn("Completed", labels)
        self.assertIn("Sample Anime", labels)
        self.assertIn("サンプル", labels)

    def test_seo_details_include_settings_values_and_gallery_alt_text(self):
        article = {
            "title": "Sample Anime",
            "content": "<h2>Anime Overview</h2><ul></ul>",
            "labels": ["Anime", "Ongoing"],
            "search_description": "Sample anime details.",
        }

        result = add_seo_details(article, {"title": "Sample Anime"})

        self.assertIn("Custom Permalink:</strong> sample-anime", result)
        self.assertIn("Featured Image Alt Text:", result)
        self.assertIn("sample-anime-trailer-screenshot.jpg", result)
        self.assertIn("delete this whole box before publishing", result)


if __name__ == "__main__":
    unittest.main()
