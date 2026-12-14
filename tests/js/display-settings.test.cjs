const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const source=fs.readFileSync(path.join(__dirname,"../../examples/display-settings-card.js"),"utf8");
function fixture(remaining=120,available=true,callService=async()=>{}){
  let Card;
  const customElements={get:()=>false,define:(_name,klass)=>{Card=klass;}};
  vm.runInNewContext(source,{HTMLElement:class{},customElements});
  const card=new Card();
  const button={disabled:false,title:""},message={textContent:""};
  const status={textContent:""},override={textContent:""},warning={textContent:""},startup={textContent:""},schedule={textContent:""},hours={textContent:""},playback={textContent:""},startupWarning={textContent:""},policy={textContent:""},recovery={textContent:""};
  card.shadowRoot={querySelector:selector=>({".resume-brightness":button,
    ".brightness-message":message,".live-status":status,".brightness-override":override,
    ".profile-warning":warning,".startup-status":startup,".schedule-status":schedule,
    ".flourish-hours":hours,".playback-status":playback,".startup-warning":startupWarning,".startup-policy":policy,".recovery-status":recovery}[selector]||null)};
  card.config={entity:"light.twinkly_front"};
  card.display={profile:{daylight_sensor:"sensor.lux",flourish_start:"16:00",flourish_end:"21:00"},
    mode:"normal",override_remaining_seconds:remaining,scheduled_brightness_pct:52,
    brightness_pct:100};
  card._hass={states:{"sensor.lux":{state:"1"},"light.twinkly_front":{state:"on"}},
    services:{twinkly_area_state:available?{clear_brightness_override:{}}:{}},callService};
  return {card,button,message,override,warning,startup,schedule,hours,status,playback,startupWarning,policy,recovery};
}
test("status distinguishes scheduled and overridden brightness",()=>{
  const f=fixture();
  f.card.updateStatus();
  assert.match(f.override.textContent,/Scheduled brightness: 52%.*2 min remaining/);
  assert.equal(f.button.disabled,false);
  f.card.display.override_remaining_seconds=0;
  f.card.updateStatus();
  assert.match(f.override.textContent,/Automatic brightness/);
  assert.equal(f.button.disabled,true);
});
test("resume targets only the selected group without changing form state",async()=>{
  const calls=[];
  const f=fixture(120,true,async(...args)=>calls.push(args));
  f.card.dirty=true;
  await f.card.resumeBrightness();
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],"twinkly_area_state");
  assert.equal(calls[0][1],"clear_brightness_override");
  assert.equal(JSON.stringify(calls[0][2]),JSON.stringify({entity_id:"light.twinkly_front"}));
  assert.equal(f.card.dirty,true);
  assert.match(f.message.textContent,/Override cleared/);
});
test("no override or older backend cannot trigger action",async()=>{
  let calls=0;
  for(const f of [fixture(0,true,async()=>calls++),fixture(120,false,async()=>calls++)]){
    f.card.updateResumeButton();
    assert.equal(f.button.disabled,true);
    await f.card.resumeBrightness();
  }
  assert.equal(calls,0);
});
test("pending service disables repeated clicks and failure remains visible",async()=>{
  let reject,calls=0;
  const f=fixture(120,true,()=>{calls++;return new Promise((_,r)=>{reject=r;});});
  const pending=f.card.resumeBrightness();
  assert.equal(f.button.disabled,true);
  await f.card.resumeBrightness();
  assert.equal(calls,1);
  reject(new Error("offline"));
  await pending;
  assert.match(f.message.textContent,/Unable to clear override: offline/);
  assert.equal(f.button.disabled,false);
});

test("invalid or unreadable saved profile is visible instead of reporting automatic control",()=>{
  const f=fixture(0);
  f.card.display.profile.enabled=false;
  f.card.display.profile_status="storage_unreadable";
  f.card.updateStatus();
  assert.match(f.warning.textContent,/storage could not be read/);
  assert.match(f.override.textContent,/Automatic brightness disabled/);
  f.card.display.profile_status="invalid";
  f.card.updateStatus();
  assert.match(f.warning.textContent,/Review and save/);
  f.card.display.profile_status="ok";
  f.card.updateStatus();
  assert.equal(f.warning.textContent,"");
});

test("profile patch preserves changes made elsewhere while the form is dirty",()=>{
  const f=fixture();
  f.card.renderedProfile=JSON.stringify({evening_min:25,movie_seconds:60,movies:["Movie: A"],enabled:true});
  f.card.display.profile={evening_min:25,movie_seconds:90,movies:["Movie: A","Movie: B"],enabled:true};
  const patch=f.card.profilePatch({evening_min:30,movie_seconds:60,movies:["Movie: A"],enabled:true});
  assert.equal(JSON.stringify(patch),JSON.stringify({evening_min:30}));
});

test("reverted changes are omitted and explicit false, zero and empty lists are preserved",()=>{
  const f=fixture();
  f.card.renderedProfile=JSON.stringify({enabled:true,override_minutes:60,movies:["Movie: A"],evening_min:25});
  assert.equal(JSON.stringify(f.card.profilePatch({enabled:false,override_minutes:0,movies:[],evening_min:25})),
    JSON.stringify({enabled:false,override_minutes:0,movies:[]}));
  assert.equal(JSON.stringify(f.card.profilePatch({evening_min:25})), "{}");
});

test("outside operating hours shows scheduled off rather than minimum brightness",()=>{
  const f=fixture(0);
  f.card.display.within_display_hours=false;
  f.card.display.profile.enabled=true;
  f.card.updateStatus();
  assert.match(f.override.textContent,/Outside display hours.*scheduled off/);
  assert.doesNotMatch(f.override.textContent,/Scheduled brightness: 52%/);
});

test("startup status distinguishes opt-in, paused, unavailable storage and outside hours",()=>{
  const f=fixture(0);
  f.card.updateStatus();
  assert.match(f.startup.textContent,/startup disabled/);
  f.card.display.profile.auto_start=true;
  f.card.display.startup_storage_status="unreadable";
  f.card.updateStatus();
  assert.match(f.startup.textContent,/storage unavailable/);
  f.card.display.startup_storage_status="ok";
  f.card.display.manual_off_today=true;
  f.card.updateStatus();
  assert.match(f.startup.textContent,/paused today/);
  f.card.display.manual_off_today=false;
  f.card.display.within_display_hours=false;
  f.card.updateStatus();
  assert.match(f.startup.textContent,/outside display hours/);
  f.card.display.within_display_hours=true;
  f.card.updateStatus();
  assert.match(f.startup.textContent,/waits for eligible darkness/);
});

test("today's effective weekend schedule and flourish hours are shown",()=>{
  const f=fixture(0);
  f.card.display.schedule_kind="weekend";
  f.card.display.active_schedule={morning_start:"08:00",evening_end:"23:00",flourish_start:"17:00",flourish_end:"22:30"};
  f.card.display.flourish_allowed_now=false;
  f.card.updateStatus();
  assert.match(f.schedule.textContent,/Weekend schedule today.*08:00.*23:00/);
  assert.match(f.status.textContent,/Allowed 17:00.*22:30/);
  assert.match(f.hours.textContent,/17:00.*22:30/);
});

test("blank weekend override is null, not zero or an invalid time",()=>{
  const f=fixture();
  assert.equal(f.card.fieldValue({type:"number",value:"",dataset:{inherit:"true"}}),null);
  assert.equal(f.card.fieldValue({type:"time",value:"",dataset:{inherit:"true"}}),null);
  assert.equal(f.card.fieldValue({type:"number",value:"40",dataset:{inherit:"true"}}),40);
  assert.equal(f.card.fieldValue({type:"time",value:"08:00",dataset:{inherit:"true"}}),"08:00");
  assert.equal(f.card.fieldValue({type:"checkbox",checked:false}),false);
  assert.equal(f.card.fieldValue({type:"number",value:"0"}),0);
});

test("removing a weekend override sends only that null field",()=>{
  const f=fixture();
  f.card.renderedProfile=JSON.stringify({weekend_enabled:true,weekend_evening_min:40,weekend_evening_end:"23:00"});
  const patch=f.card.profilePatch({weekend_enabled:true,weekend_evening_min:null,weekend_evening_end:"23:00"});
  assert.equal(JSON.stringify(patch),JSON.stringify({weekend_evening_min:null}));
});

test("startup diagnostic explains sensor, countdown and pending daylight resume",()=>{
  const f=fixture(0);
  for(const [reason,pattern] of [
    ["sensor_unavailable",/Daylight resume: waiting: daylight sensor unavailable/],
    ["confirming_darkness",/2 min remaining/],
    ["retry_wait",/waiting to retry \(15s\)/],
    ["rescan_required",/controller rescan required/],
    ["ready_for_preflight",/waiting for controller mode check/]]){
    f.card.display.startup={source:"daylight_resume",reason,darkness_remaining_seconds:61,retry_seconds:15};
    f.card.updateStatus();
    assert.match(f.startup.textContent,pattern);
  }
});

test("unload failure details supersede normal profile warning",()=>{
  const f=fixture(0);
  f.card.entryStatus={unloading:true,unload_errors:["Show audio cleanup pending"]};
  f.card.updateStatus();
  assert.match(f.warning.textContent,/Integration unload incomplete.*Show audio cleanup pending/);
});


test("tracked playback and pending shutdown are presented separately",()=>{
  const f=fixture(0);
  f.card.display.playback={tracked_mode:"native_movie",pending_transition:"daylight_shutdown",retry_seconds:15};
  f.card.display.startup={source:"daylight_resume",reason:"shutdown_pending"};
  f.card.updateStatus();
  assert.match(f.playback.textContent,/Native movie tracked.*Completing daylight switch-off.*Retry in 15s/);
  assert.match(f.startup.textContent,/pending shutdown to complete/);
});

test("uncertain and released playback never imply confirmed physical off",()=>{
  const f=fixture(0);
  f.card.display.playback={tracked_mode:"uncertain",pending_transition:"flourish_restore_paused",retry_seconds:0};
  f.card.updateStatus();
  assert.match(f.playback.textContent,/Controller playback uncertain.*restoration paused/);
  assert.doesNotMatch(f.playback.textContent,/Retry in/);
  f.card.display.playback={tracked_mode:"external_control"};
  f.card.updateStatus();
  assert.match(f.playback.textContent,/ownership released/);
  f.card.display.playback={tracked_mode:"untracked"};
  f.card.updateStatus();
  assert.equal(f.playback.textContent,"Playback: No playback tracked");
});

test("older backend clears the optional playback diagnostic",()=>{
  const f=fixture(0);
  f.card.display.playback={tracked_mode:"native_movie"};
  f.card.updateStatus();
  assert.match(f.playback.textContent,/Native movie tracked/);
  delete f.card.display.playback;
  f.card.updateStatus();
  assert.equal(f.playback.textContent,"");
});

test("off display during operating hours warns when automatic startup is explicitly disabled",()=>{
  let calls=0;
  const f=fixture(0,true,async()=>calls++);
  Object.assign(f.card.display,{within_display_hours:true,profile_status:"ok",manual_off_today:false});
  Object.assign(f.card.display.profile,{enabled:true,auto_start:false});
  f.card.display.startup={source:null,reason:"disabled"};
  f.card._hass.states["light.twinkly_front"].state="off";
  f.card.dirty=true;
  f.card.updateStatus();
  assert.match(f.startupWarning.textContent,/Display is off during scheduled hours.*automatic startup is disabled.*General and save/);
  assert.equal(f.card.dirty,true);
  assert.equal(calls,0);
  f.card.display.profile.auto_start=true;
  f.card.updateStatus();
  assert.equal(f.startupWarning.textContent,"");
});

test("startup warning does not misdiagnose intentional or unrelated off states",()=>{
  const scenarios=[
    f=>{f.card.display.within_display_hours=false;},
    f=>{f.card.display.manual_off_today=true;},
    f=>{f.card.display.profile.enabled=false;},
    f=>{delete f.card.display.profile.auto_start;},
    f=>{f.card._hass.states["light.twinkly_front"].state="on";},
    f=>{f.card._hass.states["light.twinkly_front"].state="unavailable";},
    f=>{f.card.display.startup={source:"daylight_resume",reason:"confirming_darkness"};},
    f=>{f.card.display.profile_status="invalid";},
    f=>{f.card.entryStatus={unloading:true};},
  ];
  for(const change of scenarios){
    const f=fixture(0);
    Object.assign(f.card.display,{within_display_hours:true,profile_status:"ok",manual_off_today:false});
    Object.assign(f.card.display.profile,{enabled:true,auto_start:false});
    f.card._hass.states["light.twinkly_front"].state="off";
    f.card.updateStatus();
    assert.notEqual(f.startupWarning.textContent,"");
    change(f);
    f.card.updateStatus();
    assert.equal(f.startupWarning.textContent,"");
  }
});

test("saved startup policy remains explicit while playing or outside hours",()=>{
  const f=fixture(0);
  f.card.entryStatus={startup_configuration:{"light.twinkly_front":"manual_start_only","light.twinkly_conservatory":"automatic_start"}};
  f.card.display.startup={source:"daylight_resume",reason:"already_playing"};
  f.card.display.within_display_hours=false;
  f.card.dirty=true;
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Manual startup only/);
  assert.match(f.startup.textContent,/display already playing/);
  assert.equal(f.card.dirty,true);
  f.card.entryStatus.startup_configuration["light.twinkly_front"]="automatic_start";
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Automatic startup enabled/);
  f.card.display.manual_off_today=true;
  f.card.display.startup={source:"automatic",reason:"manual_off"};
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Automatic startup enabled/);
  assert.match(f.startup.textContent,/paused today/);
});

test("saved policy distinguishes configuration faults and absent managed groups",()=>{
  const f=fixture(0);
  for(const [value,pattern] of [
    ["scheduling_disabled",/Automatic scheduling disabled/],
    ["invalid",/needs attention/],
    ["storage_unreadable",/could not be read/],
    ["toString",/Not reported/],
    [undefined,/Not reported/]]){
    f.card.entryStatus={startup_configuration:{"light.twinkly_front":value}};
    f.card.updateStatus();
    assert.match(f.policy.textContent,pattern);
  }
  f.card.entryStatus={startup_configuration:{}};
  f.card.display.profile={enabled:true,auto_start:true};
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Not reported/);
});

test("older backend derives startup policy only from known saved flags",()=>{
  const f=fixture(0);
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Not reported/);
  f.card.display.profile.enabled=true;
  f.card.display.profile.auto_start=false;
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Manual startup only/);
  f.card.display.profile.auto_start=true;
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Automatic startup enabled/);
  f.card.display.profile.enabled=false;
  f.card.updateStatus();
  assert.match(f.policy.textContent,/Automatic scheduling disabled/);
  f.card.display.profile_status="storage_unreadable";
  f.card.updateStatus();
  assert.match(f.policy.textContent,/could not be read/);
});

test("recovery status separates a safety gate from a sustained failure",()=>{
  const f=fixture(0);
  f.card.entryStatus={recovery:{reload_blocker:null,transport_failure_threshold_met:false,
    cooldown_remaining_seconds:0,discovery_probe_candidates:0,outcome:"never"}};
  f.card.dirty=true;
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/no sustained native-playback transport failure reported/);
  assert.match(f.recovery.textContent,/No reload safety gate currently active/);
  assert.match(f.recovery.textContent,/Eligible discovery candidates: 0/);
  assert.match(f.recovery.textContent,/Last automatic reload: Never attempted/);
  assert.equal(f.card.dirty,true);
  Object.assign(f.card.entryStatus.recovery,{reload_blocker:"reload_cooldown",
    transport_failure_threshold_met:true,cooldown_remaining_seconds:61,
    discovery_probe_candidates:0,outcome:"failed",storage_error:true});
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/sustained transport failure threshold met/);
  assert.match(f.recovery.textContent,/Reload blocked: reload cooldown active/);
  assert.match(f.recovery.textContent,/Cooldown: 2 min remaining/);
  assert.match(f.recovery.textContent,/storage needs attention/);
  assert.match(f.recovery.textContent,/Last automatic reload: Reload failed/);
});

test("recovery status does not claim readiness with absent or unavailable diagnostics",()=>{
  const f=fixture(0);
  f.card.entryStatus={recovery:{outcome:"never"}};
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/detailed readiness not reported/);
  f.card.entryStatus.recovery={reload_blocker:null,transport_failure_threshold_met:false};
  f.card.config.status_entity="sensor.custom_status";
  f.card._hass.states["sensor.custom_status"]={state:"unavailable"};
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/status unavailable/);
  f.card._hass.states["sensor.custom_status"].state="idle";
  f.card.entryStatus.recovery.reload_blocker="constructor";
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/unrecognised safety gate/);
  assert.doesNotMatch(f.recovery.textContent,/No reload safety gate/);
});

test("recovery status distinguishes pending playback, busy controller and rediscovery candidates",()=>{
  const f=fixture(0);
  f.card.entryStatus={recovery:{reload_blocker:"display_transition_or_override",
    transport_failure_threshold_met:false,discovery_probe_candidates:0}};
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/pending display transition or brightness override/);
  f.card.entryStatus.recovery.reload_blocker="controller_io";
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/controller communications busy/);
  Object.assign(f.card.entryStatus.recovery,{reload_blocker:null,discovery_probe_candidates:2,
    cooldown_remaining_seconds:0,storage_error:false});
  f.card.updateStatus();
  assert.match(f.recovery.textContent,/Eligible discovery candidates: 2/);
  assert.doesNotMatch(f.recovery.textContent,/Cooldown:|Reload blocked:|needs attention/);
});
