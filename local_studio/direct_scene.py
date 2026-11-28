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
    selection_metadata=None,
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
    draft = _save_scene(
        store, [character["id"]], prompt, motion, narration, settings, frames, width, height
    )
    if selection_metadata is not None:
        draft["selection_metadata"] = selection_metadata
        store.save(draft)
    return draft


def _save_scene(store, cast_ids, prompt, motion, narration, settings, frames, width, height):
    identifier = uuid.uuid4().hex
    folder = store.stories / identifier
    folder.mkdir()
    scene = {
        "title": "New scene",
        "image_prompt": prompt,
        "motion_prompt": motion.strip() or prompt,
        "narration": narration,
        "cast_ids": cast_ids,
        "frames": frames,
        "seed": 42,
        "setting_count": len(settings),
    }
    draft = {
        "id": identifier,
        "kind": "direct_scene",
        "title": prompt[:60],
        "idea": prompt,
        "cast_ids": cast_ids,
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
    try:
        current = production_fingerprint(draft, store)
    except (OSError, ValueError):
        return None
    if draft.get("preview_fingerprint") != current:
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


def create_selected_scene(
    store,
    originals,
    definitions,
    selections,
    prompt,
    motion,
    narration,
    settings,
    frames=73,
    width=512,
    height=320,
):
    """Create distinct cast identities from regions, including several in one photo."""
    from .selection import validate_regions, mask_region
    import hashlib

    if (
        not 1 <= len(originals) <= 4
        or not 1 <= len(definitions) <= 3
        or len(selections) != len(originals)
        or len(settings) > 2
    ):
        raise ValueError(
            "Use 1–4 photos, 1–3 named characters, and at most two setting references."
        )
    if any(not isinstance(d, dict) or not isinstance(d.get("name"), str) for d in definitions):
        raise ValueError("Give each character a name and description.")
    names = [d.get("name", "").strip() for d in definitions]
    if any(not name or len(name) > 80 for name in names) or len(
        set(name.casefold() for name in names)
    ) != len(names):
        raise ValueError("Give each character a distinct name of up to 80 characters.")
    if any(
        not isinstance(d.get("description"), str)
        or not d["description"].strip()
        or len(d["description"]) > 800
        for d in definitions
    ):
        raise ValueError("Describe the appearance of each named character.")
    views = [[] for _ in definitions]
    metadata = []
    for source_index, (image, payload) in enumerate(zip(originals, selections)):
        digest = hashlib.sha256(image).hexdigest()
        regions = validate_regions(payload, digest, len(definitions))
        metadata.append({"source_index": source_index, "source_hash": digest, "regions": regions})
        for region in regions:
            views[region["character"]].append((source_index, mask_region(image, region)))
    if any(not items or len(items) > 4 for items in views):
        raise ValueError("Select 1–4 views for every named character.")
    if sum(map(len, views)) + len(settings) > 6:
        raise ValueError(
            "Select at most six references in total, including setting images. Delete unused regions or remove a setting image."
        )
    # Validate prompts/settings before writing cast entries.
    from .config import Settings

    Settings(
        prompt=motion.strip() or prompt,
        narration=narration,
        frames=frames,
        width=width,
        height=height,
    ).validate()
    if not prompt.strip() or len(prompt) > 4000:
        raise ValueError("Describe the new scene in 1–4,000 characters.")
    cast_ids = []
    for definition, items in zip(definitions, views):
        character = store.add_character(
            definition["name"].strip(),
            definition["description"].strip(),
            [data for _, data in items],
        )
        cast_ids.append(character["id"])
        folder = store.cast / character["id"]
        for view_index, (source_index, _) in enumerate(items):
            save_reference(originals[source_index], folder / f"original_{view_index}.png")
    draft = _save_scene(store, cast_ids, prompt, motion, narration, settings, frames, width, height)
    folder = store.stories / draft["id"] / "sources"
    folder.mkdir()
    for index, data in enumerate(originals):
        save_reference(data, folder / f"{index}.png")
    draft["selection_metadata"] = {
        "characters": [
            {"name": name, "cast_id": identifier} for name, identifier in zip(names, cast_ids)
        ],
        "sources": metadata,
    }
    draft["scenes"][0]["all_selected_refs"] = True
    store.save(draft)
    return draft
