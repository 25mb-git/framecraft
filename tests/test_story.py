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
        self.assertIn(str(folder / "0.png"), seen[0])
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
