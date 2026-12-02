/* Read-only instrument audition. No Home Assistant service calls. */
const PRESETS = {
  kick:"Bass drum",snare:"Snare",tom_high:"High tom",tom_low:"Low tom",
  cymbal:"Cymbal",sleigh:"Sleigh bells",strings:"Bowed strings",
  pluck:"Pizzicato strings",brass:"Brass section",piano:"Piano",chime:"Christmas chimes",baton:"Conductor's baton"
};
class OrchestraInstrumentCard extends HTMLElement {
  set hass(value) { this._hass = value; if (!this.shadowRoot) this.build(); }
  setConfig(config) { this.config = config || {}; }
  getCardSize() { return 6; }
  disconnectedCallback() { this.stop(); }
  build() {
    const root = this.attachShadow({mode:"open"});
    root.innerHTML = `<ha-card header="Instrument library">
    <style>
      .body{padding:16px;display:grid;gap:12px}
      .controls{display:flex;flex-wrap:wrap;gap:8px}
      label{display:grid;gap:4px}
      select,input,button{font:inherit;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:6px;padding:8px;max-width:100%}
      canvas{width:100%;height:280px;background:#090d14;border-radius:8px}
      .status{color:var(--secondary-text-color);font-size:13px}
    </style>
    <div class="body">
      <div class="status">Simulation only · no real lights or audio commands</div>
      <label>Performer<select id="fixture"></select></label>
      <label>Instrument<select id="preset"></select></label>
      <div id="description" class="status">Play a phrase to see this instrument's musical gesture.</div>
      <div class="controls">
        <label>Tempo (BPM)<input id="bpm" type="number" min="40" max="200" value="120"></label>
        <label>Brightness (%)<input id="level" type="number" min="0" max="100" value="50"></label>
      </div>
      <canvas width="800" height="420" aria-label="Mapped LED instrument preview"></canvas>
      <label>Position<input id="seek" type="range" min="0" max="1" value="0"></label>
      <div class="controls"><button id="load">Load performers</button><button id="play">Play phrase</button><button id="pause">Pause</button><button id="stop">Stop</button><label><span>Loop</span><input id="loop" type="checkbox"></label></div>
      <div id="status" class="status" role="status"></div>
    </div></ha-card>`;
    this.$ = id => root.getElementById(id);
    for (const [key,label] of Object.entries(PRESETS)) this.$("preset").add(new Option(label,key));
    this.$("load").onclick=()=>this.load();
    this.$("play").onclick=()=>this.play();
    this.$("pause").onclick=()=>this.pause();
    this.$("stop").onclick=()=>this.stop();
    this.$("seek").oninput=()=>this.seek();
    for(const key of ["fixture","preset","bpm","level"]) this.$(key).onchange=()=>this.stop();
    this.frames=new Map(); this.generation=0; this.position=0;
    this.load();
  }
  status(message){ if(this.$) this.$("status").textContent=message; }
  async load(){
    this.stop();
    const generation=this.generation;
    try {
      const data=await this._hass.callWS({type:"twinkly_area_state/show_preview",variant:"elf_chase_v3"});
      if(generation!==this.generation)return;
      const select=this.$("fixture");select.replaceChildren();
      const keys=[...new Set([...Object.keys(data.maps||{}),...Object.keys(data.aliases||{})])].sort();
      for(const key of keys)select.add(new Option(key.replace(/^light\.twinkly_/,"").replaceAll("_"," "),key));
      if(this.config?.fixture && keys.includes(this.config.fixture))select.value=this.config.fixture;
      this.status(keys.length+" mapped performers available");
    } catch(e){this.status(e.message||String(e));}
  }
  async chunk(index,generation){
    const start=Math.floor(index/30)*30;
    if(this.frames.has(index))return;
    const data=await this._hass.callWS({type:"twinkly_area_state/orchestra_audition",
      fixture:this.$("fixture").value,preset:this.$("preset").value,
      bpm:Number(this.$("bpm").value),brightness:Number(this.$("level").value)/100,
      start_frame:start,count:30});
    if(generation!==this.generation)return;
    this.points=data.points;this.duration=data.duration_ms;
    if(data.instrument)this.$("description").textContent=data.instrument.name+": "+data.instrument.visual;
    this.$("seek").max=Math.max(0,Math.ceil(this.duration*15/1000)-1);
    data.frames.forEach((frame,i)=>this.frames.set(start+i,atob(frame)));
    this.status(data.count+" mapped LEDs · "+data.fidelity);
  }
  draw(index){
    const frame=this.frames.get(index),points=this.points;
    if(!frame||!points)return;
    const canvas=this.shadowRoot.querySelector("canvas"),ctx=canvas.getContext("2d");
    ctx.fillStyle="#090d14";ctx.fillRect(0,0,canvas.width,canvas.height);
    const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
    const loX=Math.min(...xs),hiX=Math.max(...xs),loY=Math.min(...ys),hiY=Math.max(...ys);
    const scale=Math.min((canvas.width-24)/Math.max(1e-9,hiX-loX),(canvas.height-24)/Math.max(1e-9,hiY-loY));
    for(let i=0;i<points.length;i++){
      const x=canvas.width/2+(xs[i]-(hiX+loX)/2)*scale;
      const y=canvas.height/2-(ys[i]-(hiY+loY)/2)*scale;
      const r=frame.charCodeAt(i*3),g=frame.charCodeAt(i*3+1),b=frame.charCodeAt(i*3+2);
      ctx.fillStyle=(r||g||b)?`rgb(${r},${g},${b})`:"#242a32";
      ctx.beginPath();ctx.arc(x,y,2.8,0,Math.PI*2);ctx.fill();
    }
    this.$("seek").value=index;
  }
  async play(){
    if(this.running||this.loading)return;
    if(!this.$("fixture").value){this.status("Choose a performer first");return;}
    const generation=this.generation;
    this.loading=true;
    try{
      await this.chunk(this.position,generation);
      if(generation!==this.generation)return;
      this.running=true;this.epoch=performance.now()-this.position*1000/15;
      this.tick(generation);
    }catch(e){this.status(e.message||String(e));}
    finally{if(generation===this.generation)this.loading=false;}
  }
  async tick(generation){
    if(!this.running||generation!==this.generation)return;
    let i=Math.floor((performance.now()-this.epoch)*15/1000);
    const max=Number(this.$("seek").max);
    if(i>max){
      if(!this.$("loop").checked){this.pause();this.position=0;return;}
      this.epoch=performance.now();i=0;
    }
    try{
      if(!this.frames.has(i)){
        await this.chunk(i,generation);
        if(generation!==this.generation||!this.running)return;
        this.epoch=performance.now()-i*1000/15;
      }
      this.position=i;this.draw(i);
      this.raf=requestAnimationFrame(()=>this.tick(generation));
    }catch(e){this.pause();this.status(e.message||String(e));}
  }
  pause(){this.running=false;this.loading=false;this.generation++;cancelAnimationFrame(this.raf);}
  stop(){
    this.pause();this.position=0;this.frames?.clear();this.points=null;
    if(this.$){this.$("seek").value=0;const c=this.shadowRoot.querySelector("canvas");c.getContext("2d").clearRect(0,0,c.width,c.height);}
  }
  async seek(){
    this.pause();const generation=this.generation;const i=Number(this.$("seek").value);
    try{await this.chunk(i,generation);if(generation===this.generation){this.position=i;this.draw(i);}}
    catch(e){this.status(e.message||String(e));}
  }
}
if(!customElements.get("orchestra-instrument-card"))customElements.define("orchestra-instrument-card",OrchestraInstrumentCard);

