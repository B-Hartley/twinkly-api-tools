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
    this.entryStatus = status?.attributes;
    const display = this.entryStatus?.displays?.[this.config.entity];
    this.display = display;
    if (!display) {
      if (!this.dirty) this.shadowRoot.innerHTML = "<ha-card><div style='padding:16px'>Display settings unavailable. Check group entity and integration.</div></ha-card>";
      return;
    }
    if (!this.dirty && !this.saving && (JSON.stringify(display.profile) !== this.renderedProfile || !this.shadowRoot.querySelector("form"))) this.render();
    this.updateStatus();
  }
  updateStatus() {
    const d=this.display, p=d?.profile;
    const el=this.shadowRoot.querySelector(".live-status");
    if (!el || !p) return;
    const timing=d.active_schedule||p;
    const lux=this._hass.states[p.daylight_sensor]?.state ?? "unavailable";
    const on=this._hass.states[this.config.entity]?.state;
    el.textContent=`Display: ${on} · ${d.mode} · Outside: ${lux} lux (on below ${p.daylight_lux ?? "—"} / off at ${p.daylight_off_lux || p.daylight_lux || "—"})${p.daylight_enabled && d.daylight_blocked?" · Daylight blocked":""}\n${d.active_flourish ? d.active_flourish+" / "+d.active_palette : d.movie || "No movie"} · ${d.brightness_pct ?? "—"}% · Flourish remaining: ${d.flourish_remaining_seconds}s\nHourly flourish: ${p.hourly_flourish?"On":"Off"} · Allowed ${timing.flourish_start}–${timing.flourish_end}`;
    const override=this.shadowRoot.querySelector(".brightness-override");
    if(override){
      const remaining=Math.max(0,Number(d.override_remaining_seconds)||0);
      const scheduled=d.scheduled_brightness_pct;
      override.textContent=(p.enabled!==false&&d.within_display_hours===false
        ?"Outside display hours · scheduled off"
        :scheduled==null?"Scheduled brightness unavailable":"Scheduled brightness: "+scheduled+"%")+
        (remaining>0?" · Manual override: "+Math.ceil(remaining/60)+" min remaining":p.enabled===false?" · Automatic brightness disabled":" · Automatic brightness (no override)");
    }
    const schedule=this.shadowRoot.querySelector(".schedule-status");
    if(schedule){
      const kind={weekday:"Weekday",weekend:"Weekend",daily:"Daily"}[d.schedule_kind];
      schedule.textContent=kind&&timing.morning_start&&timing.evening_end
        ?kind+" schedule today · "+timing.morning_start+"–"+timing.evening_end:"";
    }
    const policy=this.shadowRoot.querySelector(".startup-policy");
    if(policy){
      // The persisted policy is independent of the current startup gate.
      // Older integrations expose the same flags within each saved profile.
      const saved=this.entryStatus?.startup_configuration;
      let configured;
      if(saved!=null){
        configured=saved[this.config.entity];
      }else if(d.profile_status==="invalid"||d.profile_status==="storage_unreadable"){
        configured=d.profile_status;
      }else if(p.enabled===false){
        configured="scheduling_disabled";
      }else if(p.enabled===true&&typeof p.auto_start==="boolean"){
        configured=p.auto_start?"automatic_start":"manual_start_only";
      }
      const labels={
        automatic_start:"Automatic startup enabled",
        manual_start_only:"Manual startup only — enable Automatic startup in General and save if wanted",
        scheduling_disabled:"Automatic scheduling disabled",
        invalid:"Saved configuration needs attention",
        storage_unreadable:"Saved configuration could not be read"
      };
      policy.textContent="Saved startup policy: "+(Object.hasOwn(labels,configured)?labels[configured]:"Not reported");
    }
    const startup=this.shadowRoot.querySelector(".startup-status");
    if(startup){
      const diagnostic=d.startup;
      const label=diagnostic?.source==="daylight_resume"?"Daylight resume":"Automatic startup";
      const reasons={
        unloading:"suspended: integration unload incomplete",
        profile_invalid:"suspended: saved profile needs attention",
        disabled:"disabled", rescan_required:"suspended: controller rescan required",
        external_control:"suspended: controller ownership released",
        uncertain_state:"suspended: controller state uncertain; resolve or switch off explicitly",
        reloading:"suspended: integration reloading", maintenance:"suspended: maintenance active",
        mapping:"suspended: mapping active", show_error:"suspended: show cleanup needs attention",
        show_busy:"waiting for show to finish", realtime_control:"waiting for realtime control to finish",
        already_playing:"display already playing", recovery_pending:"waiting for playback recovery",
        shutdown_pending:"waiting for pending shutdown to complete",
        storage_unavailable:"suspended: manual Off storage unavailable",
        manual_off:"paused today by manual Off", outside_hours:"outside display hours",
        sensor_unavailable:"waiting: daylight sensor unavailable",
        too_bright:"waiting: outside light is above the switch-on threshold",
        daylight_blocked:"waiting for daylight confirmation or minimum off time",
        confirming_darkness:"confirming darkness ("+Math.ceil((diagnostic?.darkness_remaining_seconds||0)/60)+" min remaining)",
        retry_wait:"waiting to retry ("+(diagnostic?.retry_seconds||0)+"s)",
        no_movies:"waiting: no permitted stored movie available",
        ready_for_preflight:"eligible; waiting for controller mode check"
      };
      startup.textContent=diagnostic&&reasons[diagnostic.reason]
        ?label+": "+reasons[diagnostic.reason]
        :!p.auto_start||p.enabled===false?"Automatic startup disabled"
        :d.startup_storage_status!=="ok"?"Automatic startup suspended: manual Off storage unavailable"
        :d.manual_off_today?"Automatic startup paused today by manual Off"
        :d.within_display_hours===false?"Automatic startup enabled · outside display hours"
        :"Automatic startup enabled · waits for eligible darkness";
    }
    const activation=this.shadowRoot.querySelector(".last-automatic-activation");
    if(activation){
      const event=d.startup?.last_automatic_activation;
      const labels={automatic:"scheduled start",daylight_resume:"daylight resume"};
      const completed=typeof event?.completed_at==="string"?Date.parse(event.completed_at):NaN;
      activation.textContent=event&&Object.hasOwn(labels,event.source)&&Number.isFinite(completed)
        ?"Last automatic activation since reload: "+labels[event.source]+" · "+new Date(completed).toLocaleString()+
          (typeof event.movie==="string"&&event.movie?" · "+event.movie:"")
        :"";
    }
    // This is a saved-settings warning, not a command or a claim that daylight
    // permits startup. An intentional manual Off or pending resume is not a fault.
    const startupWarning=this.shadowRoot.querySelector(".startup-warning");
    if(startupWarning){
      const needsAttention=p.enabled===true&&p.auto_start===false&&
        d.within_display_hours===true&&on==="off"&&!d.manual_off_today&&
        d.startup?.source!=="daylight_resume"&&!this.entryStatus?.unloading&&
        (!d.profile_status||d.profile_status==="ok");
      startupWarning.textContent=needsAttention
        ?"Display is off during scheduled hours and automatic startup is disabled. Enable Automatic startup in General and save to allow startup when eligible."
        :"";
    }
    const playback=this.shadowRoot.querySelector(".playback-status");
    if(playback){
      const diagnostic=d.playback;
      const modes={
        rescan_required:"Controller topology changed; rescan required",
        external_control:"Controller ownership released; external control",
        uncertain:"Controller playback uncertain",
        flourish:"Flourish tracked",
        realtime:"Realtime output tracked",
        native_movie:"Native movie tracked",
        untracked:"No playback tracked"
      };
      const transitions={
        flourish_shutdown:"Finishing flourish shutdown",
        flourish_restore:"Restoring previous movie",
        flourish_restore_paused:"Movie restoration paused while scheduling is disabled",
        window_shutdown:"Completing scheduled switch-off",
        daylight_shutdown:"Completing daylight switch-off",
        daylight_resume:"Waiting to resume daylight-suspended movie"
      };
      const lines=diagnostic&&modes[diagnostic.tracked_mode]
        ?["Playback: "+modes[diagnostic.tracked_mode]]:[];
      const transition=transitions[diagnostic?.pending_transition];
      if(transition) lines.push(transition);
      const retry=Math.max(0,Math.ceil(Number(diagnostic?.retry_seconds)||0));
      if(retry>0) lines.push("Retry in "+retry+"s");
      playback.textContent=lines.join(" · ");
    }
    const warning=this.shadowRoot.querySelector(".profile-warning");
    if(warning){
      warning.textContent=this.entryStatus?.unloading
        ?"Integration unload incomplete. Resolve the cleanup issue and retry reload. "+
          (this.entryStatus.unload_errors||[]).join(" · ")
        :d.profile_status==="storage_unreadable"
        ?"Automatic scheduling suspended: profile storage could not be read. Restore the saved profiles and reload before saving."
        :d.profile_status==="invalid"
          ?"Automatic scheduling suspended: saved settings are invalid. Review and save this display's settings to repair them."
          :"";
    }
    const recovery=this.shadowRoot.querySelector(".recovery-status");
    if(recovery){
      // Entry-wide policy, not a per-group controller heartbeat.
      const r=this.entryStatus?.recovery;
      const gates={
        closed:"recovery closed",
        reload_in_progress:"reload in progress",
        scheduler_suspended:"scheduler suspended",
        manual_hold_storage:"manual Off storage needs attention",
        show_or_house_activity:"show or house activity",
        soak_activity:"network soak active",
        visitor_activity:"visitor activity",
        maintenance:"maintenance in progress",
        controller_io:"controller communication in progress",
        stream_or_group_error:"active stream or group error",
        display_transition_or_override:"pending display transition or override",
        invalid_cooldown:"invalid reload cooldown",
        reload_cooldown:"reload cooldown"
      };
      const lines=[];
      if(r&&Object.hasOwn(r,"reload_blocker")){
        const blocker=r.reload_blocker;
        lines.push(blocker===null?"No reload safety gate active":
          "Reload deferred: "+(Object.hasOwn(gates,blocker)?gates[blocker]:"unrecognised safety gate"));
        if(r.transport_failure_threshold_met===true)lines.push("Transport failure threshold reached");
        else if(r.transport_failure_threshold_met===false)lines.push("Transport failure threshold not reached");
        if(Number.isFinite(r.cooldown_remaining_seconds)&&r.cooldown_remaining_seconds>0)
          lines.push("Cooldown: "+Math.ceil(r.cooldown_remaining_seconds/60)+" min");
        if(Number.isInteger(r.discovery_probe_candidates)&&r.discovery_probe_candidates>=0)
          lines.push("Rediscovery candidates: "+r.discovery_probe_candidates);
      }
      if(r?.storage_error===true)lines.push("Recovery storage needs attention");
      recovery.textContent=lines.length?"Integration recovery: "+lines.join(" · "):"";
    }
    this.updateResumeButton();
    const health=this.shadowRoot.querySelector(".controller-health");
    if(health){
      const records=d.controller_health||[];
      const degraded=records.filter(r=>r.status==="degraded").length;
      const observed=records.filter(r=>r.status!=="unobserved").length;
      health.querySelector("summary").textContent="Controller health: "+degraded+" degraded / "+observed+" observed / "+records.length+" total";
      const body=health.querySelector(".health-rows");
      body.replaceChildren();
      for(const r of records){
        const row=document.createElement("div");
        row.textContent=r.name+" · "+r.status+(r.last_response_ms!=null?" · "+r.last_response_ms+" ms last / "+r.average_response_ms+" ms average":"")+(r.transport_failures!=null?" · "+r.transport_failures+" failures ("+r.consecutive_failures+" consecutive)":"")+(r.last_success!=null?" · last success "+new Date(r.last_success*1000).toLocaleString():"");
        if(r.status==="degraded")row.style.color="var(--error-color)";
        body.append(row);
      }
    }
    const note=this.shadowRoot.querySelector(".flourish-hours");
    if(note) note.textContent=d.flourish_allowed_now?"Within flourish hours.":"Outside flourish hours — available "+timing.flourish_start+"–"+timing.flourish_end+".";
  }
  updateResumeButton() {
    const button=this.shadowRoot.querySelector(".resume-brightness");
    if(!button)return;
    const available=!!this._hass.services?.twinkly_area_state?.clear_brightness_override;
    button.disabled=this.resumingBrightness||!available||!(Number(this.display?.override_remaining_seconds)>0);
    button.title=available?"Clear the temporary override without restarting the display":"Update Area Manager to enable this action";
  }
  async resumeBrightness() {
    if(this.resumingBrightness||!this._hass.services?.twinkly_area_state?.clear_brightness_override||
       !(Number(this.display?.override_remaining_seconds)>0))return;
    this.resumingBrightness=true;
    this.updateResumeButton();
    const message=()=>this.shadowRoot.querySelector(".brightness-message");
    try {
      await this._hass.callService("twinkly_area_state","clear_brightness_override",{entity_id:this.config.entity});
      if(message())message().textContent="Override cleared. Scheduled brightness resumes on the next eligible display update.";
    }catch(e){
      if(message())message().textContent="Unable to clear override: "+(e.message||String(e));
    }finally{
      this.resumingBrightness=false;
      this.updateResumeButton();
    }
  }
  stopPreview() {
    this.previewGeneration=(this.previewGeneration||0)+1;
    clearTimeout(this.previewTimer);
    this.previewTimer=null;
  }
  disconnectedCallback(){this.stopPreview();}
  buildPreview() {
    const panel=this.shadowRoot.querySelector(".preview");
    if(!panel)return;
    const d=this.display;
    const title=document.createElement("h4");title.textContent="Flourish simulator";panel.append(title);
    const hint=document.createElement("div");hint.className="hint";hint.textContent="Browser preview of the saved 2D LED map. Works outside display hours; never controls the physical lights.";panel.append(hint);
    const recapture=document.createElement("button");recapture.type="button";recapture.textContent="Recapture / update group map";
    recapture.disabled=!d.group_uid;panel.append(recapture);
    const captureStatus=document.createElement("div");captureStatus.className="hint";panel.append(captureStatus);
    recapture.onclick=async()=>{
      if(!d.group_uid||!window.confirm("Recapture this group's current 2D map? The previous archive will be retained. Stop the show and managed lighting first."))return;
      this.stopPreview();recapture.disabled=true;captureStatus.textContent="Capturing current group map...";
      try{
        await this._hass.callService("twinkly_area_state","capture_groups",{group_uid:d.group_uid,overwrite:true});
        captureStatus.textContent="Group map updated. Try Play preview.";
      }catch(e){captureStatus.textContent="Capture failed: "+(e.message||String(e));}
      finally{recapture.disabled=false;}
    };
    const controls=document.createElement("div");controls.className="fields";panel.append(controls);
    const select=(label,options)=>{
      const l=document.createElement("label");l.textContent=label;
      const el=document.createElement("select");el.style.minHeight="0";
      for(const name of options){const o=document.createElement("option");o.textContent=name;o.value=name;el.append(o);}
      l.append(el);controls.append(l);return el;
    };
    const names=d.available_flourishes||[],palettes=d.available_palettes||[];
    const effect=select("Preview flourish",["Random",...names]);
    const palette=select("Preview palette",["Random",...palettes]);
    const levelLabel=document.createElement("label");levelLabel.textContent="Preview brightness (%)";
    const level=document.createElement("input");level.type="number";level.min="1";level.max="100";level.value=d.profile.flourish_brightness||100;levelLabel.append(level);controls.append(levelLabel);
    const play=document.createElement("button");play.type="button";play.textContent="Play preview";panel.append(play);
    const stop=document.createElement("button");stop.type="button";stop.textContent="Stop preview";panel.append(stop);
    const canvas=document.createElement("canvas");canvas.width=800;canvas.height=400;canvas.style.cssText="width:100%;height:auto;background:#090d17;border-radius:8px;display:block;margin-top:10px";panel.append(canvas);
    const status=document.createElement("div");status.className="hint";status.setAttribute("role","status");panel.append(status);
    const context=canvas.getContext("2d");
    const clear=()=>{context.fillStyle="#090d17";context.fillRect(0,0,canvas.width,canvas.height);};
    clear();
    const pick=(options,previous)=>{const eligible=options.filter(x=>x!==previous);const list=eligible.length?eligible:options;return list[Math.floor(Math.random()*list.length)];};
    stop.onclick=()=>{this.stopPreview();clear();status.textContent="Preview stopped.";play.disabled=!names.length||!palettes.length;};
    play.disabled=!names.length||!palettes.length;
    play.onclick=async()=>{
      this.stopPreview();clear();
      const generation=this.previewGeneration;
      const name=effect.value==="Random"?pick(names,this.lastPreviewName):effect.value;
      const color=palette.value==="Random"?pick(palettes,this.lastPreviewPalette):palette.value;
      const brightness=Number(level.value);
      if(!Number.isInteger(brightness)||brightness<1||brightness>100){status.textContent="Enter brightness from 1 to 100.";return;}
      this.lastPreviewName=name;this.lastPreviewPalette=color;
      play.disabled=true;
      let start=0, duration=0, projected=null;
      const next=async()=>{
        if(generation!==this.previewGeneration||!this.isConnected)return;
        try{
          status.textContent=name+" · "+color+" · loading frames…";
          const data=await this._hass.callWS({type:"twinkly_area_state/flourish_preview",entity_id:this.config.entity,flourish:name,palette:color,brightness,start,count:10});
          if(generation!==this.previewGeneration||!this.isConnected)return;
          if(data.format!=="RGB"||data.fps!==10||data.start!==start||data.frames?.length!==10||!Array.isArray(data.points)||!data.points.length||data.points.length>6000||!data.points.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))||!Number.isInteger(data.duration)||data.duration<1||data.duration>30)throw Error("Invalid mapped preview response");
          duration=data.duration;
          if(!projected){
            const xs=data.points.map(p=>p[0]),ys=data.points.map(p=>p[1]);
            const left=Math.min(...xs),bottom=Math.min(...ys),right=Math.max(...xs),top=Math.max(...ys);
            const scale=Math.min((canvas.width-30)/Math.max(right-left,1e-6),(canvas.height-30)/Math.max(top-bottom,1e-6));
            projected=data.points.map(([x,y])=>[(canvas.width-(right-left)*scale)/2+(x-left)*scale,(canvas.height-(top-bottom)*scale)/2+(top-y)*scale]);
          }
          const frames=data.frames.map(encoded=>Uint8Array.from(atob(encoded),c=>c.charCodeAt(0)));
          if(frames.some(f=>f.length!==projected.length*3))throw Error("Invalid preview RGB frame");
          let i=0;
          const draw=()=>{
            if(generation!==this.previewGeneration||!this.isConnected)return;
            clear();
            const f=frames[i];
            for(let k=0;k<projected.length;k++){
              const [x,y]=projected[k],r=f[k*3],g=f[k*3+1],b=f[k*3+2];
              context.fillStyle=r||g||b?"rgb("+r+","+g+","+b+")":"#202635";
              context.fillRect(x-1.5,y-1.5,3,3);
            }
            status.textContent=name+" · "+color+" · "+((start+i)/10).toFixed(1)+" / "+duration+" s";
            i++;
            if(i<frames.length){this.previewTimer=setTimeout(draw,100);return;}
            start+=frames.length;
            if(start<duration*10)this.previewTimer=setTimeout(next,100);
            else{status.textContent=name+" · "+color+" · preview complete";play.disabled=false;}
          };
          draw();
        }catch(e){if(generation===this.previewGeneration){status.textContent="Preview unavailable: "+(e.message||String(e));play.disabled=false;}}
      };
      await next();
    };
  }
  fieldValue(el) {
    if(el.type==="checkbox")return el.checked;
    if(el.dataset?.inherit==="true"&&el.value==="")return null;
    if(el.type==="number")return Number(el.value);
    if(el.multiple)return [...el.selectedOptions].map(o=>o.value);
    return el.value;
  }
  profilePatch(values) {
    // Compare against the profile from which the form was built, not the
    // changing live sensor snapshot. Send only explicitly edited fields.
    const baseline=JSON.parse(this.renderedProfile||"{}");
    return Object.fromEntries(Object.entries(values).filter(([key,value])=>
      JSON.stringify(value)!==JSON.stringify(baseline[key])));
  }
  render() {
    this.stopPreview();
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
      .live-status { white-space:pre-line; padding:10px 0; line-height:1.6; }
      .message { margin-top:10px; font-size:13px; }
      .hint { color:var(--secondary-text-color); font-size:12px; }
    </style><ha-card><h3></h3><div class="live-status"></div><div class="playback-status hint"></div><div class="profile-warning" style="color:var(--error-color)" role="status"></div><div class="brightness-override hint"></div><div class="startup-policy" role="status"></div><div class="startup-status hint"></div><div class="last-automatic-activation hint"></div><div class="startup-warning" style="color:var(--warning-color,var(--error-color));font-weight:500" role="status"></div><div class="schedule-status hint"></div><div class="recovery-status hint" role="status"></div><button type="button" class="resume-brightness">Resume automatic brightness</button><div class="brightness-message hint" role="status" aria-live="polite"></div><details class="controller-health"><summary>Controller health</summary><div class="health-rows" style="font-size:12px;line-height:1.7"></div></details><div class="flourish-hours hint"></div><form></form><div class="preview"></div><div class="message" role="status" aria-live="polite"></div></ha-card>`;
    root.querySelector("h3").textContent = this.config.title || "Display configuration";
    root.querySelector(".resume-brightness").onclick=()=>this.resumeBrightness();
    const form = root.querySelector("form");
    const fields = {};
    const section = (name) => {
      const heading = document.createElement("h4"); heading.textContent = name; form.append(heading);
      const row = document.createElement("div"); row.className="fields"; form.append(row); return row;
    };
    const input = (row,key,title,type,min,max,inherit=false) => {
      if (!(key in p)) return;
      const label=document.createElement("label"); label.textContent=title;
      const el=document.createElement("input"); el.type=type; el.name=key;
      if(type==="checkbox") el.checked=p[key]; else el.value=p[key]??"";
      if(min!==undefined) el.min=min; if(max!==undefined) el.max=max;
      el.required=type!=="checkbox"&&!inherit;
      if(inherit)el.dataset.inherit="true";
      label.append(el);
      if(inherit){
        const hint=document.createElement("span");
        hint.className="hint";hint.textContent="Blank uses weekday setting";
        label.append(hint);
      }
      row.append(label); fields[key]=el;
    };
    let row=section("General");
    input(row,"enabled","Automatic movie rotation","checkbox");
    input(row,"auto_start","Automatic startup within display hours (manual Off pauses today)","checkbox");
    input(row,"override_minutes","Manual brightness override (minutes)","number",0,1440);
    row=section("Morning brightness (daily / weekdays)");
    input(row,"morning_start","Start time","time"); input(row,"morning_min","Starting brightness (%)","number",1,100);
    input(row,"morning_peak","Peak time","time"); input(row,"morning_max","Peak brightness (%)","number",1,100);
    row=section("Evening brightness (daily / weekdays)");
    input(row,"evening_start","Start time","time"); input(row,"evening_max","Starting brightness (%)","number",1,100);
    input(row,"evening_end","Switch-off time","time"); input(row,"evening_min","Ending brightness (%)","number",1,100);
    if("weekend_enabled" in p){
      row=section("Weekend schedule · Saturday and Sunday");
      input(row,"weekend_enabled","Use separate weekend schedule","checkbox");
      const detail=document.createElement("span");
      detail.className="hint";
      detail.textContent="Override only the times and brightness you want to change. Empty fields follow the normal weekday values. Daylight and automatic startup settings are shared.";
      row.append(detail);
      for(const [key,title,type] of [
        ["morning_start","Morning start","time"],["morning_min","Starting brightness (%)","number"],
        ["morning_peak","Morning peak","time"],["morning_max","Peak brightness (%)","number"],
        ["evening_start","Evening dimming starts","time"],["evening_max","Evening brightness (%)","number"],
        ["evening_end","Switch-off time","time"],["evening_min","Ending brightness (%)","number"],
        ["flourish_start","Flourishes allowed from","time"],["flourish_end","Flourishes allowed until","time"]]){
        input(row,"weekend_"+key,title,type,type==="number"?1:undefined,type==="number"?100:undefined,true);
      }
    }
    row=section("Movie rotation and flourishes");
    input(row,"movie_seconds","Normal movie duration (seconds)","number",5,3600);
    input(row,"flourish_start","Flourishes allowed from","time"); input(row,"flourish_end","Flourishes allowed until","time");
    input(row,"flourish_brightness","Flourish brightness (%)","number",1,100);
    input(row,"flourish_seconds","Visitor/manual flourish duration (seconds)","number",5,3600);
    input(row,"flourish_movie_seconds","Flourish movie duration (seconds)","number",5,3600);
    input(row,"hourly_flourish","Hourly flourish enabled","checkbox");
    input(row,"hourly_seconds","Hourly flourish duration (seconds)","number",5,3600);
    if(this.config.entity==="light.twinkly_front" && "house_participation" in p){
      row=section("Internal house lighting");
      const label=document.createElement("label");label.textContent="House participation";
      const select=document.createElement("select");select.name="house_participation";select.style.minHeight="0";
      for(const [value,title] of [["never","Never"],["away","Only when nobody is home"],["always","Always (including when occupied)"]]){
        const option=document.createElement("option");option.value=value;option.textContent=title;option.selected=p.house_participation===value;select.append(option);
      }
      label.append(select);const note=document.createElement("span");note.className="hint";note.textContent="Internal lights are restored after each flourish. Away mode requires confirmed absence; Always may disturb occupants.";label.append(note);row.append(label);fields.house_participation=select;
    }
    row=section("Daylight protection");
    input(row,"daylight_enabled","Daylight protection enabled","checkbox");
    input(row,"allow_manual_daylight","Allow manual switch-on in daylight during display hours","checkbox");
    input(row,"daylight_sensor","Outdoor illuminance sensor","text");
    input(row,"daylight_lux","Switch on below (lux)","number",1,100000);
    input(row,"daylight_off_lux","Switch off at (lux; 0 = same as on)","number",0,100000);
    input(row,"daylight_minutes","Sustained darkness before resuming (minutes)","number",1,60);
    input(row,"daylight_off_minutes","Sustained daylight before switching off (minutes)","number",0,60);
    input(row,"daylight_min_on_minutes","Minimum daylight-controlled on time (minutes)","number",0,60);
    input(row,"daylight_min_off_minutes","Minimum daylight-controlled off time (minutes)","number",0,60);
    row=section("Stored movie playlists");
    for(const [key,title] of [["movies","Normal movies"],["flourish_movies","Flourish movies"]]) {
      const label=document.createElement("label"); label.textContent=title;
      const select=document.createElement("select"); select.multiple=true; select.name=key;
      const names=[...new Set([...(p[key]||[]),...(this.display.available_movies||[])])];
      for(const name of names) {const option=document.createElement("option"); option.value=name; option.textContent=name; option.selected=(p[key]||[]).includes(name); select.append(option);}
      label.append(select); const hint=document.createElement("span");hint.className="hint";hint.textContent="Select multiple movies; none selected uses all available movies.";label.append(hint);row.append(label);fields[key]=select;
    }
    row=section("Custom flourish library");
    for(const [key,title,options] of [["custom_flourishes","Enabled flourishes",this.display.available_flourishes||[]],["palettes","Colour palettes (none = all)",this.display.available_palettes||[]]]) {
      if(!(key in p)) continue;
      const label=document.createElement("label");label.textContent=title;
      const select=document.createElement("select");select.multiple=true;
      for(const name of new Set([...(p[key]||[]),...options])) {const o=document.createElement("option");o.value=name;o.textContent=name;o.selected=(p[key]||[]).includes(name);select.append(o);}
      label.append(select);row.append(label);fields[key]=select;
    }
    const test=document.createElement("select");test.style.minHeight="0";
    for(const name of ["Random flourish",...(this.display.available_flourishes||[])]) {const o=document.createElement("option");o.value=name;o.textContent=name;test.append(o);}
    row.append(test);
    const run=document.createElement("button");run.type="button";run.textContent="Flourish now";row.append(run);
    run.onclick=async()=>{
      const d=this.display;
      if(!d.flourish_allowed_now){const timing=d.active_schedule||d.profile;message.textContent="Outside flourish hours: "+timing.flourish_start+"–"+timing.flourish_end;return;}
      run.disabled=true;
      try{const data={entity_id:this.config.entity};if(test.value!=="Random flourish")data.flourish=test.value;
        await this._hass.callService("twinkly_area_state","display_flourish",data);
        message.textContent="Flourish requested. Watch live status above.";
      }catch(e){message.textContent="Flourish refused: "+(e.message||String(e));}finally{run.disabled=false;}
    };
    const stop=document.createElement("button");stop.type="button";stop.textContent="Stop flourish";row.append(stop);
    stop.onclick=async()=>{stop.disabled=true;try{await this._hass.callService("twinkly_area_state","stop_display_flourish",{entity_id:this.config.entity});message.textContent="Flourish stopped.";}catch(e){message.textContent="Unable to stop: "+(e.message||String(e));}finally{stop.disabled=false;}};
    const save=document.createElement("button");save.type="submit";save.textContent="Save settings";save.disabled=true;form.append(save);
    const cancel=document.createElement("button");cancel.type="button";cancel.textContent="Discard changes";cancel.disabled=true;form.append(cancel);
    const message=root.querySelector(".message");
    this.updateStatus();
    this.buildPreview();
    form.addEventListener("input",()=>{this.dirty=true;save.disabled=false;cancel.disabled=false;message.textContent="Unsaved changes";});
    form.addEventListener("change",()=>{this.dirty=true;save.disabled=false;cancel.disabled=false;});
    cancel.onclick=()=>{this.dirty=false;this.render();};
    form.onsubmit=async(event)=>{
      event.preventDefault(); if(this.saving)return;
      if(this.display?.profile_status==="storage_unreadable"){
        message.textContent="Cannot save until profile storage has been restored and the integration reloaded.";
        return;
      }
      const values={};
      for(const [key,el] of Object.entries(fields)) {
        values[key]=this.fieldValue(el);
      }
      const profile=this.profilePatch(values);
      const baseline=JSON.parse(this.renderedProfile||"{}");
      if(!Object.keys(profile).length && this.display?.profile_status!=="invalid"){
        this.dirty=false;save.disabled=true;cancel.disabled=true;
        message.textContent="No settings changed.";
        return;
      }
      this.saving=true;save.disabled=true;cancel.disabled=true;
      for(const el of Object.values(fields))el.disabled=true;
      try {
        await this._hass.callService("twinkly_area_state","configure_display",{entity_id:this.config.entity,profile});
        this.dirty=false;
        this.renderedProfile=JSON.stringify({...baseline,...profile});
        message.textContent="Settings saved.";
      } catch(error) {
        message.textContent="Unable to save: "+(error.message||String(error));
        save.disabled=false;cancel.disabled=false;
      } finally {
        this.saving=false;
        for(const el of Object.values(fields))el.disabled=false;
      }
    };
  }
  getCardSize(){return 12;}
}
if(!customElements.get("twinkly-display-settings-card")) customElements.define("twinkly-display-settings-card",TwinklyDisplaySettingsCard);
