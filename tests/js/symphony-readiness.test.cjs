const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('examples/symphony-readiness-card.js','utf8');
test('readiness distinguishes shutdown failure from intentional stop and old reports',()=>{
 let Card; vm.runInNewContext(source,{HTMLElement:class{},customElements:{get:()=>undefined,define:(n,c)=>{Card=c}}});
 const card=new Card(), report={}, history={};
 card.shadowRoot={getElementById:id=>id==='report'?report:history};
 const render=r=>{card.hass={states:{sensor_unused:{},'sensor.twinkly_christmas_show_status':{attributes:{rehearsal_report:r}}}};return report.textContent};
 assert.match(render({outcome:'cancelled',display_restored:false,shutdown_ok:true}),/Interrupted show shutdown: Yes/);
 assert.match(render({outcome:'cancelled',shutdown_ok:false}),/WARNING: cleanup incomplete/);
 assert.match(render({outcome:'finished',display_restored:true}),/Not reported \/ not required/);
 assert.doesNotMatch(report.textContent,/WARNING/);
 assert.match(render({outcome:'finished',audio_cleanup_ok:false}),/WARNING: cleanup incomplete/);
});

test('latest saved rehearsal appears after restart even when hass arrives before config',()=>{
 let Card;
 const elements=new Map();
 class Element {
  attachShadow() {
   return this.shadowRoot={getElementById:id=>{
    if(!elements.has(id))elements.set(id,{});
    return elements.get(id);
   }};
  }
 }
 vm.runInNewContext(source,{HTMLElement:Element,customElements:{get:()=>undefined,define:(n,c)=>{Card=c}}});
 const card=new Card();
 card.hass={states:{'sensor.twinkly_christmas_show_status':{attributes:{
  rehearsal_report:null,
  rehearsal_history:[{outcome:'cancelled',shutdown_ok:false,ended_at:'2026-12-08T10:00:00Z'}]
 }}}};
 card.setConfig({});
 assert.match(elements.get('report').textContent,/Outcome: cancelled/);
 assert.match(elements.get('report').textContent,/WARNING: cleanup incomplete/);
 assert.match(elements.get('history').textContent,/cancelled/);
});

test('changing the configured status entity immediately refreshes the report',()=>{
 let Card;
 vm.runInNewContext(source,{HTMLElement:class{},customElements:{get:()=>undefined,define:(n,c)=>{Card=c}}});
 const card=new Card(), report={}, history={};
 card.shadowRoot={getElementById:id=>id==='report'?report:history};
 card.hass={states:{'sensor.other_show':{attributes:{rehearsal_report:{outcome:'finished',display_restored:true}}}}};
 card.setConfig({status_entity:'sensor.other_show'});
 assert.match(report.textContent,/Outcome: finished/);
 assert.match(report.textContent,/Previous display restored: Yes/);
});

test('completed handover reports unrestorable scenes without claiming they were restored',()=>{
 let Card;
 vm.runInNewContext(source,{HTMLElement:class{},customElements:{get:()=>undefined,define:(n,c)=>{Card=c}}});
 const card=new Card(), report={}, history={};
 card.shadowRoot={getElementById:id=>id==='report'?report:history};
 card.hass={states:{'sensor.twinkly_christmas_show_status':{attributes:{rehearsal_report:{
  outcome:'finished',display_handover_ok:true,display_restored:false,
  display_unrestorable_groups:2,audio_cleanup_ok:true
 }}}}};
 assert.match(report.textContent,/Display handover completed: Yes/);
 assert.match(report.textContent,/Previous display restored: No/);
 assert.match(report.textContent,/Previous scenes unavailable for 2 group\(s\); those groups were left off/);
 assert.doesNotMatch(report.textContent,/WARNING: cleanup incomplete/);
});


function readinessFixture(response, base = "") {
  let Card;
  vm.runInNewContext(source,{HTMLElement:class{},customElements:{get:()=>undefined,define:(n,c)=>{Card=c}}});
  const card=new Card(), calls=[];
  const elements={check:{},result:{},house:{checked:false},car:{checked:false},audioBase:{value:base}};
  card.shadowRoot={getElementById:id=>elements[id]};
  card._hass={callWS:async msg=>{calls.push(msg);return response}};
  return {card,calls,elements};
}

test('verified soundtrack and active season are shown with a qualified readiness result',async()=>{
  const f=readinessFixture({mapping_valid:true,active_season:'Christmas_2027',season_revision:3,
    installed_audio:{status:'verified',reason:null},audible_rehearsal_available:true,speaker_ready:true},
    ' https://ha.example/local/shows ');
  await f.card.check();
  assert.equal(f.calls[0].audio_base,'https://ha.example/local/shows');
  assert.match(f.elements.result.textContent,/Active season: Christmas_2027 · revision 3/);
  assert.match(f.elements.result.textContent,/Verified local MP3 size and checksum/);
  assert.match(f.elements.result.textContent,/physical audio delivery still unverified/);
  assert.equal(f.elements.check.disabled,false);
});

test('missing or corrupt soundtrack is not represented as ready',async()=>{
  const f=readinessFixture({mapping_valid:true,speaker_ready:true,audible_rehearsal_available:false,
    installed_audio:{status:'invalid',reason:'Installed soundtrack checksum differs from the release'}});
  await f.card.check();
  assert.match(f.elements.result.textContent,/NOT READY — Installed soundtrack checksum differs/);
  assert.match(f.elements.result.textContent,/Audible rehearsal: Not ready/);
  assert.equal(Object.hasOwn(f.calls[0],'audio_base'),false);
});

test('reviewed settings are visible even when the house selection blocks preparation',async()=>{
  const f=readinessFixture({score_version:"release-1",output_profile:{
    brightness_pct:5,symphony_house:true,house_brightness_pct:10,audio:true,volume:0.1,offset_ms:-50
  },silent_rehearsal_available:false,audible_rehearsal_available:false});
  await f.card.check();
  const text=f.elements.result.textContent;
  assert.match(text,/Release: release-1/);
  assert.match(text,/Twinkly 5% · house 10% · speaker volume 10% · offset -50 ms/);
  assert.match(text,/Match the reviewed house selection/);
});

test('old backend response stays conditional instead of claiming verification',async()=>{
  const f=readinessFixture({mapping_valid:true,audible_rehearsal_available:true});
  await f.card.check();
  assert.match(f.elements.result.textContent,/Conditional; installed MP3 has not been verified/);
  assert.match(f.elements.result.textContent,/Not reported by this integration version/);
});
