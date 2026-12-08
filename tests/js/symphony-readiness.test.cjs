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
