class TwinklyDisplaySettingsCard extends HTMLElement {
  setConfig(config) {
    if (!config.entity) throw new Error("Display entity required");
    this.config = config;
    this.attachShadowOnce();
  }
  attachShadowOnce() {
    if (!this.shadowRoot) this.attachShadow({mode:"open"});
  }
  set hass(hass) {
    this._hass = hass;
    if (!this.config) return;
    const status = hass.states[this.config.status_entity || "sensor.twinkly_area_manager_display_status"];
    const display = status?.attributes?.displays?.[this.config.entity];
    this.display = display;
    if (!display) {
      if (!this.dirty) this.shadowRoot.innerHTML = "<ha-card><div style='padding:16px'>Display settings unavailable. Check group entity and integration.</div></ha-card>";
      return;
    }
    if (!this.dirty && !this.saving && JSON.stringify(display.profile) !== this.renderedProfile) this.render();
  }
  render() {
    const p = this.display.profile;
    this.renderedProfile = JSON.stringify(p);
    const root = this.shadowRoot;
    root.innerHTML = `<style>
      ha-card { padding: 16px; }
      h3 { margin: 0 0 12px; font-size: 18px; }
      h4 { margin: 16px 0 8px; }
      .fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(145px,1fr)); gap:12px; }
      label { display:flex; flex-direction:column; gap:5px; font-size:13px; }
      input, select { font:inherit; color:var(--primary-text-color); background:var(--secondary-background-color); border:1px solid var(--divider-color); border-radius:6px; padding:8px; min-width:0; box-sizing:border-box; }
      input[type=checkbox] { width:20px; height:20px; }
      select { width:100%; min-height:120px; }
      button { padding:9px 16px; margin:12px 8px 0 0; border:0; border-radius:6px; cursor:pointer; background:var(--primary-color); color:var(--text-primary-color,white); }
      button:disabled { opacity:.5; cursor:default; }
      .message { margin-top:10px; font-size:13px; }
      .hint { color:var(--secondary-text-color); font-size:12px; }
    </style><ha-card><h3></h3><form></form><div class="message" role="status" aria-live="polite"></div></ha-card>`;
    root.querySelector("h3").textContent = this.config.title || "Display configuration";
    const form = root.querySelector("form");
    const fields = {};
    const section = (name) => {
      const heading = document.createElement("h4"); heading.textContent = name; form.append(heading);
      const row = document.createElement("div"); row.className="fields"; form.append(row); return row;
    };
    const input = (row,key,title,type,min,max) => {
      if (!(key in p)) return;
      const label=document.createElement("label"); label.textContent=title;
      const el=document.createElement("input"); el.type=type; el.name=key;
      if(type==="checkbox") el.checked=p[key]; else el.value=p[key];
      if(min!==undefined) el.min=min; if(max!==undefined) el.max=max;
      el.required=type!=="checkbox"; label.append(el); row.append(label); fields[key]=el;
    };
    let row=section("General");
    input(row,"enabled","Automatic movie rotation","checkbox");
    input(row,"override_minutes","Manual brightness override (minutes)","number",0,1440);
    row=section("Morning brightness");
    input(row,"morning_start","Start time","time"); input(row,"morning_min","Starting brightness (%)","number",1,100);
    input(row,"morning_peak","Peak time","time"); input(row,"morning_max","Peak brightness (%)","number",1,100);
    row=section("Evening brightness");
    input(row,"evening_start","Start time","time"); input(row,"evening_max","Starting brightness (%)","number",1,100);
    input(row,"evening_end","End time","time"); input(row,"evening_min","Ending brightness (%)","number",1,100);
    row=section("Movie rotation and flourishes");
    input(row,"movie_seconds","Normal movie duration (seconds)","number",5,3600);
    input(row,"flourish_start","Flourishes allowed from","time"); input(row,"flourish_end","Flourishes allowed until","time");
    input(row,"flourish_brightness","Flourish brightness (%)","number",1,100);
    input(row,"flourish_seconds","Visitor/manual flourish duration (seconds)","number",5,3600);
    input(row,"flourish_movie_seconds","Flourish movie duration (seconds)","number",5,3600);
    input(row,"hourly_flourish","Hourly flourish enabled","checkbox");
    input(row,"hourly_seconds","Hourly flourish duration (seconds)","number",5,3600);
    row=section("Daylight protection");
    input(row,"daylight_enabled","Daylight protection enabled","checkbox");
    input(row,"daylight_sensor","Outdoor illuminance sensor","text");
    input(row,"daylight_lux","Daylight threshold (lux)","number",1,100000);
    input(row,"daylight_minutes","Sustained daylight/darkness (minutes)","number",1,60);
    row=section("Stored movie playlists");
    for(const [key,title] of [["movies","Normal movies"],["flourish_movies","Flourish movies"]]) {
      const label=document.createElement("label"); label.textContent=title;
      const select=document.createElement("select"); select.multiple=true; select.name=key;
      const names=[...new Set([...(p[key]||[]),...(this.display.available_movies||[])])];
      for(const name of names) {const option=document.createElement("option"); option.value=name; option.textContent=name; option.selected=(p[key]||[]).includes(name); select.append(option);}
      label.append(select); const hint=document.createElement("span");hint.className="hint";hint.textContent="Select multiple movies; none selected uses all available movies.";label.append(hint);row.append(label);fields[key]=select;
    }
    const save=document.createElement("button");save.type="submit";save.textContent="Save settings";save.disabled=true;form.append(save);
    const cancel=document.createElement("button");cancel.type="button";cancel.textContent="Discard changes";cancel.disabled=true;form.append(cancel);
    const message=root.querySelector(".message");
    form.addEventListener("input",()=>{this.dirty=true;save.disabled=false;cancel.disabled=false;message.textContent="Unsaved changes";});
    form.addEventListener("change",()=>{this.dirty=true;save.disabled=false;cancel.disabled=false;});
    cancel.onclick=()=>{this.dirty=false;this.render();};
    form.onsubmit=async(event)=>{
      event.preventDefault(); if(this.saving)return;
      const profile={};
      for(const [key,el] of Object.entries(fields)) {
        profile[key]=el.type==="checkbox"?el.checked:el.type==="number"?Number(el.value):el.multiple?[...el.selectedOptions].map(o=>o.value):el.value;
      }
      this.saving=true;save.disabled=true;cancel.disabled=true;
      try {
        await this._hass.callService("twinkly_area_state","configure_display",{entity_id:this.config.entity,profile});
        this.dirty=false;
        this.renderedProfile=JSON.stringify(profile);
        message.textContent="Settings saved.";
      } catch(error) {
        message.textContent="Unable to save: "+(error.message||String(error));
        save.disabled=false;cancel.disabled=false;
      } finally {this.saving=false;}
    };
  }
  getCardSize(){return 12;}
}
if(!customElements.get("twinkly-display-settings-card")) customElements.define("twinkly-display-settings-card",TwinklyDisplaySettingsCard);
