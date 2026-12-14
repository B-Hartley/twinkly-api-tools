/* Generic browser adapter. Never calls services or physical devices. */
(function(global){
  "use strict";
  class SymphonyFrameAdapter {
    constructor(hass, roles, brightness=1, archive=null){
      if(!hass || typeof hass.callWS!=="function")throw Error("Home Assistant preview connection required");
      if(!Number.isFinite(brightness)||brightness<0||brightness>1)throw Error("Invalid brightness");
      this.hass=hass;this.roles={...roles};this.brightness=brightness;
      this.archive=archive?Object.freeze({name:archive.name,revision:archive.revision}):null;
      this.cache=new Map();this.pending=new Map();this.generation=0;
    }
    clear(){this.generation++;this.cache.clear();this.pending.clear();this.prefetchTask=null;}
    async load(start){
      if(start<0||start>=3600||this.cache.has(start))return;
      const generation=this.generation;
      let pending=this.pending.get(start);
      if(!pending){pending=this.fetch(start,generation);this.pending.set(start,pending);}
      try{await pending;}finally{if(this.pending.get(start)===pending)this.pending.delete(start);}
    }
    async prime(seconds){
      if(!Number.isFinite(seconds))throw Error("Invalid preview time");
      if(seconds<0||seconds>=240)return;
      const start=Math.floor(seconds)*15,generation=this.generation;
      for(let offset=0;offset<45;offset+=15){
        if(generation!==this.generation)return;
        await this.load(start+offset);
      }
    }
    prefetch(start){
      if(this.prefetchTask)return;
      const generation=this.generation;
      const work=async()=>{
        for(let offset=15;offset<=45;offset+=15){
          if(generation!==this.generation)return;
          await this.load(start+offset);
        }
      };
      const task=work().catch(()=>{}).finally(()=>{if(this.prefetchTask===task)this.prefetchTask=null;});
      this.prefetchTask=task;
    }
    static frameIndex(seconds){return Math.min(3599,Math.max(0,Math.floor(seconds*15+1e-9)));}
    cachedFrame(seconds){
      if(!Number.isFinite(seconds)||seconds<0||seconds>=240)return null;
      const index=SymphonyFrameAdapter.frameIndex(seconds),start=Math.floor(index/15)*15;
      return this.cache.get(start)?.[index-start]||null;
    }
    async frame(seconds){
      if(!Number.isFinite(seconds))throw Error("Invalid preview time");
      if(seconds<0||seconds>=240)return {};
      const index=SymphonyFrameAdapter.frameIndex(seconds),start=Math.floor(index/15)*15;
      const generation=this.generation;
      await this.load(start);
      if(generation!==this.generation)return null;
      const frame=this.cache.get(start)?.[index-start]||null;
      this.prefetch(start);
      return frame;
    }
    async fetch(start,generation){
      const request=this.archive
        ? {type:"twinkly_area_state/orchestra_seasons",action:"preview",...this.archive}
        : {type:"twinkly_area_state/symphony_preview",roles:this.roles};
      const data=await this.hass.callWS({...request,start_frame:start,count:15,brightness:this.brightness});
      if(generation!==this.generation)return;
      if(this.archive&&(data.season_name!==this.archive.name||data.season_revision!==this.archive.revision))
        throw Error("Archived season revision differs; select the saved season again");
      if(data.start_frame!==start||data.fps!==15||data.format!=="RGB"||
         !Array.isArray(data.leaves)||data.frames?.length!==15)throw Error("Invalid Symphony frame response");
      if(!Array.isArray(data.house_timeline))throw Error("Missing Symphony house timeline");
      this.houseTimeline=data.house_timeline;
      this.roleBindings=data.role_bindings;
      this.points=data.points;this.acts=data.acts;this.countdown=data.countdown_markers;this.fidelity=data.fidelity;this.leaves=data.leaves;
      const names=new Set();let total=0;
      for(const leaf of data.leaves){
        if(typeof leaf.key!=="string"||names.has(leaf.key)||!Number.isInteger(leaf.count)||leaf.count<1)
          throw Error("Invalid fixture span");
        names.add(leaf.key);total+=leaf.count;
      }
      if(total>6000||total!==data.points?.length)throw Error("Invalid LED footprint");
      const frames=data.frames.map(encoded=>{
        const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
        if(bytes.length!==total*3)throw Error("Invalid RGB frame length");
        const out=Object.create(null);let offset=0;
        for(const {key,count} of data.leaves){
          const rgb=bytes.subarray(offset,offset+count*3);offset+=count*3;
          out[key]={state:rgb.some(Boolean)?"on":"off",attributes:{effect:"Symphony RGB",
            brightness:255,symphony_rgb:rgb}};
        }
        return out;
      });
      this.cache.set(start,frames);
      while(this.cache.size>8)this.cache.delete(this.cache.keys().next().value);
    }
    static houseScene(timeline,seconds){
      const scene=Object.create(null);
      for(const [at,cues] of timeline){
        if(at>seconds)break;
        for(const cue of cues)for(const key of cue.targets){
          scene[key]=cue.off?null:[...cue.rgb,cue.brightness??255];
        }
      }
      return scene;
    }
    static ledColor(state,index){
      const rgb=state?.attributes?.symphony_rgb;
      if(!rgb)return undefined; // use ordinary card effect renderer
      if(!Number.isInteger(index)||index<0||index*3+2>=rgb.length)return null;
      const i=index*3,r=rgb[i],g=rgb[i+1],b=rgb[i+2];
      return r||g||b?"rgb("+r+","+g+","+b+")":null;
    }
  }
  class SymphonyComparisonAdapter {
    constructor(hass, first, second, brightness=1){
      if(!first?.name||!second?.name||(first.name===second.name&&first.revision===second.revision)||
         !Number.isInteger(first.revision)||first.revision<1||
         !Number.isInteger(second.revision)||second.revision<1)
        throw Error("Select two different saved seasons");
      this.left=new SymphonyFrameAdapter(hass,{},brightness,first);
      this.right=new SymphonyFrameAdapter(hass,{},brightness,second);
      this.generation=0;
      this.fidelity="Synchronized saved seasonal geometry; house cues from primary";
    }
    clear(){
      this.generation++;
      this.left.clear();this.right.clear();
      this.changes=null;
    }
    static compare(left,right){
      if(!left.roleBindings||!right.roleBindings)return null;
      const assignments=side=>{
        const leaves=new Map();
        let offset=0;
        for(const {key,count} of side.leaves){
          leaves.set(key,side.points.slice(offset,offset+count));
          offset+=count;
        }
        const roles=new Map();
        for(const [role,{fixture,leaves:parts}] of Object.entries(side.roleBindings)){
          if(!parts.length||parts.some(key=>!leaves.has(key)))throw Error("Missing saved fixture map");
          roles.set(role,{fixture,parts,points:parts.flatMap(key=>leaves.get(key))});
        }
        return roles;
      };
      const a=assignments(left),b=assignments(right),changes=[];
      const same=([x,y],point)=>x===point[0]&&y===point[1];
      for(const role of new Set([...a.keys(),...b.keys()])){
        const first=a.get(role),second=b.get(role),reasons=[];
        if(!first||!second)reasons.push(first?"unassigned in comparison":"new assignment in comparison");
        else{
          if(first.fixture!==second.fixture)reasons.push("fixture changed");
          if(first.parts.length!==second.parts.length||first.parts.some((key,i)=>key!==second.parts[i]))
            reasons.push("membership or part order changed");
          if(first.points.length!==second.points.length)reasons.push("LED count changed");
          else if(!first.points.every((point,i)=>same(point,second.points[i])))
            reasons.push(first.points.every((point,i)=>same(point,second.points[second.points.length-i-1]))
              ?"coordinate order reversed":"coordinates or order changed");
        }
        if(reasons.length){
          const label=item=>item?item.fixture+" ("+item.points.length+" LEDs)":"unassigned";
          changes.push(role.replaceAll("_"," ")+": "+label(first)+" → "+label(second)+" · "+reasons.join(", "));
        }
      }
      return changes;
    }
    async prime(seconds){
      await Promise.all([this.left.prime(seconds),this.right.prime(seconds)]);
    }
    combine(left,right){
      if(!left||!right)return null;
      const result=Object.create(null);
      for(const [key,value] of Object.entries(left))result["left:"+key]=value;
      for(const [key,value] of Object.entries(right))result["right:"+key]=value;
      return result;
    }
    cachedFrame(seconds){
      return this.combine(this.left.cachedFrame(seconds),this.right.cachedFrame(seconds));
    }
    async frame(seconds){
      if(!Number.isFinite(seconds))throw Error("Invalid preview time");
      if(seconds<0||seconds>=240)return {};
      const generation=this.generation;
      const [left,right]=await Promise.all([this.left.frame(seconds),this.right.frame(seconds)]);
      if(generation!==this.generation||!left||!right)return null;
      this.split=this.left.points.length;
      this.points=[...this.left.points,...this.right.points];
      this.leaves=[...this.left.leaves.map(leaf=>({...leaf,key:"left:"+leaf.key})),
                   ...this.right.leaves.map(leaf=>({...leaf,key:"right:"+leaf.key}))];
      this.acts=this.left.acts;this.countdown=this.left.countdown;
      this.houseTimeline=this.left.houseTimeline;
      this.changes??=SymphonyComparisonAdapter.compare(this.left,this.right);
      this.fidelity="Primary: "+(this.left.fidelity||"not reported")+" · Comparison: "+
        (this.right.fidelity||"not reported")+" · House cues from primary";
      return this.combine(left,right);
    }
  }
  global.SymphonyComparisonAdapter=SymphonyComparisonAdapter;
  global.SymphonyFrameAdapter=SymphonyFrameAdapter;
})(globalThis);
