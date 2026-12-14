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

test('complete four-minute preview preserves frame identity and bounded cache',async()=>{
 const ctx=vm.createContext({atob:s=>Buffer.from(s,'base64').toString('binary')});
 vm.runInContext(src,ctx);
 const requests=[];
 const adapter=new ctx.SymphonyFrameAdapter({callWS:async req=>{
   requests.push(req.start_frame);
   await flush();
   return {start_frame:req.start_frame,fps:15,format:'RGB',house_timeline:[],
     leaves:[{key:'leaf',count:1}],points:[[0,0]],
     frames:Array.from({length:15},(_,i)=>{
       const n=req.start_frame+i;
       return Buffer.from([n>>8,n&255,1]).toString('base64');
     })};
 }},{},1);
 await adapter.prime(0);
 for(let i=0;i<3600;i++){
   // Sample inside each frame interval, not on a floating-point boundary.
   const frame=await adapter.frame((i+0.5)/15);
   assert.equal(frame.leaf.attributes.symphony_rgb[0]*256+frame.leaf.attributes.symphony_rgb[1],i);
   assert.ok(adapter.cache.size<=8);
   await flush();
 }
 if(adapter.prefetchTask)await adapter.prefetchTask;
 assert.equal(new Set(requests).size,240);
 assert.equal(requests.length,240);
 assert.equal(Math.max(...requests),3585);
 adapter.clear();
 await adapter.prime(106);
 const rewind=await adapter.frame(106.01);
 assert.equal(rewind.leaf.attributes.symphony_rgb[0]*256+rewind.leaf.attributes.symphony_rgb[1],1590);
 assert.ok(adapter.cache.size<=8);
 assert.deepEqual(Object.keys(await adapter.frame(240)),[]);
});

test('buffer lookup at exact frame boundaries including finale',async()=>{
 const f=fixture();const p=f.adapter.prime(222);await settle(f);await p;
 for(let i=0;i<3600;i++)assert.equal(f.adapter.constructor.frameIndex(i/15),i);
 assert.ok(f.adapter.cachedFrame(222.5));
 assert.ok(f.adapter.cachedFrame(224.9));
 assert.equal(f.adapter.cachedFrame(225),null);
 assert.equal(f.adapter.cachedFrame(240),null);
});


test('archived adapter pins every frame request to the saved season and revision',async()=>{
 const ctx=vm.createContext({atob:s=>Buffer.from(s,'base64').toString('binary')});
 vm.runInContext(src,ctx);
 const calls=[];
 const saved={name:'Christmas_2026',revision:2};
 const adapter=new ctx.SymphonyFrameAdapter({callWS:async req=>{
   calls.push(req);
   return {start_frame:req.start_frame,fps:15,format:'RGB',house_timeline:[],
     season_name:'Christmas_2026',season_revision:2,
     leaves:[{key:'leaf',count:1}],points:[[0,0]],frames:Array(15).fill('AQID')};
 }},{ignored:'current-fixture'},0.5,saved);
 saved.revision=3;
 await adapter.prime(0);
 assert.equal(calls.length,3);
 for(const req of calls){
   assert.equal(req.type,'twinkly_area_state/orchestra_seasons');
   assert.equal(req.action,'preview');
   assert.equal(req.name,'Christmas_2026');
   assert.equal(req.revision,2);
   assert.equal(req.brightness,0.5);
   assert.equal(Object.hasOwn(req,'roles'),false);
 }
 assert.equal((await adapter.frame(0)).leaf.state,'on');
});

test('archived adapter rejects a response from a different revision without caching',async()=>{
 const ctx=vm.createContext({atob:s=>Buffer.from(s,'base64').toString('binary')});
 vm.runInContext(src,ctx);
 const adapter=new ctx.SymphonyFrameAdapter({callWS:async req=>({
   start_frame:req.start_frame,fps:15,format:'RGB',house_timeline:[],
   season_name:'Christmas_2026',season_revision:3,
   leaves:[{key:'leaf',count:1}],points:[[0,0]],frames:Array(15).fill('AQID')
 })},{},1,{name:'Christmas_2026',revision:2});
 await assert.rejects(adapter.frame(0),/revision differs/);
 assert.equal(adapter.cache.size,0);
});


function comparisonFixture(){
 const ctx=vm.createContext({atob:s=>Buffer.from(s,'base64').toString('binary')});
 vm.runInContext(src,ctx);
 const requests=[], pending=[];
 const adapter=new ctx.SymphonyComparisonAdapter({callWS:req=>{
   requests.push(req);
   return new Promise(resolve=>pending.push({req,resolve}));
 }},{name:'Christmas_2026',revision:2},{name:'Christmas_2027',revision:1},0.4);
 const resolve=(name,start)=>{
   const i=pending.findIndex(p=>p.req.name===name&&p.req.start_frame===start);
   assert.notEqual(i,-1);
   const {req,resolve}=pending.splice(i,1)[0];
   const count=name==='Christmas_2026'?1:2;
   resolve({start_frame:start,fps:15,format:'RGB',house_timeline:[],
     season_name:req.name,season_revision:req.revision,
     leaves:[{key:'shared',count}],points:Array.from({length:count},(_,j)=>[j,0]),
     frames:Array.from({length:15},(_,j)=>Buffer.from(Array.from({length:count},()=>[start>>8,(start+j)&255,count]).flat()).toString('base64'))});
 };
 return {adapter,requests,pending,resolve};
}

test('comparison waits for both layouts and namespaces identical fixture names',async()=>{
 const f=comparisonFixture(), p=f.adapter.frame(0);
 f.resolve('Christmas_2026',0);
 await flush();
 assert.equal(f.adapter.cachedFrame(0),null);
 f.resolve('Christmas_2027',0);
 const frame=await p;
 assert.deepEqual(Object.keys(frame),['left:shared','right:shared']);
 assert.equal(frame['left:shared'].attributes.symphony_rgb.length,3);
 assert.equal(frame['right:shared'].attributes.symphony_rgb.length,6);
 assert.equal(f.adapter.split,1);
 assert.equal(f.adapter.points.length,3);
 assert.equal(f.adapter.cachedFrame(0.2)['left:shared'].attributes.symphony_rgb[1],3);
 assert.equal(f.adapter.cachedFrame(0.2)['right:shared'].attributes.symphony_rgb[1],3);
 for(const req of f.requests)assert.equal(req.brightness,0.4);
 f.adapter.clear();
});

test('clearing a comparison while one layout is pending discards the complete stale pair',async()=>{
 const f=comparisonFixture(), p=f.adapter.frame(0);
 f.resolve('Christmas_2026',0);
 await flush();
 f.adapter.clear();
 const next=f.adapter.frame(120);
 f.resolve('Christmas_2027',0);
 assert.equal(await p,null);
 f.resolve('Christmas_2026',1800);
 f.resolve('Christmas_2027',1800);
 assert.ok(await next);
 assert.equal(f.adapter.cachedFrame(0),null);
 assert.ok(f.adapter.cachedFrame(120));
 f.adapter.clear();
});

test('comparison requires distinct valid archived revisions',()=>{
 const ctx=vm.createContext({});
 vm.runInContext(src,ctx);
 const a={name:'same',revision:1};
 assert.throws(()=>new ctx.SymphonyComparisonAdapter({},a,a),/two different/);
 assert.throws(()=>new ctx.SymphonyComparisonAdapter({},a,{name:'other',revision:0}),/two different/);
});


test('comparison requests distinct revisions of one season independently',async()=>{
 const ctx=vm.createContext({atob:s=>Buffer.from(s,'base64').toString('binary')});
 vm.runInContext(src,ctx);
 const requests=[];
 const adapter=new ctx.SymphonyComparisonAdapter({callWS:async req=>{
   requests.push(req);
   return {start_frame:req.start_frame,fps:15,format:'RGB',house_timeline:[],
     season_name:req.name,season_revision:req.revision,
     leaves:[{key:'leaf',count:1}],points:[[0,0]],
     frames:Array(15).fill(req.revision===1?'AQID':'BAUG')};
 }},{name:'Christmas_2026',revision:1},{name:'Christmas_2026',revision:2},0.5);
 const frame=await adapter.frame(0);
 assert.equal(frame['left:leaf'].attributes.symphony_rgb[0],1);
 assert.equal(frame['right:leaf'].attributes.symphony_rgb[0],4);
 assert.deepEqual([...new Set(requests.map(req=>req.revision))].sort(),[1,2]);
 assert.ok(requests.every(req=>req.name==='Christmas_2026'));
 adapter.clear();
});

test('comparison reports saved assignments, count and reversed order without inferring physical orientation',()=>{
 const ctx=vm.createContext({});
 vm.runInContext(src,ctx);
 const compare=ctx.SymphonyComparisonAdapter.compare;
 const side=(points,roleBindings)=>({points,roleBindings,leaves:[
   {key:"one",count:2},{key:"two",count:points.length-2}
 ]});
 const first={fixture:"one",leaves:["one"]};
 const second={fixture:"two",leaves:["two"]};
 const a=side([[0,0],[1,1],[2,2],[3,3]],{kick:first,snare:second,baton:first});
 const b=side([[1,1],[0,0],[2,2],[3,3],[4,4]],{
   kick:first,snare:{fixture:"combined",leaves:["one","two"]},chime:second});
 assert.equal(compare(a,a).length,0);
 const text=compare(a,b).join("\n");
 assert.match(text,/kick: .*coordinate order reversed/);
 assert.match(text,/snare: two \(2 LEDs\).*combined \(5 LEDs\).*membership.*LED count changed/);
 assert.match(text,/baton: .*unassigned in comparison/);
 assert.match(text,/chime: .*new assignment in comparison/);
 assert.equal(compare(a,{}),null);
});
