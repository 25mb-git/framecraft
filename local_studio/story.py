"""Durable story drafts and content-addressed production inputs."""

import hashlib
import json
import re
import uuid
from .config import ROOT, Settings
from .jobs import write_manifest
from .media import save_reference


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value):
        raise ValueError("Invalid saved item identifier.")
    return value


class StoryStore:
    def __init__(self, root=ROOT):
        self.root = root
        self.cast = root / "assets/cast"
        self.stories = root / "stories"
        self.cast.mkdir(parents=True, exist_ok=True)
        self.stories.mkdir(parents=True, exist_ok=True)

    def characters(self):
        return self._list(self.cast)

    def drafts(self):
        return self._list(self.stories)

    def _list(self, folder):
        result = []
        for path in sorted(folder.glob("*/project.json"), reverse=True):
            try:
                result.append(json.loads(path.read_text()))
            except (OSError, ValueError):
                continue
        return result

    def character(self, identifier):
        return json.loads((self.cast / safe_id(identifier) / "project.json").read_text())

    def add_character(self, name, description, uploads):
        if not name.strip() or len(name) > 80 or len(description) > 1000:
            raise ValueError(
                "Give your character a name (up to 80 characters) and a short description."
            )
        if not 1 <= len(uploads) <= 6:
            raise ValueError("Upload 1–6 reference images for each character.")
        identifier = uuid.uuid4().hex
        folder = self.cast / identifier
        folder.mkdir()
        for index, data in enumerate(uploads):
            save_reference(data, folder / f"reference_{index}.png")
        item = {
            "id": identifier,
            "name": name.strip(),
            "description": description.strip(),
            "count": len(uploads),
            "primary": 0,
            "use_cutouts": False,
        }
        write_manifest(folder, item)
        return item

    def update_character(self, identifier, primary, use_cutouts):
        item = self.character(identifier)
        if not isinstance(primary, int) or not 0 <= primary < item["count"]:
            raise ValueError("Choose an existing primary reference.")
        if use_cutouts and not all(
            (self.cast / identifier / f"cutout_{i}.png").exists() for i in range(item["count"])
        ):
            raise ValueError("Extract all references before selecting cutouts.")
        item.update(primary=primary, use_cutouts=bool(use_cutouts))
        write_manifest(self.cast / identifier, item)

    def references(self, cast_ids, budget=4):
        if not 1 <= len(cast_ids) <= 3 or len(set(cast_ids)) != len(cast_ids):
            raise ValueError("Select 1–3 distinct characters per scene.")
        characters = [self.character(identifier) for identifier in cast_ids]
        refs, descriptions = [], []
        # Every character gets its primary view before spare reference slots are filled.
        choices = [(c, c["primary"]) for c in characters]
        choices += [(c, i) for c in characters for i in range(c["count"]) if i != c["primary"]]
        for character, index in choices[:budget]:
            prefix = "cutout" if character["use_cutouts"] else "reference"
            path = self.cast / character["id"] / f"{prefix}_{index}.png"
            if not path.is_file():
                raise ValueError(
                    f"Missing reference for {character['name']}. Select originals or extract again."
                )
            refs.append(path)
            descriptions.append(
                f"Reference image {len(refs)} shows {character['name']}: {character['description']}. Preserve this character's recognizable appearance."
            )
        return refs, " ".join(descriptions)

    def new_draft(self, idea, cast_ids, count=5):
        if not idea.strip() or len(idea) > 4000 or not 2 <= count <= 8:
            raise ValueError("Enter a story idea and choose 2–8 scenes.")
        self.references(cast_ids)
        identifier = uuid.uuid4().hex
        draft = {
            "id": identifier,
            "title": "Untitled story",
            "idea": idea,
            "cast_ids": cast_ids,
            "scene_count": count,
            "scenes": [],
            "width": 512,
            "height": 320,
            "voice": "af_heart",
            "speech": "kokoro",
            "status": "draft",
            "stage": "Ready to plan",
            "error": None,
            "artifacts": {},
        }
        folder = self.stories / identifier
        folder.mkdir()
        write_manifest(folder, draft)
        return draft

    def load(self, identifier):
        return json.loads((self.stories / safe_id(identifier) / "project.json").read_text())

    def save(self, draft):
        validate_story(draft, self)
        write_manifest(self.stories / safe_id(draft["id"]), draft)


def validate_story(draft, store):
    minimum = 1 if draft.get("kind") == "direct_scene" else 2
    if not minimum <= len(draft["scenes"]) <= 8:
        raise ValueError("A story needs 2–8 scenes. Generate a storyboard first.")
    for scene in draft["scenes"]:
        if not scene.get("image_prompt", "").strip() or len(scene["image_prompt"]) > 4000:
            raise ValueError("Each scene needs an image direction (up to 4,000 characters).")
        if not set(scene["cast_ids"]).issubset(set(draft["cast_ids"])):
            raise ValueError("Scene characters must belong to this story's cast.")
        store.references(scene["cast_ids"])
        scene_settings(draft, scene).validate()
    return draft


def scene_settings(draft, scene):
    return Settings(
        prompt=scene["motion_prompt"],
        narration=scene.get("narration", ""),
        frames=scene["frames"],
        width=draft["width"],
        height=draft["height"],
        seed=scene["seed"],
        voice=draft["voice"],
        speech=draft["speech"],
    )


def parse_plan(text, draft):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(
            "The local planner did not return a storyboard. Try again with a simpler idea."
        )
    data = json.loads(text[start : end + 1])
    scenes = data.get("scenes", [])
    if len(scenes) != draft["scene_count"]:
        raise ValueError("The planner returned the wrong number of scenes. Try planning again.")
    result = []
    for index, scene in enumerate(scenes):
        cast_ids = scene.get("cast_ids", draft["cast_ids"])
        result.append(
            {
                "title": str(scene.get("title", f"Scene {index + 1}"))[:100],
                "image_prompt": str(scene["image_prompt"]),
                "motion_prompt": str(scene["motion_prompt"]),
                "narration": str(scene.get("narration", "")),
                "cast_ids": cast_ids,
                "frames": 97,
                "seed": 42 + index,
            }
        )
    return str(data.get("title", "My story"))[:120], result


def production_fingerprint(draft, store):
    """Identify the exact saved story and character assets behind a finished film."""
    references = []
    for index, scene in enumerate(draft["scenes"]):
        paths, description = scene_references(draft, index, store)
        references.append(
            {"description": description, "files": [file_hash(path) for path in paths]}
        )
    return fingerprint(
        {
            "scenes": draft["scenes"],
            "width": draft["width"],
            "height": draft["height"],
            "voice": draft["voice"],
            "speech": draft["speech"],
            "references": references,
        }
    )


def scene_references(draft, index, store):
    scene = draft["scenes"][index]
    count = scene.get("setting_count", 1 if scene.get("setting_image") else 0)
    if not isinstance(count, int) or not 0 <= count <= 2:
        raise ValueError("Use at most two setting references per scene.")
    legacy = "setting_count" not in scene and scene.get("setting_image")
    budget = (6 - count) if scene.get("all_selected_refs") else (3 if legacy else 4)
    if (
        scene.get("all_selected_refs")
        and sum(store.character(i)["count"] for i in scene["cast_ids"]) > budget
    ):
        raise ValueError(
            "Too many selected character and setting references; none will be silently discarded."
        )
    refs, description = store.references(scene["cast_ids"], budget=budget)
    if scene.get("all_selected_refs") and not scene.get("group_reference"):
        names = [store.character(identifier)["name"] for identifier in scene["cast_ids"]]
        description = (
            f"There are exactly {len(names)} distinct named characters: {', '.join(names)}. Include each once. References with the same name are alternate views of one character, not additional characters. "
            + description
        )
    for setting_index in range(count):
        filename = f"{index}.png" if legacy else f"{index}_{setting_index}.png"
        path = store.stories / draft["id"] / "settings" / filename
        if not path.is_file():
            raise ValueError(f"Scene {index + 1}: a setting reference is missing.")
        refs.append(path)
        description += f" Reference image {len(refs)} shows the desired setting, not a character. Place the characters naturally into that environment."
    description += " Use character references for distinctive identity only. Ignore their old background, staging and pose; create the requested action and new setting. Do not reproduce the reference layout unless explicitly requested."
    return refs, description
