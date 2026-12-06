const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const src=fs.readFileSync('examples/symphony-frame-adapter.js','utf8');
function fixture(){
 const ctx=vm.createContext({atob:s=>Buffer.from(s,'base64').toString('binary')});
 vm.runInContext(src,ctx);
 const calls=[],waiting=[];
 const adapter=new ctx.SymphonyFrameAdapter({callWS:req=>{
  calls.push(req);
  return new Promise(resolve=>waiting.push(()=>resolve({
   start_frame:req.start_frame,fps:15,format:'RGB',house_timeline:[],
   leaves:[{key:'leaf',count:1}],points:[[0,0]],frames:Array(15).fill('AQID')
  })));
 }},{},1);
 return {adapter,calls,waiting};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
async function settle(f){
 for(let n=0;n<20&&f.waiting.length;n++){f.waiting.shift()();await flush();}
}
test('prime buffers three blocks before playback; subsequent frames use cache',async()=>{
 const f=fixture(),p=f.adapter.prime(0);
 await settle(f);await p;
 assert.deepEqual(f.calls.map(r=>r.start_frame),[0,15,30]);
 const frame=await f.adapter.frame(1.5);
 assert.equal(frame.leaf.state,'on');
 assert.equal(f.calls.filter(r=>r.start_frame===15).length,1);
 await settle(f);
 assert.ok(f.calls.some(r=>r.start_frame===45));
 assert.ok(f.adapter.cache.size<=8);
});
test('concurrent frame requests deduplicate the same in-flight block',async()=>{
 const f=fixture(),a=f.adapter.frame(2),b=f.adapter.frame(2.1);
 assert.equal(f.calls.length,1);
 await settle(f);
 assert.equal((await a).leaf.state,'on');assert.equal((await b).leaf.state,'on');
 assert.equal(f.calls.filter(r=>r.start_frame===30).length,1);
});
test('clear during pending request discards old frames and permits seek',async()=>{
 const f=fixture(),a=f.adapter.frame(0);
 f.adapter.clear();
 const b=f.adapter.frame(120);
 await settle(f);
 assert.equal(await a,null);assert.equal((await b).leaf.state,'on');
 assert.equal(f.adapter.cache.has(0),false);
 assert.ok(f.adapter.cache.has(1800));
});
test('no fetch outside score duration; final prefetch never exceeds score',async()=>{
 const f=fixture();await f.adapter.frame(240);await f.adapter.frame(-1);
 assert.equal(f.calls.length,0);
 const p=f.adapter.prime(239);await settle(f);await p;
 assert.deepEqual(f.calls.map(r=>r.start_frame),[3585]);
});

test('house scene retains previous targets and handles blackout and backward seek',()=>{
 const {adapter}=fixture();const scene=adapter.constructor.houseScene;
 const timeline=[[0,[{targets:['hall','bar'],off:true}]],[5,[{targets:['hall'],rgb:[1,2,3],brightness:80}]],[10,[{targets:['bar'],rgb:[4,5,6],brightness:90}]],[106,[{targets:['hall','bar'],off:true}]]];
 assert.equal(scene(timeline,4).hall,null);
 assert.equal(scene(timeline,12).hall.join(','),'1,2,3,80');
 assert.equal(scene(timeline,12).bar.join(','),'4,5,6,90');
 assert.equal(scene(timeline,106).hall,null);
 assert.equal(scene(timeline,5).bar,null);
});
