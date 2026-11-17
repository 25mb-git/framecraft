"""Cast library and story production UI, independent of the quick-clip screen."""

import json
import hashlib
import streamlit as st
from .config import FRAMES, SIZES, VOICES
from .story_jobs import StoryJobs, story_diagnostics
from .media import save_reference
from .story import production_fingerprint


@st.cache_resource
def story_manager():
    return StoryJobs()


def render_stories():
    jobs = story_manager()
    store = jobs.store
    busy = jobs.busy()
    st.session_state["story_controls_busy"] = busy
    st.subheader("One character. A whole new adventure.")
    st.caption(
        "Build a cast, turn your idea into an editable storyboard, then create new scene images and animate them into a narrated film. Everything runs on this Mac."
    )
    cast_tab, story_tab = st.tabs(["1 · Your cast", "2 · Storyboard & film"])
    with cast_tab:
        with st.expander("Add a character", expanded=not store.characters()):
            name = st.text_input("Character name", max_chars=80, key="cast_name")
            description = st.text_area(
                "What makes them recognizable?",
                max_chars=1000,
                placeholder="Smiski: a tiny pale green figurine, round head, simple black dot eyes, smooth body.",
            )
            uploads = st.file_uploader(
                "Reference photos · 1–4 views of this character",
                type=["png", "jpg", "jpeg", "webp"],
                accept_multiple_files=True,
                key="cast_uploads",
            )
            if st.button("Save character", disabled=busy or not uploads or not name.strip()):
                try:
                    store.add_character(
                        name, description, [upload.getvalue() for upload in uploads]
                    )
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        for character in store.characters():
            identifier = character["id"]
            folder = store.cast / identifier
            with st.expander(character["name"], expanded=True):
                st.write(character["description"])
                columns = st.columns(character["count"])
                for index, column in enumerate(columns):
                    column.image(
                        str(folder / f"reference_{index}.png"), caption=f"Original {index + 1}"
                    )
                    cutout = folder / f"cutout_{index}.png"
                    if cutout.is_file():
                        column.image(str(cutout), caption="Extracted · inspect edges")
                primary = st.selectbox(
                    "Primary reference",
                    list(range(character["count"])),
                    index=character["primary"],
                    format_func=lambda i: f"View {i + 1}",
                    key=f"primary_{identifier}",
                    disabled=busy,
                )
                use_cutouts = st.checkbox(
                    "Use extracted characters for new scenes",
                    value=character["use_cutouts"],
                    key=f"cutout_{identifier}",
                    disabled=busy,
                )
                st.caption(
                    "Extraction removes the background; it does not train a character model. Keep originals if edges or body parts are lost. The primary view is always included; extra views fill up to four total references per scene."
                )
                a, b = st.columns(2)
                if a.button(
                    "Extract backgrounds locally", key=f"extract_{identifier}", disabled=busy
                ):
                    try:
                        jobs.launch(identifier, "extract")
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))
                if b.button("Save reference choices", key=f"save_{identifier}", disabled=busy):
                    try:
                        store.update_character(identifier, primary, use_cutouts)
                        st.success(
                            "Reference choices saved. Render scene images again to apply changes."
                        )
                    except ValueError as error:
                        st.error(str(error))
                if character.get("error"):
                    st.error(character["error"])
    with story_tab:
        characters = {c["id"]: c for c in store.characters()}
        with st.expander("Start a new story", expanded=not store.drafts()):
            idea = st.text_area(
                "Tell us the adventure",
                max_chars=4000,
                placeholder="Smiski explores Tokyo, gets lost near Shibuya, then finds a tiny sushi bar and makes a new friend.",
            )
            chosen = st.multiselect(
                "Choose 1–3 characters",
                list(characters),
                format_func=lambda i: characters[i]["name"],
                max_selections=3,
            )
            count = st.slider("Number of scenes", 2, 8, 5)
            st.caption(
                f"About {count * 4} seconds of film at the default four seconds per scene. Several minutes of local rendering; preview scene images before animating."
            )
            if st.button(
                "✦ Write my storyboard locally",
                type="primary",
                disabled=busy or not chosen or not idea.strip(),
            ):
                try:
                    draft = store.new_draft(idea, chosen, count)
                    st.session_state["story_selected"] = draft["id"]
                    jobs.launch(draft["id"], "plan")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        drafts = {d["id"]: d for d in store.drafts() if d.get("kind") != "direct_scene"}
        if drafts:
            selected = st.selectbox(
                "Saved stories",
                list(drafts),
                format_func=lambda i: drafts[i]["title"],
                key="story_selected",
            )
            draft = store.load(selected)
            folder = store.stories / selected
            st.caption(draft["idea"])
            if draft.get("error"):
                st.error(draft["error"])
            if not draft["scenes"]:
                st.info(
                    "Your local planner is preparing the storyboard. If a previous attempt failed, retry below."
                )
                if st.button("Retry storyboard planning", disabled=busy):
                    try:
                        jobs.launch(selected, "plan")
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))
            else:
                edited = json.loads(json.dumps(draft))
                prefix = selected
                edited["title"] = st.text_input(
                    "Film title", value=draft["title"], key=f"title_{prefix}", disabled=busy
                )
                c1, c2 = st.columns(2)
                canvas = c1.selectbox(
                    "Film canvas",
                    list(SIZES),
                    index=list(SIZES.values()).index((draft["width"], draft["height"])),
                    key=f"canvas_{prefix}",
                    disabled=busy,
                )
                edited["width"], edited["height"] = SIZES[canvas]
                voice = c2.selectbox(
                    "Narrator · English",
                    list(VOICES),
                    index=list(VOICES.values()).index(draft["voice"]),
                    key=f"voice_{prefix}",
                    disabled=busy,
                )
                edited["voice"] = VOICES[voice]
                setting_uploads = {}
                for index, scene in enumerate(edited["scenes"]):
                    key = f"{prefix}_{index}"
                    with st.expander(f"Scene {index + 1} · {scene['title']}", expanded=index == 0):
                        scene["title"] = st.text_input(
                            "Scene title", value=scene["title"], key=f"st_{key}", disabled=busy
                        )
                        scene["cast_ids"] = st.multiselect(
                            "Characters in this scene",
                            draft["cast_ids"],
                            default=scene["cast_ids"],
                            format_func=lambda i: characters[i]["name"],
                            key=f"sc_{key}",
                            disabled=busy,
                        )
                        scene["image_prompt"] = st.text_area(
                            "Scene image · place, action, composition",
                            value=scene["image_prompt"],
                            max_chars=4000,
                            key=f"si_{key}",
                            disabled=busy,
                        )
                        scene["motion_prompt"] = st.text_area(
                            "Animation · what moves?",
                            value=scene["motion_prompt"],
                            max_chars=4000,
                            key=f"sm_{key}",
                            disabled=busy,
                        )
                        scene["narration"] = st.text_input(
                            "Exact narration · keep it short",
                            value=scene["narration"],
                            max_chars=500,
                            key=f"sn_{key}",
                            disabled=busy,
                        )
                        scene["frames"] = FRAMES[
                            st.selectbox(
                                "Scene length",
                                list(FRAMES),
                                index=list(FRAMES.values()).index(scene["frames"]),
                                key=f"sf_{key}",
                                disabled=busy,
                            )
                        ]
                        scene["seed"] = st.number_input(
                            "Scene seed · change for a different image",
                            min_value=0,
                            max_value=2147483647,
                            value=scene["seed"],
                            key=f"ss_{key}",
                            disabled=busy,
                        )
                        setting_upload = st.file_uploader(
                            "Optional setting reference · place or object",
                            type=["png", "jpg", "jpeg", "webp"],
                            key=f"setting_{key}",
                            disabled=busy,
                        )
                        if setting_upload:
                            data = setting_upload.getvalue()
                            digest = hashlib.sha256(data).hexdigest()
                            if st.session_state.get(f"setting_saved_{key}") != digest:
                                setting_uploads[index] = data
                            scene["setting_image"] = True
                        elif scene.get("setting_image"):
                            if st.checkbox(
                                "Remove setting reference",
                                key=f"remove_setting_{key}",
                                disabled=busy,
                            ):
                                scene["setting_image"] = False
                        reference = folder / "scenes" / str(index) / "reference.png"
                        if reference.is_file():
                            st.image(
                                str(reference),
                                caption="Last rendered scene image · changes apply after rendering again",
                            )
                changed = any(
                    edited[k] != draft[k] for k in ["title", "scenes", "width", "height", "voice"]
                )
                changed = changed or bool(setting_uploads)
                if changed:
                    st.info(
                        "Save storyboard changes before rendering. Completed matching stages are reused; changed scenes regenerate."
                    )
                if st.button("Save storyboard", disabled=busy):
                    try:
                        edited.update(status="draft", stage="Storyboard saved", error=None)
                        for scene_index, data in setting_uploads.items():
                            settings_folder = folder / "settings"
                            settings_folder.mkdir(exist_ok=True)
                            save_reference(data, settings_folder / f"{scene_index}.png")
                        store.save(edited)
                        for scene_index, data in setting_uploads.items():
                            st.session_state[f"setting_saved_{prefix}_{scene_index}"] = (
                                hashlib.sha256(data).hexdigest()
                            )
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))
                left, right = st.columns(2)
                if left.button(
                    "1 · Preview scene images / resume", disabled=busy or changed, width="stretch"
                ):
                    _launch(jobs, selected, "images")
                if right.button(
                    "2 · Animate film / resume",
                    type="primary",
                    disabled=busy or changed,
                    width="stretch",
                ):
                    _launch(jobs, selected, "film")
                st.caption(
                    "Each scene is generated from the selected character references in its new setting, then animated. Identity and small details can vary. Narration is voiceover, not lip-sync."
                )
                film_current = False
                if draft["status"] == "complete" and not changed:
                    try:
                        film_current = draft.get("film_fingerprint") == production_fingerprint(
                            draft, store
                        )
                    except (OSError, ValueError):
                        pass
                if film_current and (folder / "film.mp4").is_file():
                    st.video(str(folder / "film.mp4"))
                    st.download_button(
                        "Download full film",
                        (folder / "film.mp4").read_bytes(),
                        file_name=f"{selected}.mp4",
                        mime="video/mp4",
                    )
                st.download_button(
                    "Download storyboard",
                    (folder / "project.json").read_bytes(),
                    file_name=f"{selected}.json",
                    mime="application/json",
                )
    _progress(jobs)
    with st.expander("Story model setup"):
        for name, ready in story_diagnostics().items():
            st.write(f"{'✓' if ready else '○'} {name}")
        st.code(
            "./scripts/setup_story.sh\n.venv-story/bin/python scripts/download_story_models.py",
            language="bash",
        )


def _launch(jobs, identifier, mode):
    try:
        jobs.launch(identifier, mode)
        st.rerun()
    except ValueError as error:
        st.error(str(error))


@st.fragment(run_every="2s")
def _progress(jobs, key="story", busy_key="story_controls_busy"):
    if st.session_state.get(busy_key) and not jobs.busy():
        st.session_state[busy_key] = False
        st.rerun()
    if not jobs.current:
        return
    try:
        item = json.loads((jobs.current / "project.json").read_text())
    except (OSError, ValueError):
        return
    st.divider()
    st.write(f"**Local production · {item.get('stage', '')}**")
    if jobs.thread and jobs.thread.is_alive():
        if st.button("Cancel story operation", key=f"cancel_{key}"):
            jobs.cancel()
            st.rerun()
    if item.get("error"):
        st.error(item["error"])
    for log in sorted(jobs.current.glob("**/render.log")):
        with st.expander(f"Log · {log.relative_to(jobs.current)}"):
            with log.open("rb") as handle:
                handle.seek(max(0, log.stat().st_size - 10000))
                st.code(handle.read().decode(errors="replace"), language=None)
