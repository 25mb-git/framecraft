# Architecture

Framecraft runs scene creation, animation, and narration as separate local stages. The interface separates scene approval from animation so a user can inspect the setting and characters before starting video inference.

| Layer | Responsibility |
| --- | --- |
| `app.py`, `local_studio/ui.py`, `static/studio.css` | Streamlit shell, photo motion, library, setup, presentation |
| `direct_ui.py`, `direct_scene.py` | Single-scene and named multi-character preparation, saved source/region metadata, approval tokens |
| `selection.py`, `selection_ui.py`, `static/selection/` | Local Streamlit v2 canvas, normalized box/outline validation, antialiased polygon masks |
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

## Drawing and named characters

The selector uses Streamlit's installed v2 component API with local HTML, CSS, and JavaScript. No CDN or additional drawing dependency is used. Pointer coordinates are normalized against the displayed image; drawing itself stays in the browser. Finishing a shape marks the selection as pending, and **Apply selections** makes it available to preparation. Source-image hashes prevent selections from following a replaced upload.

Server validation rejects invalid coordinates, empty shapes, duplicate regions, oversized point lists, and self-crossing outlines. Polygon crops retain the actual outline and whiten the surrounding pixels with antialiased edges. The original image, source hash, region geometry, character name, and cast ID are kept in local project storage.

Separate-character mode creates a distinct cast entry for each named character. All selected views are counted before saving; at most six references, including setting images, are used without silently dropping selections. Extraction runs across the cast sequentially under the same device lock. Each character can use automatic cutouts or the manually selected region; changing these references invalidates preview approval through existing input hashes.
