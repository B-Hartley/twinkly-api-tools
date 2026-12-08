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
