import asyncio
import base64
import fcntl
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from PIL import Image
from starlette.testclient import TestClient
from local_studio.photo_suggest import candidate_previews, suggestion_image, suggest
from local_studio.public_app import create_app
from local_studio.public_service import PublicService, PublicError


def photo():
    out = io.BytesIO()
    Image.new("RGB", (96, 96), "red").save(out, "PNG")
    encoded = base64.b64encode(out.getvalue()).decode()
    return out.getvalue(), {
        "image": encoded,
        "source_hash": hashlib.sha256(encoded.encode()).hexdigest(),
    }


def proposals():
    return json.dumps(
        {"proposals": [{"kind": "polygon", "points": [[0, 0], [1, 0], [0, 1]]}]}
    ).encode()


class SuggestionTests(unittest.TestCase):
    def test_thumbnail_matches_applied_outline_and_rejects_invalid_geometry(self):
        data, request = photo()
        self.assertEqual(suggestion_image(request)[0], data)
        candidate = candidate_previews(data, proposals())[0]
        self.assertEqual(candidate["region"]["kind"], "polygon")
        with Image.open(io.BytesIO(base64.b64decode(candidate["thumbnail"]))) as thumb:
            self.assertEqual(thumb.getpixel((85, 85)), (255, 255, 255))
            self.assertEqual(thumb.getpixel((10, 10)), (255, 0, 0))
        invalid = {
            "proposals": [
                {"kind": "polygon", "points": [[0, 0], [1, 1], [0, 1], [1, 0]]},
                {"kind": "box", "points": [[-1, 0], [1, 1]]},
                {"kind": "polygon", "points": [[0, 0]] * 513},
            ]
        }
        self.assertEqual(candidate_previews(data, json.dumps(invalid)), [])
        with self.assertRaises(PublicError):
            suggestion_image({**request, "source_hash": "stale"})
        with self.assertRaises(PublicError):
            suggestion_image({**request, "path": "/private/file"})

    def test_endpoint_auth_output_and_temporary_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "runtime").mkdir()
            (root / "runtime/vision-proposals").touch()
            service = PublicService(runtime=root, data=root / "public_data")
            try:
                with TestClient(
                    create_app(
                        service, origin="http://testserver", secure=False, start_workers=False
                    )
                ) as client:
                    session = client.get("/api/session").json()
                    headers = {"Origin": "http://testserver", "X-Framecraft-CSRF": session["csrf"]}
                    _, request = photo()
                    self.assertEqual(
                        client.post("/api/photos/suggest", json=request).status_code, 403
                    )
                    self.assertEqual(
                        client.post(
                            "/api/photos/suggest",
                            json=request,
                            headers={**headers, "Origin": "https://other.example"},
                        ).status_code,
                        403,
                    )
                    process = Mock(returncode=0)
                    process.communicate = AsyncMock(return_value=(proposals(), b""))
                    start = AsyncMock(return_value=process)
                    with (
                        patch("local_studio.photo_suggest.ROOT", root),
                        patch("local_studio.photo_suggest.asyncio.create_subprocess_exec", start),
                    ):
                        response = client.post("/api/photos/suggest", json=request, headers=headers)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(len(response.json()["candidates"]), 1)
                    self.assertEqual(response.json()["source_hash"], request["source_hash"])
                    self.assertFalse(Path(start.call_args.args[1]).exists())
                    self.assertEqual(list(service.visitors.iterdir()), [])
                    self.assertEqual(
                        client.post(
                            "/api/photos/suggest",
                            content=b"{}",
                            headers={
                                **headers,
                                "Content-Type": "application/json",
                                "Content-Length": str(3 * 1024 * 1024 + 1),
                            },
                        ).status_code,
                        413,
                    )
            finally:
                service.close()

    def test_shared_render_lock_missing_helper_and_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "runtime").mkdir()
            (root / "outputs").mkdir()
            service = PublicService(runtime=root, data=root / "public_data")
            _, request = photo()
            try:
                with patch("local_studio.photo_suggest.ROOT", root):
                    with self.assertRaises(PublicError) as error:
                        asyncio.run(suggest(service, request))
                    self.assertEqual(error.exception.status, 503)
                    (root / "runtime/vision-proposals").touch()
                    with (root / "outputs/.render.lock").open("a") as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        with self.assertRaises(PublicError) as error:
                            asyncio.run(suggest(service, request))
                        self.assertEqual(error.exception.status, 409)
                    process = Mock(returncode=None)
                    process.communicate = Mock(return_value=None)
                    process.wait = AsyncMock()
                    with (
                        patch(
                            "local_studio.photo_suggest.asyncio.create_subprocess_exec",
                            AsyncMock(return_value=process),
                        ),
                        patch(
                            "local_studio.photo_suggest.asyncio.wait_for",
                            AsyncMock(side_effect=TimeoutError),
                        ),
                    ):
                        with self.assertRaises(PublicError) as error:
                            asyncio.run(suggest(service, request))
                    self.assertEqual(error.exception.status, 408)
                    process.kill.assert_called_once()
                    self.assertTrue(service.conversion_slot.acquire(blocking=False))
                    service.conversion_slot.release()
            finally:
                service.close()
