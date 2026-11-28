# Contributing

Keep the local-only inference boundary, explicit scene approval, and original-photo workflow intact. Discuss large model/runtime changes before implementation; model environments are isolated deliberately.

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

Tests do not require model downloads, paid services, or API credentials. They exercise application behavior and real FFmpeg media operations with fake model workers. CI on Linux does not validate Apple Metal or actual model quality.

For real generation changes, use the setup instructions and check a short scene on Apple silicon. State the model revisions, hardware, input type, settings, observed result, and whether network access was disabled. Do not call a mocked test a GPU test.

## Changes and review

- Keep inference in isolated workers; UI modules should present state and user controls.
- Add focused regression tests for behavioral changes. Test malformed output, cancellation, and recovery where relevant.
- Never introduce hidden downloads, hosted inference fallbacks, or fake animation success.
- Keep uploads, models, credentials, and personal render artifacts out of git. Run `python3 scripts/audit_repository.py --history` before sharing.
- Update user-facing documentation when workflows or setup change. Preserve theme accessibility and mobile behavior.
- Use a concise commit/PR description explaining behavior and validation. Credit upstream components.

A source-code license has not yet been chosen. Check the repository's current licensing status before reusing or distributing contributions.
