/* Read-only Symphony readiness panel. Administrator access required. */
class SymphonyReadinessCard extends HTMLElement {
  setConfig(config) {
    this.config = config || {};
    if (this.shadowRoot) return;
    const root = this.attachShadow({mode:"open"});
    root.innerHTML = `<ha-card header="Christmas Symphony · readiness"><div style="padding:16px;display:grid;gap:12px">
      <div>Read-only check. Does not start playback, change lights or wake the car.</div>
      <label><input id="house" type="checkbox"> Include house lights</label>
      <label><input id="car" type="checkbox" disabled> Include Jyggy</label>
      <button id="check" type="button">Check readiness</button>
      <div id="result" role="status" aria-live="polite" style="white-space:pre-wrap;overflow-wrap:anywhere">Not checked yet. Live playback is not authorized by this report.</div>
    </div></ha-card>`;
    const house = root.getElementById("house"), car = root.getElementById("car");
    const invalidate = () => { this.generation = (this.generation || 0) + 1; root.getElementById("result").textContent = "Options changed. Check readiness again."; root.getElementById("check").disabled = false; };
    house.onchange = () => { car.disabled = !house.checked; if (!house.checked) car.checked = false; invalidate(); };
    car.onchange = invalidate;
    root.getElementById("check").onclick = () => this.check();
  }
  set hass(value) { this._hass = value; }
  getCardSize() { return 5; }
  async check() {
    const root = this.shadowRoot, button = root.getElementById("check"), result = root.getElementById("result");
    const house = root.getElementById("house").checked, car = root.getElementById("car").checked;
    const generation = this.generation = (this.generation || 0) + 1;
    button.disabled = true; result.textContent = "Checking…";
    try {
      if (!this._hass) throw Error("Home Assistant connection unavailable");
      const r = await this._hass.callWS({type:"twinkly_area_state/symphony_preflight",include_house:house,include_car:car});
      if (generation !== this.generation) return;
      const status = value => value === true ? "PASS" : value === false ? "NOT READY" : "UNKNOWN";
      const rooms = Object.entries(r.house_rooms || {});
      const warnings = Array.isArray(r.house_warnings) ? r.house_warnings : [];
      const skipped = Array.isArray(r.optional_skipped) ? r.optional_skipped : [];
      result.textContent = [
        "Checked: " + new Date().toLocaleString(),
        "Full live release: " + (r.live_released === true ? "Enabled by server (not a rehearsal certificate)" : "BLOCKED — full power and car not released"),
        "Silent rehearsal: " + (r.silent_rehearsal_available === true ? "Available at 1–"+r.silent_rehearsal_max_brightness_pct+"% brightness" : "Not available with these options"),
        "Season mapping: " + status(r.mapping_valid),
        "Controllers: " + (r.controllers ?? "Unknown") + " · LEDs: " + (r.leds ?? "Unknown") + " · Groups: " + (r.groups ?? "Unknown"),
        "Audible rehearsal: " + (r.audible_rehearsal_available === true ? "Available after installed MP3 checksum and Sonos checks" : "Not available with these options"),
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
