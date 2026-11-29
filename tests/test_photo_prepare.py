import base64
import io
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from pillow_heif import register_heif_opener
from starlette.testclient import TestClient
from local_studio.photo_prepare import prepare
from local_studio.public_app import create_app
from local_studio.public_service import PublicService


class PhotoTests(unittest.TestCase):
    def test_real_heic_and_jpeg_orientation_metadata(self):
        register_heif_opener(thumbnails=False)
        for format in ["HEIF", "JPEG", "PNG"]:
            with self.subTest(format=format):
                image = Image.new("RGB", (80, 40), "red")
                exif = Image.Exif()
                exif[274] = 6
                exif[270] = "Private description"
                encoded = io.BytesIO()
                image.save(encoded, format, exif=exif)
                result = Image.open(io.BytesIO(prepare(encoded.getvalue())))
                # The HEIF encoder resets EXIF orientation when writing this fixture;
                # JPEG/PNG preserve orientation 6 and must rotate on upload.
                self.assertEqual(result.size, (80, 40) if format == "HEIF" else (40, 80))
                self.assertEqual(result.format, "PNG")
                self.assertFalse(result.getexif())
                self.assertNotIn("exif", result.info)

    def test_camera_sized_jpegs_normalize_and_invalid_formats_fail(self):
        for size in [(4000, 3000), (8000, 6000)]:
            image = (
                Image.effect_noise(size, 80).convert("RGB")
                if size == (4000, 3000)
                else Image.new("RGB", size, "blue")
            )
            encoded = io.BytesIO()
            image.save(encoded, "JPEG", quality=95)
            image.close()
            if size == (4000, 3000):
                self.assertGreater(len(encoded.getvalue()), 2 * 1024 * 1024)
            result = prepare(encoded.getvalue())
            self.assertLess(len(result), 2 * 1024 * 1024)
            with Image.open(io.BytesIO(result)) as normalized:
                self.assertEqual(normalized.size, (1024, 768))
        for content in [b"not really a HEIC", b"not a PNG", b"video"]:
            with self.assertRaises(Exception):
                prepare(content)
        gif = io.BytesIO()
        Image.new("RGB", (20, 20)).save(gif, "GIF")
        with self.assertRaises(ValueError):
            prepare(gif.getvalue())
        with self.assertRaises(ValueError):
            prepare(b"0" * (20 * 1024 * 1024 + 1))
        image = Image.new("1", (8000, 6500))
        encoded = io.BytesIO()
        image.save(encoded, "PNG")
        with self.assertRaises(ValueError):
            prepare(encoded.getvalue())

    def test_http_preparation_auth_limits_persistence_and_no_files(self):
        with tempfile.TemporaryDirectory() as directory:
            service = PublicService(data=Path(directory))
            try:
                app = create_app(
                    service, origin="http://testserver", secure=False, start_workers=False
                )
                with TestClient(app) as client:
                    session = client.get("/api/session").json()
                    owner = service.session(client.cookies["framecraft_visitor"])["id"]
                    headers = {
                        "Origin": "http://testserver",
                        "X-Framecraft-CSRF": session["csrf"],
                        "Content-Type": "application/octet-stream",
                    }
                    image = io.BytesIO()
                    Image.new("RGB", (100, 60), "red").save(image, "JPEG")
                    self.assertEqual(
                        client.post("/api/photos/prepare", content=image.getvalue()).status_code,
                        403,
                    )
                    response = client.post(
                        "/api/photos/prepare", content=image.getvalue(), headers=headers
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    with Image.open(
                        io.BytesIO(base64.b64decode(response.json()["image"]))
                    ) as normalized:
                        self.assertEqual(normalized.format, "PNG")
                    self.assertFalse(service._workspace(owner).exists())
                    response = client.post(
                        "/api/photos/prepare", content=b"fake HEIC", headers=headers
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertFalse(service._workspace(owner).exists())
                    service.begin_conversion(owner)
                    self.assertEqual(
                        client.post(
                            "/api/photos/prepare", content=image.getvalue(), headers=headers
                        ).status_code,
                        429,
                    )
                    service.conversion_slot.release()
                    for _ in range(130):
                        service.begin_conversion(owner)
                        service.conversion_slot.release()
                    recreated = PublicService(data=Path(directory))
                    try:
                        with recreated.db() as db:
                            for bucket in ["photo_" + owner, "all_photos"]:
                                db.executemany(
                                    "INSERT INTO events VALUES (?,?)",
                                    [(bucket, recreated.clock())] * 150,
                                )
                        recreated.begin_conversion(owner)
                        recreated.conversion_slot.release()
                    finally:
                        recreated.close()
            finally:
                service.close()


class PhotoTimeoutTests(unittest.TestCase):
    def test_timeout_kills_worker_and_releases_conversion_slot(self):
        from unittest.mock import AsyncMock, Mock, patch

        with tempfile.TemporaryDirectory() as directory:
            service = PublicService(data=Path(directory))
            try:
                with TestClient(
                    create_app(
                        service, origin="http://testserver", secure=False, start_workers=False
                    )
                ) as client:
                    session = client.get("/api/session").json()
                    headers = {"Origin": "http://testserver", "X-Framecraft-CSRF": session["csrf"]}
                    process = Mock(returncode=None)
                    process.communicate = Mock(return_value=None)
                    process.wait = AsyncMock(return_value=0)
                    with (
                        patch(
                            "local_studio.public_app.asyncio.create_subprocess_exec",
                            new=AsyncMock(return_value=process),
                        ),
                        patch(
                            "local_studio.public_app.asyncio.wait_for",
                            new=AsyncMock(side_effect=TimeoutError),
                        ),
                    ):
                        response = client.post(
                            "/api/photos/prepare", content=b"photo", headers=headers
                        )
                    self.assertEqual(response.status_code, 408)
                    process.kill.assert_called_once()
                    process.wait.assert_awaited_once()
                    self.assertTrue(service.conversion_slot.acquire(blocking=False))
                    service.conversion_slot.release()
            finally:
                service.close()
