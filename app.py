"""Local Storytelling Studio — run with .venv/bin/streamlit run app.py."""

import streamlit as st
from local_studio.config import FRAMES, SIZES, VOICES, Settings, diagnostics
from local_studio.jobs import JobManager
from local_studio.media import save_reference
import tempfile
from pathlib import Path

st.set_page_config(page_title="Local Storytelling Studio", page_icon="✦", layout="wide")
st.markdown(
    """<style>
.block-container {max-width:1180px;padding-top:2.5rem;padding-bottom:3rem}
h1 {letter-spacing:-.045em;font-weight:750!important} h2,h3 {letter-spacing:-.025em}
.hero {padding:1.6rem 1.8rem;border:1px solid #9075f544;border-radius:24px;background:linear-gradient(120deg,#9075f518,#6ab8aa10);margin-bottom:1.5rem}
.eyebrow {font-size:.75rem;letter-spacing:.16em;font-weight:650;color:#967bf0;margin:0 0 .7rem}
.hero h1 {font-size:2.6rem;margin:0 0 .45rem}.hero p {opacity:.75;max-width:650px;margin:0}
[data-testid="stButton"] button,[data-testid="stDownloadButton"] button {border-radius:12px;min-height:2.7rem}
[data-testid="stMetric"] {border:1px solid #88888825;border-radius:14px;padding:1rem}
@media(max-width:700px){.block-container{padding-top:4.75rem}.hero{padding:1.2rem}.hero h1{font-size:2rem}}
</style>""",
    unsafe_allow_html=True,
)


@st.cache_resource
def manager():
    return JobManager()


jobs = manager()
with st.sidebar:
    st.markdown("### ✦ Storytelling")
    st.caption("LOCAL STUDIO / APPLE SILICON")
    st.divider()
    st.markdown("**Your image. Your imagination.**")
    st.caption(
        "FLUX creates the new scene from your references. LTX adds motion. Kokoro reads your words. Everything renders on this Mac."
    )
    st.info(
        "Start in New scene to change the setting and action. Inspect the generated scene before animating it."
    )
    st.caption(
        "Narration is a voiceover. Lip-sync and generated sound effects are not included in this version."
    )

st.markdown(
    '<div class="hero"><div class="eyebrow">MADE ON YOUR MAC</div><h1>Take your characters somewhere new.</h1><p>Extract your characters, create a new setting and action, then animate the scene you approve.</p></div>',
    unsafe_allow_html=True,
)
new_scene, stories, create, library, setup = st.tabs(
    [
        "✦  New scene",
        "✧  Story film",
        "Original photo animation",
        "▦  Your films",
        "⚙  Setup & models",
    ]
)

with new_scene:
    from local_studio.direct_ui import render_new_scene

    render_new_scene()

with stories:
    from local_studio.story_ui import render_stories

    render_stories()

with create:
    st.info(
        "This mode animates the original photo and preserves its scene/background. To move characters into a different setting, use New scene."
    )
    left, right = st.columns([1, 1.2], gap="large")
    with left:
        st.subheader("01  Start with an image")
        uploaded = st.file_uploader(
            "Character, drawing, or photograph",
            type=["png", "jpg", "jpeg", "webp"],
            help="Up to 20 MB and 25 million pixels. Transparent areas become white. The model fits your image to the chosen canvas.",
        )
        valid_upload = False
        if uploaded:
            try:
                with tempfile.TemporaryDirectory() as preview_dir:
                    preview = Path(preview_dir) / "reference.png"
                    save_reference(uploaded.getvalue(), preview)
                    st.image(preview.read_bytes(), width="stretch")
                valid_upload = True
            except ValueError as error:
                st.error(str(error))
        else:
            with st.container(border=True):
                st.markdown("### A little movement goes a long way.")
                st.write(
                    "A character turning toward the light. A hand-drawn creature blinking. Leaves moving around a still subject."
                )
                st.caption("Use one clear subject and ask for one simple action.")
    with right:
        st.subheader("02  Direct the moment")
        prompt = st.text_area(
            "What happens in the scene?",
            height=130,
            placeholder="The character slowly turns toward the camera and smiles. A gentle breeze moves their hair. Soft afternoon light, steady camera, natural movement.",
            max_chars=4000,
        )
        c1, c2 = st.columns(2)
        frames = FRAMES[c1.selectbox("Clip length", list(FRAMES), index=1)]
        width, height = SIZES[c2.selectbox("Canvas", list(SIZES))]
        st.caption(
            "24 frames per second · modest resolution to fit local memory · quality varies by image and prompt"
        )
        st.subheader("03  Give it a voice")
        narration = st.text_area(
            "Exact narration · optional",
            placeholder="A small adventure begins.",
            max_chars=500,
            height=80,
            help="Use a few words. Speech is measured before animation; text that does not fit is rejected, never cut off.",
        )
        c1, c2 = st.columns(2)
        voice = VOICES[c1.selectbox("English voice", list(VOICES))]
        speech_label = c2.selectbox(
            "Speech engine",
            ["Kokoro · local AI", "macOS · installed system voice"],
            help="macOS uses your default installed system voice, not the Kokoro voice selected at left.",
        )
        speech = "kokoro" if speech_label.startswith("Kokoro") else "macos"
        with st.expander("Reproducibility"):
            seed = st.number_input("Random seed", min_value=0, max_value=2147483647, value=42)
            st.caption("The same image, prompt, settings, and seed help reproduce a result.")
        settings = Settings(
            prompt=prompt,
            narration=narration,
            frames=frames,
            width=width,
            height=height,
            seed=seed,
            voice=voice,
            speech=speech,
        )
        busy = jobs.busy()
        st.session_state["controls_busy"] = busy
        if st.button(
            "▶  Preview narration", disabled=busy or not narration.strip(), width="stretch"
        ):
            try:
                preview_settings = Settings(
                    **{**settings.__dict__, "prompt": prompt.strip() or "Voice preview"}
                )
                jobs.start(preview_settings, preview=True)
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if st.button(
            "✦  Animate on this Mac",
            type="primary",
            width="stretch",
            disabled=busy or not valid_upload or not prompt.strip(),
        ):
            try:
                jobs.start(settings, uploaded.getvalue())
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        st.caption(
            "No API keys. No per-clip fees. Your Mac supplies the processing time and electricity."
        )

    @st.fragment(run_every="2s")
    def progress():
        if st.session_state.get("controls_busy") and not jobs.busy():
            st.session_state["controls_busy"] = False
            st.rerun()
        entries = jobs.library()
        if not entries:
            return
        directory, item = entries[0]
        st.divider()
        st.markdown(f"**Latest job · {item['stage']}**")
        if item["status"] not in {"complete", "failed", "cancelled", "interrupted"}:
            st.info("Rendering locally. You can keep this page open or browse Your films.")
            if st.button("Cancel current job"):
                jobs.cancel()
                st.rerun()
        elif item["status"] == "complete":
            st.success(f"Ready · {item.get('elapsed_seconds', 0):.0f} seconds of processing")
            if item["kind"] == "video":
                st.video(str(directory / "final.mp4"))
                st.download_button(
                    "Download film",
                    (directory / "final.mp4").read_bytes(),
                    file_name=f"{directory.name}.mp4",
                    mime="video/mp4",
                    key="latest_download",
                )
            else:
                st.audio(str(directory / "narration.wav"))
        elif item.get("error"):
            st.error(item["error"])
            if (directory / "narration.wav").exists():
                st.audio(str(directory / "narration.wav"))
        else:
            st.caption("The job was cancelled. Adjust your settings and start again.")
        log = directory / "render.log"
        if log.exists():
            with st.expander("Render log"):
                with log.open("rb") as handle:
                    handle.seek(max(0, log.stat().st_size - 12000))
                    st.code(handle.read().decode(errors="replace"), language=None)

    progress()

with library:
    st.subheader("Your local collection")
    st.caption("Films, voice studies, and render settings stay in this project's outputs folder.")
    if st.button("Refresh collection"):
        st.rerun()
    entries = jobs.library()
    if not entries:
        st.info("Your first film starts with an image. Completed clips will appear here.")
    for directory, item in entries:
        with st.expander(
            f"{item['created'][:16].replace('T', ' ')} UTC · {item['kind'].title()} · {item['status']}"
        ):
            st.write(item["settings"]["prompt"])
            if (
                item["status"] == "complete"
                and item["kind"] == "video"
                and (directory / "final.mp4").exists()
            ):
                st.video(str(directory / "final.mp4"))
                st.download_button(
                    "Download MP4",
                    (directory / "final.mp4").read_bytes(),
                    file_name=f"{directory.name}.mp4",
                    mime="video/mp4",
                    key=directory.name,
                )
            elif (directory / "narration.wav").exists():
                st.audio(str(directory / "narration.wav"))
            if item.get("error"):
                st.error(item["error"])
            st.json(item["settings"], expanded=False)
            st.download_button(
                "Download settings",
                (directory / "project.json").read_bytes(),
                file_name=f"{directory.name}.json",
                mime="application/json",
                key=f"manifest_{directory.name}",
            )

with setup:
    st.subheader("Built for this Mac")
    st.write(
        "LTX 2.3 distilled, quantized to 4-bit, creates real image-conditioned video through MLX. Gemma is its local text encoder. Kokoro supplies English narration in a separate process so speech memory is released before animation."
    )
    for name, ready in diagnostics().items():
        st.write(f"{'✓' if ready else '○'} **{name}** — {'Ready' if ready else 'Missing'}")
    st.caption(
        "These checks verify local files and tools, not generation quality or enough available memory. Close memory-heavy apps before rendering."
    )
    st.code(
        "./scripts/setup.sh\n.venv/bin/python scripts/download_models.py\n./scripts/run.sh",
        language="bash",
    )
    st.write(
        "Setup downloads packages and about 29 GB of model weights. Subsequent renders use local paths with Hugging Face and Transformers offline mode. The app never sends images or prompts to a hosted AI service."
    )
    st.caption(
        "Model licenses and research notes are in README.md. Keep at least 40 GB of free storage for setup and outputs."
    )
