import unittest
from unittest.mock import Mock, patch

from src import writer


class WriterTests(unittest.TestCase):
    def test_prompt_requires_subjective_editorial_scores_and_source_data(self):
        self.assertIn("Overall Editorial Rating", writer.SYSTEM)
        self.assertIn("Crunchyroll", writer.SYSTEM)
        self.assertIn("do not guess", writer.SYSTEM)
        self.assertIn("1,800–2,600 words", writer.SYSTEM)

    def test_editorial_overall_score_is_recalculated_from_categories(self):
        content = (
            '<table class="adw-editorial-rating"><tbody>'
            "<tr><th>Story</th><td>8.0/10</td></tr>"
            "<tr><th>Characters</th><td>8.2/10</td></tr>"
            "<tr><th>Production</th><td>7.8/10</td></tr>"
            "<tr><th>Romance</th><td>8.1/10</td></tr>"
            "<tr><th>Revenge Plot</th><td>8.5/10</td></tr>"
            "<tr><th>Overall Editorial Rating</th><td>9.9/10</td></tr>"
            "</tbody></table>"
        )

        result = writer.correct_editorial_average(content)

        self.assertIn(
            "<th>Overall Editorial Rating</th><td>8.1/10</td>",
            result,
        )

    def test_504_is_detected_as_temporary_error(self):
        error = RuntimeError(
            "504 DEADLINE_EXCEEDED: Deadline expired before operation could complete."
        )
        self.assertTrue(writer.is_temporary_error(error))

    def test_non_temporary_error_is_not_retried(self):
        error = RuntimeError("400 INVALID_ARGUMENT")
        self.assertFalse(writer.is_temporary_error(error))

    def test_timeout_exception_is_temporary(self):
        self.assertTrue(writer.is_temporary_error(TimeoutError("timed out")))

    @patch("src.writer.time.sleep")
    @patch("src.writer.genai.Client")
    @patch("src.writer.config.GEMINI_API_KEY", "test-key")
    def test_504_raises_typed_error_after_retries(
        self,
        client_class,
        sleep,
    ):
        client = client_class.return_value
        before_request = Mock()
        client.models.generate_content.side_effect = RuntimeError(
            "504 DEADLINE_EXCEEDED"
        )

        with self.assertRaises(writer.GeminiTransientError):
            writer.generate_article(
                {"anilist_id": 123, "title": "Test"},
                before_request=before_request,
            )

        self.assertEqual(client.models.generate_content.call_count, 3)
        self.assertEqual(before_request.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [10, 20])


if __name__ == "__main__":
    unittest.main()
