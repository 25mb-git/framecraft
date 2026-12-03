// Pointer-level tests of the actual shared canvas, including its private default mode.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

async function main() {
  const source = fs.readFileSync(
    path.join(__dirname, "../static/selection/canvas.js"),
    "utf8",
  );
  const { default: mount } = await import(
    `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
  );
  class Control {
    constructor() {
      this.children = [];
      this.style = {};
      this.value = "";
    }
    replaceChildren(...children) {
      this.children = children;
    }
    append(child) {
      this.children.push(child);
    }
  }
  global.document = { createElement: () => new Control() };
  global.window = { devicePixelRatio: 2 };
  global.Image = class {
    constructor() {
      this.naturalWidth = 1000;
      this.naturalHeight = 600;
    }
    set src(value) {
      this.onload();
    }
  };
  global.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
  function setup(multiple = true) {
    const controls = new Map();
    const query = (key) => {
      if (!controls.has(key)) controls.set(key, new Control());
      return controls.get(key);
    };
    const canvas = query("canvas");
    const context = new Proxy(
      {},
      {
        get: (_, key) =>
          key === "measureText"
            ? (text) => ({ width: text.length * 8 })
            : () => {},
      },
    );
    canvas.getContext = () => context;
    canvas.getBoundingClientRect = () => ({
      left: 10,
      top: 20,
      width: 300,
      height: 180,
    });
    canvas.parentElement = new Control();
    canvas.setPointerCapture = () => {};
    canvas.releasePointerCapture = () => {};
    canvas.hasPointerCapture = () => true;
    const root = {
      querySelector: query,
      querySelectorAll: () => [...controls.values()],
    };
    let selection;
    query("#tool").value = "box";
    mount({
      data: {
        source_hash: "photo",
        image: "photo",
        characters: ["Character 1"],
        multiple_references: multiple,
        max_regions: 6,
        selection: {
          dirty: false,
          regions: [
            {
              id: "first",
              character: 0,
              kind: "box",
              points: [
                [0, 0],
                [1, 1],
              ],
            },
          ],
        },
      },
      parentElement: root,
      setStateValue: (_, value) => {
        selection = value;
      },
    });
    const event = (x, y) => ({
      clientX: 10 + x * 300,
      clientY: 20 + y * 180,
      pointerId: 1,
      button: 0,
      preventDefault() {},
    });
    function drag(a, b) {
      canvas.onpointerdown(event(...a));
      canvas.onpointermove(event(...b));
      canvas.onpointerup(event(...b));
    }
    return {
      query,
      canvas,
      root,
      drag,
      event,
      get selection() {
        return selection;
      },
    };
  }
  const app = setup();
  assert.equal(app.query("#add-reference").hidden, false);
  app.drag([0.05, 0.1], [0.3, 0.8]);
  assert.equal(
    app.selection.regions.length,
    1,
    "first drawing replaces the initial full image",
  );
  assert.equal(app.selection.regions[0].id, "first");
  const first = JSON.stringify(app.selection.regions[0]);
  app.query("#add-reference").onclick();
  app.drag([0.35, 0.1], [0.6, 0.8]);
  assert.equal(app.selection.regions.length, 2);
  assert.equal(JSON.stringify(app.selection.regions[0]), first);
  const secondId = app.selection.regions[1].id;
  const second = JSON.stringify(app.selection.regions[1]);
  app.query("#reference").value = "first";
  app.query("#reference").onchange();
  app.drag([0.08, 0.1], [0.28, 0.8]);
  assert.equal(app.selection.regions.length, 2);
  assert.equal(
    JSON.stringify(app.selection.regions[1]),
    second,
    "editing one reference preserves the other",
  );
  app.query("#add-reference").onclick();
  app.root._framecraftSelectionController.applyBox([
    [0.7, 0.1],
    [0.95, 0.8],
  ]);
  assert.equal(
    app.selection.regions.length,
    3,
    "precise box adds in Add another reference mode",
  );
  assert.equal(app.selection.dirty, false);
  const thirdId = app.selection.regions[2].id;
  app.root._framecraftSelectionController.selectReference(secondId);
  app.root._framecraftSelectionController.applyBox([
    [0.4, 0.2],
    [0.6, 0.7],
  ]);
  assert.equal(app.selection.regions[1].id, secondId);
  assert.equal(app.selection.regions[2].id, thirdId);
  app.query("#full").onclick();
  assert.equal(
    app.selection.regions.length,
    3,
    "full image replaces only the selected reference",
  );
  assert.deepEqual(app.selection.regions[1].points, [
    [0, 0],
    [1, 1],
  ]);
  app.query("#delete").onclick();
  assert.deepEqual(
    app.selection.regions.map((region) => region.id),
    ["first", thirdId],
  );
  app.query("#undo").onclick();
  assert.equal(app.selection.regions.length, 3);
  app.query("#apply").onclick();
  assert.equal(app.selection.dirty, false);
  for (let i = 3; i < 6; i++) {
    app.query("#add-reference").onclick();
    app.drag([0.1 * i, 0.2], [0.1 * i + 0.05, 0.5]);
  }
  assert.equal(app.selection.regions.length, 6);
  assert.equal(app.query("#add-reference").disabled, true);
  const ids = app.selection.regions.map((region) => region.id);
  assert.equal(new Set(ids).size, 6);
  app.query("#add-reference").onclick();
  assert.equal(app.selection.regions.length, 6);

  const polygon = setup();
  polygon.query("#tool").value = "polygon";
  polygon.canvas.onpointerdown(polygon.event(0.1, 0.1));
  polygon.canvas.onpointermove(polygon.event(0.8, 0.1));
  polygon.canvas.onpointermove(polygon.event(0.5, 0.8));
  polygon.canvas.onpointerup(polygon.event(0.1, 0.1));
  assert.equal(polygon.selection.regions[0].kind, "polygon");
  assert.ok(polygon.selection.regions[0].points.length >= 3);
  const legacy = setup(false);
  assert.equal(legacy.query("#add-reference").hidden, true);
  assert.equal(legacy.query("#reference-label").hidden, true);
  legacy.drag([0.1, 0.1], [0.4, 0.8]);
  legacy.drag([0.5, 0.1], [0.8, 0.8]);
  assert.equal(
    legacy.selection.regions.length,
    1,
    "private default mode still replaces its one region",
  );
  console.log(
    "Canvas pointer, individual reference edits, precise boxes and private compatibility passed",
  );
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
