
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import hashlib
import requests
from urllib.parse import urlparse

W, H = 1200, 630


def _font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",

        "C:/Windows/Fonts/arialbd.ttf"
        if bold else
        "C:/Windows/Fonts/arial.ttf",
    ]

    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass

    return ImageFont.load_default()


def _download_cover(cover_url):
    if not cover_url:
        return None

    parsed = urlparse(cover_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(".anilist.co")
    ):
        print("[THUMBNAIL] Ignoring a non-AniList cover URL.")
        return None

    try:
        with requests.get(
            cover_url,
            stream=True,
            timeout=30,
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")

            if not content_type.lower().startswith("image/"):
                print("[THUMBNAIL] AniList cover URL did not return an image.")
                return None

            image_data = bytearray()
            for chunk in response.iter_content(chunk_size=64 * 1024):
                image_data.extend(chunk)
                if len(image_data) > 8 * 1024 * 1024:
                    print("[THUMBNAIL] AniList cover image exceeds 8 MB.")
                    return None

        with Image.open(BytesIO(image_data)) as cover:
            cover.load()
            return cover.convert("RGB")

    except (requests.RequestException, OSError, ValueError) as error:
        print("[THUMBNAIL] Could not download AniList cover:", error)
        return None


def make_thumbnail(title, status, season, studio, output, cover_url=""):

    seed = int(
        hashlib.sha256(
            (title + status).encode()
        ).hexdigest()[:8],
        16,
    )

    img = Image.new("RGB", (W, H))
    px = img.load()

    for y in range(H):
        for x in range(W):
            glow = max(
                0,
                1 - (
                    ((x - 850) ** 2 / (620 ** 2))
                    + ((y - 160) ** 2 / (430 ** 2))
                ) ** 0.5,
            )

            px[x, y] = (
                int(7 + 20 * glow),
                int(13 + 55 * glow),
                int(30 + 105 * glow),
            )

    cover = _download_cover(cover_url)
    cover_width = 420

    if cover:
        from PIL import ImageOps

        img.paste(
            ImageOps.fit(cover, (cover_width, H)),
            (0, 0),
        )

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_overlay = ImageDraw.Draw(overlay)

    draw_overlay.polygon(
        [(cover_width, 0), (W, 0), (W, H), (cover_width, H)],
        fill=(4, 8, 20, 160),
    )

    for i in range(7):
        x = cover_width + (seed % 250) + i * 110

        draw_overlay.line(
            (x, 0, x - 180, H),
            fill=(65, 180, 255, 35),
            width=3,
        )

    img = Image.alpha_composite(
        img.convert("RGBA"),
        overlay,
    ).convert("RGB")

    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        (cover_width + 48, 48, cover_width + 340, 105),
        radius=18,
        fill=(20, 135, 190),
    )

    draw.text(
        (cover_width + 68, 61),
        status.upper()[:22],
        font=_font(24, True),
        fill="white",
    )

    title = " ".join(title.split())
    words = title.split()
    lines = []
    current = ""
    title_font = _font(48, True)
    available_width = W - cover_width - 92

    for word in words:
        test = (current + " " + word).strip()

        if (
            draw.textbbox(
                (0, 0),
                test,
                font=title_font,
            )[2] > available_width
            and current
        ):
            lines.append(current)
            current = word
        else:
            current = test

    if current:
        lines.append(current)

    y = 155

    for line in lines[:4]:
        draw.text(
            (cover_width + 48, y),
            line,
            font=title_font,
            fill=(248, 250, 255),
            stroke_width=1,
            stroke_fill=(0, 0, 0),
        )

        y += 64

    draw.text(
        (cover_width + 50, 445),
        f"{season or 'Season TBA'}",
        font=_font(25),
        fill=(170, 205, 230),
    )

    draw.text(
        (cover_width + 50, 485),
        f"Studio: {studio or 'TBA'}",
        font=_font(23),
        fill=(170, 205, 230),
    )

    draw.rounded_rectangle(
        (cover_width + 48, 540, cover_width + 430, 592),
        radius=14,
        fill=(7, 18, 38),
        outline=(70, 180, 240),
        width=2,
    )

    draw.text(
        (cover_width + 68, 551),
        "ANIMEDEX WORLD",
        font=_font(26, True),
        fill=(100, 215, 255),
    )

    Path(output).parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    img.save(
        output,
        "JPEG",
        quality=90,
        optimize=True,
    )

    return str(output)


def upload_to_cloudinary(image_path):
    from . import config

    cloud_name = config.CLOUDINARY_CLOUD_NAME
    upload_preset = config.CLOUDINARY_UPLOAD_PRESET

    if not cloud_name:
        print("[CLOUDINARY] Cloud name is missing.")
        return ""

    if not upload_preset:
        print("[CLOUDINARY] Upload preset is missing.")
        return ""

    url = (
        "https://api.cloudinary.com/v1_1/"
        f"{cloud_name}/image/upload"
    )

    try:
        with open(image_path, "rb") as image_file:
            response = requests.post(
                url,
                data={
                    "upload_preset": upload_preset,
                },
                files={
                    "file": image_file,
                },
                timeout=60,
            )

        response.raise_for_status()

        result = response.json()
        image_url = result.get("secure_url", "")

        if not image_url:
            print("[CLOUDINARY] Upload URL missing.")
            return ""

        print(
            "[CLOUDINARY] Thumbnail uploaded successfully."
        )

        return image_url

    except requests.RequestException as error:
        print(
            "[CLOUDINARY] Upload request failed:",
            str(error),
        )
        return ""

    except (OSError, ValueError) as error:
        print(
            "[CLOUDINARY] File or response error:",
            str(error),
        )
        return ""
