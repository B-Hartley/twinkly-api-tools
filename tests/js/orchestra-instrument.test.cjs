const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const source=fs.readFileSync(path.join(__dirname,"../../examples/orchestra-instrument-card.js"),"utf8");

test("instrument library discovers performers without requesting the full show",async()=>{
  let Card;
  const calls=[],options=[],statuses=[];
  vm.runInNewContext(source,{HTMLElement:class{},customElements:{get:()=>false,
    define:(_,klass)=>Card=klass},Option:class{constructor(label,value){this.label=label;this.value=value;}}});
  const card=new Card();
  const select={replaceChildren:()=>options.splice(0),add:option=>options.push(option)};
  card.$=id=>id==="fixture"?select:null;
  card.stop=()=>{card.generation=(card.generation||0)+1;};
  card.status=value=>statuses.push(value);
  card.config={fixture:"light.twinkly_tree"};
  card._hass={callWS:async args=>{calls.push(args.type);return {fixtures:[{key:"light.twinkly_tree",count:400}]};}};
  await card.load();
  assert.deepEqual(calls,["twinkly_area_state/orchestra_fixtures"]);
  assert.equal(options.length,1);
  assert.equal(select.value,"light.twinkly_tree");
  assert.match(statuses.at(-1),/1 mapped performers available/);
  card._hass.callWS=async()=>({fixtures:[]});
  await card.load();
  assert.equal(options.length,0);
  assert.match(statuses.at(-1),/No valid saved 2D performer maps/);
});
