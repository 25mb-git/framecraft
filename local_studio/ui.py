"""Presentation-only Framecraft shell; no inference or project mutations."""

import base64
from pathlib import Path
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]


def render_shell():
    st.markdown(
        f"<style>{(ROOT / 'static/studio.css').read_text()}</style>", unsafe_allow_html=True
    )
    with st.sidebar:
        st.markdown(
            '<div class="fc-sidebar-title">Framecraft</div><div class="fc-sidebar-caption">LOCAL STORYTELLING STUDIO</div>',
            unsafe_allow_html=True,
        )
        st.divider()
        st.markdown("**From reference to film.**")
        st.caption(
            "Bring your characters into a new setting. Review the image, then turn it into a short film."
        )
        st.markdown("**Workflow**")
        st.write("1. Prepare your references\n2. Direct a new scene\n3. Approve and animate")
        st.divider()
        st.caption("Runs on Apple silicon after model setup. No hosted AI calls or API keys.")
        st.caption(
            "Narration is voiceover. Character details and motion can vary between generations."
        )
    encoded = base64.b64encode((ROOT / "demo_assets/tokyo-grape.webp").read_bytes()).decode()
    st.markdown(
        f"""<div class="fc-brand"><span class="fc-mark" aria-hidden="true">f</span><span class="fc-wordmark">Framecraft</span><span class="fc-subbrand">Local storytelling studio</span></div>
<section class="fc-hero"><div class="fc-hero-copy"><div class="fc-eyebrow">LOCAL IMAGE-TO-VIDEO</div><h1>Make short films from<br>your character photos.</h1><p>Choose reference photos and a setting. Review the new scene, then animate it with optional narration.</p><div class="fc-facts"><span>Reference to scene</span><span>Local AI models</span><span>Review before rendering</span></div></div><figure class="fc-frame"><img src="data:image/webp;base64,{encoded}" alt="Locally generated example: a small purple grape character exploring a Tokyo crossing"><figcaption><span>EXAMPLE / A little trip to Tokyo</span><span>Generated locally</span></figcaption></figure></section>""",
        unsafe_allow_html=True,
    )


def render_about():
    st.subheader("About Framecraft")
    st.write(
        "Framecraft connects reference preparation, scene generation, animation, narration, and assembly in one reviewable workflow. It integrates existing models; it does not train a new foundation model."
    )
    a, b, c = st.columns(3)
    with a, st.container(border=True):
        st.markdown("**Prepare & direct**")
        st.caption(
            "Crop multiple references, remove backgrounds, and describe the identity, action, and setting you want."
        )
    with b, st.container(border=True):
        st.markdown("**Review & animate**")
        st.caption(
            "FLUX creates the scene. You approve its image before LTX animates it. Kokoro adds optional narration."
        )
    with c, st.container(border=True):
        st.markdown("**Save & resume**")
        st.caption(
            "Keep casts, storyboards, previews, and films on disk. Matching completed stages can be reused after a failed render."
        )
    with st.expander("Watch a local example"):
        st.video(str(ROOT / "demo_assets/tokyo-story.mp4"))
        st.caption(
            "Pre-rendered synthetic grape-character example: two local scenes assembled into a short narrated story. Sample playback does not run a model."
        )
    with st.expander("How it works"):
        st.code(
            "References → Crop / extraction → FLUX scene image\n                                  ↓ your approval\n                         LTX animation → Kokoro voiceover → MP4",
            language=None,
        )
        st.write(
            "Multi-scene stories add a local Qwen planner and FFmpeg assembly. Workers run sequentially so models release memory between stages."
        )
    with st.expander("Hardware & practical limits"):
        st.write(
            "Apple silicon Mac, Python 3.12, FFmpeg, and downloaded model weights. Tested on an M4 Pro with 24 GB unified memory. Start with short 512 × 320 clips; close memory-heavy applications while rendering."
        )
        st.write(
            "Character count, fine details, and motion are not guaranteed. Narration does not lip-sync mouths. This release creates short scenes and stories, not long-form or high-resolution production films."
        )
        st.caption(
            "The welcome artwork is a bundled synthetic example, not a preview of your current project. It comes from an earlier local scene-generation test; model terms apply independently."
        )
    with st.expander("Possible next steps"):
        st.write(
            "• Better reference and character consistency controls\n• Longer narrative editing and scene transitions\n• Optional local lip-sync, after quality and memory testing"
        )
        st.caption("Exploration areas, not promised release dates.")
