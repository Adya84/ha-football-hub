const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../custom_components/football_hub/frontend/football-hub-panel.js'), 'utf8');
let Panel;
vm.runInNewContext(source.replace(/^import DOMPurify[^\n]+\n/, ''), {HTMLElement: class {}, customElements: {get: () => null, define: (_, cls) => {Panel = cls;}}});
function panel() { const p = Object.create(Panel.prototype); p._eventRows = () => 'EVENTS'; p._matchTimelineTabs = {live:'events',details:'events'}; return p; }
test('commentary tabs only when available, separate view state, escape markup and keep events', () => {
  const p = panel();
  assert.doesNotMatch(p._matchTimeline({}, [], 'live'), /Commentary/);
  const match = {live_summary:'<img src=x onerror=alert(1)>',commentary:[{minute:'45+2',text:'<svg onload=alert(1)>'}]};
  assert.match(p._matchTimeline(match, [], 'live'), /Commentary.*EVENTS/s);
  p._matchTimelineTabs.live = 'commentary';
  const html = p._matchTimeline(match, [], 'live');
  assert.match(html, /45\+2'/);
  assert.match(html, /&lt;svg/);
  assert.doesNotMatch(html, /<svg|<img|EVENTS/);
  assert.match(p._matchTimeline(match, [], 'details'), /EVENTS/);
});
test('only official post and existing YouTube URL format pass; publisher escaped', () => {
  const p = panel();
  const html = p._matchHighlightActions({highlights:[{url:'https://x.com/Official/status/12',publisher:'<img>'}, {url:'https://www.youtube.com/watch?v=abcdefghijk'}, {url:'https://x.com.evil.test/Official/status/12'}, {url:'javascript:alert(1)'}]});
  assert.equal((html.match(/class="match-highlight-button"/g)||[]).length, 2);
  assert.match(html, /<strong>Watch highlights via X<\/strong><small>&lt;img&gt; · Opens in a new tab<\/small>/);
  assert.match(html, /<strong>Watch highlights<\/strong><small>YouTube · Opens in a new tab<\/small>/);
  assert.match(html, /&lt;img&gt;/);
  assert.doesNotMatch(html, /evil\.test|javascript:/);
});
