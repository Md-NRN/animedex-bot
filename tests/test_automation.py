import unittest
from unittest.mock import patch

from src.automation import (
    add_seo_details,
    add_featured_image,
    eligible_anime_candidates,
    ensure_episode_tracker,
    format_article_sections,
    format_section_breaks,
    is_article_eligible,
    find_matching_posts,
    labels_for,
    needs_article_migration,
    should_update_live_post,
    thumbnail_cache_key,
    update_episode_block,
)


class AutomationFormatTests(unittest.TestCase):
    def test_article_eligibility_starts_at_2020_and_keeps_future_anime(self):
        old = {
            "id": 1,
            "status": "FINISHED",
            "seasonYear": 2019,
            "startDate": {"year": 2019},
        }
        released = {
            "id": 2,
            "status": "FINISHED",
            "seasonYear": 2020,
        }
        upcoming = {
            "id": 3,
            "status": "NOT_YET_RELEASED",
            "seasonYear": 2027,
        }

        self.assertFalse(is_article_eligible(old))
        self.assertTrue(is_article_eligible(released))
        self.assertTrue(is_article_eligible(upcoming))

    def test_article_candidates_deduplicate_and_exclude_pre_2020_anime(self):
        recent = [
            {"id": 1, "status": "FINISHED", "seasonYear": 2019},
            {"id": 2, "status": "FINISHED", "seasonYear": 2024},
        ]
        upcoming = [
            {"id": 3, "status": "NOT_YET_RELEASED", "seasonYear": 2027},
            {"id": 2, "status": "RELEASING", "seasonYear": 2024},
        ]

        candidates = eligible_anime_candidates(recent, upcoming)

        self.assertEqual([anime["id"] for anime in candidates], [2, 3])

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
        self.assertEqual(result.count("<p><!--more--></p>"), 1)
        self.assertEqual(result.count("<hr />"), 1)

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
        self.assertIn("<td>Episode 1</td>", result)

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

    def test_live_labels_update_even_if_full_tracker_updates_are_disabled(self):
        with patch("src.automation.config.AUTO_UPDATE_LIVE_POSTS", False):
            self.assertTrue(
                should_update_live_post(
                    "<p>Existing tracker</p>",
                    "<p>Existing tracker</p>",
                    ["Anime", "Ongoing"],
                    ["Anime", "Completed"],
                )
            )
            self.assertFalse(
                should_update_live_post(
                    "<p>Existing tracker</p>",
                    "<p>Existing tracker</p>",
                    ["Anime", "Ongoing"],
                    ["Anime", "Ongoing"],
                )
            )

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

    def test_seo_details_are_replaced_instead_of_duplicated(self):
        article = {
            "title": "Sample Anime",
            "content": (
                "<h2>Anime Overview</h2><p>Overview</p>"
                '<div class="adw-seo-details"><h2>SEO Details</h2>'
                "<p>Old SEO box</p></div>"
            ),
            "labels": ["Anime"],
            "search_description": "Sample anime details.",
        }

        result = add_seo_details(article, {"title": "Sample Anime"})

        self.assertEqual(result.count('class="adw-seo-details"'), 1)
        self.assertNotIn("Old SEO box", result)

    def test_article_formatter_builds_all_sections_and_overview_fields(self):
        anime = {
            "title": "Sample Anime",
            "titles": {"english": "Sample Anime", "native": "サンプル"},
            "author": "Sample Creator",
            "studio": "Sample Studio",
            "start_date": {"year": 2025, "month": 4},
            "end_date": {"year": 2025, "month": 9},
            "episodes": 12,
            "genres": ["Fantasy"],
        }
        source = (
            "<h2>Anime Overview</h2><p>A useful overview.</p>"
            "<p><!--more--></p><h2>Introduction</h2>"
            "<p>Intro content with an stray marker <!--more-->.</p>"
            "<h2>Where to Watch</h2><p>Streaming info.</p>"
        )

        result = format_article_sections(source, anime)

        for heading in (
            "Anime Overview",
            "Introduction",
            "Story Overview",
            "Main Characters",
            "Voice Actors and Cast",
            "Animation and Visual Style",
            "Episode Release Schedule",
            "Screenshot / Visual Gallery",
            "Dub Status",
            "Streaming",
            "Upcoming Episodes and Future Projects",
            "Ratings and Review",
            "Fan Reaction and Commentary Review",
            "Final Thoughts",
            "FAQs",
        ):
            self.assertIn(heading, result)

        for value in ("Sample Creator", "Sample Studio", "April 2025", "<strong>Episodes:</strong> 12"):
            self.assertIn(value, result)
        self.assertIn("<h2>❄️ Anime Overview</h2>", result)
        self.assertIn('class="adw-anime-overview"', result)
        self.assertIn("class=\"adw-platform-reviews\"", result)
        self.assertIn("📊 AnimeDex World Review and Rating", result)
        self.assertEqual(result.count("<!--more-->"), 1)
        self.assertLess(
            result.index("Episode Release Schedule"),
            result.index("Screenshot / Visual Gallery"),
        )
        self.assertEqual(result.count("<!--more-->"), 1)
        self.assertGreater(result.count("<hr />"), 1)
        self.assertNotIn(
            "<p><!--more--></p><h2>💧 Anime Overview</h2>",
            result,
        )

    def test_platform_review_snapshot_only_uses_supplied_source_data(self):
        anime = {
            "title": "Sample Anime",
            "platform_reviews": {
                "AniList": {
                    "score": 81,
                    "review_count": 24,
                    "sample_count": 5,
                    "sample_average": 80.4,
                    "url": "https://anilist.co/anime/1",
                },
                "Crunchyroll": {
                    "status": "No public review feed available",
                },
                "TMDB": {
                    "status": "TMDB_API_KEY is not configured",
                },
            },
        }

        result = format_article_sections(
            "<h2>Ratings and Review</h2><p>Editorial perspective.</p>",
            anime,
        )

        self.assertIn("81/100", result)
        self.assertIn("24 user reviews", result)
        self.assertIn("No public review feed available", result)
        self.assertIn("TMDB_API_KEY is not configured", result)
        self.assertNotIn("8.5/10", result)

    def test_build_anime_data_includes_detailed_overview_fields(self):
        from src.automation import build_anime_data

        anime = {
            "id": 123,
            "title": {
                "english": "Sample Season 2",
                "romaji": "Sample 2",
                "native": "サンプル2",
            },
            "status": "RELEASING",
            "season": "FALL",
            "seasonYear": 2026,
            "episodes": 12,
            "source": "LIGHT_NOVEL",
            "genres": ["Action", "Fantasy"],
            "studios": {"nodes": [{"name": "Season Two Studio"}]},
            "staff": {"edges": [
                {
                    "role": "Original Creator",
                    "node": {"name": {"full": "Creator Name"}},
                },
                {
                    "role": "Director",
                    "node": {"name": {"full": "Director Name"}},
                },
            ]},
            "relations": {"edges": [
                {
                    "relationType": "PREQUEL",
                    "node": {
                        "title": {"english": "Sample Season 1"},
                        "episodes": 13,
                        "studios": {"nodes": [{"name": "First Studio"}]},
                    },
                },
            ]},
        }

        data = build_anime_data(anime)
        fields = dict(data["overview_fields"])

        self.assertEqual(fields["Original Author"], "Creator Name")
        self.assertEqual(fields["Director"], "Director Name")
        self.assertEqual(fields["Animation Studio (Original Season)"], "Sample Season 1: First Studio")
        self.assertEqual(fields["Original Season Title"], "Sample Season 1")
        self.assertEqual(fields["Original Season Episodes"], "13")
        self.assertEqual(fields["Current Season Status"], "Currently Airing")
        self.assertEqual(fields["Original Source"], "Light novel")

    def test_thumbnail_cache_key_bypasses_legacy_thumbnail_urls(self):
        legacy_cache = {"7": "https://cloudinary.example/old.jpg"}

        self.assertNotIn(thumbnail_cache_key("7"), legacy_cache)

    def test_featured_image_replaces_legacy_header_image(self):
        source = (
            '<div class="separator"><img src="old.jpg" /></div>'
            "<h2>Anime Overview</h2><p>Overview</p>"
        )

        result = add_featured_image(
            source,
            "Sample Anime",
            "https://cloudinary.example/new.jpg",
        )

        self.assertNotIn("old.jpg", result)
        self.assertIn('src="https://cloudinary.example/new.jpg"', result)
        self.assertEqual(result.count("adw-featured-image"), 1)

    def test_existing_draft_title_with_generated_suffix_is_matched(self):
        index = {
            "trinity blood complete anime overview characters story guide": [
                {"id": "draft-1", "title": "Trinity Blood: Complete Anime Overview"}
            ],
            "trinity blood stampede": [
                {"id": "different-series", "title": "Trinity Blood Stampede"}
            ],
        }

        matches = find_matching_posts(
            index,
            {
                "title": "Trinity Blood",
                "titles": {"english": "Trinity Blood"},
            },
        )

        self.assertEqual([post["id"] for post in matches], ["draft-1"])

    def test_old_draft_needs_format_migration(self):
        self.assertTrue(
            needs_article_migration(
                '<div class="separator"><img src="old.jpg" /></div>'
                "<h2>Anime Overview</h2><p>Overview</p>"
                "<hr><h2>Introduction</h2><p>Story</p>"
            )
        )

    def test_episode_before_overview_triggers_format_migration(self):
        broken = (
            '<div class="adw-featured-image"><img src="cover.jpg" /></div>'
            "<h2>Episode Release Schedule</h2><p><!--more--></p>"
            "<h2>Anime Overview</h2><hr />"
            '<div class="adw-seo-details"><h2>SEO Details</h2></div>'
        )

        self.assertTrue(needs_article_migration(broken))

    def test_formatted_article_uses_one_blogger_jump_break(self):
        article = {
            "title": "Sample Anime",
            "content": "<h2>Anime Overview</h2><p>Overview.</p>",
            "labels": ["Anime"],
            "search_description": "Sample anime details.",
        }
        anime = {"title": "Sample Anime"}
        article["content"] = format_article_sections(article["content"], anime)
        article["content"] = add_featured_image(
            article["content"],
            "Sample Anime",
            "https://cloudinary.example/sample.jpg",
        )
        article["content"] = add_seo_details(article, anime)

        self.assertEqual(article["content"].count("<!--more-->"), 1)
        self.assertFalse(needs_article_migration(article["content"]))


if __name__ == "__main__":
    unittest.main()
