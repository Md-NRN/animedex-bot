
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import hashlib
import requests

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


def make_thumbnail(title, status, season, studio, output):
    # Original abstract artwork only.
    # No copied anime key visuals or character art.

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

    overlay = Image.new(
        "RGBA",
        (W, H),
        (0, 0, 0, 0),
    )

    draw_overlay = ImageDraw.Draw(overlay)

    draw_overlay.polygon(
        [(0, 0), (760, 0), (520, H), (0, H)],
        fill=(4, 8, 20, 135),
    )

    for i in range(7):
        x = (seed % 700) + i * 110

        draw_overlay.line(
            (x, 0, x - 260, H),
            fill=(65, 180, 255, 35),
            width=3,
        )

    img = Image.alpha_composite(
        img.convert("RGBA"),
        overlay,
    ).convert("RGB")

    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        (58, 55, 345, 112),
        radius=18,
        fill=(20, 135, 190),
    )

    draw.text(
        (80, 68),
        status.upper()[:22],
        font=_font(24, True),
        fill="white",
    )

    title = " ".join(title.split())

    words = title.split()
    lines = []
    current = ""

    for word in words:
        test = (current + " " + word).strip()

        if (
            draw.textbbox(
                (0, 0),
                test,
                font=_font(58, True),
            )[2] > 760
            and current
        ):
            lines.append(current)
            current = word
        else:
            current = test

    if current:
        lines.append(current)

    y = 175

    for line in lines[:3]:
        draw.text(
            (62, y),
            line,
            font=_font(58, True),
            fill=(248, 250, 255),
            stroke_width=1,
            stroke_fill=(0, 0, 0),
        )

        y += 76

    draw.text(
        (65, 430),
        f"{season}  •  {studio or 'STUDIO TBA'}",
        font=_font(25),
        fill=(170, 205, 230),
    )

    draw.rounded_rectangle(
        (62, 530, 445, 585),
        radius=14,
        fill=(7, 18, 38),
        outline=(70, 180, 240),
        width=2,
    )

    draw.text(
        (84, 543),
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
