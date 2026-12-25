# Honest Limitations & Technical Rules

1. **Websites cannot read cellular SIM signal**: Browser JavaScript has zero access to mobile radio hardware, SIM slots, voice registration, or signal strength in dBm.
2. **GPS and Wi-Fi do not prove cellular service**: A phone with no SIM card can still get GPS coordinates and Wi-Fi internet.
3. **Coverage predictions are estimates**: Operator maps, historical measurements, and tower locations cannot guarantee live service because weather, terrain, indoor walls, congestion, and temporary outages change continuously.
4. **Landmarks & towers are only references**: Walking near a shop, road, village, or cell tower never guarantees your selected operator has usable service there.
5. **Straight-line bearing ≠ safe walking route**: When no routing provider is configured or offline without a saved route, only straight-line distance/bearing is shown. Never assume a straight line crosses safe footpaths, bridges, or open roads.
6. **Arrival ≠ "Signal detected"**: The browser only announces *"Estimated coverage point reached. Check your mobile signal."* Only the native Android app confirming `ServiceState.STATE_IN_SERVICE` on the selected subscription can announce *"Signal detected."*
7. **Recharge plans change by telecom circle**: Without a verified live feed, plan entries display `needs_verification` and link straight to official operator pages instead of inventing prices.
8. **Voice & Speech Recognition**: Browser TTS depends on installed OS voice packs (`te-IN`, `en-IN`, `hi-IN`). Speech recognition (`SpeechRecognition`) in Chrome typically requires internet access.
9. **Offline map tiles**: Service Worker intentionally avoids bulk-caching OpenStreetMap tiles to respect tile usage policies.
10. **Free Render hosting**: Free web services sleep when idle and reset local SQLite files on deploy unless PostgreSQL is attached.
