# Local Storytelling Studio

An independent, fully local successor to the original storytelling app. Upload a character, drawing, or photograph, describe a movement, and render a genuine AI video on an Apple silicon Mac. Optional English narration uses the exact words you enter. No Gemini, OpenAI, API keys, hosted inference, or per-generation fees.

## Run

```bash
cd ~/Desktop/ai_storytelling_local
./scripts/run.sh
```

Open http://127.0.0.1:8503. You can also double-click `Launch Studio.command` in Finder. Stop the server with Control-C. The original `ai_storytelling_m1` project is unchanged. The server listens only on this Mac and Streamlit usage telemetry is disabled.

## Create a film

1. Upload a PNG, JPEG, or WebP (maximum 20 MB and 25 million pixels). Transparent regions become white. Images are normalized and stored with a safe filename, without upload metadata.
2. Describe one clear action and camera direction. A single subject and restrained movement are good starting points. The model fits the reference image to the selected canvas; match your reference aspect ratio to avoid changes in framing.
3. Choose a 2, 3, or 4 second clip at 24 fps and landscape 512×320 or portrait 320×512. Exact durations are 49/24, 73/24, or 97/24 seconds because LTX requires 8k+1 frames.
4. Optionally enter a few words of narration and preview a Kokoro voice. The explicit macOS alternative uses the installed default system voice; the Kokoro voice selector does not apply to it. Voiceover is separate from character mouth movement; lip-sync is not included.
5. Select **Animate on this Mac**. Speech renders first and its measured duration must fit the clip. Overlong speech produces a clear error before video inference; it is never silently truncated. Shorter speech is padded with silence while video continues.

One job (including voice previews) runs at a time across app sessions. Cancel stops the current worker process group. Outputs, errors, logs, voice previews, and settings persist in `outputs/`. Your films provides playback and MP4/settings downloads. Failed or interrupted jobs retain diagnostics; start a new render to retry. Closing a browser tab does not cancel a render; use Cancel in the app. Leave the server running while it finishes.

## First-time setup

Requires Apple silicon, macOS, Python **3.12**, FFmpeg, roughly 29 GB of downloaded model weights, and at least 40 GB free disk space. This configuration was tested on an M4 Pro Mac with 24 GB unified memory. Close memory-heavy apps while rendering. MLX needs the native Apple silicon Python interpreter.

```bash
brew install python@3.12 ffmpeg
./scripts/setup.sh
.venv/bin/python scripts/download_models.py
./scripts/run.sh
```

Setup requires internet to install packages and download pinned model revisions. Inference passes only absolute local model paths, with `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and telemetry disabled. The English pronunciation package and selected voice are checked before Kokoro loads, preventing its missing-language auto-download path. No cloud fallback exists. macOS speech uses voices already installed on your Mac. Neither the app nor its workers loads the original project's `.env`.

Model downloads are intentionally a separate command, never a button that silently downloads many gigabytes. Setup is resumable through the Hugging Face downloader. The Setup & models tab checks required files and tools; it is not a benchmark or integrity guarantee.

## Model choice and measured performance

Research date: November 15, 2026. The selected implementation is [LTX-2-MLX](https://github.com/dgrauet/ltx-2-mlx), pinned at `747b30ef10e92a011e85b2aa0f6c4ee86ced5218`. Its distilled image-to-video pipeline is the practical route to native Apple silicon inference here. The model is **LTX 2.3 distilled Q4**, with a **Gemma 3 12B 4-bit text encoder**. Gemma runs locally and is unrelated to using a Gemini API. The runtime streams weights in low-memory mode, runs text encoding separately, disables generated audio, and caps the VAE decode budget at 6 GB.

A real offline benchmark on this M4 Pro / 24 GB Mac produced **73 frames, 512×320, 24 fps in 94.26 seconds**, including model loading. Peak process RSS was 3.99 GiB; the runtime reported Metal peak memory of 6.76 GB. The run used an OS network-deny sandbox as well as offline environment settings. A local Kokoro test took 5.56 seconds to produce 2.675 seconds of narration. These are measurements of one reference/prompt, not promised render times. Other canvas sizes, prompts, memory pressure, and cold caches can change performance.

The benchmark showed real generated movement but imperfect prompt adherence and changing details. Short local clips are a starting point, not guaranteed character consistency or production-quality animation. High-resolution generation, lip-sync, long films, and scene stitching are outside this first local version. There is no slideshow or pan/zoom substitute when AI inference fails.

[Wan 2.2](https://github.com/Wan-Video/Wan2.2) is a strong alternative but its published 5B workflow targets CUDA and 24 GB GPU VRAM; that is not equivalent to 24 GB shared Mac memory. [LTX-Video](https://github.com/Lightricks/LTX-Video) offers smaller older models, but the native MLX LTX 2.3 path was validated on this specific machine. [MLX Audio](https://github.com/Neywa-Labs/mlx-audio) and [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) provide a small local narration model; keeping speech in a subprocess releases its memory before video inference.

Models and their terms:

- [LTX 2.3 Q4 model card / license](https://huggingface.co/dgrauet/ltx-2.3-mlx-q4), revision `f306259444116d71927188af2fbbf7fdc1a8089a`.
- [Gemma 3 12B 4-bit model card / terms](https://huggingface.co/mlx-community/gemma-3-12b-it-4bit), revision `86cc6a8dedbc456dd0e4af01a9d09f396f77e558`.
- [Kokoro MLX model card / license](https://huggingface.co/mlx-community/Kokoro-82M-bf16), revision `a71e4d38b236d968966a2002c4c895dbd12b1c3c`.

## Development and checks

UI in `app.py`; bounded settings/offline CLI construction in `local_studio/config.py`; job lifecycle in `jobs.py`; upload/media validation in `media.py`; one-shot speech inference in `speech.py`. Tests use temporary files and fake workers so they do not download weights or compete for GPU memory.

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q app.py local_studio scripts
```

No formatter or type checker is required by this repository. Optional lint/format uses Ruff settings in `pyproject.toml`. Models, virtual environments, benchmarks, and user outputs are excluded from git.
