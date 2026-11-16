import io
from pathlib import Path
import subprocess
import sys
import os
import signal
import time
import tempfile
import unittest
from unittest.mock import patch, Mock
from PIL import Image
from local_studio.config import Settings, diagnostics, offline_env, video_command
from local_studio.jobs import JobManager, read_manifest
from local_studio.media import duration, mux_command, save_reference, validate_video


def image_bytes():
    buffer = io.BytesIO()
    Image.new("RGBA", (48, 32), (20, 40, 80, 0)).save(buffer, "PNG")
    return buffer.getvalue()


class SettingsTests(unittest.TestCase):
    def test_validation_and_shell_free_command(self):
        settings = Settings(prompt="A character waves; $(touch /tmp/do-not-create)")
        argv = video_command(settings, Path("/tmp/clip"), Path("/tmp/studio"))
        self.assertEqual(argv[argv.index("--prompt") + 1], settings.prompt)
        self.assertIn("--no-audio", argv)
        self.assertIn("--low-ram", argv)
        self.assertTrue(Path(argv[argv.index("--model") + 1]).is_absolute())
        for change in [
            {"frames": 50},
            {"width": 1920},
            {"prompt": " "},
            {"voice": "remote"},
            {"seed": -1},
        ]:
            with self.assertRaises(ValueError):
                Settings(**{**settings.__dict__, **change}).validate()
        self.assertEqual(offline_env()["HF_HUB_OFFLINE"], "1")

    def test_missing_weights_reported(self):
        with tempfile.TemporaryDirectory() as root:
            checks = diagnostics(Path(root))
            self.assertFalse(checks["LTX 2.3 weights"])
            self.assertFalse(checks["Gemma text encoder"])
            self.assertFalse(checks["Kokoro voice weights"])

    def test_ltx_weights_without_metadata_are_not_ready(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            model = root / "models/ltx-2.3-q4"
            model.mkdir(parents=True)
            for filename in [
                "transformer-distilled-1.1.safetensors",
                "vae_encoder.safetensors",
                "vae_decoder.safetensors",
                "connector.safetensors",
                "spatial_upscaler_x2_v1_1.safetensors",
                "spatial_upscaler_x2_v1_1_config.json",
            ]:
                (model / filename).touch()
            self.assertFalse(diagnostics(root)["LTX 2.3 weights"])
            (model / "config.json").write_text("{}")
            self.assertFalse(diagnostics(root)["LTX 2.3 weights"])
            (model / "embedded_config.json").write_text("{}")
            self.assertTrue(diagnostics(root)["LTX 2.3 weights"])
            (model / "config.json").unlink()
            self.assertFalse(diagnostics(root)["LTX 2.3 weights"])


class MediaTests(unittest.TestCase):
    def test_upload_normalized_and_rejects_invalid(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "reference.png"
            save_reference(image_bytes(), output)
            with Image.open(output) as image:
                self.assertEqual(image.mode, "RGB")
                self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            for data in [b"not an image", b"", b"x" * (20 * 1024 * 1024 + 1)]:
                with self.assertRaises(ValueError):
                    save_reference(data, output)

    def test_real_media_mux_and_validation(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            settings = Settings(prompt="Test", frames=49)
            video, audio, final = [root / n for n in ("motion.mp4", "voice.wav", "final.mp4")]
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
                    "49",
                    "-c:v",
                    "libx264",
                    str(video),
                ],
                check=True,
                timeout=30,
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=1",
                    str(audio),
                ],
                check=True,
                timeout=30,
            )
            subprocess.run(
                mux_command(video, audio, final, settings.seconds),
                check=True,
                capture_output=True,
                timeout=30,
            )
            validate_video(final, settings, audio=True)
            self.assertAlmostEqual(duration(final), settings.seconds, places=1)
            with self.assertRaises(ValueError):
                validate_video(video, settings, audio=True)


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.jobs = JobManager(self.root)

    def tearDown(self):
        self.jobs.cancel()
        if self.jobs.thread:
            self.jobs.thread.join(5)
        self.temp.cleanup()

    def wait(self):
        self.jobs.thread.join(5)
        self.assertFalse(self.jobs.thread.is_alive())
        return read_manifest(self.jobs.current)

    def test_failures_are_persistent(self):
        with (
            patch("local_studio.jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command", side_effect=RuntimeError("worker failed")),
        ):
            self.jobs.start(Settings(prompt="Wave"), image_bytes())
            item = self.wait()
        self.assertEqual(item["status"], "failed")
        self.assertIn("worker failed", item["error"])
        self.assertTrue((self.jobs.current / "reference.png").exists())
        self.assertFalse(self.jobs.busy())

    def test_overlong_voice_never_starts_video(self):
        with (
            patch("local_studio.jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command") as command,
            patch("local_studio.jobs.duration", return_value=9),
        ):
            self.jobs.start(Settings(prompt="Wave", narration="Too much narration"), image_bytes())
            item = self.wait()
        self.assertEqual(command.call_count, 1)
        self.assertEqual(item["status"], "failed")
        self.assertIn("Shorten", item["error"])

    def test_cross_manager_lock_and_cancel(self):
        actual = self.jobs._command

        def sleepy(argv, directory, timeout=7200):
            actual([sys.executable, "-c", "import time; time.sleep(30)"], directory, 40)

        with (
            patch("local_studio.jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command", side_effect=sleepy),
        ):
            self.jobs.start(Settings(prompt="Wave"), image_bytes())
            other = JobManager(self.root)
            self.assertTrue(other.busy())
            with self.assertRaises(ValueError):
                other.start(Settings(prompt="Wave"), image_bytes())
            self.jobs.cancel()
            item = self.wait()
        self.assertEqual(item["status"], "cancelled")
        self.assertFalse(self.jobs.busy())

    def test_missing_output_is_not_success(self):
        with (
            patch("local_studio.jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command"),
        ):
            self.jobs.start(Settings(prompt="Wave"), image_bytes())
            item = self.wait()
        self.assertEqual(item["status"], "failed")
        self.assertIn("did not produce", item["error"])

    def test_cancel_started_process_has_single_termination_owner(self):
        actual = self.jobs._command

        def sleepy(argv, directory, timeout=7200):
            actual([sys.executable, "-c", "import time; time.sleep(30)"], directory, 40)

        with (
            patch("local_studio.jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command", side_effect=sleepy),
            patch("local_studio.jobs.os.killpg", wraps=os.killpg) as kill,
        ):
            self.jobs.start(Settings(prompt="Wave"), image_bytes())
            deadline = time.monotonic() + 3
            while self.jobs.process is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertIsNotNone(self.jobs.process)
            self.jobs.cancel()
            item = self.wait()
            self.assertEqual(item["status"], "cancelled")
            self.assertEqual(kill.call_count, 1)

    def test_darwin_signal_race_only_suppresses_exited_process(self):
        process = Mock(pid=123)
        process.poll.side_effect = [None, -15]
        with patch("local_studio.jobs.os.killpg", side_effect=PermissionError()):
            self.jobs._signal_process(process, signal.SIGTERM)
        process.poll.side_effect = [None, None]
        with patch("local_studio.jobs.os.killpg", side_effect=PermissionError()):
            with self.assertRaises(PermissionError):
                self.jobs._signal_process(process, signal.SIGTERM)

    def test_preview_completes_without_video(self):
        with (
            patch("local_studio.jobs.diagnostics", return_value={}),
            patch.object(self.jobs, "_command") as command,
            patch("local_studio.jobs.duration", return_value=1),
        ):
            self.jobs.start(Settings(prompt="Voice", narration="Hello"), preview=True)
            item = self.wait()
        self.assertEqual(item["status"], "complete")
        self.assertEqual(item["kind"], "voice")
        self.assertEqual(command.call_count, 1)


class UITests(unittest.TestCase):
    def test_empty_studio_and_defaults(self):
        from streamlit.testing.v1 import AppTest
        from local_studio.story_jobs import StoryJobs

        with tempfile.TemporaryDirectory() as root:
            with (
                patch("local_studio.jobs.JobManager", return_value=JobManager(Path(root))),
                patch("local_studio.story_ui.story_manager", return_value=StoryJobs(Path(root))),
            ):
                app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
                app.run(timeout=20)
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox[0].value, "Short scene · 3 seconds")
        self.assertTrue(next(b for b in app.button if "Animate on" in b.label).disabled)


if __name__ == "__main__":
    unittest.main()
