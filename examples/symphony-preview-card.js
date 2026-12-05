/* Read-only draft Symphony rehearsal. No physical device calls. */
const roles = ["kick","snare","tom_high","tom_low","cymbal","sleigh",
  "strings","pluck","brass","piano","chime","baton","countdown"];
const optional = new Set(["sleigh","pluck","baton","countdown"]);
// Generated from symphony_house_cues.json; simulation only.
const houseRooms=["house:drive","house:front_door","house:lounge","house:hall","house:downstairs_loo","house:bar","house:office","house:landing","house:master_bedroom","house:kitchen_disco"];
const houseScenes=[[0,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}],[5,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:landing":[255,190,90,80]}],[10,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:hall":[255,150,50,100]}],[13,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:downstairs_loo":[255,235,200,120]}],[16,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:bar":[70,140,255,100],"house:kitchen_disco":[70,140,255,70]}],[19,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:lounge":[150,70,255,100]}],[22,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:office":[255,190,50,110]}],[25,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:kitchen_disco":null,"house:master_bedroom":[140,210,255,90]}],[28,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}],[30,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:kitchen_disco":null,"house:lounge":[130,190,255,80],"house:master_bedroom":[130,190,255,80]}],[38,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:landing":null,"house:master_bedroom":null,"house:bar":[190,150,255,90],"house:office":[190,150,255,90],"house:kitchen_disco":[190,150,255,80]}],[46,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:landing":null,"house:master_bedroom":null,"house:office":[255,155,40,130],"house:bar":[255,155,40,130],"house:kitchen_disco":[255,155,40,80]}],[54,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:lounge":[255,215,180,65]}],[62,{"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:drive":[255,180,50,110]}],[65,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}],[68,{"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:drive":[255,180,50,100]}],[70,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}],[73,{"house:drive":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:front_door":[255,180,50,90]}],[74,{"house:drive":null,"house:front_door":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:lounge":[255,130,50,120],"house:hall":[255,130,50,120],"house:kitchen_disco":[255,70,50,65]}],[78,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:office":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:bar":[120,170,255,120],"house:landing":[120,170,255,120]}],[82,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:downstairs_loo":null,"house:bar":null,"house:landing":null,"house:master_bedroom":null,"house:office":[255,130,50,120],"house:hall":[255,130,50,120],"house:kitchen_disco":[255,70,50,65]}],[86,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:kitchen_disco":null,"house:master_bedroom":[120,170,255,120],"house:landing":[120,170,255,120]}],[90,{"house:drive":null,"house:front_door":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:lounge":[255,130,50,120],"house:hall":[255,130,50,120],"house:kitchen_disco":[255,70,50,65]}],[94,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:office":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:bar":[120,170,255,120],"house:landing":[120,170,255,120]}],[98,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:downstairs_loo":null,"house:bar":null,"house:landing":null,"house:master_bedroom":null,"house:office":[255,130,50,120],"house:hall":[255,130,50,120],"house:kitchen_disco":[255,70,50,65]}],[102,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:kitchen_disco":null,"house:master_bedroom":[120,170,255,120],"house:landing":[120,170,255,120]}],[106,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}],[112,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:lounge":[255,200,150,35]}],[126,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:lounge":[255,210,170,50],"house:landing":[255,210,170,50]}],[142,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:landing":null,"house:kitchen_disco":null,"house:lounge":[255,190,100,80],"house:bar":[255,190,100,80],"house:office":[255,190,100,80],"house:master_bedroom":[255,190,100,80]}],[154,{"house:drive":null,"house:lounge":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:master_bedroom":null,"house:hall":[150,210,255,100],"house:landing":[150,210,255,100],"house:front_door":[150,210,255,100],"house:kitchen_disco":[150,80,255,105]}],[166,{"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:front_door":[255,210,140,110],"house:drive":[255,210,140,110]}],[180,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:landing":[255,190,70,110]}],[185,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}],[190,{"house:drive":[255,215,155,160],"house:front_door":[255,215,155,160],"house:lounge":[255,215,155,160],"house:hall":[255,215,155,160],"house:downstairs_loo":[255,215,155,160],"house:bar":[255,215,155,160],"house:office":[255,215,155,160],"house:landing":[255,215,155,160],"house:master_bedroom":[255,215,155,160],"house:kitchen_disco":[255,215,155,160]}],[198,{"house:drive":[220,40,35,145],"house:front_door":[220,40,35,145],"house:lounge":[220,40,35,145],"house:hall":[220,40,35,145],"house:downstairs_loo":[220,40,35,145],"house:bar":[220,40,35,145],"house:office":[220,40,35,145],"house:landing":[220,40,35,145],"house:master_bedroom":[220,40,35,145],"house:kitchen_disco":[220,40,35,175]}],[206,{"house:drive":[35,200,85,145],"house:front_door":[35,200,85,145],"house:lounge":[35,200,85,145],"house:hall":[35,200,85,145],"house:downstairs_loo":[35,200,85,145],"house:bar":[35,200,85,145],"house:office":[35,200,85,145],"house:landing":[35,200,85,145],"house:master_bedroom":[35,200,85,145],"house:kitchen_disco":[35,200,85,175]}],[214,{"house:drive":[255,215,155,180],"house:front_door":[255,215,155,180],"house:lounge":[255,215,155,180],"house:hall":[255,215,155,180],"house:downstairs_loo":[255,215,155,180],"house:bar":[255,215,155,180],"house:office":[255,215,155,180],"house:landing":[255,215,155,180],"house:master_bedroom":[255,215,155,180],"house:kitchen_disco":[255,215,155,180]}],[222,{"house:drive":null,"house:front_door":null,"house:hall":null,"house:downstairs_loo":null,"house:landing":null,"house:lounge":[255,200,130,90],"house:bar":[255,200,130,90],"house:office":[255,200,130,90],"house:master_bedroom":[255,200,130,90],"house:kitchen_disco":[150,70,255,100]}],[232,{"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null,"house:drive":[255,190,80,100],"house:front_door":[255,190,80,100]}],[237,{"house:drive":[255,220,160,130],"house:front_door":[255,220,160,130],"house:lounge":[255,220,160,130],"house:hall":[255,220,160,130],"house:downstairs_loo":[255,220,160,130],"house:bar":[255,220,160,130],"house:office":[255,220,160,130],"house:landing":[255,220,160,130],"house:master_bedroom":[255,220,160,130],"house:kitchen_disco":[255,220,160,130]}],[239.8,{"house:drive":null,"house:front_door":null,"house:lounge":null,"house:hall":null,"house:downstairs_loo":null,"house:bar":null,"house:office":null,"house:landing":null,"house:master_bedroom":null,"house:kitchen_disco":null}]];
const roomEntities={
  "house:drive":["light.drive_lights"],"house:front_door":["light.front_door_lights"],
  "house:lounge":["light.lounge"],"house:hall":["light.hall","light.hall_stairs_lightstrip"],
  "house:downstairs_loo":["light.downstairs_toilet"],"house:bar":["light.bar"],
  "house:office":["light.office"],"house:landing":["light.landing"],
  "house:master_bedroom":["light.master_bedroom"],"house:kitchen_disco":["light.kitchen_hue_ceiling"]
};
const colorModes=new Set(["hs","xy","rgb","rgbw","rgbww"]);
function roomCapabilities(states,ids){
  const visited=new Set();let colour=0,white=0,unknown=0;
  function visit(id){
    if(visited.has(id))return;visited.add(id);
    const entity=states?.[id];const a=entity?.attributes;
    if(!entity||!a||["unknown","unavailable"].includes(entity.state)){unknown++;return;}
    const children=a.entity_id;
    if(Array.isArray(children)&&children.length){children.forEach(visit);return;}
    const modes=a.supported_color_modes||[];
    if(modes.some(m=>colorModes.has(m)))colour++;
    else if(modes.length)white++;
    else unknown++;
  }
  ids.forEach(visit);return {colour,white,unknown};
}
function roomGlow(value,cap){
  if(!value)return null;
  const [r,g,b,level]=value, total=cap.colour+cap.white;
  // Approximate visible glow, not measured photometry. Live white fallback is 3000 K.
  const ratio=total?cap.colour/total:0;
  return [r*ratio+255*(1-ratio),g*ratio+177*(1-ratio),b*ratio+110*(1-ratio),level];
}
const guestFlashes=[62,237];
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
    <div class="row"><label><span><input id="houseEnabled" type="checkbox" checked> Simulate house lights</span></label><label><span><input id="guestEnabled" type="checkbox"> Simulate Jyggy</span></label></div><div id="doorPreview" aria-label="Layered front door preview" style="display:grid;gap:6px"><div class="muted">Front door glazing · kitchen behind hall · approximate visible glow</div><div style="position:relative;height:100px;border:5px solid #444;border-radius:4px;background:#10131a;overflow:hidden"><div id="kitchenGlow" style="position:absolute;inset:0"></div><div id="hallGlow" style="position:absolute;inset:0"></div><div style="position:absolute;inset:0;display:grid;place-items:center;color:white;text-shadow:0 1px 3px black">Front door glazing</div></div><div id="doorExterior" class="muted"></div></div><div id="housePreview" class="roles" aria-label="Simulated house and car lights"></div><label>Timeline<input id="seek" type="range" min="0" max="3599" value="0"></label>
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
    this.$("soundtrack").onended=()=>{this.drawHouse(240);this.pause();};
    this.$("houseEnabled").onchange=()=>this.drawHouse(this.position/15);
    this.$("guestEnabled").onchange=()=>this.drawHouse(this.position/15);
    this.drawHouse(0);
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
  pause(){this.$("soundtrack")?.pause();this.running=false;this.loading=false;this.generation++;this.adapter?.clear();this.adapter=null;this.cache.clear();cancelAnimationFrame(this.raf);}
  reset(){
    this.pause();this.cache.clear();this.position=0;this.$("seek").value=0;if(this.audioUrl)this.$("soundtrack").currentTime=0;
    const c=this.shadowRoot.querySelector("canvas");c.getContext("2d").clearRect(0,0,c.width,c.height);
    this.$("scene").textContent="";this.drawHouse(0);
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
  getAdapter(){
    if(this.adapter)return this.adapter;
    if(typeof globalThis.SymphonyFrameAdapter!=="function")throw Error("Install symphony-frame-adapter.js dashboard resource first");
    const bindings={};
    for(const role of roles){
      const value=this.selects[role].value;
      if(value)bindings[role]=value;
      else if(!optional.has(role))throw Error("Assign "+role+" before playback");
    }
    this.adapter=new globalThis.SymphonyFrameAdapter(this._hass,bindings,Number(this.$("brightness").value)/100);
    return this.adapter;
  }
  async fetchFrame(index,generation){
    const adapter=this.getAdapter(),frame=await adapter.frame(index/15);
    if(generation!==this.generation||adapter!==this.adapter||!frame)return;
    this.points=adapter.points;this.acts=adapter.acts||[];this.countdown=adapter.countdown||[];
    this.cache.clear();
    this.cache.set(index,adapter.leaves.map(({key})=>String.fromCharCode(...frame[key].attributes.symphony_rgb)).join(""));
    if(!this.$("acts").options.length)for(const [at,name] of this.acts)this.$("acts").add(new Option(name,at));
    this.status(adapter.fidelity+" · "+this.points.length+" LEDs");
  }
  drawHouse(seconds){
    const host=this.$("housePreview");
    if(!host)return;
    const scene=[...houseScenes].reverse().find(([at])=>at<=seconds)?.[1]||{};
    const house=this.$("houseEnabled").checked;
    const guest=this.$("guestEnabled").checked;
    const flash=guest&&guestFlashes.some(at=>seconds>=at&&seconds<at+0.35);
    const capabilities=Object.fromEntries(houseRooms.map(key=>[key,roomCapabilities(this._hass?.states,roomEntities[key]||[])]));
    const states=[...houseRooms.map(key=>[key.slice(6).replaceAll("_"," "),house?roomGlow(scene[key],capabilities[key]):null,capabilities[key]]),["Jyggy",flash?[255,255,235,255]:null,null]];
    const glow=(id,key,opacity)=>{
      const el=this.$(id),v=house?roomGlow(scene[key],capabilities[key]):null;
      el.style.backgroundColor=v?"rgb("+v.slice(0,3).map(Math.round).join(",")+")":"transparent";
      el.style.opacity=v?String(v[3]/255*opacity):"0";
    };
    glow("kitchenGlow","house:kitchen_disco",1);
    glow("hallGlow","house:hall",0.8);
    this.$("doorExterior").textContent="External door lights: "+(house&&scene["house:front_door"]?"on (white-capable output)":"off");
    if(!this.houseTiles){
      this.houseTiles=states.map(([name])=>{
        const tile=document.createElement("div");
        tile.style.cssText="border:1px solid var(--divider-color);border-radius:6px;padding:8px;display:flex;align-items:center;gap:8px";
        const lamp=document.createElement("span");lamp.style.cssText="display:inline-block;width:18px;height:18px;border-radius:50%;border:1px solid #777";
        const label=document.createElement("span");label.textContent=name;tile.append(lamp,label);host.append(tile);return {tile,lamp};
      });
    }
    states.forEach(([name,value,cap],i)=>{
      const lamp=this.houseTiles[i].lamp;
      const color=value?value.slice(0,3).map(v=>Math.round(v*value[3]/255)).join(","):"25,30,40";
      lamp.style.backgroundColor="rgb("+color+")";
      lamp.style.boxShadow=value?"0 0 12px rgb("+color+")":"none";
      this.houseTiles[i].tile.setAttribute("aria-label",name+(value?" on":" off"));
      this.houseTiles[i].tile.title=cap?cap.colour+" colour / "+cap.white+" white / "+cap.unknown+" unknown or unavailable bulbs":"Simulated headlights";
    });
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
    this.drawHouse(t/1000);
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
      await this.getAdapter().prime(this.position/15);
      if(generation!==this.generation)return;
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
    if(i>=3600){this.drawHouse(240);this.pause();return;}
    this.drawHouse(i/15);
    try{
      if(!this.cache.has(i)){
        await this.fetchFrame(i,generation);
        if(!this.running||generation!==this.generation)return;
        if(this.audioUrl){const now=Math.floor(this.$("soundtrack").currentTime*15);if(now>=3600){this.pause();return;}if(now!==i){this.raf=requestAnimationFrame(()=>this.tick(generation));return;}i=now;}else this.epoch=performance.now()-i*1000/15;
      }
      this.position=i;this.draw(i);
      this.raf=requestAnimationFrame(()=>this.tick(generation));
    }catch(e){if(generation===this.generation){this.pause();this.status(e.message||String(e));}}
  }
}
if(!customElements.get("symphony-preview-card"))customElements.define("symphony-preview-card",SymphonyPreviewCard);
