# Local Storytelling Studio

An independent, fully local successor to the original storytelling app. Upload a character, drawing, or photograph, describe a movement, and render a genuine AI video on an Apple silicon Mac. Optional English narration uses the exact words you enter. No Gemini, OpenAI, API keys, hosted inference, or per-generation fees.

## Run

```bash
cd ~/Desktop/ai_storytelling_local
./scripts/run.sh
```

Open http://127.0.0.1:8503. You can also double-click `Launch Studio.command` in Finder. Stop the server with Control-C. The original `ai_storytelling_m1` project is unchanged. The server listens only on this Mac and Streamlit usage telemetry is disabled.

## Create a new scene from your characters

The first tab, **New scene**, changes the setting and action before animation. It is the right workflow for “these Smiski eating sushi in Tokyo.” **Original photo animation** is a separate mode that animates the uploaded photograph and generally keeps its original background.

1. Upload **1–4 character photos or drawings**. Choose **One character · multiple views** or **A group · keep everyone**. For a group, enter the requested character count and describe distinguishing features (for example, one cap and two bald heads). Count and identity are conditioning instructions, not guaranteed recognition.
2. Inspect each crop preview. The horizontal and vertical sliders select a normalized rectangle; a crop must retain at least 16 pixels in both dimensions. To isolate one person or figurine in a group photo, crop around that individual. Originals are preserved separately from cropped references.
3. Optionally upload **up to two setting photos** of places or objects. Enter the new setting/action and optional exact narration. All selected references are used: at most four character plus two setting images, each normalized to at most 512×512 for conditioning memory.
4. Select **Extract & prepare references**. Local background removal runs by default. Inspect the original crops and transparent extractions, then explicitly accept extracted characters or original crops if the extraction lost details. Failed extraction is shown clearly; it never silently switches to originals. Extraction removes backgrounds; it does not separate or identify individual characters automatically.
5. Select **Preview new scene**. FLUX generates an actual new scene, using reference identity while disregarding the old background, staging, and pose. Review the resulting characters, setting, and action. Change direction or variation seed and preview again if necessary.
6. Select **Animate this approved preview**. LTX receives that exact scene image; it does not generate another replacement image. Animation is blocked until the current preview is explicitly approved. Changed settings or reference assets invalidate approval and hide stale results.

New scenes are durable one-scene drafts in `stories/`, with their source/cropped/extracted references in `assets/cast/`. Reopen them from **Saved new scenes**. They are kept separate from the multi-scene Story film selector, which cannot bypass preview approval. Existing photos, clips, and story films remain unchanged.

A real local test using the supplied three-Smiski photograph produced a new sushi-counter image with three recognizable yellow-green figures in new eating poses. Normalizing the reference to 512 pixels reduced that four-step image-generation test to 10.3 seconds, with a reported MLX peak of 3.52 GB. This measures one image's generation steps, excluding loading; it does not guarantee every prompt will preserve character count or appearance.

## Animate the original photo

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

The benchmark showed real generated movement but imperfect prompt adherence and changing details. Short local clips are a starting point, not guaranteed character consistency or production-quality animation. High-resolution generation, lip-sync, and long-form films remain outside this version; Story film adds short multi-scene narratives. There is no slideshow or pan/zoom substitute when AI inference fails.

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

## Story films: characters in new places

Open **Story film** to create a complete short narrative. **Original photo animation** remains available for animating a single uploaded image directly.

1. In **Your cast**, name a character and describe its recognizable appearance. Upload 1–4 views. Add other characters separately; a story can contain up to three characters.
2. Optionally select **Extract backgrounds locally**. Review the transparent previews before enabling extracted references. Background segmentation can miss edges or keep unwanted objects; originals remain available and often work well. This is segmentation, not character training or guaranteed identity recognition.
3. Choose your cast and describe a whole adventure, such as “Smiski visits Tokyo, explores Shibuya, then discovers a tiny sushi restaurant.” The local Qwen planner writes an editable storyboard. Choose 2–8 scenes; the default is five four-second scenes, roughly 20 seconds total.
4. Edit each scene's setting, action, motion, narration, characters, duration, and seed. Optionally upload a place or object as a setting reference. Save the storyboard. Use brief narration: speech is measured and overlong lines must be shortened before their video renders.
5. Select **Preview scene images / resume**. FLUX.2 creates new images placing the referenced characters in each new setting. Inspect these before spending time on animation. Change the scene direction or seed and render again if needed.
6. Select **Animate film / resume**. LTX animates each scene, Kokoro supplies narration, and FFmpeg joins the clips into one downloadable film. Silent scenes receive silence so sound remains aligned.

A scene uses at most four joint reference images: each selected character's primary view first, then extra character views. A setting image takes the fourth slot. References condition the generation but cannot guarantee perfect identity, hands, objects, or interactions. Multiple views help the model; they do not train a dedicated model. There is no image slideshow fallback.

Drafts and finished films persist in `stories/`; character originals and extractions persist in `assets/cast/`. Cancel stops the active subprocess. To recover from cancellation, a failed render, or a server restart, reopen the saved story and select the same preview/animation button. Completed stages are reused only when their input hashes and validated files still match; changed references, scene directions, seeds, dimensions, or motion invalidate the affected stages. Voice changes reuse matching animation. Previous preview images remain labeled as the last render until you regenerate. Story jobs and quick clips share one device lock.

### Additional story model setup

The story tools use a separate `.venv-story` so their dependencies cannot replace the tested quick-clip runtime:

```bash
./scripts/setup_story.sh
.venv-story/bin/python scripts/download_story_models.py
./scripts/run.sh
```

Additional models are FLUX.2 Klein 4B Q4 (reference-conditioned scene editing), Qwen3 4B Instruct 4-bit (story planning), and U²-Net ONNX (CPU background extraction). Setup downloads them explicitly; inference uses local paths and offline mode. Extraction uses rembg's custom session with the explicit ONNX path, bypassing its automatic download behavior. All model workers run sequentially and release their memory between stages.

Model research and verified measurements, November 16, 2026:

- [MFLUX](https://github.com/filipstrand/mflux), pinned commit `d044b990f29f9da58eb89f8812934b132e64e2e1`, provides native MLX multi-reference FLUX.2 editing. On this M4 Pro, a 512×320 four-step sushi scene took 34.5 seconds for the generation steps; a two-reference Tokyo scene took 39.2 seconds. Loading adds time. Peak reported MLX memory was 5.85 GB. Both actual tests ran with OS-level networking denied and placed the reference character in a visibly new environment.
- [FLUX.2 Klein 4B Q4 weights](https://huggingface.co/mflux-community/flux2-klein-4b-mflux-q4), pinned revision `794cd159538149ad9830848508c31f0ea7088e58`. Consult its model card and upstream model terms.
- [Qwen3 4B Instruct 2507 4-bit](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit), pinned revision `50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b`. A real offline three-scene JSON planning test generated in 2.9 seconds excluding loading. The app validates the returned schema and never substitutes a canned story when generation fails.
- [rembg](https://github.com/danielgatis/rembg) 2.0.87 uses [U²-Net](https://github.com/xuebinqin/U-2-Net) weights, downloaded from rembg's release and checked against the published MD5 `60024c5c889badc19c04ad937298a77b`. A real offline extraction test took 0.65 seconds, with some faint unwanted edge residue; previewing the result matters.

These measurements describe individual benchmark inputs, not guaranteed complete-film render times. A five-scene film requires five image generations, five video generations, narration, and assembly. The model and runtime sources above provide their respective licenses and usage terms.
