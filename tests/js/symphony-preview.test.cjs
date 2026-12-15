const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

function fixture(audioEnabled = true) {
  let Card, now = 0, nextRaf = 0;
  const waiting = [], painted = [], house = [], cleared = [], rafs = new Map();
  const audio = {currentTime: 0, pause() {this.paused = true;}};
  const elements = {
    soundtrack: audio, seek: {value: 0}, status: {textContent: ''}, scene: {textContent: ''},
    acts: {options: [], add(option) {this.options.push(option);}},
  };
  const context = vm.createContext({
    HTMLElement: class {}, customElements: {get: () => undefined, define: (name, cls) => {Card = cls;}},
    atob: s => Buffer.from(s, 'base64').toString('binary'),
    performance: {now: () => now},
    requestAnimationFrame: fn => {rafs.set(++nextRaf, fn); return nextRaf;},
    cancelAnimationFrame: id => rafs.delete(id),
  });
  vm.runInContext(fs.readFileSync('examples/symphony-frame-adapter.js', 'utf8'), context);
  vm.runInContext(fs.readFileSync('examples/symphony-preview-card.js', 'utf8'), context);
  const card = new Card();
  card.$ = id => elements[id];
  const canvas = {width: 900, height: 480, getContext: () => ({clearRect: (...bounds) => cleared.push(bounds)})};
  card.shadowRoot = {querySelector: () => canvas};
  card.generation = 0; card.position = 0; card.epoch = 0;
  card.running = true; card.cache = new Map(); card.audioUrl = audioEnabled ? 'local-audio' : null;
  card._hass = {callWS: req => new Promise(resolve => waiting.push({start: req.start_frame, resolve: () => resolve({
    start_frame: req.start_frame, fps: 15, format: 'RGB', house_timeline: [],
    leaves: [{key: 'leaf', count: 1}], points: [[0, 0]], acts: [],
    frames: Array.from({length: 15}, (_, offset) => {
      const index = req.start_frame + offset;
      return Buffer.from([index >> 8, index & 255, 1]).toString('base64');
    }),
  })}))};
  card.getAdapter = () => card.adapter ||= new context.SymphonyFrameAdapter(card._hass, {}, 1);
  card.draw = index => {
    const frame = card.cache.get(index);
    painted.push({index, encoded: frame.charCodeAt(0) * 256 + frame.charCodeAt(1)});
  };
  card.drawHouse = seconds => house.push(seconds);
  return {card, audio, waiting, painted, house, cleared, elements, rafs,
    advance(seconds) {now = seconds * 1000; audio.currentTime = seconds;},
    resolve(start) {const at = waiting.findIndex(item => item.start === start); assert.notEqual(at, -1); waiting.splice(at, 1)[0].resolve();},
  };
}

test('slow preview responses paint the current buffered audio frame', async () => {
  const f = fixture(), pending = f.card.tick(0);
  f.advance(0.2); f.resolve(0); await pending;
  assert.deepEqual(f.painted, [{index: 3, encoded: 3}]);
  assert.equal(f.card.position, 3);
  assert.equal(f.rafs.size, 1);
});

test('silent preview keeps its monotonic clock while loading frames', async () => {
  const f = fixture(false), pending = f.card.tick(0);
  f.advance(0.2); f.resolve(0); await pending;
  assert.equal(f.card.epoch, 0);
  assert.deepEqual(f.painted, [{index: 3, encoded: 3}]);
});

test('preview still paints completed work when audio outruns the buffered block', async () => {
  const f = fixture(), pending = f.card.tick(0);
  f.advance(1.5); f.resolve(0); await pending;
  assert.deepEqual(f.painted, [{index: 0, encoded: 0}]);
  assert.equal(f.audio.currentTime, 1.5);
  assert.equal(f.rafs.size, 1);
});

test('seeking invalidates the previous asynchronous frame', async () => {
  const f = fixture(), pending = f.card.tick(0);
  const seek = f.card.seek(1800);
  f.resolve(0); await pending;
  assert.deepEqual(f.painted, []);
  f.resolve(1800); await seek;
  assert.deepEqual(f.painted, [{index: 1800, encoded: 1800}]);
  assert.equal(f.audio.currentTime, 120);
  assert.equal(f.rafs.size, 0);
});

test('a frame completing at the end clears mapped LEDs and house output', async () => {
  const f = fixture(false);
  const opening = f.card.tick(0); f.resolve(0); await opening;
  assert.equal(f.painted.length, 1);
  f.advance(239.9);
  const pending = f.card.tick(0);
  f.advance(240); f.resolve(3585); await pending;
  assert.equal(f.card.running, false);
  assert.equal(f.card.position, 3599);
  assert.equal(f.house.at(-1), 240);
  assert.deepEqual(f.cleared, [[0, 0, 900, 480]]);
  assert.match(f.elements.scene.textContent, /240.*finished/);
  assert.equal(f.rafs.size, 0);
});

test('an unexpectedly early audio end reports its actual position and clears output', () => {
  const f = fixture();
  f.advance(200); f.card.finish(f.audio.currentTime);
  assert.equal(f.card.running, false);
  assert.equal(f.card.position, 3000);
  assert.equal(f.elements.seek.value, 3000);
  assert.match(f.elements.scene.textContent, /200\.0 s.*ended early/);
  assert.doesNotMatch(f.elements.scene.textContent, /finished|240/);
  assert.match(f.elements.status.textContent, /before.*score completed/);
  assert.deepEqual(f.cleared, [[0, 0, 900, 480]]);
  assert.equal(f.house.at(-1), 240);
});

test('audio ending within the accepted duration tolerance finishes normally', () => {
  for (const seconds of [239.9, 240]) {
    const f = fixture();
    f.advance(seconds); f.card.finish(f.audio.currentTime);
    assert.equal(f.card.position, 3599);
    assert.match(f.elements.scene.textContent, /240.*finished/);
    assert.doesNotMatch(f.elements.scene.textContent, /early/);
  }
});


function seasonFixture({name="Christmas_2026", confirm=false, available=["fixture"], archived=false, secondArchived=true}={}) {
  let Card;
  const confirmations=[], calls=[];
  const context=vm.createContext({
    HTMLElement:class{},customElements:{get:()=>undefined,define:(n,c)=>{Card=c}},
    window:{confirm:message=>{confirmations.push(message);return confirm;}},
    Blob,atob,URL
  });
  vm.runInContext(fs.readFileSync('examples/symphony-preview-card.js','utf8'),context);
  const card=new Card();
  const elements={season:{value:name},compareSeason:{value:"Christmas_2027"},previewRevision:{value:""},compareRevision:{value:""},primaryCaption:{},comparisonCaption:{},comparisonView:{},previewCanvases:{style:{}},seasonAssessment:{textContent:""},status:{textContent:""},previewSource:{textContent:""},roles:{},saveProfile:{},activateProfile:{}};
  card.$=id=>elements[id];
  card.pause=()=>{};
  card.reset=()=>{};
  card.selects={};
  for(const role of ["kick","snare","tom_high","tom_low","cymbal","sleigh",
    "strings","pluck","brass","piano","chime","baton","countdown"]){
    let value="";
    card.selects[role]={get value(){return value;},set value(next){value=available.includes(next)?next:"";}};
  }
  const profiles={Christmas_2026:{revision:2,reviewed:true,archive_available:archived,roles:{kick:"fixture",snare:"missing"}},Christmas_2027:{revision:1,reviewed:false,archive_available:secondArchived,roles:{kick:"fixture"}}};
  const history={Christmas_2026:[{revision:1,reviewed:true,archive_available:true,revision_status:"current"}]};
  const report={name:"Christmas_2026",revision:2,active:true,status:"blocked",
    geometry_matches:null,physical_matches:null,roles:[
      {role:"kick",fixture:"fixture",status:"mapped",leds:4},
      {role:"snare",fixture:"missing",status:"fixture_missing"}]};
  card._hass={callWS:async msg=>{
    calls.push(msg);
    if(msg.action==="list")return {profiles,history,active:"Christmas_2026"};
    if(msg.action==="assess")return report;
    if(msg.action==="archive")return {revision:2,archive_available:true};
    return {revision:1,reviewed:false};
  }};
  return {card,elements,confirmations,calls,report,profiles};
}

test('review confirms the saved release and exact active settings, and rejects unsaved changes',async()=>{
  const f=seasonFixture({confirm:true,available:["fixture","missing"]});
  const saved=f.profiles.Christmas_2026;
  saved.show_revision={score_version:"test-release"};
  saved.output_profile={brightness_pct:4,audio:true,volume:0.1,offset_ms:150,symphony_house:false};
  for(const id of ["lockOutput","outputFields","outputHouse","houseLevelField","houseLevel","volumeField",
      "offsetField","outputAudio","outputLevel","outputVolume","outputOffset","outputSummary"])
    f.elements[id]={checkValidity:()=>true};
  await f.card.profileAction("load");
  assert.equal(f.elements.lockOutput.checked,true);
  assert.equal(f.elements.outputVolume.value,10);
  assert.equal(f.elements.houseLevelField.hidden,true);
  f.elements.outputLevel.value="5";
  await f.card.profileAction("review");
  assert.match(f.elements.status.textContent,/Save changed rehearsal settings/);
  assert.equal(f.confirmations.length,0);
  f.elements.outputLevel.value="4";
  await f.card.profileAction("review");
  assert.match(f.confirmations[0],/test-release.*\nTwinkly 4%.*10% volume/);
  assert.equal(f.calls.at(-1).action,"review");
  assert.deepEqual({...f.calls.at(-1).output_profile},saved.output_profile);
});

function soundtrackFixture(){
  const f=seasonFixture({archived:true});
  const release={sha256:"a".repeat(64),bytes:3};
  Object.assign(f.elements,{bundledAudio:{},clearAudio:{},audioFile:{},audioSource:{},
    soundtrack:{load(){},removeAttribute(){}}});
  f.card.generation=1;
  f.card.setArchiveMode({name:"saved",revision:2},null,{bundled_audio:true,show_revision:{soundtrack:release}});
  f.part={season_name:"saved",season_revision:2,offset:0,...release,data:"AQID"};
  f.card._hass.callWS=async msg=>{f.calls.push(msg);return f.part;};
  return f;
}

test('bundled audio loads only on request and clears on changing the archived selection',async()=>{
  const f=soundtrackFixture();
  assert.equal(f.calls.length,0);
  assert.equal(f.elements.bundledAudio.hidden,false);
  await f.card.loadBundledAudio();
  assert.deepEqual({...f.calls[0]},{type:"twinkly_area_state/orchestra_seasons",
    action:"soundtrack",name:"saved",revision:2,offset:0});
  assert.match(f.elements.audioSource.textContent,/Verified soundtrack for saved revision 2/);
  assert.ok(f.card.audioUrl);
  f.card.setArchiveMode(null);
  assert.equal(f.card.audioUrl,null);
  assert.equal(f.elements.bundledAudio.hidden,true);
});

test('wrong revisions, identities, missing bytes and late audio responses cannot replace the clock',async()=>{
  for(const change of [{season_revision:3},{sha256:"b".repeat(64)},{offset:12},{data:"AQI="}]){
    const f=soundtrackFixture();
    Object.assign(f.part,change);
    await f.card.loadBundledAudio();
    assert.equal(f.card.audioUrl,null);
    assert.match(f.elements.audioSource.textContent,/Silent preview/);
  }
  const f=soundtrackFixture();
  const pending=f.card.loadBundledAudio();
  f.card.generation++;
  await pending;
  assert.equal(f.card.audioUrl,null);
  assert.equal(f.elements.bundledAudio.disabled,false);
});

test('season assessment reads saved revision without modifying assignments',async()=>{
  const f=seasonFixture();
  f.card.selects.kick.value="fixture";
  await f.card.profileAction("assess");
  assert.deepEqual(f.calls.map(c=>c.action),["list","assess"]);
  assert.equal(f.calls[1].revision,2);
  assert.equal(f.card.selects.kick.value,"fixture");
  assert.match(f.elements.seasonAssessment.textContent,/Blocked/);
  assert.match(f.elements.seasonAssessment.textContent,/snare: missing · fixture missing/);
  assert.match(f.elements.status.textContent,/No profile or device settings changed/);
});

test('loading a season retains missing fixture warning in final status',async()=>{
  const f=seasonFixture();
  await f.card.profileAction("load");
  assert.equal(f.card.selects.kick.value,"fixture");
  assert.equal(f.card.selects.snare.value,"");
  assert.match(f.elements.status.textContent,/Missing fixtures — snare: missing/);
});

test('saving the active season requires explicit confirmation',async()=>{
  const f=seasonFixture();
  await f.card.profileAction("load");
  await f.card.profileAction("save");
  assert.equal(f.confirmations.length,1);
  assert.match(f.confirmations[0],/deactivate/);
  assert.deepEqual(f.calls.map(c=>c.action),["list","list"]);
});

test('saving under a new season name sends a separate draft with no activation',async()=>{
  const f=seasonFixture();
  await f.card.profileAction("load");
  f.elements.season.value="Christmas_2028";
  await f.card.profileAction("save");
  const msg=f.calls.at(-1);
  assert.equal(msg.action,"save");
  assert.equal(msg.name,"Christmas_2028");
  assert.equal(msg.revision,null);
  assert.equal(msg.roles.kick,"fixture");
  assert.equal(f.confirmations.length,0);
  assert.match(f.elements.status.textContent,/Christmas_2028 revision 1 · draft/);
});


test('saved-map preview pins the season and disables editing until current maps are selected',async()=>{
  const f=seasonFixture({archived:true});
  await f.card.profileAction("preview");
  assert.equal(f.card.archivePreview.name,"Christmas_2026");
  assert.equal(f.card.archivePreview.revision,2);
  assert.equal(f.elements.roles.hidden,true);
  assert.equal(f.elements.saveProfile.disabled,true);
  assert.equal(f.elements.activateProfile.disabled,true);
  assert.match(f.elements.previewSource.textContent,/historical maps only/);
  await f.card.profileAction("activate");
  assert.match(f.elements.status.textContent,/Load current maps before/);
  assert.deepEqual(f.calls.map(c=>c.action),["list","list"]);
  await f.card.profileAction("load");
  assert.equal(f.card.archivePreview,null);
  assert.equal(f.elements.roles.hidden,false);
  assert.equal(f.elements.activateProfile.disabled,false);
});

test('legacy season must be archived before previewing and archiving is explicit',async()=>{
  const f=seasonFixture();
  await f.card.profileAction("preview");
  assert.match(f.elements.status.textContent,/Archive the matching saved maps/);
  assert.equal(f.card.archivePreview,undefined);
  await f.card.profileAction("archive");
  assert.equal(f.calls.at(-1).action,"archive");
  assert.equal(f.calls.at(-1).revision,2);
  assert.match(f.elements.status.textContent,/Saved geometry available/);
});


test('comparison selects two archived revisions without profile writes',async()=>{
  const f=seasonFixture({archived:true});
  await f.card.profileAction("compare");
  assert.equal(f.card.archivePreview.name,"Christmas_2026");
  assert.equal(f.card.archivePreview.revision,2);
  assert.equal(f.card.comparisonPreview.name,"Christmas_2027");
  assert.equal(f.card.comparisonPreview.revision,1);
  assert.equal(f.elements.comparisonView.hidden,false);
  assert.equal(f.elements.roles.hidden,true);
  assert.equal(f.elements.saveProfile.disabled,true);
  assert.match(f.elements.primaryCaption.textContent,/Christmas_2026.*revision 2/);
  assert.match(f.elements.comparisonCaption.textContent,/Christmas_2027.*revision 1/);
  assert.match(f.elements.previewSource.textContent,/not a common scale/);
  assert.deepEqual(f.calls.map(c=>c.action),["list"]);
  await f.card.profileAction("load");
  assert.equal(f.card.comparisonPreview,null);
  assert.equal(f.elements.comparisonView.hidden,true);
  assert.equal(f.elements.roles.hidden,false);
});

test('comparison rejects same season or missing archives without changing mode',async()=>{
  const f=seasonFixture({archived:true,secondArchived:false});
  await f.card.profileAction("compare");
  assert.match(f.elements.status.textContent,/Archive both/);
  assert.equal(f.card.comparisonPreview,undefined);
  f.elements.compareSeason.value="Christmas_2026";
  await f.card.profileAction("compare");
  assert.match(f.elements.status.textContent,/two different/);
  assert.equal(f.card.comparisonPreview,undefined);
});

test('paired drawing uses each layout geometry and corresponding RGB slice',()=>{
  const f=fixture(false),card=f.card;
  const main={name:"main"},second={name:"second"};
  f.elements.comparisonCanvas=second;
  card.shadowRoot={querySelector:()=>main};
  card.comparisonPreview={name:"other",revision:1};
  card.comparisonSplit=1;
  card.points=[[0,0],[3,4],[5,6]];
  card.acts=[];card.countdown=[];
  const rgb=String.fromCharCode(1,2,3,4,5,6,7,8,9);
  card.cache.set(15,rgb);
  const painted=[];
  card.drawLayout=(canvas,points,frame)=>painted.push({canvas,points,frame});
  Object.getPrototypeOf(card).draw.call(card,15);
  assert.equal(painted.length,2);
  assert.equal(painted[0].canvas,main);
  assert.equal(painted[0].points.length,1);
  assert.equal(painted[0].frame,rgb.slice(0,3));
  assert.equal(painted[1].canvas,second);
  assert.equal(painted[1].points.length,2);
  assert.equal(painted[1].frame,rgb.slice(3));
  assert.equal(f.elements.seek.value,15);
  assert.equal(f.house.at(-1),1);
});

test('finishing comparison clears both canvases',()=>{
  const f=fixture(false),cleared=[];
  f.elements.comparisonCanvas={width:900,height:480,getContext:()=>({clearRect:(...args)=>cleared.push(args)})};
  f.card.finish();
  assert.deepEqual(cleared,[[0,0,900,480]]);
  assert.deepEqual(f.cleared,[[0,0,900,480]]);
});


test('historical revision selection is read-only and can compare the same season',async()=>{
  const f=seasonFixture({archived:true});
  f.elements.previewRevision.value="1";
  await f.card.profileAction("preview");
  assert.equal(f.card.archivePreview.revision,1);
  f.elements.compareSeason.value="Christmas_2026";
  f.elements.compareRevision.value="2";
  await f.card.profileAction("compare");
  assert.equal(f.card.archivePreview.revision,1);
  assert.equal(f.card.comparisonPreview.revision,2);
  assert.match(f.elements.primaryCaption.textContent,/revision 1/);
  assert.match(f.elements.comparisonCaption.textContent,/revision 2/);
  assert.deepEqual(f.calls.map(c=>c.action),["list","list"]);
  f.elements.compareRevision.value="1";
  await f.card.profileAction("compare");
  assert.match(f.elements.status.textContent,/two different/);
});

test('listing identifies retained revisions and unavailable choices fail explicitly',async()=>{
  const f=seasonFixture({archived:true});
  await f.card.profileAction("list");
  assert.match(f.elements.status.textContent,/Earlier revisions: Christmas_2026 rev 1/);
  f.elements.previewRevision.value="99";
  await f.card.profileAction("preview");
  assert.match(f.elements.status.textContent,/Saved revision not available/);
  assert.equal(f.card.archivePreview,undefined);
  f.elements.previewRevision.value="1.5";
  await f.card.profileAction("preview");
  assert.match(f.elements.status.textContent,/positive whole revision/);
  f.elements.previewRevision.value="1";
  await f.card.profileAction("load");
  assert.equal(f.card.loadedProfile.revision,2);
});

test('slower silent rehearsal uses canonical time and audio playback speed is not applied twice',async()=>{
  for(const audible of [false,true]){
    const f=fixture(audible);
    f.card.rate=0.5;
    f.advance(0.8);
    const pending=f.card.tick(0);
    f.resolve(0);await pending;
    assert.equal(f.painted[0].index,audible?12:6);
  }
});

test('range repeats at the exclusive end, including after a delayed chunk',async()=>{
  const f=fixture();
  Object.assign(f.elements,{loop:{checked:true},loopStart:{valueAsNumber:1},loopEnd:{valueAsNumber:2}});
  f.card.repeat=f.card.range();
  assert.deepEqual({...f.card.repeat},{start:15,end:30});
  let playedAt;
  f.card.play=()=>{playedAt=f.card.position;};
  f.advance(1.9);
  const pending=f.card.tick(0);
  f.advance(2.1);f.resolve(15);
  await pending;
  assert.equal(playedAt,15);
  assert.deepEqual(f.painted,[]);
  assert.equal(f.rafs.size,0);
  for(const end of [1,0,2.4,241,NaN]){
    f.elements.loopEnd.valueAsNumber=end;
    assert.throws(()=>f.card.range(),/repeat range/);
  }
});
