# Framecraft

**Make short films from character photos.** Runs locally on Apple silicon.

![Framecraft studio interface](docs/images/studio.png)

[Watch the short local example](demo_assets/tokyo-story.mp4) · [Example image and provenance](demo_assets/README.md)

Bring a character or group into a new setting, inspect the generated scene, and animate the image you approve. Add a short voiceover or build a multi-scene story. After setup, inference runs on your Mac—no hosted AI service or API key.

Framecraft integrates existing local models with a Streamlit studio, persistent projects, preview approval, cancellation, and resumable rendering.

## What you can make

| Workflow | Use it for |
| --- | --- |
| **Studio** | 1–4 character references plus up to 2 setting references → extraction and crop review → a new scene image → approved animation |
| **Story film** | A saved cast and an idea → editable local storyboard → scene images → narrated multi-scene MP4 |
| **Photo motion** | Animate an existing image while generally retaining its original scene/background |
| **Library** | Play and download saved clips; story films also remain in their saved-story workspace |

The Studio workflow requires you to approve the actual generated preview before animation. There is no slideshow fallback. Character count, details, and motion can vary; speech is voiceover, not lip-sync.

## Run locally

**Requires:** Apple silicon macOS, Python **3.12**, FFmpeg, internet for setup, and at least **50 GB free storage** for the full model set and outputs. Tested on an **M4 Pro with 24 GB unified memory**. Other hardware configurations are not validated.

```bash
git clone https://github.com/25mb-git/framecraft.git
cd framecraft
brew install python@3.12 ffmpeg
./scripts/setup.sh
./scripts/setup_story.sh
.venv/bin/python scripts/download_models.py
.venv-story/bin/python scripts/download_story_models.py
./scripts/run.sh
```

Open **http://127.0.0.1:8503**. On later runs, only `./scripts/run.sh` is needed; `Launch Studio.command` also works from Finder. Stop with Control-C. The existing installation can still be run from its current directory.

Model downloads are explicit, separate setup steps. The app starts without weights, but generation requires the corresponding models. [Setup and troubleshooting](docs/SETUP.md)

## Preview the interface without models

To browse the interface without downloading models, install the UI dependencies in a separate environment:

```bash
python3.12 -m venv .venv-preview
.venv-preview/bin/python -m pip install -r requirements-preview.txt
.venv-preview/bin/streamlit run app.py --server.address 127.0.0.1 --server.port 8503
```

You can explore the interface and play the bundled example in **About & setup** without downloading model weights. The example is pre-rendered; this path cannot generate new scenes or videos. Full generation requires the Apple silicon setup above.

## A first scene

1. Open **Studio**. Add your character photos, select one character or a group, and crop if necessary.
2. Describe the identity to keep and the new action/location. Optional setting photos help guide the environment.
3. Extract backgrounds and inspect the results. Explicitly choose extracted references or original crops.
4. Preview the new scene. Refine the prompt or seed until the image is right.
5. Approve that preview and animate it. Optional narration must fit the clip; overlong speech is rejected rather than cut off.

Start with one short 512 × 320 scene. The welcome image is a **synthetic example**, not output generated live by the welcome screen. No private uploads or model weights are included. [Example provenance](demo_assets/README.md)

## How it works

```text
References → crop / U²-Net extraction → FLUX.2 scene image
                                             ↓ approval
                                  LTX animation + Kokoro narration → MP4

Multi-scene story: Qwen storyboard → sequential scene pipeline → FFmpeg assembly
```

Separate workers release model memory between stages. Projects persist locally; input hashes and media validation allow completed stages to be reused after interruption. Streamlit serves only on localhost, usage telemetry is disabled, and model workers use local paths and offline settings.

[Architecture](docs/ARCHITECTURE.md) · [Full workflow and benchmark notes](docs/REFERENCE.md)

## Validation and scope

- Local tests cover draft validation, reference roles, crops, preview approval, cancellation, cache invalidation, resume, UI rendering, and real FFmpeg assembly with fake model workers.
- Actual model runs were separately checked on the test Mac. One 73-frame, 512 × 320 LTX clip took 94.26 seconds including loading; scene-image generation varies with references. These are examples, not promised render times.
- CPU CI does **not** download or run models, or validate Metal/GPU inference. Short clips and scene assembly are supported; high-resolution long films and lip-sync are not.

## Contribute and share

Read [CONTRIBUTING.md](CONTRIBUTING.md) for CPU checks and a clear separation between mocked pipeline tests and actual model testing. Read [docs/SHARING.md](docs/SHARING.md) before exporting or publishing. Models, uploads, virtual environments, and user projects stay out of git.

A source-code license has not yet been selected. Public availability alone does not grant a license; model and dependency terms also apply independently.

## Built with

Development was AI-assisted. Framecraft integrates the existing models below; it does not train a new foundation model.

[Streamlit](https://streamlit.io/) · [MLX](https://github.com/ml-explore/mlx) · [MFLUX / FLUX.2](https://github.com/filipstrand/mflux) · [LTX-2-MLX](https://github.com/dgrauet/ltx-2-mlx) · [MLX Audio / Kokoro](https://github.com/Neywa-Labs/mlx-audio) · [MLX LM / Qwen](https://github.com/ml-explore/mlx-lm) · [rembg / U²-Net](https://github.com/danielgatis/rembg) · [FFmpeg](https://ffmpeg.org/)

Pinned revisions and model-card links are documented in [SETUP.md](docs/SETUP.md) and the download scripts.
