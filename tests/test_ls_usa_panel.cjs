const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../custom_components/football_hub/frontend/football-hub-panel.js'), 'utf8');
let Panel;
vm.runInNewContext(source.replace(/^import DOMPurify[^\n]+\n/, ''), {
  HTMLElement: class {}, customElements: {get: () => null, define: (_, cls) => { Panel = cls; }}
});

test('USL League Two appears in competition lists', () => {
  assert.match(source, /"USL League One", "USL League Two", "MLS Next Pro"/);
  assert.match(source, /"usl_league_one", "usl_league_two", "mls_next_pro"/);
});

test('regional table shows distinct headings and retains ranks; escapes heading text', () => {
  const p = Object.create(Panel.prototype);
  p._logo = () => '';
  p._teamLink = (name) => name;
  p._statusInfo = () => ({competition: 'USL Championship'});
  const html = p._tableRows([
    {group: 'Eastern', rank: 1, team: 'Louisville'},
    {group: 'Western <test>', rank: 1, team: 'Sacramento'}
  ]);
  assert.match(html, /<h3>Eastern<\/h3>.*Louisville.*<h3>Western &lt;test&gt;<\/h3>.*Sacramento/s);
  assert.equal((html.match(/class="table-head"/g) || []).length, 2);
  assert.doesNotMatch(html, /<test>/);
});
