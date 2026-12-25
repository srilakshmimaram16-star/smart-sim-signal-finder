/* IndexedDB offline storage + Service Worker registration */
(function () {
  const DB_NAME = "smart-sim-finder-db";
  const DB_VERSION = 1;
  const STORES = ["coverage", "routes", "meta", "faqs"];

  let dbPromise = null;

  function openDb() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      if (!("indexedDB" in window)) {
        reject(new Error("IndexedDB is not supported in this browser."));
        return;
      }
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains("coverage")) {
          const store = db.createObjectStore("coverage", { keyPath: "id" });
          store.createIndex("operator", "operator", { unique: false });
        }
        if (!db.objectStoreNames.contains("routes")) {
          db.createObjectStore("routes", { keyPath: "target_id" });
        }
        if (!db.objectStoreNames.contains("meta")) {
          db.createObjectStore("meta", { keyPath: "key" });
        }
        if (!db.objectStoreNames.contains("faqs")) {
          db.createObjectStore("faqs", { keyPath: "key" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return dbPromise;
  }

  async function putMany(storeName, items) {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(storeName, "readwrite");
      const store = tx.objectStore(storeName);
      items.forEach((item) => store.put(item));
      tx.oncomplete = () => resolve(items.length);
      tx.onerror = () => reject(tx.error);
    });
  }

  async function getAll(storeName) {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(storeName, "readonly");
      const req = tx.objectStore(storeName).getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => reject(req.error);
    });
  }

  async function getOne(storeName, key) {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(storeName, "readonly");
      const req = tx.objectStore(storeName).get(key);
      req.onsuccess = () => resolve(req.result || null);
      req.onerror = () => reject(req.error);
    });
  }

  function registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("/service-worker.js", { scope: "/" }).catch((err) => {
          console.warn("Service worker registration skipped:", err);
        });
      });
    }
  }

  function haversineMeters(lat1, lon1, lat2, lon2) {
    const R = 6371000;
    const toRad = (d) => (d * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
  }

  window.OfflineStore = {
    init() {
      registerServiceWorker();
      return openDb().catch(() => null);
    },
    async savePreferences(operator, language) {
      try {
        await putMany("meta", [
          { key: "preferences", operator, language, saved_at: new Date().toISOString() },
        ]);
      } catch (_) {}
    },
    async loadPreferences() {
      try {
        return await getOne("meta", "preferences");
      } catch (_) {
        return null;
      }
    },
    async saveCoverageRecords(records, operator) {
      const savedAt = new Date().toISOString();
      const tagged = (records || []).map((r) => ({
        ...r,
        saved_at: savedAt,
      }));
      if (tagged.length) {
        await putMany("coverage", tagged);
      }
      await putMany("meta", [
        { key: "last_coverage_save", operator, count: tagged.length, saved_at: savedAt },
      ]);
      // Save essential multilingual FAQ for offline reading
      await putMany("faqs", [
        {
          key: "offline_basics",
          en: "Offline mode uses only previously saved coverage records and routes. GPS cannot prove cellular service.",
          te: "ఆఫ్‌లైన్ మోడ్ గతంలో సేవ్ చేసిన కవరేజ్ డేటాను మాత్రమే వాడుతుంది. GPS సిగ్నల్‌ను నిర్ధారించదు.",
          hi: "ऑफ़लाइन मोड केवल पहले से सेव किए गए कवरेज डेटा का उपयोग करता है। GPS सेलुलर सेवा की पुष्टि नहीं करता।",
          saved_at: savedAt,
        },
      ]);
      return { count: tagged.length, saved_at: savedAt };
    },
    async searchSavedCoverage(operator, lat, lon, radiusM = 10000) {
      const all = await getAll("coverage");
      const matches = all
        .filter((r) => r.operator === operator)
        .map((r) => {
          const dist =
            lat != null && lon != null
              ? Math.round(haversineMeters(lat, lon, r.latitude, r.longitude))
              : r.straight_line_distance_m;
          return { ...r, straight_line_distance_m: dist, from_offline_cache: true };
        })
        .filter((r) => r.straight_line_distance_m == null || r.straight_line_distance_m <= radiusM)
        .sort((a, b) => (a.straight_line_distance_m || 999999) - (b.straight_line_distance_m || 999999));
      return matches;
    },
    async saveRoute(targetId, routeData) {
      await putMany("routes", [
        { target_id: String(targetId), ...routeData, saved_at: new Date().toISOString() },
      ]);
    },
    async getSavedRoute(targetId) {
      try {
        return await getOne("routes", String(targetId));
      } catch (_) {
        return null;
      }
    },
    async getSummary() {
      try {
        const all = await getAll("coverage");
        const meta = await getOne("meta", "last_coverage_save");
        return { total_records: all.length, last_save: meta };
      } catch (_) {
        return { total_records: 0, last_save: null };
      }
    },
  };
})();
