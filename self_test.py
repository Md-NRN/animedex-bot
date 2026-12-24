
from pathlib import Path
from src.thumbnail import make_thumbnail

# Create output folder if it does not exist
Path("output").mkdir(parents=True, exist_ok=True)

# Test thumbnail generation
p = make_thumbnail(
    "Sample Anime Season 2",
    "Upcoming",
    "Winter 2027",
    "Studio TBA",
    "output/self-test.jpg"
)

assert Path(p).exists(), "Thumbnail generation failed!"

print("Self-test passed: thumbnail generator works.")
