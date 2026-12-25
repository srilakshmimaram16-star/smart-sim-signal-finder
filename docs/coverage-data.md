# Coverage Data Sources for India (Jio, Airtel, Vi, BSNL)

This project **never invents coverage points** and **does not scrape restricted maps**.

## Honest Assessment of Public Sources

| Source | Operators | Machine-Readable API? | What It Actually Gives | Limitations |
| --- | --- | --- | --- | --- |
| **Admin CSV Import** (built-in) | Jio, Airtel, Vi, BSNL | Yes (`POST /api/admin/coverage/import`) | Verified field measurements or permitted datasets you import | Requires authorized data collection or licensed files |
| **Consented Field Survey** (Android app) | Jio, Airtel, Vi, BSNL | Yes (`POST /api/measurements/upload`) | Real anonymized `ServiceState`, RSRP/dBm, GPS accuracy | Requires moderation before becoming searchable evidence |
| **OpenCelliD** (built-in provider) | Jio, Airtel, Vi, BSNL (via MCC 404/405 + MNC) | Yes (free API key & bulk CSV at opencellid.org) | Crowdsourced cell tower coordinates | Tower location is **not** guaranteed signal! Tagged `tower_reference`. Density varies in rural India. |
| **TRAI Network Anubhav** (`anubhav.trai.gov.in`) | Jio, Airtel, Vi, BSNL | No unrestricted free public REST API | Interactive hexagonal coverage & speed maps | Designed for human viewing, not direct API integration |
| **Open Government Data (`data.gov.in`)** | Jio, Airtel, Vi, BSNL | Yes (CSV downloads) | Historical monthly LSA/circle speed & QoS metrics | Circle/state level only; not street-level walking destinations |
| **Official Operator Coverage Portals** (jio.com, airtel.in, myvi.in, bsnl.co.in) | Each operator | No unrestricted free public API | Consumer-facing coverage maps | Do not scrape or bypass access controls; check operator licensing for commercial APIs |

## How to Enable Real Coverage Search

### Option 1: Import Verified CSV Records (Recommended First Step)
1. Copy the header from `data/coverage_schema.csv`:
   `operator,latitude,longitude,coverage_type,signal_dbm,service_status,source,recorded_at,accuracy_m,landmark`
2. Set `ADMIN_API_TOKEN` in your `.env` (or Render Environment Variables).
3. Use the **Authorized Admin: Import Verified Coverage CSV** panel on the website (or `curl`) to upload UTF-8 CSV rows.
4. Valid `coverage_type` values: `measured`, `predicted`, `tower_reference`.
5. Valid `service_status` values (optional): `IN_SERVICE`, `OUT_OF_SERVICE`, `EMERGENCY_ONLY`, `UNKNOWN`.
6. Any row whose `source` starts with `DEMO` is automatically isolated as `is_demo = True`.

### Option 2: Enable OpenCelliD Cell Tower Reference API
1. Register for an API key at [opencellid.org](https://opencellid.org/).
2. Set in `.env` / Render:
   ```env
   COVERAGE_PROVIDER=composite
   OPENCELLID_API_KEY=your_key_here
   ```
3. Results from OpenCelliD are strictly labeled **Tower reference only** so users know a nearby tower does not prove live voice or data service.

## Keeping Demo Data Separate
For UI/classroom testing only, you can explicitly load synthetic Hyderabad points:
```powershell
python migrations/init_db.py --load-demo
```
They stay invisible unless `ENABLE_DEMO_DATA=true` AND you tick the **Include synthetic DEMO test points** checkbox on the UI.
