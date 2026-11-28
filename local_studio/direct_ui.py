"""Primary workflow: prepare references, preview a new scene, approve its animation."""

from pathlib import Path
import tempfile
import hashlib
import streamlit as st
from .config import FRAMES, SIZES
from .direct_scene import create_scene, create_selected_scene, preview_token, approve_preview
from .selection import validate_regions, mask_region
from .selection_ui import select_regions
from .jobs import write_manifest
from .media import save_reference
from .story import production_fingerprint
from .story_ui import story_manager, _progress


def render_new_scene():
    jobs = story_manager()
    store = jobs.store
    busy = jobs.busy()
    st.session_state["direct_controls_busy"] = busy
    st.subheader("Your characters. A different scene.")
    st.caption(
        "Use your photos as references for a new scene. Review the image before animating it."
    )
    with st.expander(
        "Create a new scene",
        expanded=not any(d.get("kind") == "direct_scene" for d in store.drafts()),
    ):
        mode = st.radio(
            "Who is in your references?",
            [
                "One character · multiple views",
                "A group · keep everyone",
                "Separate characters from photos",
            ],
            horizontal=True,
        )
        count = (
            st.number_input("Number of characters in the group", min_value=2, max_value=12, value=3)
            if mode.startswith("A group")
            else None
        )
        separate = mode.startswith("Separate")
        definitions = []
        if separate:
            number = st.number_input(
                "Named characters", min_value=2, max_value=3, value=2, disabled=busy
            )
            for index in range(number):
                left, right = st.columns([1, 2])
                name = left.text_input(
                    f"Character {index + 1} name",
                    key=f"character_name_{index}",
                    max_chars=80,
                    disabled=busy,
                )
                appearance = right.text_input(
                    f"Character {index + 1} appearance",
                    key=f"character_description_{index}",
                    max_chars=800,
                    disabled=busy,
                )
                definitions.append({"name": name, "description": appearance})
            names = [d["name"] or f"Character {i + 1}" for i, d in enumerate(definitions)]
            description = "Named characters"
            st.caption(
                "Choose a name in the drawing tool, then draw around that character. You can select several characters in one photo or add views from another photo. Each named character becomes a separate cast member."
            )
        else:
            names = ["Group" if count else "Character"]
            description = st.text_area(
                "Describe the identity to keep",
                placeholder="Describe colors, faces, clothing, and other features to keep.",
                max_chars=800,
                key="direct_identity",
                disabled=busy,
            )
            st.caption(
                "Draw a box or outline around the subject. A group selection stays one reference containing everyone; it does not separate individuals."
            )
        uploaded = st.file_uploader(
            "Character references · 1–4 photos or drawings",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="direct_refs",
            disabled=busy,
        )
        originals, cropped, selections, source_metadata = [], [], [], []
        valid = 1 <= len(uploaded) <= 4
        if len(uploaded) > 4:
            st.error("Choose no more than four source photos.")
        selected_views = [0] * len(names)
        for index, upload in enumerate(uploaded[:4]):
            try:
                with tempfile.TemporaryDirectory() as temporary:
                    path = Path(temporary) / "reference.png"
                    save_reference(upload.getvalue(), path)
                    normalized = path.read_bytes()
                digest = hashlib.sha256(normalized).hexdigest()
                with st.expander(f"Photo {index + 1} · select characters", expanded=True):
                    method = st.radio(
                        "Selection method",
                        ["Draw on photo", "Precise box controls"],
                        horizontal=True,
                        key=f"method_{index}_{digest}",
                        disabled=busy,
                    )
                    if method == "Draw on photo":
                        payload, _ = select_regions(
                            normalized,
                            names,
                            f"photo_{index}",
                            disabled=busy,
                            whole_image=not separate,
                        )
                    else:
                        st.image(normalized, width=350)
                        regions = []
                        for character, name in enumerate(names):
                            include = st.checkbox(
                                f"Include {name} in this photo",
                                value=not separate,
                                key=f"include_{index}_{digest}_{character}",
                                disabled=busy,
                            )
                            if include:
                                horizontal = st.slider(
                                    f"{name}: left / right",
                                    0.0,
                                    1.0,
                                    (0.0, 1.0),
                                    step=0.01,
                                    key=f"precise_x_{index}_{digest}_{character}",
                                    disabled=busy,
                                )
                                vertical = st.slider(
                                    f"{name}: top / bottom",
                                    0.0,
                                    1.0,
                                    (0.0, 1.0),
                                    step=0.01,
                                    key=f"precise_y_{index}_{digest}_{character}",
                                    disabled=busy,
                                )
                                regions.append(
                                    {
                                        "character": character,
                                        "kind": "box",
                                        "points": [
                                            [horizontal[0], vertical[0]],
                                            [horizontal[1], vertical[1]],
                                        ],
                                    }
                                )
                        payload = {"source_hash": digest, "dirty": False, "regions": regions}
                    regions = validate_regions(payload, digest, len(names))
                    if not separate and len(regions) != 1:
                        raise ValueError("Select the character or group, or choose Use full image.")
                    originals.append(normalized)
                    selections.append(payload)
                    source_metadata.append({"source_hash": digest, "regions": regions})
                    for region in regions:
                        selected_views[region["character"]] += 1
                        image = mask_region(normalized, region)
                        st.image(
                            image,
                            caption=f"Applied selection: {names[region['character']]}",
                            width=200,
                        )
                        if not separate:
                            cropped.append(image)
            except ValueError as error:
                valid = False
                st.warning(str(error))
        if separate:
            if any(
                not d["name"].strip() or not d["description"].strip() for d in definitions
            ) or len({d["name"].strip().casefold() for d in definitions}) != len(definitions):
                valid = False
                st.caption("Give each character a distinct name and an appearance description.")
            if any(not 1 <= views <= 4 for views in selected_views):
                valid = False
                st.caption(
                    "Apply at least one selection for every named character, with at most four views each."
                )
        settings = st.file_uploader(
            "Setting references · optional, up to 2 places or objects",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="direct_settings",
            disabled=busy,
        )
        if len(settings) > 2:
            st.error("Choose no more than two setting references.")
        prompt = st.text_area(
            "What should happen, and where?",
            placeholder="The three Smiski sit at a cozy Tokyo sushi counter, eating sushi with chopsticks. Replace their tools with food and change their poses to sitting together.",
            max_chars=4000,
            key="direct_prompt",
        )
        narration = st.text_input(
            "Exact narration · optional",
            placeholder="A tiny taste of Tokyo.",
            max_chars=500,
            key="direct_narration",
        )
        a, b = st.columns(2)
        frames = FRAMES[a.selectbox("Scene duration", list(FRAMES), index=1, key="direct_frames")]
        width, height = SIZES[b.selectbox("Scene canvas", list(SIZES), key="direct_size")]
        st.caption(
            f"{sum(selected_views)} selected character view(s) + {len(settings)} setting reference(s). All selected views are used, up to six total; conditioning images are resized to at most 512 pixels."
        )
        if sum(selected_views) + len(settings) > 6:
            st.warning(
                "Remove regions or setting photos to keep at most six selected references. No selections will be silently dropped."
            )
        if st.button(
            "1 · Extract & prepare references",
            type="primary",
            disabled=busy
            or not valid
            or len(settings) > 2
            or sum(selected_views) + len(settings) > 6
            or not description.strip()
            or not prompt.strip(),
        ):
            try:
                if separate:
                    draft = create_selected_scene(
                        store,
                        originals,
                        definitions,
                        selections,
                        prompt,
                        prompt,
                        narration,
                        [f.getvalue() for f in settings],
                        frames,
                        width,
                        height,
                    )
                else:
                    draft = create_scene(
                        store,
                        originals,
                        cropped,
                        description,
                        count,
                        prompt,
                        prompt,
                        narration,
                        [f.getvalue() for f in settings],
                        frames,
                        width,
                        height,
                        selection_metadata=source_metadata,
                    )
                st.session_state["direct_selected"] = draft["id"]
                jobs.launch(draft["id"], "extract_scene")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
    drafts = {d["id"]: d for d in store.drafts() if d.get("kind") == "direct_scene"}
    if drafts:
        selected = st.selectbox(
            "Saved new scenes",
            list(drafts),
            format_func=lambda i: drafts[i]["title"],
            key="direct_selected",
        )
        draft = store.load(selected)
        scene = draft["scenes"][0]
        st.markdown("#### 1 · Inspect your selected characters")
        choices = []
        reference_choice_changed = not draft.get("references_reviewed")
        accept_ready = True
        extraction_ready = True
        for identifier in draft["cast_ids"]:
            character = store.character(identifier)
            cast_folder = store.cast / identifier
            st.markdown(f"**{character['name']}**")
            st.caption(character["description"])
            columns = st.columns(character["count"])
            ready = True
            for index, column in enumerate(columns):
                column.image(
                    str(cast_folder / f"reference_{index}.png"),
                    caption=f"Drawn selection {index + 1}",
                )
                cutout = cast_folder / f"cutout_{index}.png"
                if cutout.is_file():
                    column.image(str(cutout), caption="Automatic background removal")
                else:
                    ready = False
            extraction_ready = extraction_ready and ready
            if character.get("error"):
                st.error(character["name"] + ": " + character["error"])
            choice = st.radio(
                f"References for {character['name']}",
                ["Automatic cutouts", "Use drawn selections"],
                index=0 if character["use_cutouts"] or not draft.get("references_reviewed") else 1,
                key=f"review_{selected}_{identifier}",
                disabled=busy,
            )
            use_cutouts = choice == "Automatic cutouts"
            choices.append((character, use_cutouts))
            reference_choice_changed = (
                reference_choice_changed or use_cutouts != character["use_cutouts"]
            )
            accept_ready = accept_ready and (not use_cutouts or ready)
        if reference_choice_changed and draft.get("references_reviewed"):
            st.info("Accept changed reference choices before previewing or animating.")
        if st.button("Accept these references", disabled=busy or not accept_ready):
            for character, use_cutouts in choices:
                store.update_character(character["id"], character["primary"], use_cutouts)
            draft.update(references_reviewed=True, approved_preview=None)
            write_manifest(store.stories / selected, draft)
            st.rerun()
        if not extraction_ready and st.button("Retry background extraction", disabled=busy):
            try:
                jobs.launch(selected, "extract_scene")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        st.markdown("#### 2 · Create the new scene")
        revised = st.text_area(
            "New scene direction",
            value=scene["image_prompt"],
            max_chars=4000,
            key=f"direction_{selected}",
            disabled=busy,
        )
        motion = st.text_area(
            "Movement in the approved scene",
            value=scene["motion_prompt"],
            max_chars=4000,
            key=f"motion_{selected}",
            disabled=busy,
        )
        narration = st.text_input(
            "Narration for this scene",
            value=scene["narration"],
            max_chars=500,
            key=f"narration_{selected}",
            disabled=busy,
        )
        seed = st.number_input(
            "Variation seed",
            min_value=0,
            max_value=2147483647,
            value=scene["seed"],
            key=f"direct_seed_{selected}",
            disabled=busy,
        )
        changed = (revised, motion, narration, seed) != (
            scene["image_prompt"],
            scene["motion_prompt"],
            scene["narration"],
            scene["seed"],
        )
        if st.button("Save scene direction", disabled=busy or not changed):
            try:
                scene.update(
                    image_prompt=revised, motion_prompt=motion, narration=narration, seed=seed
                )
                draft.update(status="draft", approved_preview=None)
                store.save(draft)
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if changed:
            st.info("Save your changes, then create a fresh preview before animating.")
        if st.button(
            "2 · Preview new scene",
            type="primary",
            disabled=busy
            or changed
            or not draft.get("references_reviewed")
            or reference_choice_changed,
        ):
            try:
                jobs.launch(selected, "images")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        token = preview_token(draft, store) if draft.get("references_reviewed") else None
        if token and not changed and not reference_choice_changed:
            st.image(
                str(store.stories / selected / "scenes/0/reference.png"),
                caption="Actual AI-generated new scene · inspect characters, setting and poses",
            )
            st.caption(
                "If this scene is wrong, revise the direction or seed and preview again. Animation uses this exact preview without generating a replacement image."
            )
            if st.button("3 · Animate this approved preview", type="primary", disabled=busy):
                try:
                    approve_preview(draft, store)
                    jobs.launch(selected, "film")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        if draft.get("error"):
            st.error(draft["error"])
        final = store.stories / selected / "film.mp4"
        if (
            not changed
            and token
            and draft.get("status") == "complete"
            and draft.get("film_fingerprint") == production_fingerprint(draft, store)
            and final.is_file()
        ):
            st.video(str(final))
            st.download_button(
                "Download new-scene film",
                final.read_bytes(),
                file_name=f"{selected}.mp4",
                mime="video/mp4",
            )
    _progress(jobs, key="direct", busy_key="direct_controls_busy")
