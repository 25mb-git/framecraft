# Contributing

Keep generation local and preserve scene approval, saved projects, and the photo-motion workflow.

## CPU checks

Python 3.12 and FFmpeg are sufficient for the fake-worker suite:

```bash
python3.12 -m venv .venv-ci
.venv-ci/bin/python -m pip install -r requirements-ci.txt
.venv-ci/bin/python -m unittest discover -s tests -v
.venv-ci/bin/python -m compileall -q app.py local_studio scripts
.venv-ci/bin/ruff check app.py local_studio scripts tests
.venv-ci/bin/ruff format --check app.py local_studio scripts tests
```

These tests use stand-ins for the models and real FFmpeg video assembly, so model downloads are not required. Actual generation is tested separately on a Mac.

For generation changes, check a short scene on Apple silicon and record the hardware, model versions, settings, and result.

## Changes and review

- Keep inference in isolated workers; UI modules should present state and user controls.
- Add focused regression tests for behavioral changes. Test malformed output, cancellation, and recovery where relevant.
- Keep uploads, models, credentials, and personal render artifacts out of git. Run `python3 scripts/audit_repository.py --history` before sharing.
- Update user-facing documentation when workflows or setup change. Preserve theme accessibility and mobile behavior.
- Use a concise commit/PR description explaining behavior and validation. Credit upstream components.

A source-code license has not yet been chosen. Check the repository's current licensing status before reusing or distributing contributions.

## Sharing an export

Run the sharing audit before exporting source:

```bash
python3 scripts/audit_repository.py --history
python3 scripts/audit_repository.py --history --export /tmp/framecraft-source.zip
```

The export includes tracked, allowlisted files and refuses to overwrite an existing archive. The audit checks paths, file sizes, and common credential patterns; also review the files yourself. Uploads, models, saved projects, and Streamlit secrets should stay out of the export.
