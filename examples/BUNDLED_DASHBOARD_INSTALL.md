# Integration-bundled dashboard cards

Update Twinkly Area Manager through HACS and restart Home Assistant.
The installed integration now serves one JavaScript module:

    /twinkly_area_state/frontend/twinkly-dashboard.js

In Settings > Dashboards > Resources, add this URL as a JavaScript module.
Remove the old individual resources for live-house-card, symphony-frame-adapter,
symphony-preview-card, symphony-readiness-card, display-settings-card and
orchestra-instrument-card. Do not remove unrelated resources. Keep a record of
the old URLs for rollback. Reload the browser/app completely.

For YAML resource mode, replace only those entries in your existing resource list:

```yaml
- url: /twinkly_area_state/frontend/twinkly-dashboard.js
  type: module
```

The bundle preserves all existing custom card type names. No dashboard YAML,
helpers, soundtrack files, speaker configuration or instrument assignments
are changed by this migration.

For a new dashboard, create one in the Home Assistant UI and import the chosen
example dashboard YAML from this repository. Review entity IDs and existing
helper/script requirements before use. Do not overwrite an existing dashboard.

Subsequent integration updates include the matching frontend bundle. Its static
route disables long-lived cache headers; fully reload the browser/app after an
update. If a client still uses a stale module, clear that client's frontend
cache. The resource URL stays stable. No automatic dashboard storage edits or
global frontend injection are performed.

Developers: edit the canonical modules in examples/ and run
`python tools/build_dashboard_bundle.py` before committing. CI checks that the
generated bundle matches the sources and parses as JavaScript.
