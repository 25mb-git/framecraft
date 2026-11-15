"""Explicit online setup only. Inference never invokes this script."""

from pathlib import Path
from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parents[1]
MODELS = [
    (
        "dgrauet/ltx-2.3-mlx-q4",
        "f306259444116d71927188af2fbbf7fdc1a8089a",
        "ltx-2.3-q4",
        [
            "*.json",
            "LICENSE",
            "transformer-distilled-1.1.safetensors",
            "connector.safetensors",
            "audio_vae.safetensors",
            "vae_decoder.safetensors",
            "vae_encoder.safetensors",
            "vocoder.safetensors",
            "spatial_upscaler_x2_v1_1.safetensors",
        ],
    ),
    (
        "mlx-community/gemma-3-12b-it-4bit",
        "86cc6a8dedbc456dd0e4af01a9d09f396f77e558",
        "gemma-3-12b-4bit",
        ["*.json", "*.model", "*.safetensors"],
    ),
    (
        "mlx-community/Kokoro-82M-bf16",
        "a71e4d38b236d968966a2002c4c895dbd12b1c3c",
        "kokoro",
        ["*.json", "*.safetensors", "voices/*.safetensors"],
    ),
]

if __name__ == "__main__":
    for repo, revision, directory, patterns in MODELS:
        print(f"Downloading {repo} at {revision}", flush=True)
        snapshot_download(
            repo_id=repo,
            revision=revision,
            local_dir=ROOT / "models" / directory,
            allow_patterns=patterns,
        )
    print("All model downloads complete. Run .venv/bin/streamlit run app.py")
