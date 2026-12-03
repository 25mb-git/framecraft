import base64
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from PIL import Image
from starlette.testclient import TestClient
from local_studio.public_app import create_app
from local_studio.public_service import PublicService, PublicError, TTL, MAX_BODY
from local_studio.story_jobs import StoryJobs


def request_data():
    output = io.BytesIO()
    Image.new("RGB", (64, 64), "red").save(output, "PNG")
    return {
        "description": "A red character",
        "prompt": "Eating sushi",
        "references": [
            {
                "image": base64.b64encode(output.getvalue()).decode(),
                "region": {"character": 0, "kind": "box", "points": [[0, 0], [1, 1]]},
            }
        ],
    }


class PublicTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 100000.0
        self.service = PublicService(data=Path(self.temp.name), clock=lambda: self.now)
        self.addCleanup(self.service.close)
        self.app = create_app(
            self.service, origin="http://testserver", secure=False, start_workers=False
        )
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        session = self.client.get("/api/session").json()
        self.headers = {"Origin": "http://testserver", "X-Framecraft-CSRF": session["csrf"]}
        self.owner = self.service.session(self.client.cookies["framecraft_visitor"])["id"]

    def preview(self):
        response = self.client.post("/api/preview", json=request_data(), headers=self.headers)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()["id"]

    def test_owner_checks_and_private_files_not_exposed(self):
        task = self.preview()
        with TestClient(self.app) as stranger:
            session = stranger.get("/api/session").json()
            headers = {"Origin": "http://testserver", "X-Framecraft-CSRF": session["csrf"]}
            for suffix in ["", "/media"]:
                self.assertEqual(stranger.get("/api/tasks/" + task + suffix).status_code, 404)
            for suffix in ["/cancel", "/animate"]:
                self.assertEqual(
                    stranger.post(
                        "/api/tasks/" + task + suffix, json={}, headers=headers
                    ).status_code,
                    404,
                )
        for url in ["/outputs/secret.mp4", "/assets/state.sqlite", "/assets/../app.py"]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotIn("draft", self.client.get("/api/tasks/" + task).json())
        self.assertEqual(
            self.client.post(
                "/api/tasks/" + task + "/animate", json={}, headers=self.headers
            ).status_code,
            409,
        )

    def test_public_modules_are_served_only_from_explicit_asset_routes(self):
        for name in ["state", "api", "dom", "references", "editor", "results"]:
            response = self.client.get("/assets/" + name + ".mjs")
            self.assertEqual(response.status_code, 200)
            self.assertIn("text/javascript", response.headers["content-type"])
        self.assertEqual(self.client.get("/assets/secret.mjs").status_code, 404)

    def test_csrf_body_and_cookie(self):
        self.assertEqual(self.client.post("/api/preview", json=request_data()).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/preview",
                json=request_data(),
                headers={**self.headers, "Origin": "https://evil.example"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/preview",
                content="{}",
                headers={
                    **self.headers,
                    "Content-Type": "application/json",
                    "Content-Length": str(MAX_BODY + 1),
                },
            ).status_code,
            413,
        )
        with TestClient(create_app(self.service, start_workers=False)) as secure:
            cookie = secure.get("/api/session").headers["set-cookie"].lower()
            for flag in ["secure", "httponly", "samesite=strict"]:
                self.assertIn(flag, cookie)

    def test_old_hourly_events_do_not_limit_generation_or_sessions(self):
        with self.service.db() as db:
            for bucket in [
                "all_jobs",
                "visitor_" + self.owner,
                "all_films",
                "films_" + self.owner,
                "new_sessions",
            ]:
                db.executemany("INSERT INTO events VALUES (?,?)", [(bucket, self.now)] * 150)
        other = PublicService(data=Path(self.temp.name), clock=lambda: self.now)
        self.addCleanup(other.close)
        for _ in range(16):
            task = other.create_preview(self.owner, request_data())
            other.cancel(self.owner, task)
        for _ in range(6):
            with other.db() as db:
                other._admit(db, self.owner, "film")
        for _ in range(65):
            _, session = other.new_session()
            with other.db() as db:
                db.execute("DELETE FROM sessions WHERE id=?", (session["id"],))
        for _ in range(39):
            other.new_session()
        with self.assertRaises(PublicError) as error:
            other.new_session()
        self.assertEqual(error.exception.status, 429)

    def test_queue_capacity_cleanup_and_cancelled_active_protection(self):
        first = self.preview()
        for _ in range(3):
            _, session = self.service.new_session()
            self.service.create_preview(session["id"], request_data())
        _, session = self.service.new_session()
        with self.assertRaises(PublicError) as caught:
            self.service.create_preview(session["id"], request_data())
        self.assertEqual(caught.exception.status, 429)
        self.service.current_task = first
        self.service.current_runner = Mock()
        self.service.cancel(self.owner, first)
        self.now += TTL + 1
        self.service.cleanup()
        self.assertTrue(self.service._workspace(self.owner).exists())
        self.service.current_task = self.service.current_runner = None
        self.service.cleanup()
        self.assertFalse(self.service._workspace(self.owner).exists())
        with self.assertRaises(PublicError):
            self.service.owned_task(self.owner, first)

    def test_storage_and_selection_bounds(self):
        with patch.object(self.service, "_storage", return_value=512 * 1024 * 1024):
            response = self.client.post("/api/preview", json=request_data(), headers=self.headers)
            self.assertEqual(response.status_code, 429)
        bad = request_data()
        bad["references"][0]["region"]["points"] = [[-1, 0], [1, 1]]
        response = self.client.post("/api/preview", json=bad, headers=self.headers)
        self.assertEqual(response.status_code, 400)

    def test_runtime_lock_is_shared_but_store_is_separate(self):
        runtime = Path(self.temp.name) / "runtime"
        runtime.mkdir()
        visitor = Path(self.temp.name) / "visitor"
        runner = StoryJobs(runtime, data_root=visitor)
        self.addCleanup(runner.shutdown)
        self.assertEqual(runner.root, runtime)
        self.assertEqual(runner.outputs, runtime / "outputs")
        self.assertEqual(runner.store.stories, visitor / "stories")

    def test_preview_approval_and_media_ranges_validate_saved_content(self):
        from local_studio.story import StoryStore, production_fingerprint, file_hash

        task = self.preview()
        row = self.service.owned_task(self.owner, task)
        store = StoryStore(self.service._workspace(self.owner))
        draft = store.load(row["draft"])
        folder = store.stories / draft["id"]
        preview = folder / "scenes/0/reference.png"
        preview.parent.mkdir(parents=True)
        Image.new("RGB", (512, 320), "blue").save(preview)
        draft.update(
            preview_fingerprint=production_fingerprint(draft, store),
            preview_sha=file_hash(preview),
            status="images_ready",
        )
        store.save(draft)
        with self.service.db() as db:
            db.execute("UPDATE tasks SET status='complete' WHERE id=?", (task,))
        response = self.client.get("/api/tasks/" + task + "/media", headers={"Range": "bytes=0-7"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, preview.read_bytes()[:8])
        animation = self.service.animate(self.owner, task)
        self.assertEqual(self.service.owned_task(self.owner, animation)["kind"], "film")
        self.assertTrue(store.load(draft["id"])["approved_preview"])
        self.service.cancel(self.owner, animation)
        for _ in range(5):
            repeated = self.service.animate(self.owner, task)
            self.service.cancel(self.owner, repeated)
        Image.new("RGB", (512, 320), "green").save(preview)
        self.assertEqual(self.client.get("/api/tasks/" + task + "/media").status_code, 404)
        with self.assertRaises(PublicError):
            self.service.animate(self.owner, task)

    def test_queue_runner_waits_for_shared_lock_and_finishes(self):
        import threading
        from local_studio.story import StoryStore, production_fingerprint, file_hash

        service = self.service

        class Runner:
            def __init__(self, root, data_root):
                self.store = StoryStore(data_root)
                self.waited = False

            def busy(self):
                if not self.waited:
                    self.waited = True
                    return True
                return False

            def launch(self, identifier, kind):
                def render():
                    draft = self.store.load(identifier)
                    path = self.store.stories / identifier / "scenes/0/reference.png"
                    path.parent.mkdir(parents=True)
                    Image.new("RGB", (512, 320), "blue").save(path)
                    draft.update(
                        status="images_ready",
                        preview_sha=file_hash(path),
                        preview_fingerprint=production_fingerprint(draft, self.store),
                    )
                    self.store.save(draft)

                self.thread = threading.Thread(target=render)
                self.thread.start()

            def cancel(self):
                pass

            def shutdown(self):
                pass

        service.runner_factory = Runner
        task = self.preview()
        with service.db() as db:
            db.execute("UPDATE tasks SET status='running' WHERE id=?", (task,))
        service._run_task(service.owned_task(self.owner, task))
        self.assertEqual(service.status(self.owner, task)["status"], "complete")
        self.assertEqual(self.client.get("/api/tasks/" + task + "/media").status_code, 200)

    def test_same_photo_creates_three_distinct_named_references(self):
        from local_studio.story import StoryStore, scene_references

        data = request_data()
        data["characters"] = [
            {"name": name, "description": name + " figurine"} for name in ["Cap", "Tall", "Small"]
        ]
        data["references"][0].pop("region")
        data["references"][0]["regions"] = [
            {"character": i, "kind": "box", "points": [[i / 3, 0], [(i + 1) / 3, 1]]}
            for i in range(3)
        ]
        result = self.client.post("/api/preview", json=data, headers=self.headers)
        self.assertEqual(result.status_code, 202, result.text)
        row = self.service.owned_task(self.owner, result.json()["id"])
        store = StoryStore(self.service._workspace(self.owner))
        draft = store.load(row["draft"])
        self.assertEqual(len(set(draft["cast_ids"])), 3)
        refs, labels = scene_references(draft, 0, store)
        self.assertEqual(len(refs), 3)
        self.assertIn("exactly 3 distinct named characters", labels)
        for name in ["Cap", "Tall", "Small"]:
            self.assertIn(name, labels)
        self.assertTrue((store.stories / draft["id"] / "sources/0.png").is_file())
        self.assertEqual(len(draft["selection_metadata"]["sources"][0]["regions"]), 3)

    def test_multiregion_budget_and_image_formats(self):
        from local_studio.public_service import decode_image

        for format in ["PNG", "JPEG"]:
            output = io.BytesIO()
            Image.new("RGB", (64, 64), "blue").save(output, format)
            self.assertEqual(
                decode_image(base64.b64encode(output.getvalue()).decode()), output.getvalue()
            )
        with self.assertRaises(Exception):
            decode_image(base64.b64encode(b"not an image").decode())
        data = request_data()
        data["characters"] = [{"name": str(i), "description": "figure"} for i in range(3)]
        reference = {
            "image": data["references"][0]["image"],
            "regions": [
                {"character": i, "kind": "box", "points": [[0, 0], [1, 1]]} for i in range(3)
            ],
        }
        data["references"] = [reference, reference]
        data["settings"] = [reference["image"]]
        response = self.client.post("/api/preview", json=data, headers=self.headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn("six", response.json()["error"])

    def test_single_slot_group_and_legacy_do_not_force_one_figure(self):
        from local_studio.story import StoryStore, scene_references

        for legacy in [True, False]:
            with self.subTest(legacy=legacy):
                _, session = self.service.new_session()
                data = request_data()
                data["description"] = "A group of three green figurines"
                data["prompt"] = "All three figurines eat sushi together"
                data["references"] *= 2
                if not legacy:
                    data["characters"] = [
                        {"name": "Smiski group", "description": data["description"]}
                    ]
                task = self.service.create_preview(session["id"], data)
                row = self.service.owned_task(session["id"], task)
                store = StoryStore(self.service._workspace(session["id"]))
                draft = store.load(row["draft"])
                refs, description = scene_references(draft, 0, store)
                self.assertEqual(len(draft["cast_ids"]), 1)
                self.assertEqual(len(refs), 2)
                self.assertIn("three green figurines", description)
                self.assertNotIn("exactly 1", description)
                if not legacy:
                    self.assertIn("Smiski group", description)
                    self.assertEqual(len(draft["selection_metadata"]["sources"]), 2)

    def test_six_views_of_one_character_reach_conditioning_without_truncation(self):
        from local_studio.story import StoryStore, scene_references
        from local_studio.story_jobs import conditioning_references

        data = request_data()
        data["characters"] = [{"name": "Green figure", "description": "A green figure"}]
        reference = data["references"][0]
        data["references"] = [reference for _ in range(6)]
        task = self.service.create_preview(self.owner, data)
        row = self.service.owned_task(self.owner, task)
        store = StoryStore(self.service._workspace(self.owner))
        draft = store.load(row["draft"])
        self.assertEqual(store.character(draft["cast_ids"][0])["count"], 6)
        refs, labels = scene_references(draft, 0, store)
        self.assertEqual(len(refs), 6)
        self.assertIn("Reference image 6", labels)
        self.assertNotIn("exactly 1", labels)
        folder = store.stories / draft["id"] / "conditioning-test"
        folder.mkdir()
        self.assertEqual(len(conditioning_references(refs, folder)), 6)
        self.service.cancel(self.owner, task)
        data["settings"] = [reference["image"]]
        with self.assertRaises(PublicError):
            self.service.create_preview(self.owner, data)
        data["references"] = data["references"][:5]
        task = self.service.create_preview(self.owner, data)
        draft = store.load(self.service.owned_task(self.owner, task)["draft"])
        refs, labels = scene_references(draft, 0, store)
        self.assertEqual(len(refs), 6)
        self.assertIn("Reference image 6 shows the desired setting", labels)

    def test_empty_selected_sources_are_rejected(self):
        data = request_data()
        data["references"][0] = {"image": data["references"][0]["image"], "regions": []}
        with self.assertRaises(PublicError):
            self.service.create_preview(self.owner, data)

    def test_six_regions_in_one_photo_preserve_one_identity_and_all_crops(self):
        from PIL import ImageDraw
        from local_studio.story import StoryStore, scene_references

        image = Image.new("RGB", (600, 120))
        draw = ImageDraw.Draw(image)
        colors = ["red", "green", "blue", "yellow", "purple", "orange"]
        for index, color in enumerate(colors):
            draw.rectangle((index * 100, 0, index * 100 + 99, 119), fill=color)
        output = io.BytesIO()
        image.save(output, "PNG")
        regions = [
            {
                "id": f"view-{index}",
                "character": 0,
                "kind": "box",
                "points": [[index / 6, 0], [(index + 1) / 6, 1]],
            }
            for index in range(6)
        ]
        for explicit_character in [True, False]:
            data = request_data()
            data["references"] = [
                {"image": base64.b64encode(output.getvalue()).decode(), "regions": regions}
            ]
            if explicit_character:
                data["characters"] = [
                    {"name": "Same figure", "description": "Different views of the same figure"}
                ]
            task = self.service.create_preview(self.owner, data)
            store = StoryStore(self.service._workspace(self.owner))
            draft = store.load(self.service.owned_task(self.owner, task)["draft"])
            self.assertEqual(len(draft["cast_ids"]), 1)
            self.assertEqual(store.character(draft["cast_ids"][0])["count"], 6)
            refs, _ = scene_references(draft, 0, store)
            self.assertEqual(len(refs), 6)
            for index, reference in enumerate(refs):
                with Image.open(reference) as crop:
                    self.assertEqual(
                        crop.getpixel((20, 20)), image.getpixel((index * 100 + 20, 20))
                    )
            self.assertEqual(
                [region["id"] for region in draft["selection_metadata"]["sources"][0]["regions"]],
                [region["id"] for region in regions],
            )
            self.service.cancel(self.owner, task)


class BrowserUploadTests(unittest.TestCase):
    def test_shared_canvas_reference_interactions(self):
        import shutil
        import subprocess

        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is needed for shared canvas tests")
        subprocess.run(
            [node, str(Path(__file__).with_name("canvas_references.js"))],
            check=True,
            timeout=15,
            capture_output=True,
        )

    def test_deferred_upload_ordering(self):
        import shutil
        import subprocess

        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is needed for browser upload handler tests")
        subprocess.run(
            [node, str(Path(__file__).with_name("public_uploads.js"))],
            check=True,
            timeout=15,
            capture_output=True,
        )
