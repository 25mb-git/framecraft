"""One-shot local speech worker; exits before the video model is loaded."""

import argparse
import json
from pathlib import Path
import subprocess
from local_studio.config import ROOT, diagnostics


def synthesize(text, output, voice="af_heart", engine="kokoro", root=ROOT):
    missing = [
        key for key, ready in diagnostics(root, engine, voice, video=False).items() if not ready
    ]
    if missing:
        raise RuntimeError("Missing local speech assets: " + ", ".join(missing))
    if engine == "macos":
        subprocess.run(
            [
                "say",
                "-o",
                str(output),
                "--file-format=WAVE",
                "--data-format=LEI16@24000",
                "--",
                text,
            ],
            check=True,
            timeout=120,
        )
        return
    import numpy as np
    import soundfile as sf
    from mlx_audio.tts.utils import load_model

    model = load_model(str((root / "models/kokoro").resolve()))
    chunks = [
        np.asarray(chunk.audio).reshape(-1)
        for chunk in model.generate(text, voice=voice, lang_code="a")
    ]
    if not chunks:
        raise RuntimeError("The speech model produced no audio.")
    sf.write(output, np.concatenate(chunks), model.sample_rate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    request = json.loads(args.request.read_text())
    synthesize(request["narration"], args.output, request["voice"], request["speech"])
