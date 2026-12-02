"""Sequential, resumable story production sharing the quick-clip device lock."""

import fcntl
import json
import threading
import time
from PIL import Image
from .config import ROOT, diagnostics, video_command
from .jobs import JobManager, Cancelled, write_manifest
from .media import duration, mux_command, probe, validate_video
from .story import (
    StoryStore,
    file_hash,
    fingerprint,
    parse_plan,
    scene_settings,
    validate_story,
    production_fingerprint,
    scene_references,
)


def story_diagnostics(root=ROOT):
    flux = root / "models/flux2-klein-4b-q4"
    flux_files = [
        f"{part}/{name}"
        for part in ["text_encoder", "transformer"]
        for name in ["0.safetensors", "1.safetensors", "model.safetensors.index.json"]
    ]
    flux_files += [
        "vae/0.safetensors",
        "vae/model.safetensors.index.json",
        "tokenizer/tokenizer.json",
        "tokenizer/tokenizer_config.json",
    ]
    planner = root / "models/story-planner"
    return {
        "Story runtime": (root / ".venv-story/bin/python").is_file(),
        "Scene editor": (root / ".venv-story/bin/mflux-generate-flux2-edit").is_file()
        and all((flux / name).is_file() for name in flux_files),
        "Story planner": all(
            (planner / name).is_file()
            for name in [
                "config.json",
                "model.safetensors",
                "tokenizer.json",
                "tokenizer_config.json",
            ]
        ),
        "Character extraction": (root / "models/extraction/u2net.onnx").is_file(),
    }


def image_command(draft, scene, references, description, output, root=ROOT):
    return [
        str(root / ".venv-story/bin/mflux-generate-flux2-edit"),
        "--model",
        str(root / "models/flux2-klein-4b-q4"),
        "--base-model",
        "flux2-klein-4b",
        "--quantize",
        "4",
        "--steps",
        "4",
        "--low-ram",
        "--width",
        str(draft["width"]),
        "--height",
        str(draft["height"]),
        "--seed",
        str(scene["seed"]),
        "--prompt",
        description + " Create a new scene: " + scene["image_prompt"],
        "--image-paths",
        *map(str, references),
        "--output",
        str(output),
    ]


def valid_image(path, size):
    try:
        with Image.open(path) as image:
            image.load()
            return image.size == size
    except (OSError, ValueError):
        return False


class StoryJobs(JobManager):
    def __init__(self, root=ROOT, data_root=None):
        super().__init__(root)
        self.store = StoryStore(data_root or root)

    def launch(self, identifier, mode):
        if mode not in {"plan", "extract", "extract_scene", "images", "film"}:
            raise ValueError("Unknown story operation.")
        with self.mutex:
            if self.thread and self.thread.is_alive():
                raise ValueError("Wait for the current local job or cancel it first.")
            lock = (self.outputs / ".render.lock").open("a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                raise ValueError("Another local job is using the models.") from None
            try:
                checks = story_diagnostics(self.root)
                required = [
                    "Story runtime",
                    {
                        "plan": "Story planner",
                        "extract": "Character extraction",
                        "extract_scene": "Character extraction",
                        "images": "Scene editor",
                        "film": "Scene editor",
                    }[mode],
                ]
                if mode == "film":
                    draft = self.store.load(identifier)
                    checks.update(diagnostics(self.root, draft["speech"], draft["voice"]))
                    required += list(diagnostics(self.root, draft["speech"], draft["voice"]))
                missing = [name for name in required if not checks[name]]
                if missing:
                    raise ValueError("Setup needed: " + ", ".join(missing))
                folder = (self.store.cast if mode == "extract" else self.store.stories) / identifier
                item = (
                    self.store.character(identifier)
                    if mode == "extract"
                    else self.store.load(identifier)
                )
                if mode in {"images", "film"}:
                    validate_story(item, self.store)
                    if item.get("kind") == "direct_scene":
                        if not item.get("references_reviewed"):
                            raise ValueError(
                                "Review the extracted references or explicitly choose originals first."
                            )
                        if mode == "film":
                            from .direct_scene import preview_token

                            token = preview_token(item, self.store)
                            if not token or item.get("approved_preview") != token:
                                raise ValueError(
                                    "Generate and approve the current new-scene preview before animating."
                                )
                item.update(status="queued", stage="Preparing " + mode, error=None, operation=mode)
                write_manifest(folder, item)
                self.cancel_event.clear()
                self.current = folder
                self.thread = threading.Thread(
                    target=self._work, args=(folder, item, mode, lock), daemon=True
                )
                self.thread.start()
            except Exception:
                lock.close()
                raise

    def _work(self, folder, item, mode, lock):
        start = time.monotonic()

        def stage(label):
            item.update(status="running", stage=label)
            write_manifest(folder, item)

        try:
            if mode == "extract":
                stage("Separating character from background")
                self._extract_cast(folder, item)
                item.update(status="complete", stage="Review extracted references")
            elif mode == "extract_scene":
                failures = []
                for index, identifier in enumerate(item["cast_ids"]):
                    stage(f"Extracting character {index + 1}/{len(item['cast_ids'])}")
                    character = self.store.character(identifier)
                    character_folder = self.store.cast / identifier
                    character.update(status="running", error=None)
                    write_manifest(character_folder, character)
                    try:
                        self._extract_cast(character_folder, character)
                        character.update(status="complete", stage="Review extracted references")
                    except Cancelled:
                        character.update(status="cancelled", error="Extraction was cancelled.")
                        raise
                    except Exception as error:
                        character.update(status="failed", error=str(error))
                        failures.append(character["name"])
                    finally:
                        write_manifest(character_folder, character)
                if failures:
                    raise ValueError(
                        "Extraction failed for "
                        + ", ".join(failures)
                        + ". Review the selected regions, choose them without automatic extraction, or retry."
                    )
                item.update(status="draft", stage="Review each character's references")
            elif mode == "plan":
                stage("Writing your storyboard locally")
                request = {
                    **item,
                    "characters": [self.store.character(i) for i in item["cast_ids"]],
                }
                (folder / "planner_request.json").write_text(json.dumps(request))
                self._command(
                    [
                        str(self.root / ".venv-story/bin/python"),
                        "-m",
                        "local_studio.story_worker",
                        "plan",
                        str(folder / "planner_request.json"),
                        "--output",
                        str(folder / "planner_output.txt"),
                    ],
                    folder,
                    300,
                )
                title, scenes = parse_plan((folder / "planner_output.txt").read_text(), item)
                candidate = {**item, "title": title, "scenes": scenes}
                validate_story(candidate, self.store)
                item.update(title=title, scenes=scenes)
                item.update(status="planned", stage="Storyboard ready to edit")
            else:
                self._produce(folder, item, mode, stage)
            if self.cancel_event.is_set():
                raise Cancelled()
        except Cancelled:
            item.update(status="cancelled", stage="Cancelled · completed stages are saved")
        except Exception as error:
            item.update(status="failed", stage="Needs attention", error=str(error))
        finally:
            item["elapsed_seconds"] = round(time.monotonic() - start, 2)
            write_manifest(folder, item)
            lock.close()

    def _extract_cast(self, folder, character):
        if self.cancel_event.is_set():
            raise Cancelled()
        for index in range(character["count"]):
            (folder / f"cutout_{index}.png").unlink(missing_ok=True)
        request = {"folder": str(folder), "count": character["count"]}
        (folder / "extract_request.json").write_text(json.dumps(request))
        self._command(
            [
                str(self.root / ".venv-story/bin/python"),
                "-m",
                "local_studio.story_worker",
                "extract",
                str(folder / "extract_request.json"),
            ],
            folder,
            180,
        )
        for index in range(character["count"]):
            with Image.open(folder / f"cutout_{index}.png") as image:
                image.load()
                if image.mode != "RGBA" or not image.getchannel("A").getbbox():
                    raise ValueError(
                        "Extraction produced an empty mask. Use the selected region without automatic extraction."
                    )

    def _produce(self, folder, draft, mode, stage):
        artifacts = draft.setdefault("artifacts", {})
        final_paths = []
        total_seconds = 0
        for index, scene in enumerate(draft["scenes"]):
            if self.cancel_event.is_set():
                raise Cancelled()
            scene_dir = folder / "scenes" / str(index)
            scene_dir.mkdir(parents=True, exist_ok=True)
            saved = artifacts.setdefault(str(index), {})
            settings = scene_settings(draft, scene)
            refs, description = scene_references(draft, index, self.store)
            image_key = fingerprint(
                {
                    "version": 1,
                    "model": "flux2-klein-4b-q4-794cd159",
                    "prompt": scene["image_prompt"],
                    "description": description,
                    "refs": [file_hash(path) for path in refs],
                    "seed": scene["seed"],
                    "width": draft["width"],
                    "height": draft["height"],
                }
            )
            reference = scene_dir / "reference.png"
            if saved.get("image") != image_key or not valid_image(
                reference, (draft["width"], draft["height"])
            ):
                if mode == "film" and draft.get("kind") == "direct_scene":
                    raise ValueError(
                        "The approved preview is no longer current. Preview the scene again before animating."
                    )
                stage(f"Scene {index + 1}/{len(draft['scenes'])} · creating new setting")
                reference.unlink(missing_ok=True)
                self._command(
                    image_command(
                        draft,
                        scene,
                        conditioning_references(refs, scene_dir),
                        description,
                        reference,
                        self.root,
                    ),
                    scene_dir,
                    900,
                )
                if not valid_image(reference, (draft["width"], draft["height"])):
                    raise ValueError("The scene editor did not produce a valid scene image.")
                saved["image"] = image_key
                write_manifest(folder, draft)
            if mode == "images":
                continue
            # Check speech before this scene's costly video inference.
            (scene_dir / "request.json").write_text(json.dumps(settings.validate()))
            audio = scene_dir / "narration.wav"
            speech_key = fingerprint(
                {"text": settings.narration, "voice": settings.voice, "engine": settings.speech}
            )
            if settings.narration.strip():
                good_audio = False
                if saved.get("speech") == speech_key and audio.is_file():
                    try:
                        good_audio = duration(audio) > 0
                    except Exception:
                        pass
                if not good_audio:
                    stage(f"Scene {index + 1} · recording narration")
                    audio.unlink(missing_ok=True)
                    self._command(
                        [
                            str(self.root / ".venv/bin/python"),
                            "-m",
                            "local_studio.speech",
                            str(scene_dir / "request.json"),
                            str(audio),
                        ],
                        scene_dir,
                        180,
                    )
                    saved["speech"] = speech_key
                    write_manifest(folder, draft)
                if duration(audio) > settings.seconds:
                    raise ValueError(
                        f"Scene {index + 1}: narration is {duration(audio):.2f}s but the scene is {settings.seconds:.2f}s. Shorten its words or increase its length, save, then resume."
                    )
            motion_key = fingerprint(
                {
                    "image": file_hash(reference),
                    "settings": {
                        k: v
                        for k, v in settings.validate().items()
                        if k not in {"narration", "voice", "speech"}
                    },
                }
            )
            motion = scene_dir / "motion.mp4"
            good_motion = False
            if saved.get("motion") == motion_key:
                try:
                    validate_video(motion, settings)
                    good_motion = True
                except Exception:
                    pass
            if not good_motion:
                stage(f"Scene {index + 1}/{len(draft['scenes'])} · animating")
                motion.unlink(missing_ok=True)
                self._command(video_command(settings, scene_dir, self.root), scene_dir)
                validate_video(motion, settings)
                saved["motion"] = motion_key
                write_manifest(folder, draft)
            final = scene_dir / "final.mp4"
            stage(f"Scene {index + 1} · assembling voiceover")
            if settings.narration.strip():
                self._command(mux_command(motion, audio, final, settings.seconds), scene_dir, 120)
            else:
                self._command(
                    [
                        "ffmpeg",
                        "-y",
                        "-v",
                        "warning",
                        "-i",
                        str(motion),
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=r=24000:cl=mono",
                        "-map",
                        "0:v:0",
                        "-map",
                        "1:a:0",
                        "-c:v",
                        "copy",
                        "-c:a",
                        "aac",
                        "-t",
                        str(settings.seconds),
                        str(final),
                    ],
                    scene_dir,
                    120,
                )
            validate_video(final, settings, audio=True)
            saved["final"] = fingerprint([motion_key, speech_key])
            final_paths.append(final)
            total_seconds += settings.seconds
            write_manifest(folder, draft)
        if mode == "images":
            draft.update(status="images_ready", stage="Scene images ready for review")
            if draft.get("kind") == "direct_scene":
                draft.update(
                    preview_fingerprint=production_fingerprint(draft, self.store),
                    preview_sha=file_hash(folder / "scenes/0/reference.png"),
                    approved_preview=None,
                )
            return
        stage("Joining your story")
        # Generated relative names contain no user content or shell syntax.
        listing = folder / "concat.txt"
        listing.write_text(
            "".join(f"file 'scenes/{i}/final.mp4'\n" for i in range(len(final_paths)))
        )
        output = folder / "film.mp4"
        self._command(
            [
                "ffmpeg",
                "-y",
                "-v",
                "warning",
                "-f",
                "concat",
                "-safe",
                "1",
                "-i",
                str(listing),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-ar",
                "24000",
                "-ac",
                "1",
                "-movflags",
                "+faststart",
                str(output),
            ],
            folder,
            180,
        )
        metadata = probe(output)
        if abs(float(metadata["format"]["duration"]) - total_seconds) > 0.5 or not all(
            any(s["codec_type"] == kind for s in metadata["streams"]) for kind in ["video", "audio"]
        ):
            raise ValueError("The assembled film failed duration or stream validation.")
        draft.update(
            status="complete",
            stage="Your story is ready",
            film_fingerprint=production_fingerprint(draft, self.store),
        )


def conditioning_references(references, scene_dir):
    """Bound every conditioning image without modifying preserved user assets."""
    if not 1 <= len(references) <= 6:
        raise ValueError("Use up to six references in total, including setting images.")
    folder = scene_dir / "conditioning"
    folder.mkdir(exist_ok=True)
    result = []
    for index, reference in enumerate(references):
        with Image.open(reference) as image:
            image = image.convert("RGBA")
            image.thumbnail((512, 512))
            white = Image.new("RGBA", image.size, "white")
            white.alpha_composite(image)
            path = folder / f"{index}.png"
            white.convert("RGB").save(path)
            result.append(path)
    return result
