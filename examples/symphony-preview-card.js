/* Read-only draft Symphony rehearsal. No physical device calls. */
const roles = ["kick","snare","tom_high","tom_low","cymbal","sleigh",
  "strings","pluck","brass","piano","chime","baton","countdown"];
const optional = new Set(["sleigh","pluck","baton","countdown"]);
class SymphonyPreviewCard extends HTMLElement {
  setConfig(config){this.config=config||{};}
  set hass(hass){this._hass=hass;if(!this.shadowRoot)this.build();}
  getCardSize(){return 9;}
  disconnectedCallback(){this.pause();if(this.audioUrl){URL.revokeObjectURL(this.audioUrl);this.audioUrl=null;this.$("soundtrack").removeAttribute("src");}}
  build(){
    const root=this.attachShadow({mode:"open"});
    root.innerHTML=`<ha-card header="The Great Christmas Symphony — draft rehearsal">
    <style>
    .body{padding:16px;display:grid;gap:12px}.roles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
    label{display:grid;gap:3px}select,button,input{font:inherit;min-width:0;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);padding:6px;border-radius:5px}
    canvas{width:100%;height:auto;background:#080c13;border-radius:8px}.row{display:flex;gap:8px;flex-wrap:wrap}.muted{font-size:13px;color:var(--secondary-text-color)}
    </style><div class="body">
    <div class="muted">Browser-only simulation · optional soundtrack · draft choreography · countdown uses mapped LEDs when assigned</div>
    <label>Central season profile<input id="season" placeholder="Christmas_2027"></label>
    <div class="row"><button id="profiles">List profiles</button><button id="openProfile">Load profile</button><button id="saveProfile">Save draft / copy</button><button id="reviewProfile">Confirm map review</button><button id="activateProfile">Activate reviewed</button><button id="preflight">Check active season</button></div>
    <div class="roles" id="roles"></div>
    <div class="row"><button id="load">Load maps</button><button id="save">Save assignments</button><button id="forget">Clear saved assignments</button><button id="play">Play</button><button id="pause">Pause</button><button id="stop">Stop</button></div>
    <label><span>Soundtrack (optional local audio file)</span><input id="audioFile" type="file" accept="audio/*"></label><audio id="soundtrack" preload="auto"></audio><label>Brightness (%)<input id="brightness" type="number" min="0" max="100" value="50"></label>
    <canvas width="900" height="480" aria-label="Mapped Symphony LEDs"></canvas>
    <label>Timeline<input id="seek" type="range" min="0" max="3599" value="0"></label>
    <label>Jump to scene<select id="acts"></select></label>
    <div id="scene"></div><div id="status" class="muted" role="status"></div>
    </div></ha-card>`;
    this.$=id=>root.getElementById(id);
    this.selects={};this.generation=0;this.position=0;this.cache=new Map();
    for(const role of roles){
      const label=document.createElement("label");
      label.textContent=role.replaceAll("_"," ")+(optional.has(role)?" (optional)":"");
      const select=document.createElement("select");select.add(new Option("Unassigned",""));
      select.onchange=()=>this.reset();label.append(select);this.$("roles").append(label);this.selects[role]=select;
    }
    this.$("audioFile").onchange=()=>{this.reset();const audio=this.$("soundtrack");if(this.audioUrl)URL.revokeObjectURL(this.audioUrl);const file=this.$("audioFile").files[0];this.audioUrl=file?URL.createObjectURL(file):null;if(this.audioUrl)audio.src=this.audioUrl;else audio.removeAttribute("src");audio.load();};
    this.$("soundtrack").onended=()=>this.pause();
    this.$("load").onclick=()=>this.load();
    this.$("preflight").onclick=()=>this.preflight();
    for(const [id,action] of Object.entries({profiles:"list",openProfile:"load",saveProfile:"save",reviewProfile:"review",activateProfile:"activate"}))
      this.$(id).onclick=()=>this.profileAction(action);
    this.$("save").onclick=()=>this.saveBindings();
    this.$("forget").onclick=()=>this.clearBindings();
    this.$("play").onclick=()=>this.play();
    this.$("pause").onclick=()=>this.pause();
    this.$("stop").onclick=()=>this.reset();
    this.$("brightness").onchange=()=>this.reset();
    this.$("seek").oninput=()=>this.seek(Number(this.$("seek").value));
    this.$("acts").onchange=()=>this.seek(Math.floor(Number(this.$("acts").value)*15/1000));
    this.load();
  }
  status(s){this.$("status").textContent=s;}
  pause(){this.$("soundtrack")?.pause();this.running=false;this.loading=false;this.generation++;cancelAnimationFrame(this.raf);}
  reset(){
    this.pause();this.cache.clear();this.position=0;this.$("seek").value=0;if(this.audioUrl)this.$("soundtrack").currentTime=0;
    const c=this.shadowRoot.querySelector("canvas");c.getContext("2d").clearRect(0,0,c.width,c.height);
    this.$("scene").textContent="";
  }
  async preflight(){
    if(this.profileBusy)return;
    this.profileBusy=true;
    this.pause();
    this.status("Checking active seasonal mapping (no physical output)...");
    try{
      const result=await this._hass.callWS({type:"twinkly_area_state/symphony_preflight"});
      this.status([
        result.mapping_valid?"Mapping valid":"Mapping invalid",
        result.controllers+" controllers",
        result.leds+" LEDs",
        result.groups+" groups",
        result.duration_seconds+" seconds",
        result.optional_skipped?.length?"Optional instruments omitted: "+result.optional_skipped.join(", "):"All instrument roles assigned",
        result.audio_available?"Soundtrack released":"Soundtrack not released",
        result.live_released?"Live playback released":"Live playback disabled"
      ].join(" · "));
    }catch(e){this.status("Preflight failed: "+(e.message||String(e)));}
    finally{this.profileBusy=false;}
  }
  async profileAction(action){
    if(this.profileBusy)return;
    this.profileBusy=true;
    this.pause();
    try{
      const type="twinkly_area_state/orchestra_seasons";
      const data=await this._hass.callWS({type,action:"list"});
      const name=this.$("season").value.trim();
      const existing=data.profiles[name];
      if(action==="list"){
        this.status(Object.keys(data.profiles).join(", ")+" · Active: "+(data.active||"none"));return;
      }
      if(!name)throw Error("Enter a season profile name");
      if(action==="load"){
        if(!existing)throw Error("Unknown profile");
        this.reset();
        for(const role of roles){
          const value=existing.roles[role]||"";
          this.selects[role].value=value;
          if(value&&!this.selects[role].value)this.status("Missing fixture: "+value);
        }
        this.loadedProfile={name,revision:existing.revision};
        this.status("Loaded "+name+" revision "+existing.revision+"; check all assignments.");
        return;
      }
      if(existing&&(this.loadedProfile?.name!==name||this.loadedProfile.revision!==existing.revision))
        throw Error("Load current profile first to avoid overwriting a newer revision");
      const bindings={};
      for(const role of roles)if(this.selects[role].value)bindings[role]=this.selects[role].value;
      if(action!=="save"){
        if(!existing)throw Error("Save a draft first");
        if(roles.some(role=>(bindings[role]||"")!==(existing.roles[role]||"")))
          throw Error("Save changed assignments before review or activation");
        if(!window.confirm(action==="review"?"Confirm you have checked the saved map, orientation and fixture assignments.":"Activate this reviewed profile for future orchestral playback?"))return;
      }
      const msg={type,action,name,revision:existing?.revision??null};
      if(action==="save")msg.roles=bindings;
      const result=await this._hass.callWS(msg);
      this.loadedProfile={name,revision:result.revision};
      this.status(name+" revision "+result.revision+" · "+(action==="activate"?"active":result.reviewed?"reviewed":"draft"));
    }catch(e){this.status(e.message||String(e));}
    finally{this.profileBusy=false;}
  }
  storageKey(){return "twinkly.symphony.roles.v1:"+(this.config?.profile||"default");}
  savedBindings(){
    try{return JSON.parse(localStorage.getItem(this.storageKey())||"{}")||{};}
    catch(e){return {};}
  }
  saveBindings(){
    try{
      const bindings={};
      for(const role of roles)if(this.selects[role].value)bindings[role]=this.selects[role].value;
      localStorage.setItem(this.storageKey(),JSON.stringify(bindings));
      this.status("Assignments saved in this browser; review after remapping.");
    }catch(e){this.status("Could not save assignments: "+e.message);}
  }
  clearBindings(){
    try{localStorage.removeItem(this.storageKey());this.status("Saved assignments cleared.");}
    catch(e){this.status(e.message);}
  }
  async load(){
    this.reset();const generation=this.generation;
    try{
      const data=await this._hass.callWS({type:"twinkly_area_state/show_preview",variant:"elf_chase_v3"});
      if(generation!==this.generation)return;
      const keys=[...new Set([...Object.keys(data.maps||{}),...Object.keys(data.aliases||{})])].sort();
      for(const role of roles){
        const select=this.selects[role],previous=select.value||this.savedBindings()[role]||this.config?.roles?.[role];
        select.replaceChildren(new Option("Unassigned",""));
        for(const key of keys)select.add(new Option(key.replace(/^light\.twinkly_/,"").replaceAll("_"," "),key));
        if(keys.includes(previous))select.value=previous;
      }
      this.status("Assign required instruments to non-overlapping mapped performers.");
    }catch(e){if(generation===this.generation)this.status(e.message||String(e));}
  }
  async fetchFrame(index,generation){
    if(this.cache.has(index))return;
    const bindings={};
    for(const role of roles){
      const value=this.selects[role].value;
      if(value)bindings[role]=value;
      else if(!optional.has(role))throw Error("Assign "+role+" before playback");
    }
    const start=Math.floor(index/15)*15;
    const data=await this._hass.callWS({type:"twinkly_area_state/symphony_preview",
      roles:bindings,start_frame:start,count:Math.min(15,3600-start),brightness:Number(this.$("brightness").value)/100});
    if(generation!==this.generation)return;
    if(this.cache.size>=60)this.cache.clear();
    this.points=data.points;this.acts=data.acts;this.countdown=data.countdown_markers;
    data.frames.forEach((frame,i)=>this.cache.set(start+i,atob(frame)));
    if(!this.$("acts").options.length)for(const [at,name] of this.acts)this.$("acts").add(new Option(name,at));
    this.status(data.fidelity+" · "+this.points.length+" LEDs");
  }
  draw(index){
    const frame=this.cache.get(index);if(!frame||!this.points?.length)return;
    const c=this.shadowRoot.querySelector("canvas"),ctx=c.getContext("2d");
    const xs=this.points.map(p=>p[0]),ys=this.points.map(p=>p[1]);
    const loX=Math.min(...xs),hiX=Math.max(...xs),loY=Math.min(...ys),hiY=Math.max(...ys);
    const scale=Math.min((c.width-24)/Math.max(1e-9,hiX-loX),(c.height-24)/Math.max(1e-9,hiY-loY));
    ctx.fillStyle="#080c13";ctx.fillRect(0,0,c.width,c.height);
    this.points.forEach((p,i)=>{
      const r=frame.charCodeAt(i*3),g=frame.charCodeAt(i*3+1),b=frame.charCodeAt(i*3+2);
      ctx.fillStyle=(r||g||b)?`rgb(${r},${g},${b})`:"#20262e";
      ctx.beginPath();ctx.arc(c.width/2+(p[0]-(hiX+loX)/2)*scale,c.height/2-(p[1]-(hiY+loY)/2)*scale,2,0,Math.PI*2);ctx.fill();
    });
    const t=index*1000/15;
    const act=[...this.acts].reverse().find(([at])=>at<=t);
    const digit=this.countdown.find(([at])=>at<=t&&t<at+1000);
    this.$("scene").textContent=(t/1000).toFixed(1)+" s · "+(act?.[1]||"")+(digit?" · Countdown: "+digit[1]:"");
    this.$("seek").value=index;
  }
  async seek(index){
    this.pause();const generation=this.generation;
    try{await this.fetchFrame(index,generation);if(generation===this.generation){this.position=index;if(this.audioUrl)this.$("soundtrack").currentTime=index/15;this.draw(index);}}
    catch(e){if(generation===this.generation)this.status(e.message||String(e));}
  }
  async play(){
    if(this.running||this.loading)return;
    if(this.position>=3599)this.position=0;
    const generation=this.generation;this.loading=true;
    try{
      await this.fetchFrame(this.position,generation);
      if(generation!==this.generation)return;
      if(this.audioUrl){const audio=this.$("soundtrack");if(!Number.isFinite(audio.duration)||Math.abs(audio.duration-240)>0.15)throw Error("Select the complete four-minute Symphony soundtrack");audio.currentTime=this.position/15;await audio.play();if(generation!==this.generation){audio.pause();return;}}
      this.running=true;this.epoch=performance.now()-this.position*1000/15;
      this.tick(generation);
    }catch(e){if(generation===this.generation)this.status(e.message||String(e));}
    finally{if(generation===this.generation)this.loading=false;}
  }
  async tick(generation){
    if(!this.running||generation!==this.generation)return;
    let i=Math.floor(this.audioUrl?this.$("soundtrack").currentTime*15:(performance.now()-this.epoch)*15/1000);
    if(i>=3600){this.pause();return;}
    try{
      if(!this.cache.has(i)){
        await this.fetchFrame(i,generation);
        if(!this.running||generation!==this.generation)return;
        if(this.audioUrl){const now=Math.floor(this.$("soundtrack").currentTime*15);if(now>=3600){this.pause();return;}if(!this.cache.has(now)){this.raf=requestAnimationFrame(()=>this.tick(generation));return;}i=now;}else this.epoch=performance.now()-i*1000/15;
      }
      this.position=i;this.draw(i);
      this.raf=requestAnimationFrame(()=>this.tick(generation));
    }catch(e){if(generation===this.generation){this.pause();this.status(e.message||String(e));}}
  }
}
if(!customElements.get("symphony-preview-card"))customElements.define("symphony-preview-card",SymphonyPreviewCard);
