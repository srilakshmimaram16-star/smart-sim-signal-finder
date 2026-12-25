# Smart SIM Signal Finder

A beginner-friendly, honest, full-stack project built for India (**Jio, Airtel, Vi, and BSNL**) with a **Flask + PWA Website** (deployable directly to Render) and a separate **Android Studio Kotlin Companion App** for real selected-SIM signal detection.

> **Honest Tech Rule:** A website alone **cannot** read your SIM card's live cellular signal. GPS and internet access do not prove voice/mobile service. Use the website to find evidence-based coverage destinations and walk there; use the **Android Companion App** to detect actual live service for your selected SIM.

## What's Inside
- **Website (Flask + HTML/CSS/JS + Leaflet + PWA)**: Blue, white, and green mobile-first UI supporting Telugu (`te-IN`), English (`en-IN`), and Hindi (`hi-IN`), offline IndexedDB caching, evidence badges, pedestrian walking navigation, AI assistant with local FAQ fallback, official operator plan links, and protected admin CSV import.
- **Android Companion App (`android-companion/`)**: Native Kotlin app using `SubscriptionManager`, `TelephonyManager.createForSubscriptionId()`, `TelephonyCallback` (Android 12–15) + legacy fallback, offline `LocationManager` GPS, compass, Room database, multilingual TTS + chime + vibration, and consent-based anonymized field survey upload.

## Quick Start on Windows (VS Code PowerShell)

```powershell
cd smart-sim-signal-finder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python migrations/init_db.py
pytest -v
python app.py
```

Open **http://127.0.0.1:5000** in Chrome.

*(To test the UI with clearly marked synthetic points in Hyderabad, run `python migrations/init_db.py --load-demo` and set `ENABLE_DEMO_DATA=true` in `.env`. Demo rows are strictly isolated from real data.)*

## Documentation
- [docs/architecture.md](docs/architecture.md) — System design and browser vs Android boundary
- [docs/coverage-data.md](docs/coverage-data.md) — Real Indian coverage sources, OpenCelliD, and CSV import format
- [docs/deployment.md](docs/deployment.md) — Step-by-step GitHub + Render deployment + external API keys
- [docs/android-setup.md](docs/android-setup.md) — Android Studio setup, permissions, and Android 14/15 rules
- [docs/limitations.md](docs/limitations.md) — Complete honesty & safety notes
- [tests/manual-device-checklist.md](tests/manual-device-checklist.md) — Real-phone testing checklist
