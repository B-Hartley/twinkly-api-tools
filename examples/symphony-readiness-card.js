/* Read-only Symphony readiness panel. Administrator access required. */
class SymphonyReadinessCard extends HTMLElement {
  setConfig(config) {
    this.config = config || {};
    if (this.shadowRoot) { this.renderReports(); return; }
    const root = this.attachShadow({mode:"open"});
    root.innerHTML = `<ha-card header="Christmas Symphony · readiness"><div style="padding:16px;display:grid;gap:12px">
      <div>Read-only check. Does not start playback, change lights or wake the car.</div>
      <label><input id="house" type="checkbox"> Include house lights</label>
      <label><input id="car" type="checkbox" disabled> Include Jyggy</label>
      <label>Soundtrack base URL (same as Prepare)<input id="audioBase" type="url" placeholder="http://homeassistant.local:8123/local/shows"></label>
      <div style="font-size:12px;color:var(--secondary-text-color)">Optional for a silent rehearsal. Enter the folder URL, not the MP3 filename. No network playback is attempted.</div>
      <button id="check" type="button">Check readiness</button>
      <div id="result" role="status" aria-live="polite" style="white-space:pre-wrap;overflow-wrap:anywhere">Not checked yet. Live playback is not authorized by this report.</div>
      <hr><strong>Latest physical rehearsal</strong>
      <div id="report" style="white-space:pre-wrap;overflow-wrap:anywhere">No rehearsal report yet.</div>
      <details><summary>Previous rehearsals (up to ten)</summary><div id="history" style="white-space:pre-wrap;overflow-wrap:anywhere"></div></details>
      <div style="font-size:12px;color:var(--secondary-text-color)">Frame counts describe completed transport operations, not verified physical LED output.</div>
    </div></ha-card>`;
    const house = root.getElementById("house"), car = root.getElementById("car");
    const invalidate = () => { this.generation = (this.generation || 0) + 1; root.getElementById("result").textContent = "Options changed. Check readiness again."; root.getElementById("check").disabled = false; };
    house.onchange = () => { car.disabled = !house.checked; if (!house.checked) car.checked = false; invalidate(); };
    car.onchange = invalidate;
    const audioBase = root.getElementById("audioBase");
    audioBase.value = this.config.audio_base || "";
    audioBase.oninput = invalidate;
    root.getElementById("check").onclick = () => this.check();
    this.renderReports();
  }
  set hass(value) { this._hass = value; this.renderReports(); }
  renderReports() {
    const root = this.shadowRoot;
    if (!root) return;
    const attrs = this._hass?.states?.[this.config?.status_entity || "sensor.twinkly_christmas_show_status"]?.attributes || {};
    const record = value => value && typeof value === "object" && !Array.isArray(value);
    const history = Array.isArray(attrs.rehearsal_history) ? attrs.rehearsal_history.filter(record) : [];
    // The live report resets on HA restart; the persisted history still holds
    // the most recent result, including any failed cleanup that needs attention.
    const r = record(attrs.rehearsal_report) ? attrs.rehearsal_report : history[0];
    const result = v => v === true ? "Yes" : v === false ? "No" : "Not reported";
    const date = v => v && Number.isFinite(Date.parse(v)) ? new Date(v).toLocaleString() : "Unknown time";
    const n = v => Number.isFinite(v) ? String(v) : "Not reported";
    const lines = r ? [
      "Outcome: " + (r.outcome || "Unknown") + " · " + date(r.ended_at || r.started_at),
      ...(r.season ? [r.season+" · revision "+r.season_revision+" · "+(r.score_version||"Unknown score")+
        (r.output_profile?" · locked settings":" · flexible settings")] : []),
      (r.audio ? "Audible" : "Silent") + " · Twinkly " + n(r.brightness_pct) + "% · House " + (r.house_enabled ? "included" : "not included"),
      "Frames transmitted: " + n(r.frames_sent) + " / " + n(r.expected_frames),
      "Frames skipped between transmissions: " + n(r.frames_skipped) + (r.frame_counts_partial ? " (partial run)" : ""),
      "Effective frame rate: " + n(r.effective_fps) + " fps",
      "Final clock correction: " + n(r.final_clock_correction_ms) + " ms",
      "Elapsed including cleanup: " + n(r.elapsed_seconds) + " s",
      "Display handover completed: " + (r.display_handover_ok == null ? "Not reported / not required" : result(r.display_handover_ok)),
      "Previous display restored: " + result(r.display_restored),
      ...(Number.isInteger(r.display_unrestorable_groups) && r.display_unrestorable_groups > 0 ? ["Previous scenes unavailable for " + r.display_unrestorable_groups + " group(s); those groups were left off."] : []),
      ...(r.display_handover_ok === false ? ["Display handover failed. Check the previous display before another rehearsal."] : []),
      "Interrupted show shutdown: " + (r.shutdown_ok == null ? "Not reported / not required" : result(r.shutdown_ok)),
      ...(r.shutdown_ok === false || r.audio_cleanup_ok === false || r.house_cleanup_ok === false ? ["WARNING: cleanup incomplete. Check devices before another rehearsal."] : []),
      "Audio cleanup: " + result(r.audio_cleanup_ok),
      "House cleanup: " + result(r.house_cleanup_ok),
      ...(r.error ? ["Error: " + String(r.error)] : [])
    ] : ["No rehearsal report yet."];
    if (attrs.rehearsal_storage_error) lines.push("Warning: rehearsal history storage failed; latest results may only be in memory.");
    root.getElementById("report").textContent = lines.join("\n");
    root.getElementById("history").textContent = history.length ? history.slice(0,10).map(h => date(h.ended_at) + " · " + h.outcome + " · " + n(h.frames_sent) + "/" + n(h.expected_frames) + " frames · " + n(h.effective_fps) + " fps").join("\n") : "No saved history.";
  }
  getCardSize() { return 8; }
  async check() {
    const root = this.shadowRoot, button = root.getElementById("check"), result = root.getElementById("result");
    const house = root.getElementById("house").checked, car = root.getElementById("car").checked;
    const generation = this.generation = (this.generation || 0) + 1;
    button.disabled = true; result.textContent = "Checking…";
    try {
      if (!this._hass) throw Error("Home Assistant connection unavailable");
      const audioBase = root.getElementById("audioBase")?.value?.trim() || "";
      const r = await this._hass.callWS({type:"twinkly_area_state/symphony_preflight",include_house:house,include_car:car,
        ...(audioBase ? {audio_base:audioBase} : {})});
      if (generation !== this.generation) return;
      const status = value => value === true ? "PASS" : value === false ? "NOT READY" : "UNKNOWN";
      const rooms = Object.entries(r.house_rooms || {});
      const warnings = Array.isArray(r.house_warnings) ? r.house_warnings : [];
      const skipped = Array.isArray(r.optional_skipped) ? r.optional_skipped : [];
      const output = r.output_profile;
      const settings = output ? [
        "Reviewed settings required for Prepare",
        "Twinkly "+output.brightness_pct+"% · "+(output.symphony_house?"house "+output.house_brightness_pct+"%":"house off")+
        " · "+(output.audio?"speaker volume "+Math.round(output.volume*100)+"% · offset "+output.offset_ms+" ms":"silent"),
        ...(house!==output.symphony_house ? ["Match the reviewed house selection and check again."] : [])
      ] : [];
      const installed = r.installed_audio;
      const audioCheck = installed?.status === "verified" ? "Verified local MP3 size and checksum"
        : installed?.status === "invalid" ? "NOT READY — "+(installed.reason || "Installed soundtrack invalid")
        : installed?.status === "not_checked" ? "Not checked — "+(installed.reason || "Enter soundtrack base URL")
        : "Not reported by this integration version";
      const audible = installed
        ? r.audible_rehearsal_available === true ? "Eligible for Prepare; physical audio delivery still unverified"
          : "Not ready — check soundtrack, speaker and selected options"
        : r.audible_rehearsal_available === true ? "Conditional; installed MP3 has not been verified"
          : "Not available with these options";
      result.textContent = [
        "Checked: " + new Date().toLocaleString(),
        "Full live release: " + (r.live_released === true ? "Enabled by server (not a rehearsal certificate)" : "BLOCKED — full power and car not released"),
        "Silent rehearsal: " + (r.silent_rehearsal_available === true ? "Available at "+(output?output.brightness_pct:"1–"+r.silent_rehearsal_max_brightness_pct)+"% brightness" : "Not available with these options"),
        "Season mapping: " + status(r.mapping_valid),
        "Active season: " + (r.active_season || "Not reported") + (r.season_revision != null ? " · revision "+r.season_revision : ""),
        ...(r.score_version ? ["Release: "+r.score_version] : []),
        ...settings,
        "Controllers: " + (r.controllers ?? "Unknown") + " · LEDs: " + (r.leds ?? "Unknown") + " · Groups: " + (r.groups ?? "Unknown"),
        "Audible rehearsal: " + audible,
        "Installed soundtrack: " + audioCheck,
        "Released soundtrack: " + status(r.audio_available) + " · Duration: " + (r.duration_seconds ?? "Unknown") + " s",
        "Sonos readiness: " + status(r.speaker_ready),
        "House lights: " + (house ? (rooms.length ? rooms.map(([name,count])=>name.replace(/^house:/,"")+": "+count).join(", ") : "No resolved rooms") : "Not requested"),
        ...(house ? ["House rehearsal maximum: " + (r.house_rehearsal_max_brightness_pct ?? "Unknown") + "%", "House scenes: " + (r.house_scenes ?? "Unknown"), ...warnings.map(w=>"Warning: "+String(w))] : []),
        "Jyggy controls: " + (car ? status(r.car_available) : "Not requested"),
        "Optional instruments skipped: " + (skipped.length ? skipped.join(", ") : "None reported"),
        "Physical synchronization, emergency stop and restoration still require rehearsal."
      ].join("\n");
    } catch(e) {
      if (generation === this.generation) result.textContent = "Readiness check failed: " + (e?.message || String(e)) + "\nDo not treat this as ready.";
    } finally { if (generation === this.generation) button.disabled = false; }
  }
}
if (!customElements.get("symphony-readiness-card")) customElements.define("symphony-readiness-card", SymphonyReadinessCard);
