# System Architecture

```mermaid
flowchart LR
    U[User in Mobile/Desktop Browser] -->|HTTPS| W[Flask Backend & Gunicorn on Render]
    U -->|Offline Shell + Saved Data| SW[PWA Service Worker + IndexedDB]
    A[Android Companion App Kotlin] -->|TelephonyManager + SubscriptionManager| SIM[Actual Selected SIM Service]
    A -->|Offline Storage| ROOM[Room SQLite DB]
    A -->|HTTPS Consented Anonymized Sync| W
    W --> DB[(SQLite Local / PostgreSQL Prod)]
    W --> COV[Coverage Provider: DB / OpenCelliD]
    W --> RTE[Routing Provider: ORS / OSRM]
    W --> LLM[LLM Provider: Gemini / OpenAI-Compatible / Local FAQ]
    W --> RAG[Official Operator Plan Sources]
```

## Key Architectural Boundaries

1. **Browser vs Native Android**:
   - The web application uses standard web APIs (Geolocation, DeviceOrientation, Web Speech, IndexedDB, Leaflet).
   - Browsers **cannot** read cellular voice/registration status for a specific SIM card.
   - Only the **Android Companion App** (`android-companion/`) reads `ServiceState` and `SignalStrength` through `SubscriptionManager` and `TelephonyManager.createForSubscriptionId()`.

2. **Authoritative Data vs AI**:
   - Coverage candidates come strictly from `services/coverage.py`.
   - Walking routes come strictly from `services/routing.py` (never invented straight lines).
   - Live SIM status comes strictly from the Android companion app.
   - The AI assistant (`services/ai_agent.py`) receives verified context from those services and is strictly prompted never to invent prices, destinations, routes, or signal bars.

3. **Demo Data Isolation**:
   - Synthetic test points have `is_demo = True` and `verified_status = 'demo'`.
   - Normal queries filter `is_demo = False` unconditionally.
   - Demo points can only be queried when **both** `ENABLE_DEMO_DATA=true` on the server **and** the caller explicitly passes `include_demo=true`.

4. **Offline Mode**:
   - Website: Service Worker caches the app shell (`HTML`, `CSS`, `JS`, icons). IndexedDB stores operator/language preferences, saved coverage records with source/timestamps, and saved walking routes. Map tiles are **not** bulk-cached to respect OpenStreetMap tile policy.
   - Android: `LocationManager` GPS, `SensorManager` compass, `TelephonyManager`, `TextToSpeech`, and Room database all run offline without internet.
