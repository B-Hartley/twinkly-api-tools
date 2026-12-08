# Symphony readiness dashboard

Update Twinkly Area Manager and restart Home Assistant. Register the integration's
[bundled dashboard module](BUNDLED_DASHBOARD_INSTALL.md), then add the Symphony
Readiness view from `christmas_dashboard_v3.yaml`, or add a manual card:

```yaml
type: custom:symphony-readiness-card
```

Administrator access is required for the readiness check. Run it while no show
is active. It is read-only and does not start playback. Physical synchronization,
stop and restoration still need a separate rehearsal.

The card also displays the latest rehearsal and up to ten saved reports. After
a Home Assistant restart, the latest persisted report remains visible. A failed
cleanup warning should be resolved before another rehearsal. Transmitted frame
counts do not prove that physical LEDs displayed those frames.
