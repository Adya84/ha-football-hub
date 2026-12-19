const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
let Panel;
const panelContext = {
  HTMLElement: class {},
  customElements: { get: () => false, define: (_name, value) => { Panel = value; } },
  localStorage: { setItem() {} },
  fetch: async () => ({ ok: true, json: async () => ({}) }),
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../custom_components/football_hub/frontend/football-hub-panel.js'), 'utf8'), panelContext);
const match = (id, home, away) => ({ id, home_team: home, away_team: away, timestamp: 1789212600 });
const championship = { key: 'championship', name: 'Championship' };
const leagueTwo = { key: 'league_two', name: 'League Two' };
function setup() {
  const panel = Object.create(Panel.prototype);
  panel._activeTab = 'double-pick-league';
  panel._doublePickGame = { competitions: [championship, leagueTwo] };
  panel._doublePickCache = {
    championship: { competitionKey: 'championship', fixtures: [match('5836836', 'West Bromwich Albion', 'Queens Park Rangers')] },
    league_two: { competitionKey: 'league_two', fixtures: [match('walsall-test', 'Walsall', 'Test opponent')] },
  };
  panel._doublePickRound = () => ({ startDate: '2026-09-12', endDate: '2026-09-12' });
  panel._doublePickRoundCompetitions = () => [championship, leagueTwo];
  return panel;
}
function capture(panel, competition, fixtures) {
  panel._statusInfo = () => ({ competition_key: competition });
  panel._attrs = (name) => name === 'fixtures' ? { fixtures } : {};
  panel._captureDoublePickData();
}
test('partial sensor updates retain West Brom and Walsall across competition switches and repeated renders', () => {
  const panel = setup();
  for (let i = 0; i < 3; i++) {
    capture(panel, 'championship', [match('other', 'Derby County', 'Birmingham City')]);
    capture(panel, 'league_two', []);
  }
  const fixtures = panel._doublePickRoundFixtures();
  assert.equal(fixtures.length, 3);
  assert.ok(fixtures.some(f => f.home_team === 'West Bromwich Albion'));
  assert.ok(fixtures.some(f => f.home_team === 'Walsall'));
  assert.equal(panel._doublePickCache.championship.fixtures.length, 2);
  assert.equal(panel._doublePickCache.league_two.fixtures.length, 1);
});
test('updated matches replace the same ID without duplicates', () => {
  const panel = setup();
  capture(panel, 'championship', [{ ...match('5836836', 'West Bromwich Albion', 'Queens Park Rangers'), home_goals: 1, away_goals: 1 }]);
  assert.equal(panel._doublePickCache.championship.fixtures.length, 1);
  assert.equal(panel._doublePickCache.championship.fixtures[0].home_goals, 1);
});
test('a cache belonging to another competition is not retained', () => {
  const panel = setup();
  panel._doublePickCache.championship.competitionKey = 'league_two';
  capture(panel, 'championship', []);
  assert.equal(panel._doublePickCache.championship.fixtures.length, 0);
});

test('Acca settles picks when an old scheduled fixture and a finished provider fixture have different IDs', () => {
  const panel = Object.create(Panel.prototype);
  const kickoff = 1797087600;
  const stale = { ...match('old-liverpool', 'Liverpool', 'Leeds United'), timestamp: kickoff, status_short: 'NS', home_goals: null, away_goals: null };
  const final = { ...stale, id: 'new-liverpool', status_short: 'FT', home_goals: 0, away_goals: 0 };
  panel._doublePickGame = { round: 19, pickCount: 1, players: [{ id: 'ady', name: 'Ady', points: 0 }], competitions: [{ key: 'premier_league', name: 'Premier League' }], rounds: { '19': { number: 19, startDate: '2026-12-12', endDate: '2026-12-12', picks: { ady: ['premier_league|||Liverpool'] }, results: {}, settled: false } } };
  panel._doublePickCache = { premier_league: { competitionKey: 'premier_league', fixtures: [stale, final] } };
  panel._doublePickRoundCompetitions = () => panel._doublePickGame.competitions;
  panel._doublePickFreshResultFixtures = [];
  panel._saveDoublePickGame = () => {};
  panel._render = () => {};
  const result = panel._settleDoublePickRound(panel._doublePickGame.rounds['19'], true);
  assert.equal(result.settled, true);
  assert.equal(panel._doublePickGame.rounds['19'].results.ady[0].score, '0-0');
  assert.equal(panel._doublePickRoundFixtures().length, 1);
});

test('Acca sync adopts corrected completed-round payers returned by the shared game', async () => {
  const panel = Object.create(Panel.prototype);
  panel._doublePickGame = {
    shareId: 'acca-1', shareEditToken: 'token', shareUrl: 'https://example.test/acca/acca-1',
    round: 4,
    rounds: { '2': { payerId: 'wrong-player' }, '3': { payerId: 'wrong-player' }, '4': { payerId: 'next-player' } },
  };
  panel._doublePickSharePayload = () => ({ gameType: 'acca' });
  panel._saveSharedPreferences = () => {};
  panelContext.fetch = async () => ({
    ok: true,
    json: async () => ({
      shareUrl: 'https://example.test/acca/acca-1',
      competition: { gameType: 'acca', rounds: { '2': { payerId: 'rob' }, '3': { payerId: 'me' }, '4': { payerId: 'rob' } } },
    }),
  });

  await panel._syncDoublePickShare();

  assert.equal(panel._doublePickGame.rounds['2'].payerId, 'rob');
  assert.equal(panel._doublePickGame.rounds['3'].payerId, 'me');
});
