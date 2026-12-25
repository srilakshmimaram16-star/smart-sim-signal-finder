# Android Companion App Setup Guide

The Android companion app lives in `android-companion/` and performs **actual selected-SIM service detection** using Android telephony APIs.

## Why a Separate Android App Is Needed
Web browsers and PWAs cannot read `TelephonyManager` or `SubscriptionManager` due to operating system privacy restrictions. A native Kotlin app is required to:
- List active SIM subscriptions on Dual-SIM phones.
- Read `ServiceState` (`IN_SERVICE`, `OUT_OF_SERVICE`, `EMERGENCY_ONLY`, `UNKNOWN`).
- Read available LTE/5G signal metrics (`RSRP`, `RSRQ`, `dBm`) where the device permits.
- Confirm that Wi-Fi internet is **not** confused with cellular voice service.

## Setup Steps (Android Studio on Windows)
1. Install **Android Studio** (current stable release with JDK 17).
2. Open Android Studio -> **Open** -> select the folder:
   `smart-sim-signal-finder/android-companion`
3. Let Gradle sync download dependencies (requires internet on your PC).
4. In `android-companion/app/build.gradle.kts`, update `BACKEND_BASE_URL` to your deployed **HTTPS** Render URL:
   ```kotlin
   buildConfigField("String", "BACKEND_BASE_URL", "\"https://your-app-name.onrender.com\"")
   ```
5. Connect a physical Android phone (Android 8.0+ / API 26+, Android 12–15 recommended) with USB debugging enabled.
6. Click **Run** to install the app onto your phone.

## Permissions Required
- `READ_PHONE_STATE`: Read active SIM list and register `TelephonyCallback` / `ServiceStateListener`.
- `ACCESS_FINE_LOCATION` & `ACCESS_COARSE_LOCATION`: GPS tracking AND required on **Android 14/15** so Android does not strip operator/cell details from `ServiceState`.
- `POST_NOTIFICATIONS`: Shows the ongoing foreground tracking notification on Android 13+.
- `FOREGROUND_SERVICE` & `FOREGROUND_SERVICE_LOCATION`: Required on Android 14/15 to keep active GPS tracking alive while walking.
- `VIBRATE`: Double vibration alert when the selected SIM transitions from no-service to verified `IN_SERVICE`.

## Important Android 14/15 & Device Limitations
- Some OEMs (certain battery-saver skins) restrict background location/telephony callbacks when the app is swiped away. Keep the app running in foreground or disable aggressive battery optimization during field walks.
- Without `READ_PHONE_STATE`, the app shows **Live SIM status unavailable**.
- Signal strength numbers (`dBm`/`RSRP`) alone never guarantee calling works; the app waits for **2 consecutive `IN_SERVICE` reports** before announcing **"Signal detected."**
- Text-to-Speech voice packs for Telugu (`te-IN`) or Hindi (`hi-IN`) may need to be downloaded inside Android Settings -> Text-to-speech output -> Google Speech Services.

## Privacy & Consented Field Survey
- Records are stored locally in Room (`smart_sim_companion.db`) while offline.
- Upload happens **only** when the user explicitly checks the consent box and taps **Upload Consented Records (HTTPS)**.
- The app **never** collects phone numbers, MSISDN, IMSI, IMEI, ICCID, contacts, or SMS messages. A random per-session UUID is used instead.
- Tap **Delete All Local Records** at any time to wipe local data.
