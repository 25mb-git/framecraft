import mountSelector from "/assets/canvas.js";
import { element, button } from "./dom.mjs";

export class PhotoEditor {
  constructor(state, api, onChange, onMessage) {
    Object.assign(this, { state, api, onChange, onMessage });
    this.dialog = document.querySelector("#photo-editor");
    this.sourceId = null;
    this.finding = false;
    this.reviewing = false;
    this.dispose = null;
    this.key = "";
    this.renderVersion = 0;
    document.querySelector("#editor-close").onclick = () => this.close();
    document.querySelector("#find-characters").onclick = () => this.find();
    this.dialog.oncancel = () => this.close();
    this.templates = Promise.all(
      ["/assets/canvas.html", "/assets/canvas.css"].map((url) =>
        fetch(url).then((response) => response.text()),
      ),
    );
  }
  async open(sourceId, characterId, viewId) {
    this.sourceId = sourceId;
    this.activeCharacterId = characterId;
    this.activeViewId = viewId;
    this.key = "";
    this.dismiss();
    if (!this.dialog.open) this.dialog.showModal();
    await this.refresh();
  }
  close() {
    this.renderVersion++;
    this.dialog.close();
    this.sourceId = null;
    this.reviewing = false;
    if (this.dispose) this.dispose();
    this.dispose = null;
    this.onChange();
  }
  editorKey(source) {
    return JSON.stringify([
      this.state.characters,
      source.regions,
      source.dirty,
      this.state.usedCapacity(),
    ]);
  }
  async refresh() {
    if (!this.dialog.open) return;
    const source = this.state.source(this.sourceId);
    if (!source) {
      this.close();
      return;
    }
    const key = this.editorKey(source);
    if (key === this.key) return;
    const version = ++this.renderVersion;
    const [html, css] = await this.templates;
    if (
      version !== this.renderVersion ||
      this.sourceId !== source.id ||
      !this.dialog.open ||
      this.state.source(source.id) !== source
    )
      return;
    this.key = key;
    if (this.dispose) this.dispose();
    const host = document.querySelector("#editor-body");
    host.replaceChildren();
    document.querySelector("#editor-title").textContent = source.filename;
    const surface = element("div", { className: "selection-host" });
    const root = surface.attachShadow({ mode: "open" });
    // Both resources are bundled static files; no user content enters HTML.
    root.innerHTML = html;
    root.append(
      element("style", {
        textContent:
          css + "\nselect{font-size:16px}button,select{min-height:44px}",
      }),
    );
    host.append(surface);
    const identities = this.state.characters.map((character) => character.id);
    const selection = {
      source_hash: source.digest,
      dirty: source.dirty,
      regions: source.regions.map((region) => ({
        id: region.id,
        kind: region.kind,
        points: region.points,
        character: identities.indexOf(region.characterId),
      })),
    };
    this.dispose = mountSelector({
      data: {
        source_hash: source.digest,
        image: `data:image/png;base64,${source.image}`,
        characters: this.state.characters.map((character) => character.name),
        selection,
        multiple_references: true,
        selected_reference: this.activeViewId,
        max_regions: 6 - (this.state.usedCapacity() - source.regions.length),
        disabled: false,
      },
      parentElement: root,
      setStateValue: (_, value) => {
        if (!this.state.source(source.id)) return;
        this.state.setRegions(
          source.id,
          value.regions.map((region) => ({
            id: region.id,
            kind: region.kind,
            points: region.points,
            characterId: identities[region.character],
          })),
          value.dirty,
        );
        this.activeViewId = value.selected_reference ?? null;
        this.activeCharacterId =
          identities[value.active_character] || this.activeCharacterId;
        this.key = this.editorKey(source);
        this.onChange();
      },
    });
    const requestedView = this.activeViewId;
    const chosen = identities.indexOf(this.activeCharacterId);
    if (chosen >= 0) {
      root.querySelector("#character").value = String(chosen);
      root.querySelector("#character").onchange();
    }
    if (requestedView)
      root._framecraftSelectionController.selectReference(requestedView);
    else if (requestedView === null)
      root.querySelector("#add-reference").onclick();
    host.append(this.preciseControls(source, root));
  }
  preciseControls(source, root) {
    const details = element(
      "details",
      { className: "precision" },
      element("summary", { textContent: "Keyboard alternative: precise box" }),
    );
    const inputs = [];
    for (const [label, value] of [
      ["Left", 0],
      ["Top", 0],
      ["Right", 1],
      ["Bottom", 1],
    ]) {
      const input = element("input", {
        type: "number",
        min: 0,
        max: 1,
        step: 0.01,
        value,
      });
      input.oninput = () => {
        source.dirty = true;
        this.key = this.editorKey(source);
        this.onChange();
      };
      details.append(element("label", { textContent: label }, input));
      inputs.push(input);
    }
    details.append(
      button("Apply precise box", () => {
        const [left, top, right, bottom] = inputs.map((input) =>
          Number(input.value),
        );
        if (
          ![left, top, right, bottom].every(
            (value) => Number.isFinite(value) && value >= 0 && value <= 1,
          ) ||
          left >= right ||
          top >= bottom
        ) {
          this.notice("Use a nonempty box within 0–1.");
          return;
        }
        root._framecraftSelectionController.applyBox([
          [left, top],
          [right, bottom],
        ]);
      }),
    );
    return details;
  }
  notice(text) {
    document.querySelector("#editor-notice").textContent = text;
  }
  dismiss() {
    document.querySelector("#suggestions").replaceChildren();
    this.reviewing = false;
    this.notice(
      "Select names before drawing. Apply your changes before closing.",
    );
    this.onChange();
  }
  async find() {
    const source = this.state.source(this.sourceId);
    if (!source || this.finding) return;
    this.dismiss();
    const snapshot = this.state.snapshot();
    this.finding = true;
    const trigger = document.querySelector("#find-characters");
    trigger.disabled = true;
    trigger.textContent = "Finding characters…";
    this.onChange();
    try {
      const result = await this.api.json("/api/photos/suggest", {
        image: source.image,
        source_hash: source.digest,
      });
      if (
        this.sourceId !== source.id ||
        snapshot !== this.state.snapshot() ||
        result.source_hash !== source.digest
      )
        throw new Error("The photos or names changed. Find characters again.");
      this.showSuggestions(source, result.candidates, snapshot);
    } catch (error) {
      if (this.sourceId === source.id) this.notice(error.message);
    } finally {
      this.finding = false;
      trigger.disabled = false;
      trigger.textContent = "Find characters";
      this.onChange();
    }
  }
  showSuggestions(source, candidates, snapshot) {
    const host = document.querySelector("#suggestions");
    host.replaceChildren(
      element("h3", { textContent: "Review possible characters" }),
      element("p", {
        className: "hint",
        textContent:
          "Suggestions may merge or miss figures. Choose which to keep and assign each to an existing character or a new name.",
      }),
    );
    this.reviewing = true;
    const rows = [],
      names = this.state.characters.map((character) => character.name);
    candidates.forEach((candidate, index) => {
      const keep = element("input", { type: "checkbox" });
      const assignment = element("select");
      this.state.characters.forEach((character) =>
        assignment.append(
          element("option", {
            value: character.id,
            textContent: character.name,
          }),
        ),
      );
      assignment.append(
        element("option", { value: "new", textContent: "New character" }),
      );
      assignment.value = this.state.characters[index]?.id || "new";
      const newName = this.state.nextName(names);
      if (assignment.value === "new") names.push(newName);
      const name = element("input", { value: newName, maxLength: 80 });
      const nameLabel = element(
        "label",
        {
          textContent: "New character name",
          hidden: assignment.value !== "new",
        },
        name,
      );
      assignment.onchange = () => {
        nameLabel.hidden = assignment.value !== "new";
      };
      host.append(
        element(
          "div",
          { className: "suggestion-row" },
          element("img", {
            src: `data:image/png;base64,${candidate.thumbnail}`,
            alt: candidate.label,
          }),
          element(
            "div",
            {},
            element(
              "label",
              {},
              keep,
              element("span", {
                textContent: `Keep ${index + 1} · ${candidate.label}`,
              }),
            ),
            element("label", { textContent: "Assign to" }, assignment),
            nameLabel,
          ),
        ),
      );
      rows.push({ keep, assignment, name, region: candidate.region });
    });
    if (!rows.length)
      host.append(
        element("p", {
          textContent:
            "No clear figures found. You can still draw selections manually.",
        }),
      );
    host.append(
      element("p", {
        className: "hint",
        textContent:
          "Using these replaces views from this photo only. Views from other photos stay unchanged.",
      }),
    );
    const accept = button(
      "Use selected characters",
      () => {
        try {
          this.state.acceptSuggestions(
            source.id,
            snapshot,
            rows
              .filter((row) => row.keep.checked)
              .map((row) => ({
                characterId: row.assignment.value,
                newName: row.name.value,
                region: row.region,
              })),
          );
          this.dismiss();
          this.key = "";
          this.onChange();
          this.notice(
            "Selections applied. You can adjust any outline before closing.",
          );
        } catch (error) {
          this.notice(error.message);
        }
      },
      "primary",
    );
    accept.disabled = !rows.length;
    host.append(
      accept,
      button("Dismiss suggestions", () => this.dismiss()),
    );
  }
}
