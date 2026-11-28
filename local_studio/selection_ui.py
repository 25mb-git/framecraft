"""Local, dependency-free Streamlit v2 canvas wrapper."""

import base64
import hashlib
from io import BytesIO
from pathlib import Path
from PIL import Image
import streamlit as st
import streamlit.components.v2 as components

ASSETS = Path(__file__).resolve().parents[1] / "static/selection"


@st.cache_resource
def _component():
    return components.component(
        "framecraft.reference_selection",
        html=(ASSETS / "canvas.html").read_text(),
        css=(ASSETS / "canvas.css").read_text(),
        js=(ASSETS / "canvas.js").read_text(),
    )


def select_regions(image, names, key, disabled=False, whole_image=False):
    source_hash = hashlib.sha256(image).hexdigest()
    identity = hashlib.sha256((source_hash + str(len(names))).encode()).hexdigest()[:16]
    component_key = f"selection_{key}_{identity}"
    initial = {
        "source_hash": source_hash,
        "dirty": False,
        "regions": [{"character": 0, "kind": "box", "points": [[0, 0], [1, 1]]}]
        if whole_image
        else [],
    }
    state = st.session_state.get(component_key, {})
    selection = state.get("selection", initial)
    with Image.open(BytesIO(image)) as picture:
        picture.thumbnail((1000, 1000))
        buffer = BytesIO()
        picture.save(buffer, "PNG")
    result = _component()(
        key=component_key,
        data={
            "source_hash": source_hash,
            "image": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode(),
            "characters": names,
            "selection": selection,
            "disabled": disabled,
        },
        default={"selection": selection},
        on_selection_change=lambda: None,
    )
    return result.selection, source_hash
