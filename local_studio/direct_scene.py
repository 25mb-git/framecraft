"""Reference preparation and explicit preview approval for a single new scene."""

import math
import uuid
from io import BytesIO
from PIL import Image
from .media import save_reference
from .story import fingerprint, file_hash, production_fingerprint
from .jobs import write_manifest


def crop_reference(data, rectangle):
    """Crop normalized coordinates; reject inverted, empty, nonfinite or outside bounds."""
    if len(rectangle) != 4 or not all(
        isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1 for v in rectangle
    ):
        raise ValueError("Crop coordinates must be between 0 and 1.")
    left, top, right, bottom = rectangle
    if left >= right or top >= bottom:
        raise ValueError("Crop edges must leave a nonempty image.")
    with Image.open(BytesIO(data)) as image:
        box = (
            round(left * image.width),
            round(top * image.height),
            round(right * image.width),
            round(bottom * image.height),
        )
        if box[2] - box[0] < 16 or box[3] - box[1] < 16:
            raise ValueError("Keep at least 16 pixels in each crop dimension.")
        output = BytesIO()
        image.crop(box).save(output, "PNG")
        return output.getvalue()


def create_scene(
    store,
    originals,
    cropped,
    description,
    group_count,
    prompt,
    motion,
    narration,
    settings,
    frames=73,
    width=512,
    height=320,
):
    if not 1 <= len(originals) <= 4 or len(cropped) != len(originals) or len(settings) > 2:
        raise ValueError("Use 1–4 character references and at most 2 setting references.")
    if not description.strip() or not prompt.strip():
        raise ValueError("Describe the character or group and the new scene.")
    identity = description.strip()
    if group_count:
        if not 2 <= group_count <= 12:
            raise ValueError("Choose a group of 2–12 characters.")
        identity += f" This is a group of {group_count} characters. Include exactly {group_count} distinct characters in the new scene."
    character = store.add_character(
        "Scene group" if group_count else "Scene character", identity, cropped
    )
    cast_folder = store.cast / character["id"]
    for index, data in enumerate(originals):
        save_reference(data, cast_folder / f"original_{index}.png")
    identifier = uuid.uuid4().hex
    folder = store.stories / identifier
    folder.mkdir()
    scene = {
        "title": "New scene",
        "image_prompt": prompt,
        "motion_prompt": motion.strip() or prompt,
        "narration": narration,
        "cast_ids": [character["id"]],
        "frames": frames,
        "seed": 42,
        "setting_count": len(settings),
    }
    draft = {
        "id": identifier,
        "kind": "direct_scene",
        "title": prompt[:60],
        "idea": prompt,
        "cast_ids": [character["id"]],
        "scene_count": 1,
        "scenes": [scene],
        "width": width,
        "height": height,
        "voice": "af_heart",
        "speech": "kokoro",
        "status": "draft",
        "stage": "Extract references, then review",
        "error": None,
        "artifacts": {},
        "references_reviewed": False,
    }
    if settings:
        (folder / "settings").mkdir()
        for index, data in enumerate(settings):
            save_reference(data, folder / "settings" / f"0_{index}.png")
    store.save(draft)
    return draft


def preview_token(draft, store):
    if draft.get("preview_fingerprint") != production_fingerprint(draft, store):
        return None
    path = store.stories / draft["id"] / "scenes/0/reference.png"
    if not path.is_file() or file_hash(path) != draft.get("preview_sha"):
        return None
    return fingerprint([draft["preview_fingerprint"], draft["preview_sha"]])


def approve_preview(draft, store):
    token = preview_token(draft, store)
    if not token:
        raise ValueError(
            "Generate and inspect a new scene preview for the current references and settings first."
        )
    draft["approved_preview"] = token
    write_manifest(store.stories / draft["id"], draft)
