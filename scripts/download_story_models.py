"""Explicit online installation; never called by an inference worker."""

import hashlib
from pathlib import Path
import urllib.request
from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parents[1]
MODELS = [
    (
        "mflux-community/flux2-klein-4b-mflux-q4",
        "794cd159538149ad9830848508c31f0ea7088e58",
        "flux2-klein-4b-q4",
    ),
    (
        "mlx-community/Qwen3-4B-Instruct-2507-4bit",
        "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b",
        "story-planner",
    ),
]

if __name__ == "__main__":
    for repo, revision, folder in MODELS:
        snapshot_download(repo_id=repo, revision=revision, local_dir=ROOT / "models" / folder)
    destination = ROOT / "models/extraction/u2net.onnx"
    destination.parent.mkdir(parents=True, exist_ok=True)
    checksum = "60024c5c889badc19c04ad937298a77b"
    if not destination.exists() or hashlib.md5(destination.read_bytes()).hexdigest() != checksum:
        temporary = destination.with_suffix(".download")
        with (
            urllib.request.urlopen(
                "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx",
                timeout=120,
            ) as response,
            temporary.open("wb") as output,
        ):
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        if hashlib.md5(temporary.read_bytes()).hexdigest() != checksum:
            raise RuntimeError(
                "Extraction weight checksum mismatch. Run the download command again."
            )
        temporary.replace(destination)
    print("Story models ready. Launch ./scripts/run.sh and open Story film.")
