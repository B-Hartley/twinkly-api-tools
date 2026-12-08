const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('examples/live-house-card.js','utf8');

function fixture(mode='both') {
 let Card, timers=[], calls=[], paints=0;
 const elements = new Map();
 const set=(key,value)=>elements.set(key,{value,options:[{value}],textContent:''});
 set('flourish-display',mode);set('flourish-occupancy','occupied');
 set('flourish-level','100');set('flourish-repeat','once');
 set('palette','Traditional');set('flourish','Grand illumination');
 set('conservatory-flourish','Candy cane');set('conservatory-palette','Winter');set('conservatory-level','35');set('status','');set('caption','');
 elements.set('conservatory-panel',{hidden:true});
 elements.set('conservatory-canvas',{width:800,height:400,getContext:()=>({fillRect(){paints++}})});
 const context={HTMLElement:class{},customElements:{get:()=>undefined,define:(name,cls)=>{Card=cls}},window:{},atob:s=>Buffer.from(s,'base64').toString('binary'),setTimeout:fn=>{timers.push(fn);return timers.length},clearTimeout(){},console};
 vm.runInNewContext(source,context);
 const card=new Card();
 card._previewMode=true;card.isConnected=true;card._previewGeneration=0;
 card.previewEl=key=>elements.get(key);
 card.stopPreview=()=>{card._previewGeneration++;card._flourishRunning=false;};
 card.render=()=>{};
 card._hass={callWS:async req=>{
  calls.push(req);
  if(req.type.endsWith('/show_preview'))return {aliases:{'light.twinkly_front':['leaf']},maps:{leaf:{count:1}}};
  const front=req.entity_id==='light.twinkly_front';
  return {format:'RGB',fps:10,start:req.start,duration:front?1:2,points:[[0,0]],frames:Array(10).fill('AQID'),leaf_indices:{leaf:[0]}};
 }};
 return {card,timers,calls,elements,get paints(){return paints}};
}
async function drain(f) {
 for(let i=0;i<40&&f.timers.length;i++){f.timers.shift()();await new Promise(resolve=>setImmediate(resolve));}
}
test('both displays share frames; shorter front ends before conservatory',async()=>{
 const f=fixture();await f.card.playCombinedFlourish();
 assert.equal(f.card._previewTime,0);
 assert.equal(f.card._previewFrame.out.leaf.state,'on');
 await drain(f);
 assert.equal(f.card._previewTime,1.9);
 assert.equal(f.card._previewFrame.out.leaf,undefined);
 assert.equal(f.card._flourishRunning,false);
 assert.equal(f.calls.filter(x=>x.entity_id==='light.twinkly_front').length,1);
 assert.equal(f.calls.filter(x=>x.entity_id==='light.twinkly_conservatory').length,2);
 assert.ok(f.paints>=40);
});
test('conservatory only does not request front map or house cues',async()=>{
 const f=fixture('conservatory');await f.card.playCombinedFlourish();await drain(f);
 assert.ok(f.calls.every(x=>x.entity_id==='light.twinkly_conservatory'&&!x.simulate_house));
 assert.equal(f.card._previewTime,1.9);
});
test('generation change cancels pending frames',async()=>{
 const f=fixture();await f.card.playCombinedFlourish();const old=f.paints;
 f.card.stopPreview();await drain(f);assert.equal(f.paints,old);
});

test('each display uses its own palette and brightness',async()=>{
 const f=fixture();await f.card.playCombinedFlourish();
 const a=f.calls.find(x=>x.entity_id==='light.twinkly_front'),b=f.calls.find(x=>x.entity_id==='light.twinkly_conservatory');
 assert.equal(a.palette,'Traditional');assert.equal(a.brightness,100);
 assert.equal(b.palette,'Winter');assert.equal(b.brightness,35);
});


test('finale animation follows audio beyond the cue sheet',()=>{
 const f=fixture();f.elements.set('audio',{currentTime:125,paused:true,ended:false});
 f.card._previewPlan={variant:'elf_chase_v3',duration:100,timeline:[[95,[{targets:['light.twinkly_front'],effect:'Movie: Finale'}]]],movies:{'light.twinkly_front':['Finale']}};
 f.card.previewTick();assert.equal(f.card._previewTime,125);
 assert.match(f.elements.get('caption').textContent,/25\.0 s beyond cue sheet/);
 f.elements.get('audio').currentTime=90;f.card.previewTick();assert.equal(f.card._previewTime,90);
});

test('live Symphony room glow reflects brightness changes within one frame',()=>{
 let Card;
 vm.runInNewContext(source,{HTMLElement:class{},customElements:{get:()=>undefined,define:(name,cls)=>{Card=cls}},window:{}});
 const card=new Card(),visual={innerHTML:''};
 const room={state:'on',attributes:{rgb_color:[255,177,110],brightness:51}};
 const off={state:'off',attributes:{}};
 card.config={fit_to_screen:false};card._mode='live-show';card._previewMode=false;
 card._livePlan={variant:'symphony',maps:{}};card._liveFrame={};
 card.shadowRoot={querySelector:()=>visual};
 for(const name of ['initLayout','updateControls','loadLiveMaps','syncLiveFrame','liveTick'])card[name]=()=>{};
 card.state=id=>id==='light.hall'?room:off;
 card.mappedPlan=()=>card._livePlan;card.mappedTime=()=>1;card.mappedState=card.state;
 const glow=()=>visual.innerHTML.match(/<path\b[^>]*class="roomGlow"\/>/)?.[0]||'';
 card.render();
 assert.match(glow(),/fill-opacity="0\.184"/);
 room.attributes.brightness=102;card.render();
 assert.match(glow(),/fill-opacity="0\.368"/);
});
