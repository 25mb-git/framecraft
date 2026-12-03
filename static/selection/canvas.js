export default function ({ data, parentElement, setStateValue }) {
  const query = (selector) => parentElement.querySelector(selector);
  const canvas = query("canvas");
  const context = canvas.getContext("2d");
  const copy = (value) => JSON.parse(JSON.stringify(value));
  const multiple = Boolean(data.multiple_references);
  const names = data.characters;
  const colors = ["#6254e8", "#008e79", "#c74c1d"];
  let state = parentElement._framecraftSelection;
  if (!state || state.source !== data.source_hash) {
    state = {
      source: data.source_hash,
      regions: copy(data.selection.regions),
      dirty: data.selection.dirty,
      history: [],
      active: 0,
      selected: null,
      serial: 0,
      draft: null,
      image: new Image(),
      ready: false,
    };
    parentElement._framecraftSelection = state;
    for (const region of state.regions) region.id ||= nextId();
    state.selected = data.selected_reference || state.regions[0]?.id || null;
    state.active =
      state.regions.find((region) => region.id === state.selected)?.character ||
      0;
  }
  function nextId() {
    let id;
    do {
      id = `region-${++state.serial}`;
    } while (state.regions.some((region) => region.id === id));
    return id;
  }
  const character = query("#character");
  const reference = query("#reference");
  character.replaceChildren(
    ...names.map((name, index) => {
      const option = document.createElement("option");
      option.value = index;
      option.textContent = name || `Character ${index + 1}`;
      return option;
    }),
  );
  state.active = Math.min(state.active, names.length - 1);
  character.value = state.active;
  const maxRegions = multiple
    ? Math.min(6, data.max_regions ?? 6)
    : names.length;
  const publish = () =>
    setStateValue("selection", {
      source_hash: state.source,
      regions: copy(state.regions),
      dirty: state.dirty,
      selected_reference: state.selected,
      active_character: state.active,
    });
  function checkpoint() {
    state.history.push({
      regions: copy(state.regions),
      selected: state.selected,
      active: state.active,
    });
    if (state.history.length > 20) state.history.shift();
  }
  function updateControls() {
    const available = state.regions.filter(
      (region) => region.character === state.active,
    );
    reference.replaceChildren(
      ...available.map((region, index) => {
        const option = document.createElement("option");
        option.value = region.id;
        option.textContent = `Reference ${index + 1}`;
        return option;
      }),
    );
    if (
      !state.selected ||
      !available.some((region) => region.id === state.selected)
    ) {
      state.selected = null;
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "New reference";
      reference.append(option);
    }
    reference.value = state.selected || "";
    query("#reference-label").hidden = !multiple;
    query("#add-reference").hidden = !multiple;
    query("#add-reference").disabled =
      data.disabled || state.regions.length >= maxRegions;
    query("#delete").textContent = multiple
      ? "Remove this reference"
      : "Delete selected";
    query("#delete").disabled = data.disabled || !state.selected;
    query("#apply").disabled = data.disabled || !state.dirty;
    query("#undo").disabled = data.disabled || !state.history.length;
    query("#status").textContent = data.external_save
      ? `${state.regions.length} reference(s). Save references when finished.`
      : state.dirty
        ? "Changes not applied. Apply selections to continue."
        : `${state.regions.length} reference(s) applied.`;
    query("#drawing-hint").textContent = multiple
      ? state.selected
        ? "Drawing replaces only the selected reference. Use Add another reference to keep it and draw a new one."
        : `Draw a new reference for ${names[state.active]}. Existing references will stay.`
      : "Choose a character, then draw its box or outline. Drawing again replaces that character’s region.";
  }
  function draw() {
    updateControls();
    if (!state.ready) return;
    if (data.fit_height) {
      const heightLimit = Math.max(
        160,
        Math.min(400, window.innerHeight * 0.38),
      );
      canvas.style.width = `${Math.min(canvas.parentElement.clientWidth, (heightLimit * state.image.naturalWidth) / state.image.naturalHeight)}px`;
    }
    const width = canvas.getBoundingClientRect().width;
    const height =
      (width * state.image.naturalHeight) / state.image.naturalWidth;
    const ratio = window.devicePixelRatio || 1;
    canvas.style.height = `${height}px`;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.drawImage(state.image, 0, 0, width, height);
    for (const region of [
      ...state.regions,
      ...(state.draft ? [state.draft] : []),
    ]) {
      if (!region.points.length) continue;
      context.beginPath();
      if (region.kind === "box") {
        const [a, b] = region.points;
        context.rect(
          a[0] * width,
          a[1] * height,
          (b[0] - a[0]) * width,
          (b[1] - a[1]) * height,
        );
      } else {
        region.points.forEach(([x, y], index) =>
          context[index ? "lineTo" : "moveTo"](x * width, y * height),
        );
        context.closePath();
      }
      context.fillStyle = `${colors[region.character]}25`;
      context.strokeStyle = colors[region.character];
      context.lineWidth = region.id === state.selected ? 3 : 2;
      context.fill();
      context.stroke();
      const ordinal =
        state.regions
          .filter((item) => item.character === region.character)
          .findIndex((item) => item.id === region.id) + 1;
      const label =
        names[region.character] +
        (multiple && ordinal ? ` · Reference ${ordinal}` : "");
      const x = Math.max(
        3,
        Math.min(...region.points.map((point) => point[0])) * width,
      );
      const y = Math.max(
        18,
        Math.min(...region.points.map((point) => point[1])) * height,
      );
      context.font = "600 13px sans-serif";
      context.fillStyle = colors[region.character];
      context.fillRect(
        x,
        y - 16,
        Math.min(width - x, context.measureText(label).width + 12),
        21,
      );
      context.fillStyle = "#fff";
      context.fillText(label, x + 5, y, Math.max(1, width - x - 10));
    }
  }
  function point(event) {
    const bounds = canvas.getBoundingClientRect();
    return [
      Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)),
      Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height)),
    ];
  }
  function canDraw() {
    if (data.disabled) return false;
    if (!state.selected && state.regions.length >= maxRegions) {
      query("#status").textContent =
        "Remove a reference before adding another.";
      return false;
    }
    return true;
  }
  function commit(region, applied = false) {
    if (!canDraw()) return;
    checkpoint();
    region.id = state.selected || nextId();
    const index = state.regions.findIndex((item) =>
      multiple ? item.id === region.id : item.character === region.character,
    );
    if (index < 0) state.regions.push(region);
    else state.regions.splice(index, 1, region);
    state.selected = region.id;
    state.dirty = !applied;
    draw();
    publish();
  }
  character.onchange = () => {
    state.active = Number(character.value);
    state.selected =
      state.regions.find((region) => region.character === state.active)?.id ||
      null;
    draw();
    publish();
  };
  reference.onchange = () => {
    state.selected = reference.value || null;
    draw();
    publish();
  };
  query("#add-reference").onclick = () => {
    if (!data.disabled && state.regions.length < maxRegions) {
      state.selected = null;
      draw();
      publish();
    }
  };
  canvas.onpointerdown = (event) => {
    if (!state.ready || event.button > 0 || !canDraw()) return;
    event.preventDefault();
    canvas.setPointerCapture(event.pointerId);
    const start = point(event);
    state.draft = {
      id: state.selected,
      character: state.active,
      kind: query("#tool").value,
      points: [start, start],
    };
    draw();
  };
  canvas.onpointermove = (event) => {
    if (!state.draft) return;
    const current = point(event);
    if (state.draft.kind === "box") state.draft.points[1] = current;
    else if (
      state.draft.points.length < 512 &&
      Math.hypot(
        current[0] - state.draft.points.at(-1)[0],
        current[1] - state.draft.points.at(-1)[1],
      ) > 0.002
    )
      state.draft.points.push(current);
    draw();
  };
  canvas.onpointerup = (event) => {
    if (!state.draft) return;
    const region = state.draft;
    state.draft = null;
    if (region.kind === "box") {
      const a = region.points[0],
        b = point(event);
      region.points = [
        [Math.min(a[0], b[0]), Math.min(a[1], b[1])],
        [Math.max(a[0], b[0]), Math.max(a[1], b[1])],
      ];
    } else
      region.points = region.points.filter(
        (p, i, points) =>
          !i || p[0] !== points[i - 1][0] || p[1] !== points[i - 1][1],
      );
    if (canvas.hasPointerCapture(event.pointerId))
      canvas.releasePointerCapture(event.pointerId);
    commit(region);
  };
  canvas.onpointercancel = () => {
    state.draft = null;
    draw();
  };
  query("#delete").onclick = () => {
    if (!state.selected) return;
    checkpoint();
    state.regions = state.regions.filter(
      (region) => region.id !== state.selected,
    );
    state.selected =
      state.regions.find((region) => region.character === state.active)?.id ||
      null;
    state.dirty = true;
    draw();
    publish();
  };
  query("#clear").onclick = () => {
    checkpoint();
    state.regions = [];
    state.selected = null;
    state.dirty = true;
    draw();
    publish();
  };
  query("#undo").onclick = () => {
    if (!state.history.length) return;
    const previous = state.history.pop();
    Object.assign(state, previous);
    character.value = state.active;
    state.dirty = true;
    draw();
    publish();
  };
  query("#apply").onclick = () => {
    state.dirty = false;
    draw();
    publish();
  };
  query("#full").hidden = names.length !== 1;
  query("#full").onclick = () =>
    commit({
      character: state.active,
      kind: "box",
      points: [
        [0, 0],
        [1, 1],
      ],
    });
  // Public precise controls use the same selected/add semantics as pointer drawing.
  parentElement._framecraftSelectionController = {
    applyBox: (points) =>
      commit({ character: state.active, kind: "box", points }, true),
    selectReference: (id) => {
      const region = state.regions.find((item) => item.id === id);
      if (region) {
        state.active = region.character;
        state.selected = id;
        character.value = state.active;
        draw();
        publish();
      }
    },
  };
  parentElement.querySelectorAll("button,select").forEach((control) => {
    control.disabled = Boolean(data.disabled);
  });
  if (!state.ready) {
    state.image.onload = () => {
      state.ready = true;
      canvas.parentElement.style.maxWidth = `${Math.min(850, (560 * state.image.naturalWidth) / state.image.naturalHeight)}px`;
      draw();
    };
    state.image.src = data.image;
  }
  const observer = new ResizeObserver(draw);
  observer.observe(canvas.parentElement);
  if (data.fit_height) window.addEventListener("resize", draw);
  draw();
  return () => {
    observer.disconnect();
    if (data.fit_height) window.removeEventListener("resize", draw);
    canvas.onpointerdown =
      canvas.onpointermove =
      canvas.onpointerup =
      canvas.onpointercancel =
        null;
  };
}
