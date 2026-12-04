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
    this.addingCharacter = false;
    this.newCharacterError = "";
    this.provisionalCharacters = new Set();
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
      this.settleCharacter(characterId);
      if (
        !this.state.character(characterId) &&
        !this.uploads.isReading(input)
      ) {
        input.remove();
        this.pickers.delete(characterId);
      }
    }
  }
  settleCharacter(characterId) {
    if (!this.provisionalCharacters.has(characterId)) return;
    if (
      [...this.state.pending.values()].some(
        (upload) => upload.characterId === characterId,
      )
    )
      return;
    this.provisionalCharacters.delete(characterId);
    if (
      this.state.character(characterId) &&
      !this.state.views(characterId).length
    ) {
      this.newCharacterError =
        this.errors.get(characterId) || this.newCharacterError;
      this.errors.delete(characterId);
      if (this.state.characters.length > 1)
        this.state.removeCharacter(characterId);
    }
    if (!this.state.character(characterId)) {
      const input = this.pickers.get(characterId);
      if (input && !this.uploads.isReading(input)) {
        input.remove();
        this.pickers.delete(characterId);
      }
    }
    this.onChange();
  }
  picker(key, onSelect) {
    if (!this.pickers.has(key)) {
      // Keep each input connected until its File objects have been consumed.
      // Card rerenders must not interrupt an iPhone Photo Library selection.
      const input = element("input", {
        type: "file",
        accept: "image/*",
        multiple: true,
        hidden: true,
      });
      input.onchange = () => onSelect(input);
      document.querySelector("#photo-inputs").append(input);
      this.pickers.set(key, input);
    }
    return this.pickers.get(key);
  }
  photoButton(characterId, text, className = "add-views") {
    const input = this.picker(characterId, (selected) =>
      this.addPhotos(characterId, selected),
    );
    const action = button(text, () => input.click(), className);
    action.dataset.uploadCharacterId = characterId;
    action.disabled = this.state.usedCapacity() >= LIMITS.views;
    return action;
  }
  addCharacter() {
    if (this.addingCharacter) return;
    this.picker("new-character", (input) =>
      this.addCharacterPhotos(input),
    ).click();
  }
  async addCharacterPhotos(input) {
    if (!input.files.length || this.addingCharacter) return;
    this.newCharacterError = "";
    let character;
    try {
      // Opening or cancelling the picker never creates an empty identity.
      character = this.state.addCharacter();
      this.provisionalCharacters.add(character.id);
      this.addingCharacter = true;
      await this.uploads.add(character.id, input);
    } catch (error) {
      this.newCharacterError = error.message;
    } finally {
      if (character) this.settleCharacter(character.id);
      this.addingCharacter = false;
      if (!this.uploads.isReading(input)) input.value = "";
      this.onChange();
    }
  }
  emptyCard(character) {
    const card = element(
      "div",
      { className: "character-welcome" },
      element("p", {
        className: "welcome-title",
        textContent: "Start with a character photo",
      }),
      element("p", {
        className: "hint",
        textContent: "Choose one or more photos of the same character.",
      }),
      this.photoButton(
        character.id,
        "Add your first character",
        "primary first-character",
      ),
    );
    if (this.errors.has(character.id))
      card.append(
        element("p", {
          className: "error",
          role: "alert",
          textContent: this.errors.get(character.id),
        }),
      );
    return card;
  }
  render() {
    const active = document.activeElement;
    const focused = active?.dataset?.characterId;
    const focusedUpload = active?.dataset?.uploadCharacterId;
    const selection = focused
      ? [active.selectionStart, active.selectionEnd]
      : null;
    const host = document.querySelector("#characters");
    host.replaceChildren();
    const empty =
      this.state.characters.length === 1 &&
      !this.state.viewCount() &&
      !this.state.pending.size;
    for (const character of this.state.characters)
      host.append(
        empty ? this.emptyCard(character) : this.characterCard(character),
      );
    document.querySelector("#add-character").hidden = empty;
    document.querySelector("#add-character").disabled =
      this.state.characters.length >= LIMITS.characters ||
      this.state.usedCapacity() >= LIMITS.views ||
      this.addingCharacter;
    document.querySelector("#reference-capacity").textContent =
      `${this.state.usedCapacity()} of ${LIMITS.views} references used`;
    document.querySelector("#reference-capacity").hidden = empty;
    document.querySelector("#character-error").textContent =
      this.newCharacterError;
    document.querySelector("#character-limit").textContent =
      this.state.usedCapacity() >= LIMITS.views
        ? "All 6 references are in use, including any setting photo. Remove a photo or crop to add another."
        : this.state.characters.length >= LIMITS.characters
          ? "All 3 characters added. You can still add more photos to a character."
          : "";
    document.querySelector("#add-character").textContent = this.addingCharacter
      ? "Adding photos…"
      : "Add another character";
    this.renderSources();
    this.renderSetting();
    if (focusedUpload) {
      [...host.querySelectorAll("button")]
        .find((item) => item.dataset.uploadCharacterId === focusedUpload)
        ?.focus({ preventScroll: true });
    }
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
        textContent: views.length
          ? `${views.length} photo reference${views.length === 1 ? "" : "s"}`
          : [...this.state.pending.values()].some(
                (upload) => upload.characterId === character.id,
              )
            ? "Adding photos…"
            : "",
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
          { className: "pending-view", role: "status" },
          element("span", { textContent: `Adding ${upload.file.name}…` }),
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
        views.length
          ? "Add more photos of this character"
          : "Add photos of this character",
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
