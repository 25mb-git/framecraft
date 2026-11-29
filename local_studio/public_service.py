"""Bounded public-demo queue with persistent quotas and private visitor workspaces."""

import atexit
import base64
from contextlib import contextmanager
import fcntl
import hashlib
from io import BytesIO
from pathlib import Path
import secrets
import shutil
import sqlite3
import threading
import time
import uuid
from PIL import Image
from .config import ROOT
from .direct_scene import create_scene, create_selected_scene, approve_preview, preview_token
from .media import save_reference
from .selection import mask_region, validate_regions
from .story import StoryStore, production_fingerprint
from .story_jobs import StoryJobs

TTL = 24 * 3600
MAX_BODY = 9 * 1024 * 1024
MAX_UPLOAD = 2 * 1024 * 1024
MAX_STORAGE = 512 * 1024 * 1024
MAX_SESSIONS = 40
MAX_QUEUE = 3
PUBLIC_ERROR = "This render could not finish. Try a simpler scene later."


class PublicError(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status
        super().__init__(message)


class PublicRunner(StoryJobs):
    def _command(self, argv, directory, timeout=7200):
        return super()._command(argv, directory, min(timeout, 600))


class PublicService:
    def __init__(self, runtime=ROOT, data=None, clock=time.time, runner_factory=PublicRunner):
        self.runtime = Path(runtime).resolve()
        self.data = Path(data or self.runtime / "public_data").resolve()
        if self.data == self.runtime or self.data in [
            self.runtime / name for name in ["assets", "stories", "outputs", "models"]
        ]:
            raise ValueError("Public data must use a separate directory.")
        self.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.visitors = self.data / "visitors"
        self.visitors.mkdir(exist_ok=True, mode=0o700)
        self.clock, self.runner_factory = clock, runner_factory
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = self.cleaner = None
        self.current_runner = None
        self.current_task = None
        self.preparing = set()
        self.conversion_slot = threading.BoundedSemaphore(1)
        self.lock = threading.RLock()
        self.service_lock = None
        with self.db() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, token_hash TEXT UNIQUE, csrf TEXT, created REAL, expires REAL);
                CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, owner TEXT, kind TEXT, status TEXT, draft TEXT,
                created REAL, updated REAL, error TEXT, FOREIGN KEY(owner) REFERENCES sessions(id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS events (bucket TEXT, occurred REAL);
                CREATE INDEX IF NOT EXISTS event_bucket_time ON events(bucket, occurred);
                CREATE INDEX IF NOT EXISTS tasks_owner ON tasks(owner);""")
        atexit.register(self.close)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.data / "state.sqlite", timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _quota(self, db, bucket, limit):
        now = self.clock()
        count = db.execute(
            "SELECT COUNT(*) FROM events WHERE bucket=? AND occurred>?", (bucket, now - 3600)
        ).fetchone()[0]
        if count >= limit:
            raise PublicError("The demo has reached its hourly limit. Please try again later.", 429)
        db.execute("INSERT INTO events VALUES (?,?)", (bucket, now))

    def begin_conversion(self, owner):
        if not self.conversion_slot.acquire(blocking=False):
            raise PublicError("Another photo is being prepared. Please try again shortly.", 429)
        try:
            with self.lock, self.db() as db:
                self._quota(db, "photo_" + owner, 24)
                self._quota(db, "all_photos", 120)
        except Exception:
            self.conversion_slot.release()
            raise

    def new_session(self):
        now = self.clock()
        token, identifier, csrf = (
            secrets.token_urlsafe(32),
            uuid.uuid4().hex,
            secrets.token_urlsafe(32),
        )
        with self.lock, self.db() as db:
            if db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] >= MAX_SESSIONS:
                raise PublicError("The demo is full right now. Please return later.", 429)
            self._quota(db, "new_sessions", 60)
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?,?)",
                (identifier, hashlib.sha256(token.encode()).hexdigest(), csrf, now, now + TTL),
            )
        return token, {"id": identifier, "csrf": csrf, "expires": now + TTL}

    def session(self, token):
        if not isinstance(token, str) or len(token) != 43:
            raise PublicError("Start a new demo session.", 401)
        with self.db() as db:
            row = db.execute(
                "SELECT id,csrf,expires FROM sessions WHERE token_hash=?",
                (hashlib.sha256(token.encode()).hexdigest(),),
            ).fetchone()
        if not row or row["expires"] <= self.clock():
            raise PublicError("Your demo session has expired. Reload to start again.", 401)
        return dict(row)

    def _workspace(self, owner):
        # IDs are generated by the service and looked up from the session cookie.
        if len(owner) != 32 or any(c not in "0123456789abcdef" for c in owner):
            raise PublicError("Session not found.", 404)
        return self.visitors / owner

    def _storage(self):
        return sum(
            p.stat().st_size for p in self.data.rglob("*") if p.is_file() and not p.is_symlink()
        )

    def _admit(self, db, owner, kind):
        session = db.execute("SELECT expires FROM sessions WHERE id=?", (owner,)).fetchone()
        if not session or session[0] <= self.clock():
            raise PublicError("Your demo session has expired.", 401)
        if db.execute(
            "SELECT COUNT(*) FROM tasks WHERE owner=? AND status IN ('preparing','queued','running')",
            (owner,),
        ).fetchone()[0]:
            raise PublicError("Wait for your current job or cancel it first.", 409)
        if (
            db.execute(
                "SELECT COUNT(*) FROM tasks WHERE status IN ('preparing','queued','running')"
            ).fetchone()[0]
            >= MAX_QUEUE + 1
        ):
            raise PublicError("The render queue is full. Please try again later.", 429)
        active = db.execute(
            "SELECT COUNT(*) FROM tasks WHERE status IN ('preparing','queued','running')"
        ).fetchone()[0]
        if owner in self.preparing:
            raise PublicError("Your upload is still being prepared.", 409)
        if self._storage() + (active + 1) * 48 * 1024 * 1024 > MAX_STORAGE:
            raise PublicError("Demo storage is full. Please try again later.", 429)
        self._quota(db, "all_jobs", 12)
        self._quota(db, "visitor_" + owner, 4)
        if kind == "film":
            self._quota(db, "all_films", 4)
            self._quota(db, "films_" + owner, 1)

    def create_preview(self, owner, request):
        parsed = parse_request(request)
        task = uuid.uuid4().hex
        now = self.clock()
        # Reserve a queue slot and durable quotas before image decoding/writing.
        with self.lock, self.db() as db:
            self._admit(db, owner, "images")
            db.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
                (task, owner, "images", "preparing", None, now, now, None),
            )
            self.preparing.add(owner)
        try:
            workspace = self._workspace(owner)
            store = StoryStore(workspace)
            staging = workspace / "incoming" / task
            staging.mkdir(parents=True)
            originals, selections, settings = [], [], []
            for index, value in enumerate(parsed["references"]):
                data = decode_image(value["image"])
                source = staging / f"reference_{index}.png"
                normalize_image(data, source)
                normalized = source.read_bytes()
                # Browser coordinates are relative to the same oriented/normalized image.
                regions = value.get("regions", [value.get("region")])
                validate_regions(
                    {"source_hash": "public", "dirty": False, "regions": regions},
                    "public",
                    len(parsed["characters"]),
                )
                originals.append(normalized)
                selections.append(
                    {
                        "source_hash": hashlib.sha256(normalized).hexdigest(),
                        "dirty": False,
                        "regions": regions,
                    }
                )
            for index, encoded in enumerate(parsed["settings"]):
                data = decode_image(encoded)
                path = staging / f"setting_{index}.png"
                normalize_image(data, path)
                settings.append(path.read_bytes())
            if parsed["legacy"]:
                draft = create_scene(
                    store,
                    originals,
                    [
                        mask_region(image, selection["regions"][0])
                        for image, selection in zip(originals, selections)
                    ],
                    parsed["description"],
                    None,
                    parsed["prompt"],
                    parsed["prompt"],
                    parsed["narration"],
                    settings,
                    frames=73,
                )
            else:
                draft = create_selected_scene(
                    store,
                    originals,
                    parsed["characters"],
                    selections,
                    parsed["prompt"],
                    parsed["prompt"],
                    parsed["narration"],
                    settings,
                    frames=73,
                )
                if len(parsed["characters"]) == 1:
                    # One slot may describe a whole group or multiple views of it.
                    # Keep its names/geometry, without forcing a one-figure scene.
                    draft["scenes"][0]["all_selected_refs"] = False
            draft["references_reviewed"] = True
            store.save(draft)
            shutil.rmtree(staging)
            with self.db() as db:
                db.execute(
                    "UPDATE tasks SET draft=?,status='queued',updated=? WHERE id=? AND status='preparing'",
                    (draft["id"], self.clock(), task),
                )
            self.wake.set()
            return task
        except Exception:
            with self.db() as db:
                db.execute(
                    "UPDATE tasks SET status='failed',error=?,updated=? WHERE id=?",
                    (
                        "The uploaded images or selections could not be prepared.",
                        self.clock(),
                        task,
                    ),
                )
            raise PublicError(
                "The uploaded images or selections could not be prepared. Check the selection and try a smaller PNG, JPEG, or WebP."
            ) from None
        finally:
            with self.lock:
                self.preparing.discard(owner)

    def owned_task(self, owner, task):
        with self.db() as db:
            row = db.execute("SELECT * FROM tasks WHERE owner=? AND id=?", (owner, task)).fetchone()
        if not row:
            raise PublicError("Job not found.", 404)
        return dict(row)

    def animate(self, owner, preview):
        task = self.owned_task(owner, preview)
        if task["kind"] != "images" or task["status"] != "complete":
            raise PublicError("Finish and review a scene preview first.", 409)
        store = StoryStore(self._workspace(owner))
        draft = store.load(task["draft"])
        if not preview_token(draft, store):
            raise PublicError("This preview is no longer available. Create a new scene.", 409)
        identifier, now = uuid.uuid4().hex, self.clock()
        with self.lock, self.db() as db:
            self._admit(db, owner, "film")
            approve_preview(draft, store)
            db.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
                (identifier, owner, "film", "queued", task["draft"], now, now, None),
            )
        self.wake.set()
        return identifier

    def cancel(self, owner, task):
        self.owned_task(owner, task)
        with self.lock, self.db() as db:
            db.execute(
                "UPDATE tasks SET status='cancelled',updated=? WHERE id=? AND owner=? AND status IN ('preparing','queued','running')",
                (self.clock(), task, owner),
            )
            if self.current_task == task and self.current_runner:
                self.current_runner.cancel()
        self.wake.set()

    def status(self, owner, task):
        row = self.owned_task(owner, task)
        position = 0
        if row["status"] == "queued":
            with self.db() as db:
                position = db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE status IN ('queued','running') AND created<=?",
                    (row["created"],),
                ).fetchone()[0]
        return {
            "id": row["id"],
            "kind": row["kind"],
            "status": row["status"],
            "queue_position": position,
            "error": row["error"],
        }

    def tasks(self, owner):
        with self.db() as db:
            ids = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM tasks WHERE owner=? ORDER BY created DESC LIMIT 8", (owner,)
                )
            ]
        return [self.status(owner, identifier) for identifier in ids]

    def media(self, owner, task):
        row = self.owned_task(owner, task)
        if row["status"] != "complete":
            raise PublicError("Media not available.", 404)
        store = StoryStore(self._workspace(owner))
        draft = store.load(row["draft"])
        folder = store.stories / draft["id"]
        if row["kind"] == "images":
            if not preview_token(draft, store):
                raise PublicError("Preview no longer available.", 404)
            path, kind = folder / "scenes/0/reference.png", "image/png"
        else:
            if draft.get("film_fingerprint") != production_fingerprint(draft, store):
                raise PublicError("Video no longer available.", 404)
            path, kind = folder / "film.mp4", "video/mp4"
        if (
            not path.is_file()
            or path.is_symlink()
            or not path.resolve().is_relative_to(self._workspace(owner))
        ):
            raise PublicError("Media not available.", 404)
        return path, kind

    def start(self):
        self.service_lock = (self.data / ".service.lock").open("a")
        try:
            fcntl.flock(self.service_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.service_lock.close()
            self.service_lock = None
            raise RuntimeError("A public demo service is already running.") from None
        with self.db() as db:
            db.execute(
                "UPDATE tasks SET status='failed',error=? WHERE status IN ('preparing','running')",
                ("The service restarted. Please try again.",),
            )
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.cleaner = threading.Thread(target=self._cleanup_loop, daemon=True)
        self.thread.start()
        self.cleaner.start()

    def _loop(self):
        while not self.stop.is_set():
            with self.db() as db:
                row = db.execute(
                    "SELECT * FROM tasks WHERE status='queued' ORDER BY created LIMIT 1"
                ).fetchone()
                if row:
                    db.execute(
                        "UPDATE tasks SET status='running',updated=? WHERE id=?",
                        (self.clock(), row["id"]),
                    )
            if not row:
                self.wake.wait(1)
                self.wake.clear()
                continue
            self._run_task(dict(row))

    def _run_task(self, task):
        runner = self.runner_factory(self.runtime, data_root=self._workspace(task["owner"]))
        with self.lock:
            self.current_runner, self.current_task = runner, task["id"]
        deadline = time.monotonic() + 900
        try:
            while True:
                if self.stop.is_set() or time.monotonic() > deadline:
                    raise PublicError("The studio is busy. Please try again later.")
                if self.owned_task(task["owner"], task["id"])["status"] == "cancelled":
                    return
                if runner.busy():
                    self.stop.wait(0.5)
                    continue
                try:
                    runner.launch(task["draft"], task["kind"])
                    break
                except ValueError:
                    if runner.busy():
                        self.stop.wait(0.5)
                        continue
                    raise
            while runner.thread.is_alive():
                if (
                    self.stop.wait(0.25)
                    or time.monotonic() > deadline
                    or self.owned_task(task["owner"], task["id"])["status"] == "cancelled"
                ):
                    runner.cancel()
                runner.thread.join(0.1)
            draft = runner.store.load(task["draft"])
            complete = draft["status"] in {"images_ready", "complete"}
            error = (
                None
                if complete
                else (
                    "Your narration is too long for a three-second clip. Create a new preview with fewer words."
                    if "narration is" in (draft.get("error") or "").lower()
                    else PUBLIC_ERROR
                )
            )
            with self.db() as db:
                db.execute(
                    "UPDATE tasks SET status=?,error=?,updated=? WHERE id=? AND status='running'",
                    ("complete" if complete else "failed", error, self.clock(), task["id"]),
                )
        except Exception:
            runner.cancel()
            with self.db() as db:
                db.execute(
                    "UPDATE tasks SET status='failed',error=?,updated=? WHERE id=? AND status='running'",
                    (PUBLIC_ERROR, self.clock(), task["id"]),
                )
        finally:
            runner.shutdown()
            with self.lock:
                self.current_runner = self.current_task = None

    def cleanup(self):
        with self.lock, self.db() as db:
            expired = db.execute(
                "SELECT id FROM sessions WHERE expires<=?", (self.clock(),)
            ).fetchall()
            for (owner,) in expired:
                if owner in self.preparing:
                    continue
                current = db.execute(
                    "SELECT owner FROM tasks WHERE id=?", (self.current_task,)
                ).fetchone()
                if current and current[0] == owner:
                    if self.current_runner:
                        self.current_runner.cancel()
                    continue
                active = db.execute(
                    "SELECT id FROM tasks WHERE owner=? AND status IN ('preparing','running')",
                    (owner,),
                ).fetchall()
                if active:
                    if self.current_task in [row[0] for row in active] and self.current_runner:
                        self.current_runner.cancel()
                    continue
                shutil.rmtree(self._workspace(owner), ignore_errors=True)
                db.execute("DELETE FROM sessions WHERE id=?", (owner,))
            db.execute("DELETE FROM events WHERE occurred<?", (self.clock() - 3600,))

    def _cleanup_loop(self):
        while not self.stop.is_set():
            self.cleanup()
            self.stop.wait(60)

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.current_runner:
            self.current_runner.cancel()
        for thread in [self.thread, self.cleaner]:
            if thread and thread is not threading.current_thread():
                thread.join(8)
        if self.service_lock:
            self.service_lock.close()
            self.service_lock = None


def decode_image(encoded):
    if not isinstance(encoded, str) or len(encoded) > ((MAX_UPLOAD + 2) // 3) * 4:
        raise ValueError("Image too large.")
    data = base64.b64decode(encoded, validate=True)
    if len(data) > MAX_UPLOAD:
        raise ValueError("Image too large.")
    with Image.open(BytesIO(data)) as image:
        if image.format not in {"PNG", "JPEG", "WEBP"} or image.width * image.height > 4_000_000:
            raise ValueError("Use a PNG, JPEG, or WebP with at most four million pixels.")
    return data


def parse_request(request):
    if not isinstance(request, dict) or set(request) - {
        "references",
        "settings",
        "description",
        "characters",
        "prompt",
        "narration",
    }:
        raise PublicError("Invalid scene request.")
    for field, limit, required in [
        ("description", 500, True),
        ("prompt", 1200, True),
        ("narration", 80, False),
    ]:
        value = request.get(field, "")
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise PublicError(
                "Add a short character description and scene prompt; keep narration to a few words."
            )
    refs = request.get("references")
    settings = request.get("settings", [])
    if (
        not isinstance(refs, list)
        or not 1 <= len(refs) <= 2
        or not isinstance(settings, list)
        or len(settings) > 1
    ):
        raise PublicError("Use one or two character references and at most one setting image.")
    if any(
        not isinstance(ref, dict) or set(ref) not in ({"image", "region"}, {"image", "regions"})
        for ref in refs
    ):
        raise PublicError("Apply a selection to each reference image.")
    characters = request.get(
        "characters", [{"name": "Character 1", "description": request["description"]}]
    )
    if not isinstance(characters, list) or not 1 <= len(characters) <= 3:
        raise PublicError("Choose one to three named characters.")
    names = []
    for character in characters:
        if not isinstance(character, dict) or set(character) != {"name", "description"}:
            raise PublicError("Name and describe each character.")
        for field, limit in [("name", 80), ("description", 500)]:
            if (
                not isinstance(character[field], str)
                or not character[field].strip()
                or len(character[field]) > limit
            ):
                raise PublicError("Name and describe each character briefly.")
        names.append(character["name"].strip().casefold())
    if len(set(names)) != len(names):
        raise PublicError("Give each character a different name.")
    count = sum(
        len(ref.get("regions", [ref.get("region")]))
        if isinstance(ref.get("regions", []), list)
        else 100
        for ref in refs
    )
    if count + len(settings) > 6:
        raise PublicError("Use at most six selected references including the setting image.")
    return {
        "legacy": "characters" not in request,
        "characters": characters,
        "references": refs,
        "settings": settings,
        "description": request["description"],
        "prompt": request["prompt"],
        "narration": request.get("narration", ""),
    }


def normalize_image(data, destination):
    save_reference(data, destination)
    with Image.open(destination) as image:
        image.thumbnail((1024, 1024))
        image.save(destination, "PNG")
