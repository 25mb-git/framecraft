import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw
from local_studio.selection import validate_regions, mask_region
from local_studio.direct_scene import create_selected_scene
from local_studio.story import StoryStore, scene_references, file_hash
from local_studio.story_jobs import StoryJobs


def source_image():
    image = Image.new("RGB", (300, 180), "white")
    painter = ImageDraw.Draw(image)
    for index, color in enumerate(["red", "green", "blue"]):
        painter.rectangle((index * 100, 0, (index + 1) * 100 - 1, 179), fill=color)
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def box(character, left, right):
    return {"character": character, "kind": "box", "points": [[left, 0], [right, 1]]}


def payload(image, regions, dirty=False):
    return {"source_hash": hashlib.sha256(image).hexdigest(), "dirty": dirty, "regions": regions}


class GeometryTests(unittest.TestCase):
    def test_rejects_pending_wrong_source_and_malformed_regions(self):
        image = source_image()
        digest = hashlib.sha256(image).hexdigest()
        invalid = [
            None,
            [],
            {},
            payload(image, [box(0, 0, 1)], True),
            payload(image, [box(0, 0, 1), box(0, 0, 1)]),
            payload(image, [box(0, i / 7, (i + 1) / 7) for i in range(7)]),
            payload(image, [box(True, 0, 1)]),
            payload(image, [{"character": 0, "kind": [], "points": []}]),
            payload(image, [box(0, -0.01, 1)]),
            payload(image, [box(0, float("nan"), 1)]),
            payload(image, [box(0, 0.5, 0.5)]),
            payload(image, [{"character": 0, "kind": "polygon", "points": [[0, 0]] * 513}]),
            payload(
                image, [{"character": 0, "kind": "polygon", "points": [[0, 0], [0.5, 0.5], [1, 1]]}]
            ),
        ]
        for value in invalid:
            with self.subTest(value=str(value)[:100]), self.assertRaises(ValueError):
                validate_regions(value, digest, 1)
        with self.assertRaises(ValueError):
            validate_regions(payload(image, [box(0, 0, 1)]), "replaced-image", 1)

    def test_repeated_character_regions_have_individual_ids_and_geometry(self):
        image = source_image()
        digest = hashlib.sha256(image).hexdigest()
        regions = [
            {**box(0, index / 3, (index + 1) / 3), "id": f"reference-{index}"} for index in range(3)
        ]
        result = validate_regions(payload(image, regions), digest, 1)
        self.assertEqual([region["character"] for region in result], [0, 0, 0])
        self.assertEqual([region["id"] for region in result], [region["id"] for region in regions])
        for invalid in [
            [{**regions[0], "id": "../unsafe"}],
            [regions[0], {**regions[1], "id": regions[0]["id"]}],
            [regions[0], {**regions[0], "id": "different-id"}],
            [{**regions[0], "character": 1}],
        ]:
            with self.assertRaises(ValueError):
                validate_regions(payload(image, invalid), digest, 1)

    def test_polygon_whitens_neighbor_inside_bounding_box(self):
        image = source_image()
        triangle = {"character": 0, "kind": "polygon", "points": [[0, 0], [1, 0], [0, 1]]}
        data = mask_region(image, triangle)
        with Image.open(io.BytesIO(data)) as result:
            self.assertEqual(result.size, (300, 180))
            self.assertEqual(result.getpixel((270, 150)), (255, 255, 255))
            self.assertEqual(result.getpixel((20, 20)), (255, 0, 0))
        other = {"character": 0, "kind": "polygon", "points": [[0, 0], [1, 1], [0, 1]]}
        self.assertNotEqual(
            hashlib.sha256(data).hexdigest(), hashlib.sha256(mask_region(image, other)).hexdigest()
        )
        with self.assertRaises(ValueError):
            mask_region(image, box(0, 0, 0.01))

    def test_component_default_mount_and_source_key(self):
        from streamlit.testing.v1 import AppTest

        code = """from local_studio.selection_ui import select_regions
from PIL import Image
from io import BytesIO
buffer=BytesIO();Image.new("RGB",(100,100),"red").save(buffer,"PNG")
value,digest=select_regions(buffer.getvalue(),["Character"],"test",whole_image=True)
import streamlit as st
st.json(value)
"""
        app = AppTest.from_string(code).run(timeout=20)
        self.assertFalse(app.exception)
        self.assertIn('"dirty": false', app.json[0].value)


class MultiCharacterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = StoryStore(self.root)
        self.image = source_image()
        self.definitions = [
            {"name": name, "description": f"A {name.lower()} figure"}
            for name in ["Red", "Green", "Blue"]
        ]
        self.regions = [box(i, i / 3, (i + 1) / 3) for i in range(3)]

    def tearDown(self):
        self.temp.cleanup()

    def create(self, images=None, selections=None, settings=None):
        return create_selected_scene(
            self.store,
            images or [self.image],
            self.definitions,
            selections or [payload(self.image, self.regions)],
            "The characters eat sushi together",
            "Wave",
            "",
            settings or [],
        )

    def test_three_named_characters_from_same_photo_keep_originals_and_metadata(self):
        draft = self.create()
        self.assertEqual(len(set(draft["cast_ids"])), 3)
        refs, roles = scene_references(draft, 0, self.store)
        self.assertEqual(len(refs), 3)
        for index, (identifier, color) in enumerate(
            zip(draft["cast_ids"], [(255, 0, 0), (0, 128, 0), (0, 0, 255)])
        ):
            character = self.store.character(identifier)
            self.assertEqual(character["name"], self.definitions[index]["name"])
            self.assertEqual(
                file_hash(self.store.cast / identifier / "original_0.png"),
                hashlib.sha256(self.image).hexdigest(),
            )
            with Image.open(refs[index]) as image:
                self.assertEqual(image.getpixel((50, 50)), color)
            self.assertIn(character["name"], roles)
        folder = self.store.stories / draft["id"]
        self.assertEqual(
            file_hash(folder / "sources/0.png"), hashlib.sha256(self.image).hexdigest()
        )
        self.assertEqual(draft["selection_metadata"]["sources"][0]["regions"], self.regions)

    def test_all_six_views_used_and_seventh_ref_rejected_before_writes(self):
        images = [self.image, self.image]
        selections = [payload(self.image, self.regions)] * 2
        draft = self.create(images, selections)
        refs, _ = scene_references(draft, 0, self.store)
        self.assertEqual(len(refs), 6)
        before = len(self.store.characters())
        with self.assertRaisesRegex(ValueError, "six references"):
            self.create(images, selections, [self.image])
        self.assertEqual(len(self.store.characters()), before)

    def test_every_character_requires_region(self):
        with self.assertRaisesRegex(ValueError, "every named character"):
            self.create(selections=[payload(self.image, self.regions[:2])])

    def test_scene_extraction_runs_sequentially_and_preserves_partial_results(self):
        draft = self.create()
        jobs = StoryJobs(self.root)
        seen = []

        def worker(argv, directory, timeout=7200):
            seen.append(directory.name)
            self.assertTrue(jobs.busy())
            if directory.name == draft["cast_ids"][1]:
                raise RuntimeError("Example extraction failure")
            request = json.loads(Path(argv[-1]).read_text())
            for index in range(request["count"]):
                with Image.open(directory / f"reference_{index}.png") as image:
                    image.convert("RGBA").save(directory / f"cutout_{index}.png")

        with (
            patch(
                "local_studio.story_jobs.story_diagnostics",
                return_value={"Story runtime": True, "Character extraction": True},
            ),
            patch.object(jobs, "_command", side_effect=worker),
        ):
            jobs.launch(draft["id"], "extract_scene")
            jobs.thread.join(5)
        self.assertEqual(seen, draft["cast_ids"])
        self.assertEqual(self.store.load(draft["id"])["status"], "failed")
        self.assertEqual(self.store.character(draft["cast_ids"][1])["status"], "failed")
        self.assertTrue((self.store.cast / draft["cast_ids"][2] / "cutout_0.png").is_file())
        self.assertFalse(jobs.busy())

    def test_legacy_and_multi_character_review_render(self):
        from streamlit.testing.v1 import AppTest

        self.create()
        jobs = StoryJobs(self.root)
        with patch("local_studio.direct_ui.story_manager", return_value=jobs):
            app = AppTest.from_string(
                "from local_studio.direct_ui import render_new_scene\nrender_new_scene()"
            ).run(timeout=20)
            self.assertFalse(app.exception)
            labels = [radio.label for radio in app.radio]
            for name in ["Red", "Green", "Blue"]:
                self.assertIn(f"References for {name}", labels)
            self.assertTrue(
                next(
                    button for button in app.button if button.label == "Accept these references"
                ).disabled
            )

    def test_changed_mask_invalidates_preview_for_same_source(self):
        from local_studio.direct_scene import preview_token
        from local_studio.story import production_fingerprint

        draft = self.create()
        preview = self.store.stories / draft["id"] / "scenes/0/reference.png"
        preview.parent.mkdir(parents=True)
        preview.write_bytes(self.image)
        draft["preview_fingerprint"] = production_fingerprint(draft, self.store)
        draft["preview_sha"] = file_hash(preview)
        self.assertTrue(preview_token(draft, self.store))
        reference = self.store.cast / draft["cast_ids"][0] / "reference_0.png"
        new_outline = {"character": 0, "kind": "polygon", "points": [[0, 0], [1 / 3, 0], [0, 1]]}
        reference.write_bytes(mask_region(self.image, new_outline))
        self.assertIsNone(preview_token(draft, self.store))
