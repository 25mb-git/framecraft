// Reference state is independent of DOM and network timing. Character IDs never change.
export const LIMITS = Object.freeze({
  characters: 3,
  sources: 6,
  views: 6,
  uploadBytes: 20 * 1024 * 1024,
});
export const nameKey = (name) =>
  name.trim().toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ");
const copy = (value) => JSON.parse(JSON.stringify(value));

export class ReferenceState {
  constructor() {
    this.serial = 0;
    this.characters = [];
    this.sources = [];
    this.pending = new Map();
    this.setting = null;
    this.settingPending = false;
    this.addCharacter();
  }

  id(prefix) {
    return `${prefix}-${++this.serial}`;
  }
  character(id) {
    return this.characters.find((character) => character.id === id);
  }
  source(id) {
    return this.sources.find((source) => source.id === id);
  }
  views(characterId) {
    return this.sources.flatMap((source) =>
      source.regions
        .filter((region) => region.characterId === characterId)
        .map((region) => ({ source, region })),
    );
  }
  viewCount() {
    return this.sources.reduce(
      (count, source) => count + source.regions.length,
      0,
    );
  }
  usedCapacity() {
    return (
      this.viewCount() +
      this.pending.size +
      (this.setting || this.settingPending ? 1 : 0)
    );
  }
  nextName(names = this.characters.map((character) => character.name)) {
    const used = new Set(names.map(nameKey));
    let number = 1;
    while (used.has(nameKey(`Character ${number}`))) number++;
    return `Character ${number}`;
  }
  addCharacter(name = this.nextName()) {
    if (this.characters.length >= LIMITS.characters)
      throw new Error(
        "Use up to three characters. Add another view inside an existing character instead.",
      );
    const character = { id: this.id("character"), name };
    this.characters.push(character);
    return character;
  }
  renameCharacter(id, name) {
    const character = this.character(id);
    if (character) character.name = name;
  }
  removeCharacter(id) {
    if (this.characters.length === 1)
      throw new Error(
        "Keep at least one character. You can rename it or remove its views.",
      );
    this.characters = this.characters.filter(
      (character) => character.id !== id,
    );
    for (const source of this.sources) {
      source.regions = source.regions.filter(
        (region) => region.characterId !== id,
      );
      if (!source.regions.length) source.dirty = false;
    }
    for (const [key, upload] of this.pending)
      if (upload.characterId === id) this.pending.delete(key);
  }
  removeView(sourceId, viewId) {
    const source = this.source(sourceId);
    if (source) {
      source.regions = source.regions.filter((region) => region.id !== viewId);
      if (!source.regions.length) source.dirty = false;
    }
  }
  removeSource(id) {
    this.sources = this.sources.filter((source) => source.id !== id);
  }

  reserveUploads(characterId, files) {
    if (!this.character(characterId))
      throw new Error(
        "This character was removed. Choose a character before adding photos.",
      );
    if (files.length + this.usedCapacity() > LIMITS.views)
      throw new Error(
        "Use up to six reference views in total. Remove a view or the setting photo before adding more.",
      );
    return files.map((file) => {
      const upload = { id: this.id("upload"), characterId, file };
      this.pending.set(upload.id, upload);
      return upload;
    });
  }
  cancelUpload(id) {
    this.pending.delete(id);
  }
  completeUpload(id, image, digest) {
    const upload = this.pending.get(id);
    if (!upload || !this.character(upload.characterId))
      return { ignored: true };
    let source = this.sources.find((item) => item.digest === digest);
    if (
      source &&
      source.regions.some((region) => region.characterId === upload.characterId)
    ) {
      this.pending.delete(id);
      return { duplicate: true, source };
    }
    if (this.usedCapacity() > LIMITS.views)
      throw new Error(
        "Reference capacity changed while uploading. Remove an unused view and try again.",
      );
    if (!source) {
      if (this.sources.length >= LIMITS.sources) {
        // Removing a last view frees its slot. Reclaim only an unreferenced
        // source when needed; a source still used by any character stays intact.
        const unused = this.sources.findIndex((item) => !item.regions.length);
        if (unused < 0)
          throw new Error(
            "All six source photos still have views. Remove a view before adding another photo.",
          );
        this.sources.splice(unused, 1);
      }
      source = {
        id: this.id("source"),
        filename: upload.file.name,
        image,
        digest,
        regions: [],
        dirty: false,
      };
      this.sources.push(source);
    }
    source.regions.push({
      id: this.id("view"),
      characterId: upload.characterId,
      kind: "box",
      points: [
        [0, 0],
        [1, 1],
      ],
    });
    this.pending.delete(id);
    return { source };
  }
  setRegions(sourceId, regions, dirty) {
    const source = this.source(sourceId);
    if (!source) return;
    if (regions.some((region) => !this.character(region.characterId)))
      throw new Error("The character list changed. Open the photo again.");
    source.regions = copy(regions).map((region) => ({
      ...region,
      id: region.id || this.id("view"),
    }));
    source.dirty = dirty;
  }
  snapshot() {
    return JSON.stringify([
      this.characters,
      this.sources.map((source) => [
        source.id,
        source.digest,
        source.regions,
        source.dirty,
      ]),
    ]);
  }
  acceptSuggestions(sourceId, snapshot, selections) {
    const source = this.source(sourceId);
    if (!source || this.snapshot() !== snapshot)
      throw new Error(
        "The photos, names or selections changed. Find characters again before applying suggestions.",
      );
    if (!selections.length || selections.length > LIMITS.views)
      throw new Error(
        "Keep one to six suggestions within the reference budget.",
      );
    const characters = copy(this.characters);
    const regions = [];
    for (const selection of selections) {
      let character = characters.find(
        (item) => item.id === selection.characterId,
      );
      if (!character) {
        const name = selection.newName?.trim();
        if (
          !name ||
          name.length > 80 ||
          characters.some((item) => nameKey(item.name) === nameKey(name)) ||
          characters.length >= LIMITS.characters
        )
          throw new Error(
            "Use distinct names and at most three characters. Assign an existing name for another view.",
          );
        character = { id: this.id("character"), name };
        characters.push(character);
      }
      regions.push({
        ...copy(selection.region),
        id: this.id("view"),
        characterId: character.id,
      });
      delete regions.at(-1).character;
    }
    const otherViews = this.viewCount() - source.regions.length;
    if (
      otherViews +
        regions.length +
        this.pending.size +
        (this.setting || this.settingPending ? 1 : 0) >
      LIMITS.views
    )
      throw new Error("Keep up to six views including the setting photo.");
    this.characters = characters;
    source.regions = regions;
    source.dirty = false;
  }
  blockingReason() {
    if (this.pending.size || this.settingPending)
      return "Preparing your photos…";
    if (this.usedCapacity() > LIMITS.views)
      return "Keep up to six reference views including the setting photo.";
    if (this.sources.some((source) => source.dirty))
      return "Save your reference changes in the photo editor.";
    for (const source of this.sources) {
      const shapes = source.regions.map((region) =>
        JSON.stringify([region.kind, region.points]),
      );
      if (new Set(shapes).size !== shapes.length)
        return "Edit the shared photo to select a different region for each reference.";
    }
    const names = this.characters.map((character) => nameKey(character.name));
    if (names.some((name) => !name)) return "Name each character.";
    if (new Set(names).size !== names.length)
      return "Give each character a different name.";
    const empty = this.characters.find(
      (character) => !this.views(character.id).length,
    );
    if (empty && this.characters.length === 1)
      return "Choose Add your first character to get started.";
    if (empty)
      return `Add a photo for ${empty.name}, or remove that unused character.`;
    return "";
  }
  payload(description, prompt, narration) {
    const reason = this.blockingReason();
    if (reason) throw new Error(reason);
    return {
      description,
      prompt,
      narration,
      characters: this.characters.map((character) => ({
        name: character.name,
        description,
      })),
      references: this.sources
        .filter((source) => source.regions.length)
        .map((source) => ({
          image: source.image,
          regions: source.regions.map((region) => ({
            id: region.id,
            kind: region.kind,
            points: region.points,
            character: this.characters.findIndex(
              (character) => character.id === region.characterId,
            ),
          })),
        })),
      settings: this.setting ? [this.setting] : [],
    };
  }
}
