import unittest
from scripts.audit_repository import allowed_path, check_file


class SharingTests(unittest.TestCase):
    def test_only_curated_media_and_source_are_allowed(self):
        for name in [
            "app.py",
            "docs/SETUP.md",
            "docs/images/studio.png",
            ".streamlit/config.toml",
            "static/selection/canvas.js",
            "static/selection/canvas.html",
            ".github/workflows/cpu-checks.yml",
            "demo_assets/tokyo-grape.webp",
        ]:
            self.assertTrue(allowed_path(name), name)
        for name in [
            "outputs/private.mp4",
            "assets/cast/reference.png",
            ".env.local",
            "models/model.safetensors",
            "demo_assets/upload.png",
            "docs/.env.secret",
            "docs/images/private.png",
            ".streamlit/secrets.toml",
            ".streamlit/secrets.local.toml",
            ".streamlit/other.toml",
            "static/selection/other.js",
            "static/selection/secrets.toml",
            "../README.md",
        ]:
            self.assertFalse(allowed_path(name), name)

    def test_findings_do_not_print_secret_values(self):
        token = b"ghp_" + b"x" * 36
        result = check_file("README.md", token)
        self.assertTrue(result)
        self.assertNotIn(token.decode(), " ".join(result))

    def test_size_and_symlinks_are_rejected(self):
        self.assertTrue(check_file("README.md", b"x" * (2 * 1024 * 1024 + 1)))
        self.assertTrue(check_file("README.md", b"target", mode="120000"))

    def test_streamlit_secrets_rejected_without_credential_signature(self):
        data = b'[database]\npassword = "ordinary-example-password"\n'
        findings = check_file(".streamlit/secrets.toml", data)
        self.assertTrue(any("outside the sharing allowlist" in finding for finding in findings))
        self.assertFalse(any("signature" in finding for finding in findings))
