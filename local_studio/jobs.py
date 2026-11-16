"""Single-device job queue with persistent results and cancellable process groups."""

import atexit
from dataclasses import asdict
from datetime import datetime, timezone
import fcntl
import json
import os
import signal
import subprocess
import threading
import time
import uuid

from local_studio.config import ROOT, diagnostics, offline_env, video_command
from local_studio.media import duration, mux_command, save_reference, validate_video

TERMINAL = {"complete", "failed", "cancelled", "interrupted"}


def read_manifest(directory):
    try:
        return json.loads((directory / "project.json").read_text())
    except (OSError, ValueError):
        return None


def write_manifest(directory, manifest):
    temporary = directory / "project.json.tmp"
    temporary.write_text(json.dumps(manifest, indent=2))
    temporary.replace(directory / "project.json")


class Cancelled(Exception):
    pass


class JobManager:
    def __init__(self, root=ROOT):
        self.root = root
        self.outputs = root / "outputs"
        self.outputs.mkdir(parents=True, exist_ok=True)
        self.mutex = threading.RLock()
        self.cancel_event = threading.Event()
        self.thread = None
        self.process = None
        self.current = None
        atexit.register(self.shutdown)

    def busy(self):
        with self.mutex:
            if self.thread and self.thread.is_alive():
                return True
            with (self.outputs / ".render.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return False
                except BlockingIOError:
                    return True

    def start(self, settings, image=None, preview=False):
        settings.validate()
        with self.mutex:
            if self.thread and self.thread.is_alive():
                raise ValueError("A local job is already running. Wait or cancel it first.")
            lock = (self.outputs / ".render.lock").open("a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                raise ValueError(
                    "Another studio process is using the models. Wait for it to finish."
                ) from None
            try:
                speech = settings.speech if settings.narration.strip() else "none"
                checks = diagnostics(self.root, speech, settings.voice, video=not preview)
                missing = [key for key, ready in checks.items() if not ready]
                if missing:
                    raise ValueError("Setup needed: " + ", ".join(missing))
                if preview and not settings.narration.strip():
                    raise ValueError("Enter narration to preview a voice.")
                directory = self.outputs / (
                    datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
                )
                directory.mkdir()
                if not preview:
                    save_reference(image or b"", directory / "reference.png")
                (directory / "request.json").write_text(json.dumps(asdict(settings)))
                manifest = {
                    "id": directory.name,
                    "created": datetime.now(timezone.utc).isoformat(),
                    "status": "queued",
                    "stage": "Preparing",
                    "kind": "voice" if preview else "video",
                    "settings": asdict(settings),
                    "error": None,
                }
                write_manifest(directory, manifest)
                self.cancel_event.clear()
                self.current = directory
                self.thread = threading.Thread(
                    target=self._run, args=(directory, settings, preview, lock), daemon=True
                )
                self.thread.start()
                return directory.name
            except Exception:
                lock.close()
                raise

    def cancel(self):
        # The worker owns process termination; issuing signals here races its wait loop.
        self.cancel_event.set()

    def shutdown(self):
        self.cancel()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=7)

    @staticmethod
    def _signal_process(process, sig):
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            # Darwin may report EPERM for an exited, unreaped process group.
            # Reap it, but never hide a permission failure for a live worker.
            if process.poll() is None:
                raise

    def _command(self, argv, directory, timeout=7200):
        if self.cancel_event.is_set():
            raise Cancelled()
        with (directory / "render.log").open("a") as log:
            with self.mutex:
                if self.cancel_event.is_set():
                    raise Cancelled()
                process = subprocess.Popen(
                    argv,
                    cwd=self.root,
                    env=offline_env(),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
                self.process = process
            start = time.monotonic()
            try:
                while process.poll() is None:
                    if self.cancel_event.wait(0.2) or time.monotonic() - start > timeout:
                        try:
                            self._signal_process(process, signal.SIGTERM)
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            self._signal_process(process, signal.SIGKILL)
                            process.wait(timeout=3)
                        except ProcessLookupError:
                            pass
                        if self.cancel_event.is_set():
                            raise Cancelled()
                        raise TimeoutError(
                            "This stage exceeded its time limit. See the render log."
                        )
                if self.cancel_event.is_set():
                    raise Cancelled()
                if process.returncode:
                    raise RuntimeError(
                        f"Local worker exited with code {process.returncode}. See the render log for details."
                    )
            finally:
                with self.mutex:
                    self.process = None

    def _run(self, directory, settings, preview, lock):
        manifest = read_manifest(directory)
        start = time.monotonic()

        def stage(label):
            manifest.update(status="running", stage=label)
            write_manifest(directory, manifest)

        try:
            audio = directory / "narration.wav"
            if settings.narration.strip():
                stage("Synthesizing local narration")
                self._command(
                    [
                        str(self.root / ".venv/bin/python"),
                        "-m",
                        "local_studio.speech",
                        str(directory / "request.json"),
                        str(audio),
                    ],
                    directory,
                    180,
                )
                speech_seconds = duration(audio)
                manifest["narration_seconds"] = speech_seconds
                if not preview and speech_seconds > settings.seconds:
                    raise ValueError(
                        f"Narration is {speech_seconds:.2f}s but your clip is {settings.seconds:.2f}s. Shorten the text or choose a longer clip. Your voice preview is saved; video rendering has not started."
                    )
            if not preview:
                stage("Animating your image · local LTX 2.3")
                self._command(video_command(settings, directory, self.root), directory)
                validate_video(directory / "motion.mp4", settings)
                stage("Assembling your film")
                if settings.narration.strip():
                    self._command(
                        mux_command(
                            directory / "motion.mp4",
                            audio,
                            directory / "final.mp4",
                            settings.seconds,
                        ),
                        directory,
                        120,
                    )
                else:
                    (directory / "motion.mp4").replace(directory / "final.mp4")
                validate_video(
                    directory / "final.mp4", settings, audio=bool(settings.narration.strip())
                )
            if self.cancel_event.is_set():
                raise Cancelled()
            manifest.update(status="complete", stage="Ready to play")
        except Cancelled:
            manifest.update(status="cancelled", stage="Cancelled")
        except Exception as error:
            manifest.update(status="failed", stage="Needs attention", error=str(error))
        finally:
            manifest["elapsed_seconds"] = round(time.monotonic() - start, 2)
            write_manifest(directory, manifest)
            lock.close()

    def library(self):
        active = self.busy()
        projects = []
        for directory in sorted(self.outputs.iterdir(), reverse=True):
            if not directory.is_dir():
                continue
            manifest = read_manifest(directory)
            if manifest:
                if not active and manifest["status"] not in TERMINAL:
                    manifest.update(
                        status="interrupted",
                        stage="Interrupted",
                        error="The app stopped before this job finished. Start a new render.",
                    )
                projects.append((directory, manifest))
        return projects
