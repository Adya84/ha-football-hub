const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
let Panel;
const source = fs.readFileSync(path.join(__dirname, "../custom_components/football_hub/frontend/football-hub-panel.js"), "utf8");
vm.runInNewContext(source.replace(/^import DOMPurify[^\n]*\n/, ""), {
  URL, HTMLElement: class {}, customElements: { get: () => false, define: (_name, value) => { Panel = value; } }
});
const panel = Object.create(Panel.prototype);
function portrait(fallback) {
  const badge = { textContent: "DB1", remove() { this.removed = true; } };
  const image = { src: "https://example.org/db1.png", dataset: { db2Photo: fallback },
    closest() { return { querySelector: () => badge }; },
    addEventListener(type, fn) { assert.equal(type, "error"); this.fail = fn; },
    remove() { this.removed = true; },
  };
  panel._wirePortraitFallback(image);
  return { image, badge };
}
test("failed DB1 image switches to verified DB2 once, then silhouette", () => {
  const { image, badge } = portrait("https://example.org/db2.png");
  image.fail();
  assert.equal(image.src, "https://example.org/db2.png");
  assert.equal(badge.textContent, "DB2");
  assert.equal(image.removed, undefined);
  image.fail();
  assert.equal(image.removed, true);
  assert.equal(badge.removed, true);
});
test("invalid or repeated alternate images do not load", () => {
  for (const fallback of ["javascript:alert(1)", "http://example.org/db2.png", "https://user:pass@example.org/db2.png", "https://example.org/db1.png"]) {
    const { image, badge } = portrait(fallback);
    image.fail();
    assert.equal(image.src, "https://example.org/db1.png");
    assert.equal(image.removed, true);
    assert.equal(badge.removed, true);
  }
});
