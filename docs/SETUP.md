# Setup and troubleshooting

To generate scenes and videos, you need an Apple silicon Mac. You can also preview the interface before downloading the models.

## Install

Use native arm64 Python **3.12**, not a Rosetta interpreter. Python 3.13 is not supported by this setup. Install `python@3.12` and `ffmpeg` with Homebrew, then run these commands from the repository root:

```bash
./scripts/setup.sh
./scripts/setup_story.sh
.venv/bin/python scripts/download_models.py
.venv-story/bin/python scripts/download_story_models.py
./scripts/run.sh
```

Two isolated environments keep the tested LTX/speech stack separate from the scene editing/planning stack. Downloads need internet; they are never triggered silently by the UI. Allow at least 50 GB of free space, plus room for outputs. The core models alone occupy roughly 29 GB; the scene editor, planner, and extraction model add more.

The launch script uses absolute project-relative paths and localhost port **8503**. The double-click launcher uses the same script. No API credentials or `.env` file are required.

## Preview without models

From the repository root, install only the interface dependencies:

```bash
python3.12 -m venv .venv-preview
.venv-preview/bin/python -m pip install -r requirements-preview.txt
.venv-preview/bin/streamlit run app.py --server.address 127.0.0.1 --server.port 8503
```

This opens the studio and the pre-rendered example in **About & setup**. It does not generate new scenes or video. Use the full setup above for model inference.

## Model inventory

| Capability | Local folder | Source |
| --- | --- | --- |
| Animation | `models/ltx-2.3-q4` | [LTX 2.3 distilled Q4](https://huggingface.co/dgrauet/ltx-2.3-mlx-q4) |
| LTX text encoding | `models/gemma-3-12b-4bit` | [Gemma 3 12B 4-bit](https://huggingface.co/mlx-community/gemma-3-12b-it-4bit) |
| English narration | `models/kokoro` | [Kokoro MLX](https://huggingface.co/mlx-community/Kokoro-82M-bf16) |
| Reference scene editing | `models/flux2-klein-4b-q4` | [FLUX.2 Klein 4B Q4](https://huggingface.co/mflux-community/flux2-klein-4b-mflux-q4) |
| Story planning | `models/story-planner` | [Qwen3 4B Instruct](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit) |
| Background extraction | `models/extraction/u2net.onnx` | [rembg](https://github.com/danielgatis/rembg) / [U²-Net](https://github.com/xuebinqin/U-2-Net) |

Download scripts pin Hugging Face revisions and check the extraction model checksum. See each model card for its own terms. Runtime versions are pinned in `requirements.txt` and `requirements-story.txt`.

## Offline behavior

Inference passes absolute local paths with `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and telemetry disabled. Kokoro's English pronunciation package and voice files are preflighted. rembg's custom session points to the local ONNX model and local `U2NET_HOME`. Streamlit usage telemetry is disabled. A network-denied OS sandbox was used for individual model benchmarks, but the ordinary launcher does not install a system-wide network firewall.

## Common issues

- **Missing models:** open About & setup; rerun the appropriate download script. Checks validate expected files, not full integrity or available memory.
- **Slow render or memory pressure:** close heavy apps, begin with a short landscape scene, and inspect the render log. Only one local job can run at a time.
- **Narration too long:** shorten the exact text or choose a longer scene. Speech is measured before its video renders.
- **Selecting characters:** draw a box or freehand outline, then choose Apply selections. Use Separate characters from photos to give up to three regions different names. Undo, Delete selected, and Clear all change pending selections; apply them before preparing references. Precise box controls provide a keyboard alternative.
- **Poor extraction:** inspect each automatic cutout and choose Use drawn selections if details are lost. The manually drawn outline remains masked even when automatic background removal is skipped.
- **Wrong setting or character count:** revise the new-scene direction or seed, then preview again. Approval does not guarantee the model preserved every detail.
- **Interrupted render:** reopen the saved story and resume. Matching validated stages are reused; changed inputs invalidate affected stages.
- **Port 8503 occupied:** the studio may already be running. Try opening http://127.0.0.1:8503 first. If you need to restart it, press Control-C in the terminal running the existing app, then launch again.

## Tested performance

On an M4 Pro Mac with 24 GB unified memory, one LTX test produced a 73-frame, 512 × 320 clip at 24 fps in **94.26 seconds**, including model loading. That run used local model files with network access blocked. This is one measured example; render times and output quality vary with the input, settings, and available memory.

## Saved projects

Character references are stored in `assets/cast/`, scenes and story films in `stories/`, and photo-motion clips in `outputs/`. Originals and drawn selections remain separate. These folders and model downloads are excluded from git. Keep them when updating the app if you want to retain your work.

## Public demo hosting

The public interface runs separately from the private Streamlit studio. Install the local models first, then:

```bash
.venv/bin/python -m pip install -r requirements-public.txt
FRAMECRAFT_PUBLIC_ORIGIN=http://127.0.0.1:8504 \
FRAMECRAFT_PUBLIC_SECURE_COOKIES=0 ./scripts/run_public.sh
```

Open http://127.0.0.1:8504 for a local check. For public HTTPS hosting, set `FRAMECRAFT_PUBLIC_ORIGIN` to the exact public origin (including its port) and `FRAMECRAFT_PUBLIC_SECURE_COOKIES=1`, then forward that HTTPS endpoint to loopback port 8504. Run one server process. The private app remains on port 8503.

Start with a named character card and add photos inside it. Add another view keeps the same identity; Add character creates someone different. You can use up to six source photos and six selected views in total, including the optional setting photo. Whole-photo views work without cropping. Remove view affects only that character; source-photo removal is a separate action in Shared photos and group selections.

Use Edit view to open the single photo editor. For a shared/group photo, assign different regions to existing or new character names, manually or with Find characters. Suggestions require review before use. iPhone HEIC/HEIF, JPEG, PNG and WebP photos up to 20 MB and 50 million pixels are accepted and automatically resized. Orientation is corrected and embedded metadata is removed; RAW files and videos are not supported.

Visitor workspaces and queue state live in ignored `public_data/`; `FRAMECRAFT_PUBLIC_DATA` can choose another separate directory. Sessions expire after 24 hours; a background cleanup runs every minute and waits for any active worker to stop before deleting its files. Keep the browser cookie to revisit results.

There are no hourly request limits. The demo allows at most four pending/active jobs, forty sessions, and a 512 MB storage admission budget. The queue shares the private studio's render lock, so local and public models do not run concurrently. Each worker command has a ten-minute timeout; jobs waiting for the studio have a fifteen-minute deadline.

One image converts at a time, with a 30-second upload deadline and a 20-second conversion timeout. Raw uploads are not saved; generation receives normalized PNGs no larger than 2 MB.

### Optional Find characters

On macOS 14 or newer, build the Apple Vision helper once with Apple Command Line Tools installed:

```bash
./scripts/setup_vision.sh
```

The executable is stored in ignored `runtime/`. No model download or cloud account is needed. If it is unavailable, manual selection still works. The helper requests CPU devices and shares the studio render lock; it cannot run alongside generation.

Use Find characters on a photo, review the suggestions, and choose which ones to keep. Assign an existing name for another view of that character, or give a new character a name. Use selected characters replaces selections on that photo only; Dismiss leaves them alone. Several suggestions can be assigned to the same character. In the public photo editor, Add another reference starts a new region without replacing the selected one. Use the reference selector to edit or delete a specific region; Use full image replaces only that selected reference. Choose Save references when finished. Close or Escape offers Keep editing or Discard changes when there are unsaved edits. Adjust any accepted outline in Edit selections. Suggestions can merge or miss figures, so they are never applied automatically. The preview thumbnail uses the same outline or labeled box that will be applied.

The authenticated finder accepts only normalized photos, runs one bounded request at a time with a 15-second timeout, and removes its temporary image afterwards. It returns up to six proposals for review; the existing three-character/six-reference limits still apply.

### Public interface source map

`static/public/app.js` connects the screen. The adjacent modules separate reference state (`state.mjs`), network and upload lifecycle (`api.mjs`), character cards (`references.mjs`), the single photo editor and suggestions (`editor.mjs`), results (`results.mjs`), and shared DOM helpers (`dom.mjs`). Character IDs stay stable during uploads; only the final request converts them to the model's ordered character list. The server validates the six-view budget again before writing a draft.
