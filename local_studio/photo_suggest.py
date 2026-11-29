"""Optional local foreground proposals, always reviewed before reference selection."""

import asyncio
import base64
import fcntl
import hashlib
from io import BytesIO
import json
import tempfile
from pathlib import Path
from PIL import Image
from .config import ROOT
from .public_service import PublicError, decode_image
from .selection import validate_regions, mask_region


def suggestion_image(request):
    if not isinstance(request, dict) or set(request) != {"image", "source_hash"}:
        raise PublicError("Choose a prepared photo first.")
    encoded = request["image"]
    try:
        data = decode_image(encoded)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        if request["source_hash"] != digest:
            raise ValueError("Wrong photo")
        with Image.open(BytesIO(data)) as image:
            if image.format != "PNG" or max(image.size) > 1024:
                raise ValueError("Unprepared photo")
    except (TypeError, ValueError, OSError):
        raise PublicError("This photo changed. Add it again before finding characters.") from None
    return data, digest


def candidate_previews(data, output):
    result = json.loads(output)
    if (
        not isinstance(result, dict)
        or set(result) != {"proposals"}
        or not isinstance(result["proposals"], list)
        or len(result["proposals"]) > 6
    ):
        raise ValueError("Invalid proposals")
    candidates, seen = [], set()
    for proposal in result["proposals"]:
        try:
            if not isinstance(proposal, dict) or set(proposal) != {"kind", "points"}:
                continue
            region = validate_regions(
                {"source_hash": "image", "dirty": False, "regions": [{**proposal, "character": 0}]},
                "image",
                1,
            )[0]
            key = json.dumps(region, sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            cropped = mask_region(data, region)
            with Image.open(BytesIO(cropped)) as image:
                image.thumbnail((192, 192))
                thumbnail = BytesIO()
                image.save(thumbnail, "PNG")
            candidates.append(
                {
                    "region": region,
                    "thumbnail": base64.b64encode(thumbnail.getvalue()).decode(),
                    "label": "Outline suggestion"
                    if region["kind"] == "polygon"
                    else "Box suggestion",
                }
            )
        except (ValueError, TypeError, OSError):
            continue
    return candidates


async def suggest(service, request):
    data, digest = suggestion_image(request)
    helper = ROOT / "runtime/vision-proposals"
    if not helper.is_file():
        raise PublicError(
            "Find characters is not available on this host. You can still draw selections manually.",
            503,
        )
    if not service.conversion_slot.acquire(blocking=False):
        raise PublicError(
            "Another photo is being prepared. Try again shortly, or draw manually.", 409
        )
    lock = process = None
    try:
        outputs = service.runtime / "outputs"
        outputs.mkdir(exist_ok=True)
        lock = (outputs / ".render.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PublicError(
                "The Mac is rendering a scene. Try Find characters later, or draw manually.", 409
            ) from None
        with tempfile.TemporaryDirectory(prefix="framecraft-suggestions-") as directory:
            source = Path(directory) / "photo.png"
            source.write_bytes(data)
            process = await asyncio.create_subprocess_exec(
                str(helper),
                str(source),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                output, _ = await asyncio.wait_for(process.communicate(), timeout=15)
                if process.returncode or len(output) > 256 * 1024:
                    raise ValueError("Finder failed")
                candidates = candidate_previews(data, output)
            finally:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    await process.wait()
        return {"source_hash": digest, "candidates": candidates}
    except TimeoutError:
        raise PublicError(
            "Finding characters took too long. Try again or draw selections manually.", 408
        ) from None
    except (OSError, ValueError):
        raise PublicError(
            "Characters could not be found in this photo. Draw selections manually.", 400
        ) from None
    finally:
        if lock:
            lock.close()
        service.conversion_slot.release()
