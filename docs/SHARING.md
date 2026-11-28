# Sharing Framecraft

The project repository is `25mb-git/framecraft`. The sharing audit checks tracked files and optional git history before export. `.streamlit/secrets.toml` and other local secrets are excluded.

## What belongs in git

Source, tests, explicit dependency/setup manifests, documentation, the small curated synthetic example in `demo_assets/`, and the reviewed interface screenshot at `docs/images/studio.png`. Do **not** commit model weights, virtual environments, user uploads, generated personal projects, logs containing prompts, or local credential files.

Run the local audit before sharing:

```bash
python3 scripts/audit_repository.py --history
```

It checks tracked paths against an allowlist, file sizes, common credential signatures, and optional history. It reports paths/reasons without printing matched secret values. This is a limited heuristic check, not a security guarantee; inspect the diff, git history, and sample provenance yourself.

To export the audited tracked working-tree files to a new archive:

```bash
python3 scripts/audit_repository.py --history --export /tmp/framecraft-source.zip
```

The archive contains only tracked allowlisted files. Untracked changes are not included. The script refuses to overwrite an existing archive. A clean export still requires human review before publication.

## Before publishing

- Review `git status`, the staged diff, and previous commits for personal material.
- Verify the synthetic example's provenance and all upstream links.
- Decide on a source-code license. No license is currently supplied; public availability does not itself grant reuse rights. Model terms are independent.
- Run the CPU checks and describe any real GPU test separately.

For a portfolio walkthrough, show the demo, explain the approval and recovery design, and describe the hardware tested and the model limitations.
