"""Local paths and explicit, bounded generation settings."""

from dataclasses import asdict, dataclass
from pathlib import Path
import importlib.util
import os
import shutil

ROOT = Path(__file__).resolve().parents[1]
VOICES = {"Heart · warm": "af_heart", "Bella · bright": "af_bella", "Michael · calm": "am_michael"}
FRAMES = {
    "Quick study · 2 seconds": 49,
    "Short scene · 3 seconds": 73,
    "Longer beat · 4 seconds": 97,
}
SIZES = {"Landscape · 16:10": (512, 320), "Portrait · 10:16": (320, 512)}


@dataclass(frozen=True)
class Settings:
    prompt: str
    narration: str = ""
    frames: int = 73
    width: int = 512
    height: int = 320
    seed: int = 42
    voice: str = "af_heart"
    speech: str = "kokoro"

    @property
    def seconds(self):
        return self.frames / 24

    def validate(self):
        if not self.prompt.strip() or len(self.prompt) > 4000:
            raise ValueError("Describe the movement in 1–4,000 characters.")
        if len(self.narration) > 500:
            raise ValueError(
                "Keep narration under 500 characters; short clips need a short phrase."
            )
        if self.frames not in FRAMES.values() or (self.width, self.height) not in SIZES.values():
            raise ValueError("Choose a supported duration and canvas.")
        if self.voice not in VOICES.values() or self.speech not in {"kokoro", "macos"}:
            raise ValueError("Choose a supported local voice.")
        if not 0 <= self.seed <= 2147483647:
            raise ValueError("Seed must be between 0 and 2147483647.")
        return asdict(self)


def offline_env():
    return {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "DO_NOT_TRACK": "1",
        "PYTHONUNBUFFERED": "1",
        "LTX2_VAE_DECODE_BUDGET_GB": "6",
    }


def diagnostics(root=ROOT, speech="kokoro", voice="af_heart", video=True):
    checks = {}
    checks["FFmpeg"] = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    if video:
        checks["LTX runtime"] = (root / ".venv/bin/ltx-2-mlx").is_file()
        for name, folder, files in [
            (
                "LTX 2.3 weights",
                "ltx-2.3-q4",
                [
                    "config.json",
                    "embedded_config.json",
                    "transformer-distilled-1.1.safetensors",
                    "vae_encoder.safetensors",
                    "vae_decoder.safetensors",
                    "connector.safetensors",
                    "spatial_upscaler_x2_v1_1.safetensors",
                    "spatial_upscaler_x2_v1_1_config.json",
                ],
            ),
            (
                "Gemma text encoder",
                "gemma-3-12b-4bit",
                [
                    "config.json",
                    "tokenizer.json",
                    "model.safetensors.index.json",
                    "model-00001-of-00002.safetensors",
                    "model-00002-of-00002.safetensors",
                ],
            ),
        ]:
            directory = root / "models" / folder
            checks[name] = all((directory / f).is_file() for f in files) and any(
                directory.glob("*.safetensors")
            )
    if speech == "kokoro":
        folder = root / "models/kokoro"
        checks["Kokoro voice weights"] = (
            (folder / "config.json").is_file()
            and any(folder.glob("*.safetensors"))
            and (folder / "voices" / f"{voice}.safetensors").is_file()
        )
        checks["English pronunciation data"] = (
            importlib.util.find_spec("en_core_web_sm") is not None
        )
    elif speech == "macos":
        checks["macOS speech"] = bool(shutil.which("say"))
    return checks


def video_command(settings, directory, root=ROOT):
    settings.validate()
    return [
        str(root / ".venv/bin/ltx-2-mlx"),
        "generate",
        "--distilled",
        "--low-ram",
        "--no-audio",
        "--model",
        str((root / "models/ltx-2.3-q4").resolve()),
        "--gemma",
        str((root / "models/gemma-3-12b-4bit").resolve()),
        "--image",
        str((directory / "reference.png").resolve()),
        "0",
        "1",
        "--prompt",
        settings.prompt,
        "--frames",
        str(settings.frames),
        "--width",
        str(settings.width),
        "--height",
        str(settings.height),
        "--frame-rate",
        "24",
        "--seed",
        str(settings.seed),
        "--output",
        str((directory / "motion.mp4").resolve()),
    ]
