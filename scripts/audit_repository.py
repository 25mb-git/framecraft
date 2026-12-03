"""Limited pre-sharing audit and allowlisted export. No secret values are printed."""

import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {
    "README.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "LICENSE.md",
    "pyproject.toml",
    "requirements.txt",
    "requirements-story.txt",
    "requirements-ci.txt",
    "requirements-preview.txt",
    "requirements-public.txt",
    "app.py",
    "Launch Studio.command",
    ".gitignore",
    ".gitattributes",
}
DIRECTORIES = {
    "local_studio",
    "scripts",
    "tests",
    "docs",
    "static",
    "demo_assets",
    ".github",
    ".streamlit",
}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".toml", ".css", ".sh", ".command", ".yml", ".yaml"}
DEMO_FILES = {
    "demo_assets/README.md",
    "demo_assets/tokyo-grape.webp",
    "demo_assets/tokyo-story.mp4",
}
MAX_BYTES = 2 * 1024 * 1024
SIGNATURES = [
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"(?:ghp_|github_pat_)[A-Za-z0-9_]{30,}"),
    re.compile(rb"sk-[A-Za-z0-9_-]{32,}"),
    re.compile(rb"AKIA[A-Z0-9]{16}"),
]


def allowed_path(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        return False
    if name in ROOT_FILES or name == "docs/images/studio.png":
        return True
    if name in {
        "native/vision_proposals.swift",
        "tests/public_uploads.js",
        "tests/canvas_references.js",
        "static/public/index.html",
        "static/public/app.js",
        "static/public/state.mjs",
        "static/public/api.mjs",
        "static/public/dom.mjs",
        "static/public/references.mjs",
        "static/public/editor.mjs",
        "static/public/results.mjs",
        "static/public/style.css",
        "static/selection/canvas.js",
        "static/selection/canvas.html",
        "static/selection/canvas.css",
    }:
        return True
    if path.parts[:2] == ("static", "selection"):
        return False
    if path.parts[0] == ".streamlit":
        return name == ".streamlit/config.toml"
    if len(path.parts) < 2 or path.parts[0] not in DIRECTORIES:
        return False
    if path.parts[0] == "demo_assets":
        return name in DEMO_FILES
    if any(
        part.startswith(".env") or part in {"__pycache__", "models", "outputs", "stories", "assets"}
        for part in path.parts
    ):
        return False
    return path.suffix in TEXT_SUFFIXES


def check_file(name, data, mode="100644"):
    findings = []
    if not allowed_path(name):
        findings.append("path is outside the sharing allowlist")
    if mode == "120000":
        findings.append("symbolic links are not exported")
    if len(data) > MAX_BYTES:
        findings.append("file exceeds the 2 MB sharing limit")
    if any(pattern.search(data) for pattern in SIGNATURES):
        findings.append("possible credential signature; inspect privately")
    return [f"{name}: {finding}" for finding in findings]


def git(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root)


def audit(root=ROOT, history=False):
    names = git("ls-files", "-z", root=root).decode().split("\0")
    names = [name for name in names if name]
    findings = []
    for name in names:
        path = root / name
        if path.is_symlink():
            findings.append(f"{name}: symbolic links are not exported")
        elif not path.is_file():
            findings.append(f"{name}: tracked file is missing")
        else:
            findings.extend(check_file(name, path.read_bytes()))
    if history:
        seen = set()
        for commit in git("rev-list", "--all", root=root).decode().splitlines():
            for entry in git("ls-tree", "-rz", commit, root=root).split(b"\0"):
                if not entry:
                    continue
                header, raw_name = entry.split(b"\t", 1)
                mode, kind, blob = header.decode().split()
                name = raw_name.decode()
                identity = (blob, name)
                if identity in seen:
                    continue
                seen.add(identity)
                if kind != "blob":
                    findings.append(f"history {name}: non-file git entry requires review")
                    continue
                data = git("cat-file", "blob", blob, root=root)
                findings.extend("history " + finding for finding in check_file(name, data, mode))
    return names, sorted(set(findings))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Also inspect all reachable commits")
    parser.add_argument(
        "--export", type=Path, help="Write a new ZIP containing audited tracked files"
    )
    args = parser.parse_args()
    names, findings = audit(history=args.history)
    if findings:
        print("Sharing audit needs review:")
        for finding in findings:
            print("- " + finding)
        return 1
    print(
        f"Checked {len(names)} tracked files; no allowlist, size, or signature findings. Human review is still required."
    )
    if args.export:
        with zipfile.ZipFile(args.export, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                archive.write(ROOT / name, f"framecraft/{name}")
        print(f"Created {args.export}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
