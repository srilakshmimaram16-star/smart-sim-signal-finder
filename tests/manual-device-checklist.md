# Manual Real-Device Test Checklist

Automated pytest tests verify backend logic, API validation, demo isolation, mocked routing/LLM calls, and database flows.
The items below **MUST be tested on real phones** (cannot be proven purely in unit tests):

## A. Browser / Website Tests (Android Chrome & Desktop Chrome over HTTPS)
- [ ] Switch SIM operators: Jio, Airtel, Vi, BSNL — verify buttons and plan links update.
- [ ] Switch languages: English (`en-IN`), Telugu (`te-IN`), Hindi (`hi-IN`).
- [ ] Tap **Test Voice** in each language; verify missing-voice warning appears if a TTS pack is not installed (no silent English switch for Telugu/Hindi!).
- [ ] Deny GPS location permission -> confirm clear error message and Retry button appear.
- [ ] Allow GPS location permission outdoors -> verify coordinates and ±accuracy update.
- [ ] Walk outdoors with an active pedestrian route (`ROUTING_PROVIDER=ors`):
  - [ ] Remaining distance & ETA decrease while walking toward target.
  - [ ] Turn right / Turn left / Continue straight voice alerts fire once without repeating spam.
  - [ ] Walk 50+ m off route -> confirm "You are moving away from the route" alert & rate-limited reroute.
  - [ ] Confirm compass arrow hides or warns when device heading is unavailable.
  - [ ] Reach target -> confirm browser says **"Estimated coverage point reached. Check your mobile signal."** (and NEVER says "Signal detected"!).
- [ ] Disconnect mobile data / enable Airplane Mode -> reload installed PWA -> verify saved offline coverage records load and clearly note data age & offline limits.

## B. Physical Android Companion App Tests (Single-SIM & Dual-SIM Android 12–15)
- [ ] Install APK via Android Studio on a real Android device with SIM card(s).
- [ ] Grant `READ_PHONE_STATE`, `ACCESS_FINE_LOCATION`, and `POST_NOTIFICATIONS`.
- [ ] Dual-SIM phone: confirm both SIM slots appear in the dropdown and selecting Slot 2 tracks Slot 2 ONLY.
- [ ] Start tracking while connected to **Wi-Fi with cellular OFF (no SIM service)** -> verify app shows `OUT_OF_SERVICE` or `EMERGENCY_ONLY`, NOT `IN_SERVICE`!
- [ ] Walk from a dead zone (basement / indoor no-service area) to an open outdoor area where the selected SIM genuinely registers -> confirm stability check (2 consecutive `IN_SERVICE` states) plays chime, vibrates, and speaks **"Signal detected."**
- [ ] Test Telugu (`te-IN`) and Hindi (`hi-IN`) TTS announcements on device.
- [ ] Deny `READ_PHONE_STATE` -> verify app honestly displays **"Live SIM status unavailable"**.
- [ ] Confirm distance walked increases while moving and stops updating after tapping **Stop**.
- [ ] Enable consent checkbox -> tap **Upload Consented Records (HTTPS)** -> verify records arrive in backend `/api/admin/measurements?status=pending` without phone number/IMSI/IMEI.
- [ ] Tap **Delete All Local Records** -> confirm count drops to 0.
