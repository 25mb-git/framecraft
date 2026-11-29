"""Bounded image conversion worker; raw visitor uploads remain in memory only."""

from io import BytesIO
import sys
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

MAX_UPLOAD = 20 * 1024 * 1024
MAX_PIXELS = 50_000_000


def prepare(data):
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("Choose a photo smaller than 20 MB.")
    register_heif_opener(thumbnails=False)
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(BytesIO(data)) as image:
        if image.format not in {"PNG", "JPEG", "WEBP", "HEIF"}:
            raise ValueError(
                "Choose an iPhone HEIC/HEIF, PNG, JPG, or WebP photo. RAW files and videos are not supported."
            )
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("Choose a photo with at most 50 million pixels.")
        image = ImageOps.exif_transpose(image)
        image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        # Copy pixels into a fresh image: no EXIF, GPS, profiles, thumbnails or comments.
        clean = Image.new("RGB", image.size, "white")
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            rgba = image.convert("RGBA")
            clean.paste(rgba, mask=rgba.getchannel("A"))
        else:
            clean.paste(image.convert("RGB"))
        while True:
            output = BytesIO()
            clean.save(output, "PNG")
            if output.tell() <= 2 * 1024 * 1024:
                return output.getvalue()
            clean.thumbnail((int(clean.width * 0.8), int(clean.height * 0.8)))


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(prepare(sys.stdin.buffer.read(MAX_UPLOAD + 1)))
    except Exception:
        # Do not print parser diagnostics or image metadata to server logs.
        sys.exit(1)
