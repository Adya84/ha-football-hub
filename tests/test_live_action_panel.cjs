const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "../custom_components/football_hub/frontend/football-hub-panel.js"), "utf8");
const match = {fixture_id:"ls:1793703",home_team:"Coventry City",away_team:"Chelsea",kickoff:"2026-12-27T14:00:00Z",status_short:"HT"};
const data = {sport:"football",match:{id:"318q66hxdp2dqo9",home:"Coventry City",away:"Chelsea",time:"2026-12-27T14:00:00+00:00",status:"live",coverage_mlive:true},tracker:{id:"318q66hxdp2dqo9",sport:"football"}};
function panel(fetch, document) {
  let Panel;
  vm.runInNewContext(source.replace(/^import DOMPurify[^\n]+\n/, ""), {HTMLElement:class {},customElements:{get:()=>null,define:(_,cls)=>{Panel=cls;}},fetch,document,URLSearchParams,AbortController,setTimeout,clearTimeout});
  const p=Object.create(Panel.prototype);
  p._matchTimelineTabs={live:"events",details:"events"};
  p._eventRows=()=>"EVENTS";
  return p;
}
test("Live Action is optional, visible for live fixtures even without commentary, does not load on Events",()=>{
  const p=panel(()=>{throw new Error("Network must not run")});
  assert.match(p._matchTimeline(match,[],"live"),/Live Action.*EVENTS/s);
  assert.equal(p._liveActionRequested,undefined);
  assert.doesNotMatch(p._matchTimeline({...match,status_short:"FT"},[],"live"),/Live Action/);
  p._matchTimelineTabs.live="action";
  assert.match(p._matchTimeline(match,[],"live"),/Powered by SportScore/);
  assert.equal(p._liveActionRequested.size,1);
  assert.match(p._matchTimeline(match,[],"details"),/EVENTS/);
});
test("Lookup validates the exact teams, time, coverage, safe id and ordered home/away",async()=>{
  let calls=[];
  const p=panel(async(url,options)=>{calls.push([url,options]);return {ok:true,json:async()=>data}});
  assert.equal(await p._lookupLiveAction(p._liveActionFixture(match)),data.tracker.id);
  assert.equal(calls.length,1);
  assert.match(calls[0][0],/^https:\/\/sportscore\.com\/api\/widget\/match\/\?sport=football&slug=coventry-city-vs-chelsea$/);
  assert.equal(calls[0][1].credentials,"omit");
  for (const changed of [
    {...data,match:{...data.match,time:"2026-12-26T14:00:00Z"}},
    {...data,match:{...data.match,home:"Chelsea",away:"Coventry City"}},
    {...data,match:{...data.match,coverage_mlive:false}},
    {...data,match:{...data.match,id:"evil/url"},tracker:{...data.tracker,id:"evil/url"}},
    {...data,tracker:{...data.tracker,id:"another"}},
    {...data,match:{...data.match,status:"finished"}},
  ]) {
    const invalid=panel(async()=>({ok:true,json:async()=>changed}));
    assert.equal(await invalid._lookupLiveAction(invalid._liveActionFixture(match)),null);
  }
});
test("Exact live match with tracker coverage works when optional tracker metadata is omitted",async()=>{
  const {tracker, ...withoutTracker}=data;
  let calls=0;
  const p=panel(async()=>{calls++;return {ok:true,json:async()=>withoutTracker}});
  assert.equal(await p._lookupLiveAction(p._liveActionFixture(match)),data.match.id);
  assert.equal(calls,1);
  const noCoverage=panel(async()=>({ok:true,json:async()=>({...withoutTracker,match:{...data.match,coverage_mlive:false}})}));
  assert.equal(await noCoverage._lookupLiveAction(noCoverage._liveActionFixture(match)),null);
});
test("Rate limit stops lookup and does not try another slug",async()=>{
  let calls=0;const p=panel(async()=>{calls++;return {ok:false,status:429}});
  assert.equal(await p._lookupLiveAction(p._liveActionFixture(match)),null);
  assert.equal(calls,1);
});
test("Frame is created once from verified id and removed when changing tab",()=>{
  let items=[], removed=0, host={replaceChildren(slot){this.slot=slot;}};
  const document={createElement(tag){return {tag,style:{},setAttribute(k,v){this[k]=v;},remove(){removed++;}}}};
  const p=panel(undefined,document);
  const fixture=p._liveActionFixture(match);
  p._liveActionRequested=new Map([["live",fixture]]);
  p._liveActionCache=new Map([[fixture.key,{id:data.tracker.id,pending:false}]]);
  p.shadowRoot={querySelector:()=>host};
  p.append=frame=>items.push(frame);
  p._mountLiveAction();
  p._mountLiveAction();
  assert.equal(items.length,1);
  assert.equal(items[0].src,"https://sportscore.com/api/widget/tracker/?sport=football&id="+data.tracker.id);
  assert.equal(items[0].sandbox,"allow-scripts allow-same-origin");
  assert.equal(items[0].referrerPolicy,"no-referrer");
  assert.equal(host.slot.name,items[0].slot);
  p._liveActionRequested.clear();
  p._mountLiveAction();
  assert.equal(removed,1);
  assert.equal(p._liveActionFrames.size,0);
});
