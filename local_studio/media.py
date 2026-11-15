"""Decode uploads safely and validate real media before publishing it."""

from io import BytesIO
import json
from pathlib import Path
import subprocess
import warnings
from PIL import Image, ImageOps


def save_reference(data: bytes, destination: Path):
    if not data or len(data) > 20 * 1024 * 1024:
        raise ValueError("Upload an image smaller than 20 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format not in {"PNG", "JPEG", "WEBP"}:
                    raise ValueError("Use a PNG, JPEG, or WebP image.")
                if image.width * image.height > 25_000_000:
                    raise ValueError("Use an image with at most 25 million pixels.")
                image = ImageOps.exif_transpose(image).convert("RGBA")
                background = Image.new("RGBA", image.size, "white")
                background.alpha_composite(image)
                image = background.convert("RGB")
                image.thumbnail((2048, 2048))
                image.save(destination, "PNG")
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError(
            "This image could not be decoded. Try another PNG, JPEG, or WebP."
        ) from error


def probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def duration(path):
    return float(probe(path)["format"]["duration"])


def validate_video(path, settings, audio=False):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("The model did not produce a video. See the render log.")
    metadata = probe(path)
    streams = metadata["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    if not video or video["width"] != settings.width or video["height"] != settings.height:
        raise ValueError("The generated video has an unexpected canvas.")
    if abs(float(metadata["format"]["duration"]) - settings.seconds) > 0.15:
        raise ValueError("The generated video has an unexpected duration.")
    if audio and not any(s["codec_type"] == "audio" for s in streams):
        raise ValueError("Narration is missing from the assembled video.")
    return metadata


def mux_command(video, audio, output, seconds):
    return [
        "ffmpeg",
        "-y",
        "-v",
        "warning",
        "-i",
        str(video),
        "-i",
        str(audio),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-af",
        "apad",
        "-t",
        str(seconds),
        "-movflags",
        "+faststart",
        str(output),
    ]
