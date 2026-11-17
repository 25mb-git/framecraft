import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from local_studio.story import StoryStore, parse_plan, validate_story
from local_studio.story_jobs import StoryJobs, image_command


def image_bytes(color="green"):
    output = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(output, "PNG")
    return output.getvalue()


class StoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = StoryStore(self.root)
        self.character = self.store.add_character(
            "Sprout", "A tiny green character", [image_bytes(), image_bytes("lime")]
        )
        self.draft = self.store.new_draft("Sprout travels to Tokyo", [self.character["id"]], 2)
        self.draft["scenes"] = [
            {
                "title": f"Scene {i}",
                "image_prompt": f"Sprout in Tokyo location {i}",
                "motion_prompt": "Sprout waves",
                "narration": "",
                "cast_ids": [self.character["id"]],
                "frames": 49,
                "seed": i,
            }
            for i in range(2)
        ]
        self.store.save(self.draft)
        self.jobs = StoryJobs(self.root)

    def tearDown(self):
        self.jobs.cancel()
        if self.jobs.thread:
            self.jobs.thread.join(5)
        self.temporary.cleanup()

    def test_cast_limits_and_primary_reference(self):
        self.store.update_character(self.character["id"], 1, False)
        refs, description = self.store.references([self.character["id"]])
        self.assertEqual(refs[0].name, "reference_1.png")
        self.assertIn("Sprout", description)
        with self.assertRaises(ValueError):
            self.store.update_character(self.character["id"], 0, True)
        with self.assertRaises(ValueError):
            self.store.add_character("Too many", "", [image_bytes()] * 5)
        with self.assertRaises(ValueError):
            self.store.character("../../elsewhere")

    def test_planner_rejects_malformed_and_unknown_cast(self):
        with self.assertRaises(ValueError):
            parse_plan("not JSON", self.draft)
        with self.assertRaises(ValueError):
            parse_plan('{"scenes":[]}', self.draft)
        title, scenes = parse_plan(
            json.dumps({"title": "Adventure", "scenes": self.draft["scenes"]}), self.draft
        )
        self.assertEqual(title, "Adventure")
        self.draft["scenes"] = scenes
        self.draft["scenes"][0]["cast_ids"] = ["unknown"]
        with self.assertRaises(ValueError):
            validate_story(self.draft, self.store)

    def test_command_passes_joint_local_references(self):
        refs, text = self.store.references(self.draft["cast_ids"])
        argv = image_command(
            self.draft, self.draft["scenes"][0], refs, text, self.root / "image.png", self.root
        )
        self.assertIn("--low-ram", argv)
        self.assertEqual(
            argv[argv.index("--image-paths") + 1 : argv.index("--output")], list(map(str, refs))
        )
        self.assertTrue(Path(argv[argv.index("--model") + 1]).is_absolute())

    def fake_worker(self, argv, directory, timeout=7200):
        if "mflux-generate-flux2-edit" in argv[0]:
            self.calls.append("image")
            Image.new("RGB", (512, 320), "green").save(argv[argv.index("--output") + 1])
        elif "ltx-2-mlx" in argv[0]:
            self.calls.append("motion")
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=size=512x320:rate=24",
                    "-frames:v",
                    argv[argv.index("--frames") + 1],
                    "-c:v",
                    "libx264",
                    argv[argv.index("--output") + 1],
                ],
                check=True,
                timeout=20,
            )
        else:
            subprocess.run(argv, check=True, capture_output=True, timeout=30)

    def run_story(self, mode):
        with (
            patch(
                "local_studio.story_jobs.story_diagnostics",
                return_value={
                    "Story runtime": True,
                    "Scene editor": True,
                    "Story planner": True,
                    "Character extraction": True,
                },
            ),
            patch("local_studio.story_jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command", side_effect=self.fake_worker),
        ):
            self.jobs.launch(self.draft["id"], mode)
            self.jobs.thread.join(20)
            self.assertFalse(self.jobs.thread.is_alive())
        return self.store.load(self.draft["id"])

    def test_full_film_and_resume_reuse_images_motion(self):
        self.calls = []
        result = self.run_story("film")
        self.assertEqual(result["status"], "complete", result.get("error"))
        self.assertEqual(self.calls, ["image", "motion", "image", "motion"])
        self.assertTrue((self.store.stories / self.draft["id"] / "film.mp4").exists())
        self.calls.clear()
        result = self.run_story("film")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(self.calls, [])
        result["scenes"][0]["image_prompt"] = "Sprout eating sushi"
        self.store.save(result)
        self.calls.clear()
        result = self.run_story("film")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(self.calls, ["image"])
        # Fake image contents were identical; video reuse is correctly based on actual pixels.

    def test_scene_image_preview_does_not_animate(self):
        self.calls = []
        result = self.run_story("images")
        self.assertEqual(result["status"], "images_ready")
        self.assertEqual(self.calls, ["image", "image"])

    def test_failed_second_scene_resumes_only_unfinished_motion(self):
        self.calls = []
        original = self.fake_worker
        failures = []

        def fail_second(argv, directory, timeout=7200):
            if "ltx-2-mlx" in argv[0] and directory.name == "1" and not failures:
                failures.append(True)
                raise RuntimeError("simulated worker crash")
            return original(argv, directory, timeout)

        with patch.object(self, "fake_worker", side_effect=fail_second):
            result = self.run_story("film")
        self.assertEqual(result["status"], "failed")
        self.assertIn("simulated", result["error"])
        self.calls.clear()
        result = self.run_story("film")
        self.assertEqual(result["status"], "complete", result.get("error"))
        self.assertEqual(self.calls, ["motion"])

    def test_setting_reference_reserves_fourth_slot(self):
        self.draft["scenes"][0]["setting_image"] = True
        self.store.save(self.draft)
        folder = self.store.stories / self.draft["id"] / "settings"
        folder.mkdir()
        (folder / "0.png").write_bytes(image_bytes("blue"))
        original = self.fake_worker
        seen = []

        def capture(argv, directory, timeout=7200):
            if "mflux-generate-flux2-edit" in argv[0]:
                seen.append(argv)
            original(argv, directory, timeout)

        self.calls = []
        with patch.object(self, "fake_worker", side_effect=capture):
            result = self.run_story("images")
        self.assertEqual(result["status"], "images_ready")
        setting_condition = Path(seen[0][seen[0].index("--output") - 1])
        with Image.open(setting_condition) as conditioned:
            self.assertEqual(conditioned.getpixel((0, 0)), (0, 0, 255))
        self.assertIn("desired setting", seen[0][seen[0].index("--prompt") + 1])

    def test_saved_story_editor_renders(self):
        from streamlit.testing.v1 import AppTest

        with patch("local_studio.story_ui.story_manager", return_value=self.jobs):
            app = AppTest.from_string(
                "from local_studio.story_ui import render_stories\nrender_stories()"
            )
            app.run(timeout=20)
            self.assertFalse(app.exception)
            self.assertTrue(any(button.label == "Save storyboard" for button in app.button))

    def test_invalid_plan_keeps_previous_story_renderable(self):
        invalid = json.loads(json.dumps(self.draft))
        invalid["scenes"][0]["cast_ids"] = ["unknown-character"]

        def invalid_planner(argv, directory, timeout=7200):
            (directory / "planner_output.txt").write_text(json.dumps(invalid))

        with (
            patch(
                "local_studio.story_jobs.story_diagnostics",
                return_value={"Story runtime": True, "Story planner": True},
            ),
            patch.object(self.jobs, "_command", side_effect=invalid_planner),
        ):
            self.jobs.launch(self.draft["id"], "plan")
            self.jobs.thread.join(5)
        result = self.store.load(self.draft["id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["scenes"], self.draft["scenes"])
        from streamlit.testing.v1 import AppTest

        with patch("local_studio.story_ui.story_manager", return_value=self.jobs):
            app = AppTest.from_string(
                "from local_studio.story_ui import render_stories\nrender_stories()"
            )
            app.run(timeout=20)
            self.assertFalse(app.exception)

    def test_four_character_views_and_setting_have_distinct_labels(self):
        character = self.store.add_character("Four views", "Green figurine", [image_bytes()] * 4)
        self.draft["cast_ids"] = [character["id"]]
        for scene in self.draft["scenes"]:
            scene["cast_ids"] = [character["id"]]
        self.draft["scenes"][0]["setting_image"] = True
        self.store.save(self.draft)
        settings = self.store.stories / self.draft["id"] / "settings"
        settings.mkdir()
        (settings / "0.png").write_bytes(image_bytes("blue"))
        self.calls = []
        original = self.fake_worker
        seen = []

        def capture(argv, directory, timeout=7200):
            if "mflux-generate-flux2-edit" in argv[0]:
                seen.append(argv)
            original(argv, directory, timeout)

        with patch.object(self, "fake_worker", side_effect=capture):
            self.assertEqual(self.run_story("images")["status"], "images_ready")
        prompt = seen[0][seen[0].index("--prompt") + 1]
        self.assertEqual(prompt.count("Reference image 4"), 1)
        self.assertIn("Reference image 4 shows the desired setting", prompt)
        self.assertEqual(
            len(seen[0][seen[0].index("--image-paths") + 1 : seen[0].index("--output")]), 4
        )

    def test_extraction_session_uses_local_model_directory(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import Mock
        from local_studio.story_worker import extract

        weights = self.root / "models/extraction/u2net.onnx"
        weights.parent.mkdir(parents=True)
        weights.touch()
        folder = self.store.cast / self.character["id"]

        def session(name, **kwargs):
            self.assertEqual(os.environ["U2NET_HOME"], str(weights.parent.resolve()))
            self.assertEqual(name, "u2net_custom")
            self.assertEqual(kwargs["model_path"], str(weights))
            self.assertEqual(kwargs["providers"], ["CPUExecutionProvider"])
            return object()

        rembg = SimpleNamespace(
            new_session=Mock(side_effect=session), remove=lambda data, session: data
        )
        with (
            patch("local_studio.story_worker.ROOT", self.root),
            patch.dict("sys.modules", {"rembg": rembg}),
            patch.dict(os.environ, {"U2NET_HOME": "/wrong/directory"}),
        ):
            extract({"folder": str(folder), "count": 1})
        self.assertTrue((folder / "cutout_0.png").exists())

    def make_direct_scene(self, settings=()):
        from local_studio.direct_scene import create_scene

        draft = create_scene(
            self.store,
            [image_bytes()] * 4,
            [image_bytes()] * 4,
            "Three green figures, one cap and two bald",
            3,
            "Eat sushi at a Tokyo counter",
            "Eat sushi with chopsticks",
            "",
            list(settings),
            frames=49,
        )
        draft["references_reviewed"] = True
        self.store.save(draft)
        self.draft = draft
        self.calls = []
        return draft

    def test_direct_scene_requires_preview_approval_and_reuses_exact_image(self):
        from local_studio.direct_scene import approve_preview, preview_token

        self.make_direct_scene()
        with self.assertRaisesRegex(ValueError, "approve"):
            self.run_story("film")
        self.assertEqual(self.calls, [])
        draft = self.run_story("images")
        self.assertEqual(self.calls, ["image"])
        self.assertTrue(preview_token(draft, self.store))
        with self.assertRaisesRegex(ValueError, "approve"):
            self.run_story("film")
        approve_preview(draft, self.store)
        self.calls.clear()
        result = self.run_story("film")
        self.assertEqual(result["status"], "complete", result.get("error"))
        self.assertEqual(self.calls, ["motion"])
        result["scenes"][0]["image_prompt"] = "Visit a Tokyo arcade"
        self.store.save(result)
        self.assertIsNone(preview_token(result, self.store))
        with self.assertRaisesRegex(ValueError, "approve"):
            self.run_story("film")

    def test_direct_scene_uses_four_character_and_two_setting_refs(self):
        from local_studio.story import scene_references, production_fingerprint

        self.make_direct_scene([image_bytes("blue"), image_bytes("red")])
        refs, description = scene_references(self.draft, 0, self.store)
        self.assertEqual(len(refs), 6)
        self.assertIn("exactly 3", description)
        self.assertEqual(description.count("Reference image 5"), 1)
        self.assertIn("Reference image 6 shows the desired setting", description)
        before = production_fingerprint(self.draft, self.store)
        refs[5].write_bytes(image_bytes("yellow"))
        self.assertNotEqual(before, production_fingerprint(self.draft, self.store))
        self.assertTrue((self.store.cast / self.draft["cast_ids"][0] / "original_0.png").exists())

    def test_crop_bounds_and_conditioning_memory_limit(self):
        from local_studio.direct_scene import crop_reference
        from local_studio.story_jobs import conditioning_references

        image = image_bytes()
        for rectangle in [(0, 0, 0, 1), (-1, 0, 1, 1), (0, 0, float("nan"), 1), (0, 0, 0.01, 1)]:
            with self.assertRaises(ValueError):
                crop_reference(image, rectangle)
        with Image.open(io.BytesIO(crop_reference(image, (0.25, 0, 1, 1)))) as cropped:
            self.assertEqual(cropped.size, (48, 64))
        path = self.root / "large.png"
        Image.new("RGB", (1600, 800), "green").save(path)
        refs = conditioning_references([path], self.root)
        with Image.open(refs[0]) as conditioned:
            self.assertEqual(conditioned.size, (512, 256))
        with Image.open(path) as original:
            self.assertEqual(original.size, (1600, 800))

    def test_direct_scene_editor_does_not_expose_animation_before_preview(self):
        from streamlit.testing.v1 import AppTest

        self.make_direct_scene()
        with patch("local_studio.direct_ui.story_manager", return_value=self.jobs):
            app = AppTest.from_string(
                "from local_studio.direct_ui import render_new_scene\nrender_new_scene()"
            )
            app.run(timeout=20)
            self.assertFalse(app.exception)
            self.assertFalse(any("Animate this approved" in b.label for b in app.button))
