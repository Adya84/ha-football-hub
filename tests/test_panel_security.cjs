const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");
const frontend = process.env.FOOTBALL_HUB_TEST_FRONTEND || path.join(__dirname, "../custom_components/football_hub/frontend");
const panel = process.env.FOOTBALL_HUB_TEST_PANEL || path.join(frontend, "football-hub-panel.js");
const source = fs.readFileSync(panel, "utf8");

function loadPanel() {
  const stored = new Map();
  let definition;
  const fragment = { querySelectorAll: () => [] };
  const context = {
    HTMLElement: class {},
    customElements: { get: () => null, define: (_, cls) => { definition = cls; } },
    localStorage: { setItem: (key, value) => stored.set(key, value) },
    DOMPurify: { isSupported: true, sanitize: (markup, options) => {
      assert.equal(options.RETURN_DOM_FRAGMENT, true);
      assert.ok(options.ADD_TAGS.includes("ha-icon"));
      assert.ok(options.FORBID_TAGS.includes("style"));
      assert.equal(markup, "<b>safe</b>");
      return fragment;
    }},
  };
  vm.runInNewContext(source.replace(/^import DOMPurify[^\n]+\n/, ""), context);
  return { proto: definition.prototype, stored, fragment };
}
function filterHarness() {
  const { proto, stored } = loadPanel();
  const inputs = ["country", "competition", "gender"].map(kind => ({
    checked: true, dataset: { liveFilterKind: kind, liveFilterValue: "PRIVATE-INPUT-MUST-NOT-BE-SAVED" }
  }));
  const panel = Object.create(proto);
  Object.assign(panel, {
    _liveFilterEntries: [],
    _hiddenLiveCountries: new Set(["Wales"]),
    _hiddenLiveCompetitions: new Set(["Old league"]),
    _hiddenLiveGenders: new Set(),
    shadowRoot: { querySelector: selector => inputs[Number(selector.match(/"(\d+)"/)[1])] },
    _render() {},
  });
  panel._liveFilterAttributes("country", "England");
  panel._liveFilterAttributes("competition", "England|||League One", "England");
  panel._liveFilterAttributes("gender", "Women's");
  return { panel, stored, inputs };
}
test("filter writes retain the existing keys and public catalogue values, not DOM values", () => {
  const { panel, stored, inputs } = filterHarness();
  panel._setAllLiveFilters(false);
  assert.deepEqual(JSON.parse(stored.get("football_hub_hidden_live_countries")), ["Wales", "England"]);
  assert.deepEqual(JSON.parse(stored.get("football_hub_hidden_live_competitions")), ["Old league", "England|||League One"]);
  assert.deepEqual(JSON.parse(stored.get("football_hub_hidden_live_genders")), ["Women's"]);
  assert.ok(inputs.every(input => !input.checked));
  assert.ok(![...stored.values()].join("").includes("PRIVATE-INPUT"));
});
test("select all clears hidden values, including previously saved preferences", () => {
  const { panel, stored, inputs } = filterHarness();
  panel._setAllLiveFilters(true);
  assert.ok(inputs.every(input => input.checked));
  for (const value of stored.values()) assert.deepEqual(JSON.parse(value), []);
});
test("individual and country child changes use public model data only", () => {
  const { panel, stored } = filterHarness();
  const entries = panel._visibleLiveFilterControls();
  panel._changeLiveFilter(entries[0], false);
  panel._changeLiveFilter(entries[1], false);
  panel._saveLiveFilterPreferences();
  assert.ok(JSON.parse(stored.get("football_hub_hidden_live_competitions")).includes("England|||League One"));
  assert.ok(![...stored.values()].join("").includes("PRIVATE-INPUT"));
  panel._changeLiveFilter(entries[1], true);
  panel._saveLiveFilterPreferences();
  assert.deepEqual(JSON.parse(stored.get("football_hub_hidden_live_competitions")), ["Old league"]);
});
test("renderer requests a sanitized fragment and has no direct innerHTML assignment", () => {
  const { proto, fragment } = loadPanel();
  assert.equal(proto._safeMarkup("<b>safe</b>"), fragment);
  assert.doesNotMatch(source, /\.innerHTML\s*=/);
  assert.match(source, /shadowRoot\.replaceChildren\(style, content\)/);
});
test("invalid dates are escaped instead of reinterpreted as markup", () => {
  const { proto } = loadPanel();
  assert.equal(proto._formatDate("<b>not a date</b>"), "&lt;b&gt;not a date&lt;/b&gt;");
});

test("football category preferences serialize only fixed football labels", () => {
  const { panel, stored } = filterHarness();
  panel._hiddenLiveGenders.add("PRIVATE-INPUT-MUST-NOT-BE-SAVED");
  panel._changeLiveFilter({kind:"gender", value:"arbitrary"}, false);
  assert.equal(panel._hiddenLiveGenders.has("arbitrary"), false);
  panel._changeLiveFilter({kind:"gender", value:"Women's"}, false);
  panel._changeLiveFilter({kind:"gender", value:"Men's"}, false);
  panel._saveLiveFilterPreferences();
  assert.deepEqual(JSON.parse(stored.get("football_hub_hidden_live_genders")), ["Men's","Women's"]);
  assert.deepEqual([...panel._readFootballCategories(["Women's", "arbitrary", "Men's", "Women's"])], ["Men's","Women's"]);
  assert.equal(panel._readFootballCategories("Women's").size, 0);
  panel._changeLiveFilter({kind:"gender", value:"Men's"}, true);
  panel._saveLiveFilterPreferences();
  assert.deepEqual(JSON.parse(stored.get("football_hub_hidden_live_genders")), ["Women's"]);
  let shared;
  panel._statusInfo = () => ({config_entry_id:"example"});
  panel._favouriteLiveCompetitions = new Set();
  panel._hass = {callService: (_domain, _service, value) => {shared = JSON.parse(value.preferences); return Promise.resolve();}};
  panel._saveSharedPreferences();
  assert.deepEqual(shared.hiddenGenders, ["Women's"]);
});

test("photo fallback retries once, then preserves the existing placeholder", () => {
  const { proto } = loadPanel();
  const primary = "https://img.a.transfermarkt.technology/portrait/header/s_1.jpg";
  const backup = "https://r2.thesportsdb.com/images/media/player/thumb/abcdef.jpg";
  const api = "https://media.api-sports.io/football/players/123.png";
  function image(next, logo = true) {
    return {
      src: primary, next, style: {}, removed: false,
      getAttribute: () => next,
      removeAttribute() { next = null; },
      classList: { contains: () => logo },
      addEventListener(_, callback) { this.fail = callback; },
      remove() { this.removed = true; },
    };
  }
  const legacy = image(backup), alternate = image(api), invalid = image("javascript:alert(1)"), hidden = image(backup, false), plain = image(null);
  proto._bindPhotoFallbacks({querySelectorAll: () => [legacy, alternate, invalid, hidden, plain]});
  assert.equal(legacy.src, primary);
  assert.equal(legacy.removed, false);
  legacy.fail(); assert.equal(legacy.src, backup); assert.equal(legacy.removed, false);
  legacy.fail(); assert.equal(legacy.removed, true);
  alternate.fail(); assert.equal(alternate.src, api);
  invalid.fail(); assert.equal(invalid.src, primary); assert.equal(invalid.removed, true);
  hidden.fail(); assert.equal(hidden.src, backup);
  hidden.fail(); assert.equal(hidden.style.display, "none");
  plain.fail(); assert.equal(plain.removed, true);
  assert.match(proto._logo(primary, "Example", "54", backup), /data-photo-backup="https:\/\/r2\.thesportsdb\.com/);
});
