# Architecture

Framecraft is a local integration and workflow application, not a newly trained model. The interface separates scene approval from animation so a user can inspect the setting and characters before spending time on video inference.

| Layer | Responsibility |
| --- | --- |
| `app.py`, `local_studio/ui.py`, `static/studio.css` | Streamlit shell, photo motion, library, setup, presentation |
| `direct_ui.py`, `direct_scene.py` | Single-scene reference preparation, crop validation, approval tokens |
| `story_ui.py`, `story.py` | Cast library, story drafts, reference roles and input fingerprints |
| `jobs.py`, `story_jobs.py` | Shared device lock, isolated workers, cancellation, resumable stages |
| `story_worker.py`, `speech.py` | Local planner, CPU extraction, isolated speech inference |
| `media.py`, `config.py` | Safe upload normalization, media probes, bounded settings, local command construction |
| `scripts/` | Explicit setup/downloads, launching, repository sharing audit |

## Production lifecycle

1. Originals remain stored locally; cropped references are normalized, and conditioning images are bounded to 512 pixels.
2. The scene editor receives references with explicit character/setting roles. Scene previews are actual model outputs.
3. A direct scene requires a matching preview fingerprint and explicit approval before LTX can run. It cannot silently replace the approved image.
4. Speech and video execute in separate subprocesses; completed stages persist alongside input hashes.
5. FFmpeg validates and assembles media. A failed generation produces an error, never a slideshow fallback.

The device lock is shared across browser sessions and job types. The worker owns process-group termination; UI cancellation requests termination through an event. Metadata is persisted through atomic file replacement. Recovery reuses matching validated artifacts.

## Local data boundaries

`assets/cast/` stores user references, `stories/` stores drafts/scenes/films, and `outputs/` stores photo-motion clips and speech studies. These, models, benchmarks, and virtual environments are ignored by git. `demo_assets/` is a separate, deliberately curated example folder, not an automatic copy of user outputs.

## Validation boundaries

Unit and AppTest checks use temporary data and fake model workers. FFmpeg assembly is exercised with generated test media. This is suitable for CPU CI. Real MLX inference needs the model environments, weights, and an Apple silicon Mac; the CI workflow makes no claim to cover it.
