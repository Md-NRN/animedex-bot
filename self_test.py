from src.thumbnail import make_thumbnail
from pathlib import Path
p = make_thumbnail("Sample Anime Season 2", "Upcoming", "Winter 2027", "Studio TBA", "output/self-test.jpg")
assert Path(p).exists()
print("Self-test passed: thumbnail generator works.")
