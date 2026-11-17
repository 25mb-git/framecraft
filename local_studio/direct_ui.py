"""Primary workflow: prepare references, preview a new scene, approve its animation."""

from pathlib import Path
import tempfile
import streamlit as st
from .config import FRAMES, SIZES
from .direct_scene import create_scene, crop_reference, preview_token, approve_preview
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
        "Extract and review your characters, create a genuinely new scene, then animate the preview you approve. The original photo's background and poses are not the target."
    )
    with st.expander(
        "Create a new scene",
        expanded=not any(d.get("kind") == "direct_scene" for d in store.drafts()),
    ):
        mode = st.radio(
            "Who is in your references?",
            ["One character · multiple views", "A group · keep everyone"],
            horizontal=True,
        )
        count = (
            st.number_input("Number of characters in the group", min_value=2, max_value=12, value=3)
            if mode.startswith("A group")
            else None
        )
        st.caption(
            "Background extraction keeps the selected subject or group; it does not recognize or separate each individual. The requested group count guides generation but is not guaranteed. For one character in a group photo, crop tightly around that character."
        )
        uploaded = st.file_uploader(
            "Character references · 1–4 photos or drawings",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="direct_refs",
            disabled=busy,
        )
        originals, cropped = [], []
        valid = 1 <= len(uploaded) <= 4
        if len(uploaded) > 4:
            st.error("Choose no more than four character references.")
        for index, upload in enumerate(uploaded[:4]):
            try:
                with tempfile.TemporaryDirectory() as temporary:
                    path = Path(temporary) / "reference.png"
                    save_reference(upload.getvalue(), path)
                    normalized = path.read_bytes()
                with st.expander(
                    f"Reference {index + 1} · crop before extraction", expanded=index == 0
                ):
                    horizontal = st.slider(
                        "Left / right crop",
                        0.0,
                        1.0,
                        (0.0, 1.0),
                        step=0.01,
                        key=f"dx_{index}_{upload.file_id}",
                        disabled=busy,
                    )
                    vertical = st.slider(
                        "Top / bottom crop",
                        0.0,
                        1.0,
                        (0.0, 1.0),
                        step=0.01,
                        key=f"dy_{index}_{upload.file_id}",
                        disabled=busy,
                    )
                    result = crop_reference(
                        normalized, (horizontal[0], vertical[0], horizontal[1], vertical[1])
                    )
                    st.image(result, caption="Selected crop · original stays saved", width=250)
                originals.append(normalized)
                cropped.append(result)
            except ValueError as error:
                valid = False
                st.error(str(error))
        description = st.text_area(
            "Describe the identity to keep",
            placeholder="Three pale yellow-green Smiski figures with dot eyes: one wears a cap and two are bald. Keep their colors and distinctive faces.",
            max_chars=800,
            key="direct_identity",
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
            f"{len(uploaded)} character reference(s) + {len(settings)} setting reference(s). All selected references are used, up to six total, each resized to at most 512 pixels for local memory."
        )
        if st.button(
            "1 · Extract & prepare references",
            type="primary",
            disabled=busy
            or not valid
            or len(settings) > 2
            or not description.strip()
            or not prompt.strip(),
        ):
            try:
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
                )
                st.session_state["direct_selected"] = draft["id"]
                jobs.launch(draft["cast_ids"][0], "extract")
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
        character = store.character(draft["cast_ids"][0])
        cast_folder = store.cast / character["id"]
        st.markdown("#### 1 · Inspect your extracted references")
        columns = st.columns(character["count"])
        extraction_ready = True
        for index, column in enumerate(columns):
            column.image(str(cast_folder / f"reference_{index}.png"), caption=f"Crop {index + 1}")
            cutout = cast_folder / f"cutout_{index}.png"
            if cutout.is_file():
                column.image(str(cutout), caption="Extracted · check missing parts")
            else:
                extraction_ready = False
        if character.get("error"):
            st.error("Extraction failed: " + character["error"])
        choice = st.radio(
            "References to use",
            ["Extracted characters", "Original crops · keep reference background for guidance"],
            index=0 if character["use_cutouts"] or not draft.get("references_reviewed") else 1,
            key=f"review_{selected}",
            disabled=busy,
        )
        reference_choice_changed = choice.startswith("Extracted") != character[
            "use_cutouts"
        ] or not draft.get("references_reviewed")
        if reference_choice_changed and draft.get("references_reviewed"):
            st.info("Accept the changed reference choice before previewing or animating.")
        if st.button(
            "Accept these references",
            disabled=busy or (choice.startswith("Extracted") and not extraction_ready),
        ):
            store.update_character(
                character["id"], character["primary"], choice.startswith("Extracted")
            )
            draft.update(references_reviewed=True, approved_preview=None)
            write_manifest(store.stories / selected, draft)
            st.rerun()
        if not extraction_ready and st.button("Retry background extraction", disabled=busy):
            try:
                jobs.launch(character["id"], "extract")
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
