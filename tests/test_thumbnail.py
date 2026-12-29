import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.thumbnail import make_thumbnail


class ThumbnailTests(unittest.TestCase):
    @patch("src.thumbnail._download_cover")
    def test_thumbnail_uses_cover_image_in_left_panel(self, download_cover):
        download_cover.return_value = Image.new("RGB", (300, 500), "red")

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "thumbnail.jpg"
            make_thumbnail(
                "Sample Anime",
                "RELEASING",
                "FALL 2026",
                "Sample Studio",
                str(output),
                "https://s4.anilist.co/file/cover.jpg",
            )

            with Image.open(output) as thumbnail:
                self.assertEqual(thumbnail.size, (1200, 630))
                red, green, blue = thumbnail.getpixel((200, 300))
                self.assertGreater(red, 180)
                self.assertLess(green, 80)
                self.assertLess(blue, 80)


if __name__ == "__main__":
    unittest.main()
