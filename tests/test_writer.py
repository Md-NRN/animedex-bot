import unittest
from unittest.mock import Mock, patch

from src import writer


class WriterTests(unittest.TestCase):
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
