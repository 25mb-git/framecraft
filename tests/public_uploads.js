// Test the same state and upload modules used by the browser, without a model or DOM.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const fs = require("node:fs");
const { File } = require("node:buffer");

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}
async function waitFor(condition) {
  for (let i = 0; i < 200 && !condition(); i++)
    await new Promise((resolve) => setImmediate(resolve));
  assert.ok(condition(), "expected asynchronous step");
}
const file = (name) => ({ name, size: 100, type: "application/octet-stream" });
const picker = (names) => ({ files: names.map(file), value: names.join(",") });

async function main() {
  const moduleURL = (name) =>
    pathToFileURL(path.join(__dirname, "../static/public/", name)).href;
  const { ReferenceState, LIMITS } = await import(moduleURL("state.mjs"));
  const { PhotoUploads, StudioAPI } = await import(moduleURL("api.mjs"));
  // Browser fetch is a Window method; an API instance must not become its receiver.
  const originalFetch = globalThis.fetch;
  globalThis.fetch = function () {
    assert.equal(this, globalThis);
    return Promise.resolve({ ok: true, json: async () => ({ csrf: "ready" }) });
  };
  try {
    assert.equal((await new StudioAPI().json("/api/session")).csrf, "ready");
  } finally {
    globalThis.fetch = originalFetch;
  }
  const state = new ReferenceState(),
    first = state.characters[0];
  const pending = new Map(),
    errors = [];
  const api = {
    prepare: (item) => {
      const request = deferred();
      pending.set(item.name, request);
      return request.promise;
    },
  };
  const uploads = new PhotoUploads(
    state,
    api,
    () => {},
    (text, id) => errors.push({ text, id }),
    async (image) => `digest:${image}`,
  );
  const finish = async (name, image = name) => {
    await waitFor(() => pending.has(name));
    pending.get(name).resolve(image);
  };

  // Several photos append to one stable identity, including a rename during loading.
  const input = picker(["front", "side"]);
  const firstUpload = uploads.add(first.id, input);
  assert.equal(input.value, "front,side");
  state.renameCharacter(first.id, "Coral cat");
  await finish("front");
  await finish("side");
  await firstUpload;
  assert.equal(input.value, "");
  assert.equal(state.views(first.id).length, 2);
  assert.equal(
    state.payload("A coral cat", "Eating sushi", "").characters.length,
    1,
  );
  const front = state.sources[0];
  state.setRegions(
    front.id,
    [
      {
        characterId: first.id,
        kind: "box",
        points: [
          [0.1, 0.1],
          [0.9, 0.9],
        ],
      },
    ],
    false,
  );
  const originalCrop = JSON.stringify(front.regions);
  const third = uploads.add(first.id, picker(["back"]));
  await finish("back");
  await third;
  assert.equal(JSON.stringify(front.regions), originalCrop);
  assert.equal(state.views(first.id).length, 3);
  const duplicate = uploads.add(first.id, picker(["front-again"]));
  await finish("front-again", "front");
  await duplicate;
  assert.equal(state.views(first.id).length, 3);
  assert.match(errors.at(-1).text, /already a view/);

  // Reusing a source for another character does not replace the first character's crop.
  const second = state.addCharacter("Blue cat");
  const shared = uploads.add(second.id, picker(["same-source"]));
  await finish("same-source", "front");
  await shared;
  assert.equal(state.sources.length, 3);
  assert.equal(state.views(second.id).length, 1);
  assert.deepEqual(front.regions[0].points, [
    [0.1, 0.1],
    [0.9, 0.9],
  ]);
  state.removeView(front.id, state.views(second.id)[0].region.id);
  assert.equal(state.views(first.id).length, 3);
  assert.equal(state.views(second.id).length, 0);

  // Removing a character during an upload cannot redirect its result to a new character.
  const removedInput = picker(["late"]);
  const removed = uploads.add(second.id, removedInput);
  await waitFor(() => pending.has("late"));
  state.removeCharacter(second.id);
  const replacement = state.addCharacter("Replacement");
  await finish("late");
  await removed;
  assert.equal(state.views(replacement.id).length, 0);
  assert.equal(state.views(first.id).length, 3);
  state.removeCharacter(replacement.id);

  // Six views can all belong to one identity; settings consume the same capacity.
  for (const name of ["fourth", "fifth", "sixth"]) {
    const job = uploads.add(first.id, picker([name]));
    await finish(name);
    await job;
  }
  assert.equal(state.usedCapacity(), LIMITS.views);
  assert.equal(state.payload("Cat", "Tokyo", "").references.length, 6);
  await uploads.add(first.id, picker(["overflow"]));
  assert.equal(state.views(first.id).length, 6);
  assert.ok(!pending.has("overflow"));
  await uploads.addSetting(picker(["setting-overflow"]));
  assert.equal(state.setting, null);
  state.removeView(state.sources.at(-1).id, state.sources.at(-1).regions[0].id);
  const setting = uploads.addSetting(picker(["setting"]));
  await finish("setting");
  await setting;
  assert.equal(state.usedCapacity(), 6);
  assert.equal(state.payload("Cat", "Tokyo", "").references.length, 5);
  uploads.removeSetting();

  // Removing the last view frees capacity without requiring hidden source cleanup.
  const freshCharacter = state.addCharacter("New subject");
  const oldSources = new Set(
    state.sources
      .filter((source) => source.regions.length)
      .map((source) => source.id),
  );
  const freshPhoto = uploads.add(freshCharacter.id, picker(["new-subject"]));
  await finish("new-subject");
  await freshPhoto;
  assert.equal(state.views(freshCharacter.id).length, 1);
  assert.equal(state.sources.length, 6);
  for (const id of oldSources)
    assert.ok(state.source(id), "a source with existing views must stay");
  assert.equal(state.views(first.id).length, 5);
  state.removeCharacter(freshCharacter.id);

  // Canceled work and stale failures do not resurrect views or remove existing photos.
  const cancel = uploads.add(first.id, picker(["cancel"]));
  await waitFor(() => pending.has("cancel"));
  state.cancelUpload([...state.pending.keys()][0]);
  const errorsBefore = errors.length;
  pending.get("cancel").reject(new Error("late failure"));
  await cancel;
  assert.equal(errors.length, errorsBefore);
  assert.equal(state.views(first.id).length, 5);

  // Old completion cannot clear a newer selection on the same persistent input.
  state.removeView(state.sources.at(-2).id, state.sources.at(-2).regions[0].id);
  const reused = picker(["older"]);
  const older = uploads.add(first.id, reused);
  await waitFor(() => pending.has("older"));
  reused.files = [file("newer")];
  reused.value = "newer";
  const newer = uploads.add(first.id, reused);
  await finish("older", "front");
  await older;
  assert.equal(reused.value, "newer");
  await finish("newer", "side");
  await newer;
  assert.equal(reused.value, "");

  // Canceling a replacement still clears its consumed picker, but never a newer choice.
  const settingState = new ReferenceState();
  settingState.setting = "visible-A";
  const settingUploads = new PhotoUploads(
    settingState,
    api,
    () => {},
    () => {},
  );
  const settingInput = picker(["replacement-B"]);
  const replacementB = settingUploads.addSetting(settingInput);
  await waitFor(() => pending.has("replacement-B"));
  settingUploads.removeSetting();
  assert.equal(
    settingInput.value,
    "replacement-B",
    "do not reset before File consumption",
  );
  await finish("replacement-B");
  await replacementB;
  assert.equal(settingState.setting, null);
  assert.equal(
    settingInput.value,
    "",
    "discarded consumed File can be selected again",
  );

  settingState.setting = "visible-A";
  settingInput.files = [file("older-B")];
  settingInput.value = "older-B";
  const olderB = settingUploads.addSetting(settingInput);
  await waitFor(() => pending.has("older-B"));
  settingUploads.removeSetting();
  settingInput.files = [file("newer-C")];
  settingInput.value = "newer-C";
  const newerC = settingUploads.addSetting(settingInput);
  await finish("older-B");
  await olderB;
  assert.equal(settingInput.value, "newer-C");
  assert.equal(settingState.settingPending, true);
  await finish("newer-C");
  await newerC;
  assert.equal(settingState.setting, "newer-C");
  assert.equal(settingInput.value, "");

  // Suggestions never mutate state before explicit acceptance and preserve other sources.
  const suggestions = new ReferenceState(),
    base = suggestions.characters[0];
  const [token] = suggestions.reserveUploads(base.id, [file("group")]);
  const group = suggestions.completeUpload(token.id, "group", "group").source;
  const before = suggestions.snapshot();
  const proposed = [0, 1, 2].map((index) => ({
    characterId: index === 0 ? base.id : "new",
    newName: `Character ${index + 1}`,
    region: {
      kind: "box",
      points: [
        [index / 3, 0],
        [(index + 1) / 3, 1],
      ],
    },
  }));
  assert.equal(suggestions.snapshot(), before);
  suggestions.acceptSuggestions(group.id, before, proposed);
  assert.equal(suggestions.characters.length, 3);
  assert.equal(
    suggestions.payload("Three figures", "Sushi", "").references[0].regions
      .length,
    3,
  );
  const stale = suggestions.snapshot();
  suggestions.renameCharacter(base.id, "Renamed");
  assert.throws(
    () => suggestions.acceptSuggestions(group.id, stale, proposed),
    /changed/,
  );
  const middle = suggestions.characters[1].id;
  const otherPoints = JSON.stringify(group.regions[2].points);
  suggestions.removeCharacter(middle);
  assert.equal(group.regions.length, 2);
  assert.equal(JSON.stringify(group.regions[1].points), otherPoints);
  assert.deepEqual(
    suggestions
      .payload("Two figures", "Sushi", "")
      .references[0].regions.map((region) => region.character),
    [0, 1],
  );

  // Several regions in a shared photo may be alternate references for one identity.
  const repeated = new ReferenceState(),
    sameCharacter = repeated.characters[0];
  const [onePhoto] = repeated.reserveUploads(sameCharacter.id, [
    file("views in one photo"),
  ]);
  const repeatedSource = repeated.completeUpload(
    onePhoto.id,
    "source",
    "digest",
  ).source;
  const initial = repeated.snapshot();
  repeated.acceptSuggestions(
    repeatedSource.id,
    initial,
    [0, 1, 2].map((index) => ({
      characterId: sameCharacter.id,
      region: {
        kind: "box",
        points: [
          [index / 3, 0],
          [(index + 1) / 3, 1],
        ],
      },
    })),
  );
  assert.equal(repeated.characters.length, 1);
  assert.equal(repeated.views(sameCharacter.id).length, 3);
  const ids = repeatedSource.regions.map((region) => region.id);
  assert.equal(new Set(ids).size, 3);
  const firstCrop = JSON.stringify(repeatedSource.regions[0]);
  const thirdCrop = JSON.stringify(repeatedSource.regions[2]);
  repeated.setRegions(
    repeatedSource.id,
    repeatedSource.regions.map((region) =>
      region.id === ids[1]
        ? {
            ...region,
            points: [
              [0.4, 0.1],
              [0.6, 0.9],
            ],
          }
        : region,
    ),
    false,
  );
  assert.equal(JSON.stringify(repeatedSource.regions[0]), firstCrop);
  assert.equal(JSON.stringify(repeatedSource.regions[2]), thirdCrop);
  repeated.removeView(repeatedSource.id, ids[1]);
  assert.deepEqual(
    repeatedSource.regions.map((region) => region.id),
    [ids[0], ids[2]],
  );
  assert.deepEqual(
    repeated
      .payload("One character", "Tokyo", "")
      .references[0].regions.map((region) => region.character),
    [0, 0],
  );

  // Browser Files with blank or unknown MIME still reach authoritative byte validation.
  const bytes = Buffer.from("image bytes handled by the server");
  for (const type of [
    "",
    "application/octet-stream",
    "application/x-unknown",
    "image/heic",
    "image/jpeg",
  ]) {
    const actual = new File([bytes], "Library export", { type });
    const client = new StudioAPI(async (_, options) => {
      assert.deepEqual(Buffer.from(await options.body.arrayBuffer()), bytes);
      return { ok: true, json: async () => ({ image: "prepared" }) };
    });
    assert.equal(await client.prepare(actual), "prepared");
  }
  const rejecting = new StudioAPI(async () => ({
    ok: false,
    json: async () => ({ error: "Unsupported image bytes" }),
  }));
  await assert.rejects(
    rejecting.prepare(file("not-a-photo")),
    /Unsupported image bytes/,
  );
  await assert.rejects(
    rejecting.prepare({ size: LIMITS.uploadBytes + 1 }),
    /20 MB/,
  );

  // The real input elements live outside re-rendered cards; imports stay local.
  const html = fs.readFileSync(
    path.join(__dirname, "../static/public/index.html"),
    "utf8",
  );
  assert.match(html, /id="photo-inputs" hidden/);
  // Render the actual card controller: its picker stays connected across uploads.
  class Node {
    constructor() {
      this.children = [];
      this.dataset = {};
      this.value = "";
    }
    append(...children) {
      for (const child of children) {
        child.remove();
        child.parent = this;
        this.children.push(child);
      }
    }
    replaceChildren(...children) {
      for (const child of [...this.children]) child.remove();
      this.append(...children);
    }
    remove() {
      if (this.parent)
        this.parent.children = this.parent.children.filter(
          (child) => child !== this,
        );
      this.parent = null;
    }
    setAttribute() {}
    click() {
      this.clicked = true;
    }
    get childElementCount() {
      return this.children.length;
    }
    get isConnected() {
      return this.root || Boolean(this.parent?.isConnected);
    }
  }
  const previousDocument = globalThis.document,
    previousImage = globalThis.Image;
  const nodes = new Map();
  globalThis.document = {
    activeElement: null,
    createElement: () => new Node(),
    querySelector: (selector) => {
      if (!nodes.has(selector)) {
        const node = new Node();
        node.root = true;
        nodes.set(selector, node);
      }
      return nodes.get(selector);
    },
  };
  globalThis.Image = class {};
  try {
    const { ReferenceCards } = await import(moduleURL("references.mjs"));
    const connectedState = new ReferenceState(),
      response = deferred();
    let controller;
    const connectedUploads = new PhotoUploads(
      connectedState,
      { prepare: () => response.promise },
      () => controller.render(),
      () => {},
      async () => "digest",
    );
    controller = new ReferenceCards(
      connectedState,
      connectedUploads,
      { open() {} },
      () => {},
      () => {},
      () => true,
    );
    controller.render();
    assert.equal(nodes.get("#add-character").hidden, true);
    assert.equal(
      connectedState.blockingReason(),
      "Choose Add your first character to get started.",
    );
    assert.equal(nodes.get("#reference-capacity").hidden, true);
    assert.equal(
      nodes.get("#characters").children[0].className,
      "character-welcome",
    );
    const identity = connectedState.characters[0].id;
    const connectedInput = controller.pickers.get(identity);
    connectedInput.value = "library selection";
    connectedInput.files = [file("library photo")];
    const consumption = controller.addPhotos(identity, connectedInput);
    assert.equal(connectedInput.isConnected, true);
    assert.equal(connectedInput.value, "library selection");
    controller.render();
    assert.equal(controller.pickers.get(identity), connectedInput);
    assert.equal(connectedInput.isConnected, true);
    response.resolve("prepared photo");
    await consumption;
    assert.equal(connectedInput.isConnected, true);
    assert.equal(connectedInput.value, "");
    controller.render();
    assert.equal(nodes.get("#add-character").hidden, false);
    controller.addCharacter();
    const newInput = controller.pickers.get("new-character");
    assert.equal(newInput.clicked, true);
    assert.equal(
      connectedState.characters.length,
      1,
      "Opening a picker does not create a character",
    );
    newInput.files = [];
    await controller.addCharacterPhotos(newInput);
    assert.equal(
      connectedState.characters.length,
      1,
      "Picker cancellation leaves no blank card",
    );
    const failure = deferred();
    connectedUploads.api.prepare = () => failure.promise;
    connectedUploads.onError = (message, id) =>
      controller.showError(message, id);
    newInput.files = [file("unsupported photo")];
    newInput.value = "phone file";
    const failedUpload = controller.addCharacterPhotos(newInput);
    assert.equal(connectedState.characters.length, 2);
    assert.equal(newInput.isConnected, true);
    assert.equal(
      newInput.value,
      "phone file",
      "New-character picker remains intact while consuming files",
    );
    failure.reject(new Error("Unsupported photo"));
    await failedUpload;
    assert.equal(
      connectedState.characters.length,
      1,
      "All-failed new character is removed",
    );
    assert.match(controller.newCharacterError, /Unsupported photo/);
    assert.equal(
      connectedState.views(identity).length,
      1,
      "Existing references survive failed onboarding",
    );
    connectedUploads.api.prepare = async () => "new-photo";
    newInput.files = [file("retry photo")];
    await controller.addCharacterPhotos(newInput);
    assert.equal(
      connectedState.characters.length,
      2,
      "Retry creates exactly one identity",
    );
    assert.equal(
      connectedState.views(connectedState.characters[1].id).length,
      1,
    );
    assert.equal(controller.newCharacterError, "");
    for (const outcome of ["fail", "cancel", "both-fail"]) {
      const first = deferred(),
        second = deferred();
      connectedUploads.api.prepare = (selected) =>
        selected.name === "batch-a" ? first.promise : second.promise;
      newInput.files = [file("batch-a")];
      const batchA = controller.addCharacterPhotos(newInput);
      const provisional = connectedState.characters.at(-1);
      const otherInput = controller.picker(provisional.id, (input) =>
        controller.addPhotos(provisional.id, input),
      );
      otherInput.files = [file("batch-b")];
      const batchB = controller.addPhotos(provisional.id, otherInput);
      if (outcome === "cancel") {
        const original = [...connectedState.pending.values()].find(
          (upload) => upload.file.name === "batch-a",
        );
        connectedState.cancelUpload(original.id);
        first.resolve("cancelled-a");
      } else first.reject(new Error("Failed A"));
      await batchA;
      assert.ok(
        connectedState.character(provisional.id),
        "First batch ending must preserve a character with another batch pending",
      );
      if (outcome === "both-fail") second.reject(new Error("Failed B"));
      else second.resolve("successful-b");
      await batchB;
      if (outcome === "both-fail") {
        assert.equal(
          connectedState.character(provisional.id),
          undefined,
          "All failed overlapping batches leave no ghost character",
        );
        assert.match(controller.newCharacterError, /Failed B/);
      } else {
        assert.equal(
          connectedState.views(provisional.id).length,
          1,
          "The second batch must complete for its original character",
        );
        connectedState.removeCharacter(provisional.id);
      }
    }
    const cancelled = deferred();
    connectedUploads.api.prepare = () => cancelled.promise;
    newInput.files = [file("cancelled new character")];
    const cancellation = controller.addCharacterPhotos(newInput);
    await waitFor(() => connectedState.pending.size === 1);
    connectedState.cancelUpload([...connectedState.pending.keys()][0]);
    cancelled.resolve("cancelled-photo");
    await cancellation;
    assert.equal(
      connectedState.characters.length,
      2,
      "Cancelling preparation removes only the empty provisional identity",
    );
    controller.render();
    assert.equal(nodes.get("#character-limit").textContent, "");
  } finally {
    globalThis.document = previousDocument;
    globalThis.Image = previousImage;
  }
  assert.match(html, /id="photo-editor"/);
  assert.equal((html.match(/id="photo-editor"/g) || []).length, 1);
  console.log(
    "Character identity, six-view capacity, source reuse and upload lifecycle regressions passed",
  );
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
