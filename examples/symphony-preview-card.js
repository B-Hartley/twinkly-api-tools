/* Read-only draft Symphony rehearsal. No physical device calls. */
const roles = ["kick","snare","tom_high","tom_low","cymbal","sleigh",
  "strings","pluck","brass","piano","chime","baton","countdown"];
const optional = new Set(["sleigh","pluck","baton","countdown"]);
// Room definitions only; choreography is supplied by the backend.
const houseRooms=["house:drive","house:front_door","house:lounge","house:hall","house:downstairs_loo","house:bar","house:office","house:landing","house:master_bedroom","house:kitchen_disco"];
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
  disconnectedCallback(){this.pause();if(this.audioUrl)this.setAudio(null);}
  build(){
    const root=this.attachShadow({mode:"open"});
    root.innerHTML=`<ha-card header="The Great Christmas Symphony — draft rehearsal">
    <style>
    .body{padding:16px;display:grid;gap:12px;grid-template-columns:minmax(0,1fr)}.roles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}[hidden]{display:none!important}
    details{border:1px solid var(--divider-color);border-radius:8px;padding:10px}summary{cursor:pointer}details .roles{margin-top:10px}label{min-width:0}button{cursor:pointer}button:disabled{opacity:.55;cursor:default}
    label{display:grid;gap:3px}select,button,input{font:inherit;min-width:0;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);padding:6px;border-radius:5px}
    canvas{width:100%;height:auto;background:#080c13;border-radius:8px}.comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.comparison[hidden]{display:none}.comparison-view[hidden]{display:none}
    @media(max-width:600px){.comparison{grid-template-columns:1fr}}.row{display:flex;gap:8px;flex-wrap:wrap}.muted{font-size:13px;color:var(--secondary-text-color)}
    </style><div class="body">
    <div class="muted">Browser-only simulation · optional soundtrack · draft choreography · countdown uses mapped LEDs when assigned</div>
    <label>Central season profile<input id="season" placeholder="Christmas_2027"></label>
    <label>Preview revision (optional)<input id="previewRevision" type="number" min="1" step="1" placeholder="Latest"></label>
    <div class="row"><button id="profiles">List profiles</button><button id="openProfile">Load profile</button><button id="assessProfile">Assess saved profile</button><button id="archiveProfile">Archive matching maps</button><button id="previewProfile">Preview saved maps</button><button id="saveProfile">Save draft / copy</button><button id="reviewProfile">Confirm map review</button><button id="activateProfile">Activate reviewed</button><button id="preflight">Check active season</button></div>
    <div class="muted">List profiles to see retained revisions. Revision fields apply only to preview and comparison; editing always uses the latest draft. To keep an active season running, copy it under a new name before editing.</div>
    <div class="row"><label>Compare with saved season<input id="compareSeason" placeholder="Christmas_2026"></label><label>Comparison revision (optional)<input id="compareRevision" type="number" min="1" step="1" placeholder="Latest"></label><button id="compareProfiles">Compare saved maps</button></div>
    <div id="previewSource" class="muted">Preview source: current maps and assignments</div>
    <details id="mapChanges" hidden><summary id="changeCount">Map comparison</summary>
      <p id="changeList" style="white-space:pre-wrap;overflow-wrap:anywhere"></p>
      <div class="muted">Primary → comparison. Check physical orientation separately, even when the saved coordinates match.</div>
    </details>
    <div id="seasonAssessment" class="muted" role="status" style="white-space:pre-wrap;overflow-wrap:anywhere"></div>
    <div class="roles" id="roles"></div>
    <details id="outputEditor">
      <summary>Rehearsal settings for this draft</summary>
      <p class="muted">Lock the exact settings used by Prepare and Start. Leave unlocked to choose settings at each rehearsal. The car and full power remain disabled.</p>
      <label><span><input id="lockOutput" type="checkbox"> Lock settings when saving a draft</span></label>
      <div class="roles" id="outputFields" hidden>
        <label>Twinkly brightness (%)<input id="outputLevel" type="number" min="1" max="10" value="2"></label>
        <label><span><input id="outputHouse" type="checkbox"> Include house lights</span></label>
        <label id="houseLevelField" hidden>House brightness (%)<input id="houseLevel" type="number" min="1" max="25" value="10"></label>
        <label><span><input id="outputAudio" type="checkbox"> Include soundtrack</span></label>
        <label id="volumeField" hidden>Speaker volume (%)<input id="outputVolume" type="number" min="0" max="100" value="5"></label>
        <label id="offsetField" hidden>Lighting offset (ms)<input id="outputOffset" type="number" min="-2000" max="2000" value="0"></label>
      </div>
    </details>
    <div id="outputSummary" class="muted"></div>
    <div class="row"><button id="load">Load current maps</button><button id="save">Save assignments</button><button id="forget">Clear saved assignments</button><button id="play">Play</button><button id="pause">Pause</button><button id="stop">Stop</button></div>
    <div class="row"><button id="bundledAudio" hidden>Load saved version’s soundtrack</button><button id="clearAudio" hidden>Use silent preview</button></div>
    <label><span>Soundtrack (optional local audio file)</span><input id="audioFile" type="file" accept="audio/*"></label><audio id="soundtrack" preload="auto"></audio>
    <div id="audioSource" role="status" class="muted">Silent preview</div>
    <div class="row">
      <label>Preview brightness (%)<input id="brightness" type="number" min="0" max="100" value="50"></label>
      <label>House preview (%)<input id="housePreviewLevel" type="number" min="0" max="100" value="100"></label>
      <button id="matchLevels" hidden>Use saved lighting levels</button>
    </div>
    <div id="status" class="muted" role="status"></div>
    <label>Timeline<input id="seek" type="range" min="0" max="3599" value="0"></label>
    <div class="row">
      <button id="backFrame">Previous frame</button><button id="nextFrame">Next frame</button>
      <label>Speed<select id="speed"><option value="0.25">¼×</option><option value="0.5">½×</option><option value="1" selected>1×</option></select></label>
      <label>Jump to scene<select id="acts"></select></label>
    </div>
    <div class="row">
      <label><span><input type="checkbox" id="loop"> Repeat range</span></label>
      <label>From (s)<input id="loopStart" type="number" min="0" max="239" value="185"></label>
      <label>Until (s)<input id="loopEnd" type="number" min="1" max="240" value="190"></label>
    </div>
    <div id="scene"></div>
    <div id="previewCanvases" class="comparison" style="grid-template-columns:1fr">
      <div><div id="primaryCaption" class="muted">Mapped Symphony LEDs</div><canvas width="900" height="480" aria-label="Mapped Symphony LEDs"></canvas></div>
      <div id="comparisonView" class="comparison-view" hidden><div id="comparisonCaption" class="muted"></div><canvas id="comparisonCanvas" width="900" height="480" aria-label="Comparison season LEDs"></canvas></div>
    </div>
    <div class="row"><label><span><input id="houseEnabled" type="checkbox" checked> Simulate house lights</span></label><label><span><input id="guestEnabled" type="checkbox"> Simulate Jyggy</span></label></div><div id="doorPreview" aria-label="Layered front door preview" style="display:grid;gap:6px"><div class="muted">Front door glazing · kitchen behind hall · approximate visible glow</div><div style="position:relative;height:100px;border:5px solid #444;border-radius:4px;background:#10131a;overflow:hidden"><div id="kitchenGlow" style="position:absolute;inset:0"></div><div id="hallGlow" style="position:absolute;inset:0"></div><div style="position:absolute;inset:0;display:grid;place-items:center;color:white;text-shadow:0 1px 3px black">Front door glazing</div></div><div id="doorExterior" class="muted"></div></div><div id="housePreview" class="roles" aria-label="Simulated house and car lights"></div>

    </div></ha-card>`;
    this.$=id=>root.getElementById(id);
    this.selects={};this.generation=0;this.position=0;this.cache=new Map();
    for(const role of roles){
      const label=document.createElement("label");
      label.textContent=role.replaceAll("_"," ")+(optional.has(role)?" (optional)":"");
      const select=document.createElement("select");select.add(new Option("Unassigned",""));
      select.onchange=()=>this.reset();label.append(select);this.$("roles").append(label);this.selects[role]=select;
    }
    for(const id of ["lockOutput","outputHouse","outputAudio"])this.$(id).onchange=()=>this.updateOutputFields();
    this.$("audioFile").onchange=()=>{this.reset();this.setAudio(this.$("audioFile").files[0]);};
    this.$("bundledAudio").onclick=()=>this.loadBundledAudio();
    this.$("clearAudio").onclick=()=>{this.reset();this.setAudio(null);};
    this.$("soundtrack").onended=()=>{
      const time=this.$("soundtrack").currentTime;
      if(this.running&&this.repeat&&time>=239.85)this.restartRange();
      else this.finish(time);
    };
    this.$("houseEnabled").onchange=()=>this.drawHouse(this.position/15);
    this.$("guestEnabled").onchange=()=>this.drawHouse(this.position/15);
    this.drawHouse(0);
    this.$("load").onclick=()=>this.load();
    this.$("preflight").onclick=()=>this.preflight();
    for(const [id,action] of Object.entries({profiles:"list",openProfile:"load",assessProfile:"assess",archiveProfile:"archive",previewProfile:"preview",compareProfiles:"compare",saveProfile:"save",reviewProfile:"review",activateProfile:"activate"}))
      this.$(id).onclick=()=>this.profileAction(action);
    this.$("season").oninput=()=>{this.$("seasonAssessment").textContent="";};
    this.$("save").onclick=()=>this.saveBindings();
    this.$("forget").onclick=()=>this.clearBindings();
    this.$("play").onclick=()=>this.play();
    this.$("pause").onclick=()=>this.pause();
    this.$("stop").onclick=()=>this.reset();
    this.$("brightness").onchange=()=>this.reset();
    this.$("housePreviewLevel").onchange=()=>this.drawHouse(this.position/15);
    this.$("matchLevels").onclick=()=>{
      const output=this.selectedOutput;
      if(!output)return;
      this.$("brightness").value=output.brightness_pct;
      this.$("houseEnabled").checked=output.symphony_house;
      this.$("housePreviewLevel").value=output.house_brightness_pct??100;
      this.$("guestEnabled").checked=false;
      this.seek(this.position);
    };
    this.$("seek").oninput=()=>this.seek(Number(this.$("seek").value));
    this.$("backFrame").onclick=()=>this.seek(Math.max(0,this.position-1));
    this.$("nextFrame").onclick=()=>this.seek(Math.min(3599,this.position+1));
    for(const id of ["loop","loopStart","loopEnd","speed"])this.$(id).onchange=()=>{
      const resume=this.running;
      this.pause(true);
      if(resume)this.play();
    };
    this.$("acts").onchange=()=>this.seek(Math.floor(Number(this.$("acts").value)*15/1000));
    this.load();
  }
  status(s){this.$("status").textContent=s;}
  setAudio(blob,release=false){
    const audio=this.$("soundtrack");
    if(this.audioUrl)URL.revokeObjectURL(this.audioUrl);
    if(!blob||release)this.$("audioFile").value="";
    this.audioUrl=blob?URL.createObjectURL(blob):null;
    this.releaseAudio=release;
    if(blob)audio.src=this.audioUrl;
    else audio.removeAttribute("src");
    audio.load();
    this.$("clearAudio").hidden=!blob;
    this.$("audioSource").textContent=release?"Verified soundtrack for "+this.archivePreview.name+" revision "+this.archivePreview.revision+
      (this.comparisonPreview?" · primary season supplies the clock":""):
      blob?"Local file · release checksum unverified":"Silent preview";
  }
  async loadBundledAudio(){
    const archive=this.archivePreview,expected=this.audioManifest;
    if(!archive||!expected||this.profileBusy||this.audioBusy)return;
    this.reset();
    this.setAudio(null);
    const generation=this.generation,button=this.$("bundledAudio");
    this.audioBusy=button.disabled=true;
    try{
      if(!Number.isSafeInteger(expected.bytes)||expected.bytes<1||expected.bytes>16*1024*1024||
         !/^[a-f0-9]{64}$/.test(expected.sha256))throw Error("Invalid release soundtrack metadata");
      const chunks=[];
      for(let offset=0;offset<expected.bytes;){
        this.$("audioSource").textContent="Loading soundtrack · "+Math.floor(offset*100/expected.bytes)+"%";
        const part=await this._hass.callWS({type:"twinkly_area_state/orchestra_seasons",
          action:"soundtrack",name:archive.name,revision:archive.revision,offset});
        if(this.generation!==generation||archive!==this.archivePreview)return;
        if(part.season_name!==archive.name||part.season_revision!==archive.revision||
           part.sha256!==expected.sha256||part.bytes!==expected.bytes||part.offset!==offset)
          throw Error("Soundtrack does not match the selected revision");
        const bytes=Uint8Array.from(atob(part.data),c=>c.charCodeAt(0));
        if(bytes.length!==Math.min(384*1024,expected.bytes-offset))throw Error("Incomplete soundtrack chunk");
        chunks.push(bytes);offset+=bytes.length;
      }
      this.setAudio(new Blob(chunks,{type:"audio/mpeg"}),true);
    }catch(e){
      if(generation===this.generation)this.$("audioSource").textContent="Silent preview · "+(e.message||String(e));
    }finally{
      this.audioBusy=button.disabled=false;
      if(generation!==this.generation&&!this.audioUrl)this.$("audioSource").textContent="Silent preview";
    }
  }
  updateOutputFields(){
    this.$("outputFields").hidden=!this.$("lockOutput").checked;
    this.$("houseLevelField").hidden=!this.$("outputHouse").checked;
    this.$("offsetField").hidden=this.$("volumeField").hidden=!this.$("outputAudio").checked;
  }
  readOutput(){
    if(!this.$("lockOutput")?.checked)return null;
    const number=id=>{
      const field=this.$(id);
      if(!field.value||!field.checkValidity())throw Error("Check the rehearsal settings and permitted ranges");
      return Number(field.value);
    };
    const output={brightness_pct:number("outputLevel"),audio:this.$("outputAudio").checked,
      symphony_house:this.$("outputHouse").checked};
    if(output.symphony_house)output.house_brightness_pct=number("houseLevel");
    if(output.audio){output.volume=number("outputVolume")/100;output.offset_ms=number("outputOffset");}
    return output;
  }
  describeOutput(p){
    return p?"Twinkly "+p.brightness_pct+"% · "+(p.symphony_house?"house "+p.house_brightness_pct+"%":"house off")+
      " · "+(p.audio?"soundtrack at "+Math.round(p.volume*100)+"% volume, offset "+p.offset_ms+" ms":"silent"):
      "Flexible settings within rehearsal limits";
  }
  showOutput(profile,edit=false){
    const panel=this.$("outputSummary"),p=profile?.output_profile;
    this.selectedOutput=p;
    if(this.$("matchLevels"))this.$("matchLevels").hidden=!p;
    if(!panel)return;
    panel.textContent=profile?(profile.reviewed?"Reviewed":"Draft")+" · "+
      (profile.show_revision?.score_version||"Unpinned score")+" · "+this.describeOutput(p):"";
    if(!edit)return;
    this.$("lockOutput").checked=!!p;
    this.$("outputLevel").value=p?.brightness_pct??2;
    this.$("outputHouse").checked=!!p?.symphony_house;
    this.$("houseLevel").value=p?.house_brightness_pct??10;
    this.$("outputAudio").checked=!!p?.audio;
    this.$("outputVolume").value=p?.audio?Math.round(p.volume*100):5;
    this.$("outputOffset").value=p?.offset_ms??0;
    this.updateOutputFields();
  }
  pause(keepAdapter=false){
    this.$("soundtrack")?.pause();this.running=false;this.loading=false;this.generation++;
    if(!keepAdapter){this.adapter?.clear();this.adapter=null;}
    this.cache.clear();cancelAnimationFrame(this.raf);
  }
  clearCanvases(){
    const main=this.shadowRoot.querySelector("canvas"),second=this.$("comparisonCanvas");
    for(const canvas of [main,second])if(canvas)canvas.getContext("2d").clearRect(0,0,canvas.width,canvas.height);
  }
  finish(seconds=240){
    // Match the soundtrack duration tolerance used by Play, but never describe
    // an unexpectedly truncated file as a completed four-minute rehearsal.
    const complete=Number.isFinite(seconds)&&seconds>=239.85;
    const elapsed=Number.isFinite(seconds)?Math.max(0,Math.min(240,seconds)):0;
    this.position=complete?3599:Math.floor(elapsed*15+1e-9);
    this.$("seek").value=this.position;this.drawHouse(240);this.pause();
    this.clearCanvases();
    this.$("scene").textContent=complete?"240.0 s · Symphony finished":elapsed.toFixed(1)+" s · Soundtrack ended early";
    if(!complete)this.status("Soundtrack ended before the 240-second score completed. Select the complete four-minute soundtrack.");
  }
  reset(){
    this.pause();this.cache.clear();this.position=0;this.$("seek").value=0;if(this.audioUrl)this.$("soundtrack").currentTime=0;
    this.clearCanvases();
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
  setArchiveMode(archive,comparison=null,profile=null){
    if(this.releaseAudio)this.setAudio(null);
    this.audioManifest=archive&&profile?.bundled_audio?profile.show_revision?.soundtrack:null;
    if(this.$("bundledAudio"))this.$("bundledAudio").hidden=!this.audioManifest;
    if(this.$("outputEditor"))this.$("outputEditor").hidden=!!archive;
    if(this.$("mapChanges"))this.$("mapChanges").hidden=true;
    if(this.$("acts"))this.$("acts").replaceChildren();
    this.showOutput(profile);
    this.archivePreview=archive;
    this.comparisonPreview=comparison;
    this.comparisonSplit=null;
    const source=this.$("previewSource");
    if(source)source.textContent=comparison
      ?"Preview source: two saved seasons · same timeline and brightness · independently fitted (not a common scale)"
      :archive?"Preview source: saved "+archive.name+" · revision "+archive.revision+" · historical maps only"
      :"Preview source: current maps and assignments";
    const label=profile=>profile.name+" · revision "+profile.revision;
    const first=this.$("primaryCaption"),second=this.$("comparisonCaption");
    if(first)first.textContent=archive?label(archive):"Mapped Symphony LEDs";
    if(second)second.textContent=comparison?label(comparison):"";
    const view=this.$("comparisonView"),canvases=this.$("previewCanvases");
    if(view)view.hidden=!comparison;
    if(canvases)canvases.style.gridTemplateColumns=comparison?"":"1fr";
    const rolePanel=this.$("roles");
    if(rolePanel)rolePanel.hidden=!!archive;
    for(const id of ["save","forget","saveProfile","reviewProfile","activateProfile"]){
      const button=this.$(id);
      if(button)button.disabled=!!archive;
    }
  }
  showAssessment(report){
    const names={matches_reviewed:"Saved mapping matches",needs_review:"Draft needs visual review",
      changed:"Mapping changed",blocked:"Blocked"};
    const states={mapped:"mapped",missing:"required assignment missing",optional_unassigned:"optional; not assigned",
      fixture_missing:"fixture missing",map_missing:"2D map missing or incomplete",overlap:"overlapping fixture selection"};
    const comparison=value=>value===true?"matches":value===false?"changed or unverified":"not checked";
    const lines=[
      report.name+" · revision "+report.revision+(report.active?" · active":" · inactive"),
      names[report.status]||"Assessment incomplete",
      "Geometry: "+comparison(report.geometry_matches)+" · Physical binding: "+comparison(report.physical_matches),
      ...(report.revision_status?["Show revision: "+(report.revision_status==="current"?"matches pinned release":report.revision_status==="unpinned"?"unpinned; save and review a new draft":"changed; new draft required for live use")]:[]),
      ...(report.preview_status==="historical"?["Archived preview: matching historical renderer available"]:report.preview_status==="unavailable"?["Archived preview: no matching bundled renderer"]:[]),
      ...(Number.isFinite(report.mapped_leds)?["Unique mapped LEDs: "+report.mapped_leds]:[]),
      ...(report.message?[report.message]:[]),
      ...(report.roles||[]).map(r=>r.role.replaceAll("_"," ")+": "+(r.fixture||"unassigned")+
        " · "+(states[r.status]||r.status)+(Number.isFinite(r.leds)?" · "+r.leds+" LEDs":"")),
      "Read-only assessment of saved assignments and loaded maps; no physical review or activation."
    ];
    this.$("seasonAssessment").textContent=lines.join("\n");
  }
  archiveSelection(data,name,revisionText){
    const latest=Object.hasOwn(data.profiles,name)?data.profiles[name]:null;
    if(!revisionText)return latest;
    const revision=Number(revisionText);
    if(!/^\d+$/.test(revisionText)||!Number.isSafeInteger(revision)||revision<1)
      throw Error("Enter a positive whole revision number");
    if(latest?.revision===revision)return latest;
    const history=Object.hasOwn(data.history||{},name)?data.history[name]:[];
    const saved=history.find(profile=>profile.revision===revision);
    if(!saved)throw Error("Saved revision not available: "+name+" revision "+revision);
    return saved;
  }
  async profileAction(action){
    if(this.profileBusy)return;
    this.profileBusy=true;
    this.pause();
    try{
      const type="twinkly_area_state/orchestra_seasons";
      const name=this.$("season").value.trim();
      const compareName=this.$("compareSeason")?.value?.trim()||"";
      const previewRevision=this.$("previewRevision")?.value?.trim()||"";
      const compareRevision=this.$("compareRevision")?.value?.trim()||"";
      const previewSelectionUnchanged=()=>this.$("season").value.trim()===name&&
        (this.$("previewRevision")?.value?.trim()||"")===previewRevision;
      this.$("seasonAssessment").textContent="";
      const data=await this._hass.callWS({type,action:"list"});
      const existing=Object.hasOwn(data.profiles,name)?data.profiles[name]:null;
      if(action==="list"){
        const releaseLabel=p=>p.preview_status==="historical"?", historical renderer available":
          p.revision_status==="changed"?", show changed":p.revision_status==="unpinned"?", show unpinned":"";
        const retained=Object.entries(data.history||{}).flatMap(([key,items])=>items.map(p=>
          key+" rev "+p.revision+" ("+(p.reviewed?"reviewed":"draft")+
          (p.archive_available?", maps archived":", no saved maps")+
          releaseLabel(p)+")"));
        this.status((Object.entries(data.profiles).map(([key,p])=>key+" (rev "+p.revision+", "+(p.reviewed?"reviewed":"draft")+(p.archive_available?", maps archived":"")+releaseLabel(p)+")").join(", ")||"No saved profiles")+" · Active: "+(data.active||"none")+(retained.length?" · Earlier revisions: "+retained.join(", "):""));return;
      }
      if(!name)throw Error("Enter a season profile name");
      if(action==="archive"){
        if(!existing)throw Error("Unknown profile");
        const result=await this._hass.callWS({type,action:"archive",name,revision:existing.revision});
        this.status(result.archive_available?"Saved geometry available for "+name+" revision "+result.revision:"Archive unavailable");
        return;
      }
      if(action==="compare"){
        if(!compareName)throw Error("Select two different saved seasons or revisions");
        const selected=this.archiveSelection(data,name,previewRevision);
        const other=this.archiveSelection(data,compareName,compareRevision);
        if(name===compareName&&selected?.revision===other?.revision)
          throw Error("Select two different saved seasons or revisions");
        if(!selected?.archive_available||!other?.archive_available)
          throw Error("Archive both saved seasons before comparing");
        if(selected.preview_status==="unavailable"||other.preview_status==="unavailable")
          throw Error("A selected revision has no matching bundled renderer");
        if(!previewSelectionUnchanged()||this.$("compareSeason").value.trim()!==compareName||
          (this.$("compareRevision")?.value?.trim()||"")!==compareRevision)return;
        this.reset();
        this.setArchiveMode({name,revision:selected.revision},{name:compareName,revision:other.revision},selected);
        if(this.$("outputSummary"))this.$("outputSummary").textContent+=" · Comparison — "+this.describeOutput(other.output_profile);
        this.status("Saved revisions selected. Play or seek to compare both on the same timeline.");
        return;
      }
      if(action==="preview"){
        const selected=this.archiveSelection(data,name,previewRevision);
        if(!selected?.archive_available)throw Error("Archive the matching saved maps before previewing");
        if(selected.preview_status==="unavailable")throw Error("No matching bundled renderer for this revision");
        if(!previewSelectionUnchanged())return;
        this.reset();
        this.setArchiveMode({name,revision:selected.revision},null,selected);
        this.status("Saved maps selected. Press Play or seek to rehearse; no physical output.");
        return;
      }
      if(action==="assess"){
        if(!existing)throw Error("Unknown profile");
        const report=await this._hass.callWS({type,action:"assess",name,revision:existing.revision});
        if(this.$("season").value.trim()!==name)return;
        this.showAssessment(report);
        this.status("Assessment complete. No profile or device settings changed.");
        return;
      }
      if(action==="load"){
        if(!existing)throw Error("Unknown profile");
        if(this.$("season").value.trim()!==name)throw Error("Profile selection changed; load again");
        this.reset();
        this.setArchiveMode(null);
        this.showOutput(existing,true);
        const missing=[];
        for(const role of roles){
          const value=existing.roles[role]||"";
          this.selects[role].value=value;
          if(value&&!this.selects[role].value)missing.push(role.replaceAll("_"," ")+": "+value);
        }
        this.loadedProfile={name,revision:existing.revision};
        this.status("Loaded "+name+" revision "+existing.revision+"; check all assignments."+
          (missing.length?" Missing fixtures — "+missing.join("; "):""));
        return;
      }
      if(this.archivePreview)throw Error("Load current maps before saving, reviewing or activating a season");
      if(existing&&(this.loadedProfile?.name!==name||this.loadedProfile.revision!==existing.revision))
        throw Error("Load current profile first to avoid overwriting a newer revision");
      const bindings={};
      for(const role of roles)if(this.selects[role].value)bindings[role]=this.selects[role].value;
      const output=this.readOutput();
      if(action!=="save"){
        if(!existing)throw Error("Save a draft first");
        if(roles.some(role=>(bindings[role]||"")!==(existing.roles[role]||"")))
          throw Error("Save changed assignments before review or activation");
        const saved=existing.output_profile||null;
        if(!!output!==!!saved||output&&([...Object.keys(output),...Object.keys(saved)].some(k=>output[k]!==saved[k])))
          throw Error("Save changed rehearsal settings as a new draft before review or activation");
        if(existing.revision_status==="changed"||existing.revision_status==="unpinned")
          throw Error("Save a new draft with the current release before review or activation");
        const release=existing.show_revision;
        const details=name+" revision "+existing.revision+" · "+(release?.score_version||"")+"\n"+
          (release?.soundtrack?.sha256?"Soundtrack SHA-256 "+release.soundtrack.sha256+"\n":"")+
          this.describeOutput(output)+"\n";
        if(!window.confirm(details+(action==="review"?"Confirm you have reviewed this release, the map, orientation, assignments and rehearsal settings.":"Activate this reviewed profile for future orchestral playback?")))return;
      }
      if(this.$("season").value.trim()!==name)throw Error("Profile selection changed; try again");
      if(action==="save"&&data.active===name&&!window.confirm("Saving this active season will deactivate it until it is reviewed and activated again. Its previous revision will be retained for preview. Use a new name to keep the working season active. Continue?"))return;
      if(action==="save"&&data.active!==name&&existing?.archive_available&&!window.confirm("Saving creates a new draft; the previous revision will be retained for preview only. Continue?"))return;
      const msg={type,action,name,revision:existing?.revision??null};
      if(action==="save")msg.roles=bindings;
      if(output&&(action==="save"||action==="review"))msg.output_profile=output;
      const result=await this._hass.callWS(msg);
      if(this.$("season").value.trim()!==name){this.status("Updated "+name+". Load your selected profile to continue.");return;}
      this.showOutput(result);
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
    this.reset();this.setArchiveMode(null);const generation=this.generation;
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
    const brightness=Number(this.$("brightness").value)/100;
    if(this.comparisonPreview){
      if(typeof globalThis.SymphonyComparisonAdapter!=="function")throw Error("Update the Symphony frame adapter dashboard resource");
      this.adapter=new globalThis.SymphonyComparisonAdapter(this._hass,this.archivePreview,this.comparisonPreview,brightness);
      return this.adapter;
    }
    const bindings={};
    if(!this.archivePreview){
      for(const role of roles){
        const value=this.selects[role].value;
        if(value)bindings[role]=value;
        else if(!optional.has(role))throw Error("Assign "+role+" before playback");
      }
    }
    this.adapter=new globalThis.SymphonyFrameAdapter(this._hass,bindings,brightness,this.archivePreview||null);
    return this.adapter;
  }
  async fetchFrame(index,generation){
    const adapter=this.getAdapter(),frame=await adapter.frame(index/15);
    if(generation!==this.generation||adapter!==this.adapter||!frame)return;
    this.houseTimeline=adapter.houseTimeline;
    this.points=adapter.points;this.acts=adapter.acts||[];this.countdown=adapter.countdown||[];
    this.comparisonSplit=adapter.split??null;
    if(this.comparisonPreview&&adapter.changes&&this.$("mapChanges")?.hidden){
      this.$("mapChanges").hidden=false;
      this.$("changeCount").textContent="Changed role assignments or maps · "+adapter.changes.length;
      this.$("changeList").textContent=adapter.changes.join("\n")||"All saved assignments and ordered coordinates match.";
    }
    this.cacheFrame(index,frame,adapter);
    if(!this.$("acts").options.length)for(const [at,name] of this.acts)this.$("acts").add(new Option(name,at));
    const count=this.comparisonSplit===null?this.points.length+" LEDs":
      this.comparisonSplit+" / "+(this.points.length-this.comparisonSplit)+" LEDs";
    this.status(adapter.fidelity+" · "+count);
  }
  cacheFrame(index,frame,adapter){
    this.cache.clear();
    this.cache.set(index,adapter.leaves.map(({key})=>String.fromCharCode(...frame[key].attributes.symphony_rgb)).join(""));
  }
  drawHouse(seconds){
    const host=this.$("housePreview");
    if(!host)return;
    const scene=globalThis.SymphonyFrameAdapter.houseScene(this.houseTimeline||[],seconds);
    const level=Math.max(0,Math.min(100,Number(this.$("housePreviewLevel")?.value??100)));
    for(const key of Object.keys(scene))if(scene[key]){
      scene[key][3]=Math.round(scene[key][3]*level/100);
      if(!scene[key][3])scene[key]=null;
    }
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
  drawLayout(c,points,frame){
    if(!c||!points.length)return;
    const ctx=c.getContext("2d");
    const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
    const loX=Math.min(...xs),hiX=Math.max(...xs),loY=Math.min(...ys),hiY=Math.max(...ys);
    const scale=Math.min((c.width-24)/Math.max(1e-9,hiX-loX),(c.height-24)/Math.max(1e-9,hiY-loY));
    ctx.fillStyle="#080c13";ctx.fillRect(0,0,c.width,c.height);
    points.forEach((p,i)=>{
      const r=frame.charCodeAt(i*3),g=frame.charCodeAt(i*3+1),b=frame.charCodeAt(i*3+2);
      ctx.fillStyle=(r||g||b)?`rgb(${r},${g},${b})`:"#20262e";
      ctx.beginPath();ctx.arc(c.width/2+(p[0]-(hiX+loX)/2)*scale,c.height/2-(p[1]-(hiY+loY)/2)*scale,2,0,Math.PI*2);ctx.fill();
    });
  }
  draw(index){
    const frame=this.cache.get(index);if(!frame||!this.points?.length)return;
    const c=this.shadowRoot.querySelector("canvas");
    if(this.comparisonPreview){
      const split=this.comparisonSplit;
      if(!Number.isInteger(split)||split<1||split>=this.points.length)return;
      this.drawLayout(c,this.points.slice(0,split),frame.slice(0,split*3));
      this.drawLayout(this.$("comparisonCanvas"),this.points.slice(split),frame.slice(split*3));
    }else this.drawLayout(c,this.points,frame);
    const t=index*1000/15;
    this.drawHouse(t/1000);
    const act=[...this.acts].reverse().find(([at])=>at<=t);
    if(act)this.$("acts").value=String(act[0]);
    const digit=this.countdown.find(([at])=>at<=t&&t<at+1000);
    this.$("scene").textContent=(t/1000).toFixed(2)+" s · Frame "+index+" · "+(act?.[1]||"")+(digit?" · Countdown: "+digit[1]:"");
    this.$("seek").value=index;
  }
  async seek(index){
    if(this.profileBusy)return;
    this.pause(true);this.position=index;const generation=this.generation;
    try{await this.fetchFrame(index,generation);if(generation===this.generation){this.position=index;if(this.audioUrl)this.$("soundtrack").currentTime=index/15;this.draw(index);}}
    catch(e){if(generation===this.generation)this.status(e.message||String(e));}
  }
  range(){
    if(!this.$("loop")?.checked)return null;
    const start=this.$("loopStart").valueAsNumber,end=this.$("loopEnd").valueAsNumber;
    if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end>240||start>=end)
      throw Error("Choose a repeat range in whole seconds from 0 to 240, with the end after the start.");
    return {start:start*15,end:end*15};
  }
  restartRange(){
    this.pause(true);
    this.position=this.repeat.start;
    return this.play();
  }
  async play(){
    if(this.running||this.loading||this.profileBusy||this.audioBusy)return;
    const generation=this.generation;this.loading=true;
    try{
      this.repeat=this.range();
      this.rate=Number(this.$("speed")?.value||1);
      if(this.repeat){
        if(this.position<this.repeat.start||this.position>=this.repeat.end)this.position=this.repeat.start;
      }else if(this.position>=3599)this.position=0;
      await this.getAdapter().prime(this.position/15);
      if(generation!==this.generation)return;
      await this.fetchFrame(this.position,generation);
      if(generation!==this.generation)return;
      if(this.audioUrl){
        const audio=this.$("soundtrack");
        if(!Number.isFinite(audio.duration)||Math.abs(audio.duration-240)>0.15)
          throw Error("Select the complete four-minute Symphony soundtrack");
        audio.playbackRate=this.rate;
        audio.currentTime=this.position/15;
        await audio.play();
        if(generation!==this.generation)return;
      }
      this.running=true;this.epoch=performance.now()-this.position*1000/(15*this.rate);
      this.tick(generation);
    }catch(e){if(generation===this.generation)this.status(e.message||String(e));}
    finally{if(generation===this.generation)this.loading=false;}
  }
  async tick(generation){
    if(!this.running||generation!==this.generation)return;
    const playhead=()=>Math.floor((this.audioUrl?this.$("soundtrack").currentTime:(performance.now()-this.epoch)*(this.rate||1)/1000)*15+1e-9);
    let i=playhead();
    if(this.repeat&&i>=this.repeat.end)return this.restartRange();
    if(i>=3600){this.finish();return;}
    this.drawHouse(i/15);
    try{
      if(!this.cache.has(i)){
        await this.fetchFrame(i,generation);
        if(!this.running||generation!==this.generation)return;
        const now=playhead();
        if(this.repeat&&now>=this.repeat.end)return this.restartRange();
        if(now>=3600){this.finish();return;}
        // Render the current buffered frame when loading spans several audio frames.
        // If it is not buffered yet, show completed work and catch up next tick.
        // Silent playback keeps its original monotonic epoch through the same delays.
        const current=this.adapter.cachedFrame(now/15);
        if(current){i=now;this.cacheFrame(i,current,this.adapter);}
      }
      this.position=i;this.draw(i);
      this.raf=requestAnimationFrame(()=>this.tick(generation));
    }catch(e){if(generation===this.generation){this.pause();this.status(e.message||String(e));}}
  }
}
if(!customElements.get("symphony-preview-card"))customElements.define("symphony-preview-card",SymphonyPreviewCard);
