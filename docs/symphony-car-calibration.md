# Symphony vehicle timing calibration

The vehicle remains disabled in Symphony. Tomorrow's house rehearsal is independent of this work.

Only test when the car is parked safely, the headlights will not dazzle road users or neighbours, and an adult is present. Use a separate explicit calibration session, not the live show. Keep the camera stationary with the reference bush and car in frame.

1. Wake the car and verify it is responsive. Do not repeatedly wake or flash an unresponsive car.
2. Record a visible reference light transition and the first headlight illumination on the same camera timebase. Record the actual command dispatch time relative to the reference transition using synchronized logging; a nominal delay alone is not a reliable reference. If this cannot be measured, mark the trial invalid.
3. Repeat for at least five successful trials with sufficient spacing. Record missed flashes separately; any miss blocks release pending investigation. Test both the initial guest and farewell conditions (separate datasets), including the intended wake refresh strategy.
4. Save each dataset as CSV: trial,marker_seconds,command_delay_seconds,flash_seconds.
5. Run python tools/calibrate_symphony_car.py observations.csv. The median is a candidate advance, not a release decision. A spread or residual that indicates inconsistent behaviour requires more investigation.
6. Verify the candidate advance in another independent camera recording. No retries of missed show flashes. No queued commands after stopping. A service response is not proof of visible illumination.

The existing show has target guest flashes at 62 and 237 seconds. Do not alter these artistic targets; future scheduling should advance only command dispatch. Keep car enablement separate from the low-power room rehearsal and require explicit opt-in. Full brightness and vehicle participation remain blocked until physical validation.
