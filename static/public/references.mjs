import { LIMITS } from "./state.mjs";
import { element, button, cropThumbnail } from "./dom.mjs";

export class ReferenceCards {
  constructor(
    state,
    uploads,
    editor,
    onChange,
    onError,
    confirmRemoval = (text) => window.confirm(text),
  ) {
    Object.assign(this, {
      state,
      uploads,
      editor,
      onChange,
      onError,
      confirmRemoval,
    });
    this.errors = new Map();
    this.pickers = new Map();
  }
  showError(message, characterId) {
    this.errors.set(characterId, message);
    this.render();
    this.onError(message);
  }
  async addPhotos(characterId, input) {
    this.errors.delete(characterId);
    try {
      await this.uploads.add(characterId, input);
    } finally {
      if (
        !this.state.character(characterId) &&
        !this.uploads.isReading(input)
      ) {
        input.remove();
        this.pickers.delete(characterId);
      }
    }
  }
  photoButton(characterId, text) {
    if (!this.pickers.has(characterId)) {
      // Keep the real File input connected and unchanged until its upload ends.
      // Rendering cards must never reset or detach an iPhone library selection.
      const input = element("input", {
        type: "file",
        accept: "image/*",
        multiple: true,
        hidden: true,
      });
      input.onchange = () => this.addPhotos(characterId, input);
      document.querySelector("#photo-inputs").append(input);
      this.pickers.set(characterId, input);
    }
    return button(
      text,
      () => this.pickers.get(characterId).click(),
      "add-views",
    );
  }
  render() {
    const active = document.activeElement;
    const focused = active?.dataset?.characterId;
    const selection = focused
      ? [active.selectionStart, active.selectionEnd]
      : null;
    const host = document.querySelector("#characters");
    host.replaceChildren();
    for (const character of this.state.characters)
      host.append(this.characterCard(character));
    document.querySelector("#add-character").disabled =
      this.state.characters.length >= LIMITS.characters;
    document.querySelector("#reference-capacity").textContent =
      `${this.state.usedCapacity()} of ${LIMITS.views} reference slots used`;
    this.renderSources();
    this.renderSetting();
    if (focused) {
      const input = [...host.querySelectorAll("input")].find(
        (item) => item.dataset.characterId === focused,
      );
      if (input) {
        input.focus({ preventScroll: true });
        input.setSelectionRange(...selection);
      }
    }
  }
  characterCard(character) {
    const views = this.state.views(character.id);
    const card = element("section", { className: "character-card" });
    const name = element("input", { value: character.name, maxLength: 80 });
    name.dataset.characterId = character.id;
    name.setAttribute(
      "aria-label",
      `Character ${this.state.characters.indexOf(character) + 1} name`,
    );
    name.oninput = () => {
      this.state.renameCharacter(character.id, name.value);
      this.onChange(false);
    };
    const heading = element(
      "div",
      { className: "character-card-heading" },
      name,
      element("span", {
        className: "view-count",
        textContent: `${views.length} view${views.length === 1 ? "" : "s"}`,
      }),
    );
    if (this.state.characters.length > 1) {
      heading.append(
        button(
          "Remove character",
          () => {
            if (
              views.length &&
              !this.confirmRemoval(
                `Remove ${character.name} and its ${views.length} view(s)? Other characters and source photos will stay.`,
              )
            )
              return;
            this.state.removeCharacter(character.id);
            const input = this.pickers.get(character.id);
            if (input && !this.uploads.isReading(input)) {
              input.remove();
              this.pickers.delete(character.id);
            }
            this.onChange();
          },
          "remove-character",
        ),
      );
    }
    card.append(heading);
    const tiles = element("div", { className: "view-grid" });
    for (const [viewIndex, { source, region }] of views.entries()) {
      const tile = element(
        "div",
        { className: "view-tile" },
        cropThumbnail(source, region),
      );
      tile.append(
        element("strong", {
          className: "view-label",
          textContent: `Reference ${viewIndex + 1}`,
        }),
      );
      tile.append(
        element("span", {
          className: "view-filename",
          textContent: source.filename,
        }),
      );
      tile.append(
        button(
          "Edit view",
          () => this.editor.open(source.id, character.id, region.id),
          "text-button",
        ),
      );
      tile.append(
        button(
          "Remove view",
          () => {
            this.state.removeView(source.id, region.id);
            this.onChange();
          },
          "text-button remove-view",
        ),
      );
      tiles.append(tile);
    }
    for (const upload of this.state.pending.values()) {
      if (upload.characterId !== character.id) continue;
      tiles.append(
        element(
          "div",
          { className: "pending-view" },
          element("span", { textContent: `Preparing ${upload.file.name}…` }),
          button("Cancel upload", () => {
            this.state.cancelUpload(upload.id);
            this.onChange();
          }),
        ),
      );
    }
    if (tiles.childElementCount) card.append(tiles);
    else
      card.append(
        element("p", {
          className: "hint",
          textContent:
            "Add photos of this character. Whole photos work; cropping is optional.",
        }),
      );
    card.append(
      this.photoButton(
        character.id,
        views.length ? "Add another view" : "Add photos",
      ),
    );
    if (this.errors.has(character.id)) {
      const error = element("p", {
        className: "error",
        textContent: this.errors.get(character.id),
      });
      error.setAttribute("role", "alert");
      card.append(error);
    }
    return card;
  }
  renderSources() {
    const host = document.querySelector("#source-library");
    host.replaceChildren();
    for (const source of this.state.sources) {
      const image = element("img", {
        src: `data:image/png;base64,${source.image}`,
        alt: source.filename,
      });
      const row = element(
        "div",
        { className: "source-row" },
        image,
        element(
          "div",
          {},
          element("strong", { textContent: source.filename }),
          element("p", {
            className: "hint",
            textContent: `${source.regions.length} assigned view(s)`,
          }),
        ),
      );
      row.append(
        button("Edit / split characters", () => this.editor.open(source.id)),
      );
      row.append(
        button(
          "Remove source photo",
          () => {
            if (
              !this.confirmRemoval(
                `Remove this source photo and all ${source.regions.length} views made from it? Views from other photos will stay.`,
              )
            )
              return;
            this.state.removeSource(source.id);
            this.onChange();
          },
          "text-button",
        ),
      );
      host.append(row);
    }
    host.append(
      this.photoButton(
        this.state.characters[0].id,
        "Add a shared / group photo",
      ),
    );
  }
  renderSetting() {
    const host = document.querySelector("#setting-preview");
    host.replaceChildren();
    if (this.state.setting)
      host.append(
        element("img", {
          src: `data:image/png;base64,${this.state.setting}`,
          alt: "Setting reference",
        }),
        button("Remove setting", () => this.uploads.removeSetting()),
      );
    if (this.state.settingPending)
      host.append(
        element("p", {
          className: "hint",
          textContent: "Preparing setting photo…",
        }),
      );
    document.querySelector("#setting-error").textContent =
      this.errors.get("setting") || "";
  }
}
