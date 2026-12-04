# Framecraft

Make short films from character photos.

[**Try Framecraft in your browser**](https://my.mora-aldebaran.ts.net:8443) — no installation needed. The public demo runs on a Mac mini; upload your references, review a scene preview, and animate it.

![Framecraft studio](docs/images/studio.png)

[Watch an example](demo_assets/tokyo-story.mp4) · [Setup guide](docs/SETUP.md)

Upload a character or group, describe a new setting and action, and review the generated scene before animating it. Add narration or build a story across several scenes. In the local app, references, drafts, previews, and finished films stay on your Mac.

## From hosted APIs to local models

The project began as a storytelling prototype using hosted services, including OpenAI and Gemini. Framecraft is the local version: scene generation, story planning, animation, and narration run on Apple silicon after the models are downloaded. It does not require a hosted AI account or per-generation API payment.

The main design choice is to separate scene creation from animation. You can check the characters and setting before spending time on video generation, and resume completed stages when a render is interrupted.

## Workflow

1. **Prepare references.** Upload up to four photos and two setting images. Draw a box or freehand outline around a character, keep a group, or name and select up to three separate characters from the same photo. Apply the selections, then review background extraction.
2. **Create a scene.** Describe the action and location. Generate a preview and adjust the direction or seed if needed.
3. **Approve and animate.** Animate the exact preview you approved, with optional short narration.
4. **Build a story.** Use Story film for an editable storyboard and a sequence of narrated scenes.

Photo motion is a separate option for animating an existing image while generally keeping its original setting. Library holds saved clips; story projects remain available in their workspace.

## Public demo mode

Start with Add your first character and choose one or more photos of the same character. Use Add more photos of this character for another angle, or Add another character for someone different. The browser workspace keeps these photos beside scene previews and approved three-second videos. Up to six views share the available reference slots, including an optional setting photo. To take several views from one photo, open Edit and choose Add another reference before drawing each additional region. Each reference has its own Edit and Remove controls. Choose Box or Outline to draw, then Save references to return to the scene. More tools contains precise coordinates, full-image selection, and Clear all. Find characters offers editable suggestions; several suggestions can share the same character name. It runs on the host Mac, keeps visitor sessions separate from the private studio, and expires uploads and results after 24 hours. [Hosting instructions](docs/SETUP.md#public-demo-hosting).

Tailscale Funnel connects the public HTTPS website to the app on the Mac mini, which generates the videos. Visitors need no Tailscale account, app, or installation. The public interface queues requests and keeps visitor sessions separate from the personal studio.

## Run locally

<details>
<summary>Install or launch the full Mac app</summary>

### Already installed on this Mac

If the app is already running, open **http://127.0.0.1:8503**. Otherwise:

```bash
cd ~/Desktop/ai_storytelling_local
./scripts/run.sh
```

You can also double-click `Launch Studio.command` in the project folder.

### First-time setup

Requires **Apple silicon macOS, Python 3.12, FFmpeg**, and at least **50 GB free storage** for the full model set and outputs. Tested on an **M4 Pro with 24 GB unified memory**.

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

Open **http://127.0.0.1:8503**. On later runs, open the cloned folder and run `./scripts/run.sh`; downloads are only needed during setup.

For a [lightweight interface preview](docs/SETUP.md#preview-without-models), install only the UI dependencies. You can browse the studio and play the bundled example without downloading models; generating new media requires the full setup.

Each named character can have several selected views, with up to six references total including setting images. Freehand selections mask out the area outside the outline; they are not just rectangular crops. Precise box sliders remain available as a keyboard alternative.

</details>

## Models

The optional public character finder uses [Apple Vision](https://developer.apple.com/documentation/vision/vngenerateforegroundinstancemaskrequest) on macOS. It suggests foreground regions and may merge or miss characters; you decide which selections to use.

| Model | Role |
| --- | --- |
| [FLUX.2 Klein 4B Q4](https://huggingface.co/mflux-community/flux2-klein-4b-mflux-q4) | Create new scene images from character and setting references |
| [LTX 2.3 distilled Q4](https://huggingface.co/dgrauet/ltx-2.3-mlx-q4) | Animate the approved scene image |
| [Gemma 3 12B 4-bit](https://huggingface.co/mlx-community/gemma-3-12b-it-4bit) | Help LTX understand the prompt, running locally on the Mac |
| [Kokoro 82M bf16](https://huggingface.co/mlx-community/Kokoro-82M-bf16) | Read English narration aloud |
| [Qwen3 4B Instruct 2507 4-bit](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit) | Plan editable multi-scene stories |
| [U²-Net](https://github.com/xuebinqin/U-2-Net) | Remove reference-image backgrounds |

[MLX](https://github.com/ml-explore/mlx) is the Apple silicon runtime. The application uses [MFLUX](https://github.com/filipstrand/mflux), [LTX-2-MLX](https://github.com/dgrauet/ltx-2-mlx), [MLX Audio](https://github.com/Neywa-Labs/mlx-audio), [MLX LM](https://github.com/ml-explore/mlx-lm), [rembg](https://github.com/danielgatis/rembg), [Streamlit](https://streamlit.io/), and [FFmpeg](https://ffmpeg.org/). Model revisions and terms are linked in the [setup guide](docs/SETUP.md).

## Repository layout

| Path | Contents |
| --- | --- |
| `app.py` | Streamlit entry point |
| `local_studio/` | UI, project storage, workers, model commands, and media validation |
| `scripts/` | Setup, model downloads, launcher, and sharing audit |
| `tests/` | Application, recovery, approval, and media tests |
| `static/` | Studio styling |
| `docs/` | Setup guide and interface screenshot |
| `demo_assets/` | Small curated examples, with [provenance](demo_assets/README.md) |

Models, uploads, and saved projects stay out of git. The app frees memory between generation steps and can reuse completed work after an interruption.

## Current limits and checks

Start with short 512 × 320 scenes. Character count, fine details, and motion can vary. Narration is voiceover, not lip-sync; overlong speech must be shortened before its video renders.

Automated tests check the app controls, saved projects, cancellation, and video assembly. Video generation was also tested on the Mac; see the [test results](docs/SETUP.md#tested-performance).

[Contributing and tests](CONTRIBUTING.md)

A source-code license has not yet been selected. Upstream model and dependency terms apply separately.
