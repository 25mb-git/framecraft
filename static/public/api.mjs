import { LIMITS } from "./state.mjs";

export class StudioAPI {
  constructor(fetcher = (...args) => globalThis.fetch(...args)) {
    this.fetch = fetcher;
    this.csrf = "";
  }
  async json(url, data) {
    const response = await this.fetch(
      url,
      data === undefined
        ? {}
        : {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Framecraft-CSRF": this.csrf,
            },
            body: JSON.stringify(data),
          },
    );
    const result = await response.json();
    if (!response.ok)
      throw new Error(
        result.error || "The request could not finish. Please try again.",
      );
    return result;
  }
  async prepare(file) {
    if (file.size > LIMITS.uploadBytes)
      throw new Error("Choose a photo smaller than 20 MB.");
    // Safari may report blank or generic MIME. Only the server validates the bytes.
    let response;
    try {
      response = await this.fetch("/api/photos/prepare", {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Framecraft-CSRF": this.csrf,
        },
        body: file,
      });
    } catch {
      throw new Error(
        "Photo upload did not finish. Try again, or save the photo to Files and select it there.",
      );
    }
    const result = await response.json();
    if (!response.ok)
      throw new Error(result.error || "This photo could not be opened.");
    return result.image;
  }
}

export async function imageDigest(encoded) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(encoded),
  );
  return [...new Uint8Array(bytes)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

// One preparation request at a time, including settings; a stale upload cannot
// change identities or clear a newer picker selection.
export class PhotoUploads {
  constructor(state, api, onChange, onError, digest = imageDigest) {
    Object.assign(this, { state, api, onChange, onError, digest });
    this.queue = Promise.resolve();
    this.pickerVersions = new WeakMap();
    this.settingVersion = 0;
    this.settingPickerVersions = new WeakMap();
    this.activeInputs = new Map();
    this.resetWhenIdle = new WeakSet();
  }
  isReading(input) {
    return (this.activeInputs.get(input) || 0) > 0;
  }
  enqueue(task) {
    const job = this.queue.then(task);
    this.queue = job.catch(() => {});
    return job;
  }
  async add(characterId, input) {
    const files = [...input.files];
    const version = (this.pickerVersions.get(input) || 0) + 1;
    this.pickerVersions.set(input, version);
    if (!files.length) return;
    let uploads;
    try {
      uploads = this.state.reserveUploads(characterId, files);
    } catch (error) {
      this.onError(error.message, characterId);
      if (this.isReading(input)) this.resetWhenIdle.add(input);
      else input.value = "";
      return;
    }
    this.activeInputs.set(input, (this.activeInputs.get(input) || 0) + 1);
    this.onChange();
    try {
      await Promise.all(
        uploads.map((upload) =>
          this.enqueue(async () => {
            if (!this.state.pending.has(upload.id)) return;
            try {
              const image = await this.api.prepare(upload.file);
              if (!this.state.pending.has(upload.id)) return;
              const digest = await this.digest(image);
              if (!this.state.pending.has(upload.id)) return;
              const result = this.state.completeUpload(
                upload.id,
                image,
                digest,
              );
              if (result.duplicate)
                this.onError(
                  "That photo is already a view of this character. Other views are unchanged.",
                  characterId,
                );
            } catch (error) {
              if (this.state.pending.has(upload.id))
                this.onError(
                  `${upload.file.name}: ${error.message}`,
                  characterId,
                );
            } finally {
              this.state.cancelUpload(upload.id);
              this.onChange();
            }
          }),
        ),
      );
    } finally {
      const active = this.activeInputs.get(input) - 1;
      if (active) this.activeInputs.set(input, active);
      else {
        this.activeInputs.delete(input);
        if (
          this.pickerVersions.get(input) === version ||
          this.resetWhenIdle.has(input)
        )
          input.value = "";
        this.resetWhenIdle.delete(input);
      }
    }
  }
  async addSetting(input) {
    const file = input.files[0];
    if (!file) return;
    if (
      !this.state.setting &&
      !this.state.settingPending &&
      this.state.usedCapacity() >= LIMITS.views
    ) {
      this.onError(
        "The setting uses one reference slot. Remove a view first.",
        "setting",
      );
      input.value = "";
      return;
    }
    const version = ++this.settingVersion;
    // Removing a setting invalidates its result, not the File input's lifecycle.
    const pickerVersion = (this.settingPickerVersions.get(input) || 0) + 1;
    this.settingPickerVersions.set(input, pickerVersion);
    this.state.settingPending = true;
    this.onChange();
    try {
      await this.enqueue(async () => {
        if (version !== this.settingVersion) return;
        const image = await this.api.prepare(file);
        if (version === this.settingVersion) this.state.setting = image;
      });
    } catch (error) {
      if (version === this.settingVersion)
        this.onError(error.message, "setting");
    } finally {
      if (this.settingPickerVersions.get(input) === pickerVersion)
        input.value = "";
      if (version === this.settingVersion) {
        this.state.settingPending = false;
        this.onChange();
      }
    }
  }
  removeSetting() {
    this.settingVersion++;
    this.state.setting = null;
    this.state.settingPending = false;
    this.onChange();
  }
}
