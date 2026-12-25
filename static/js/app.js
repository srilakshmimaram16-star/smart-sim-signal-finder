/* Smart SIM Signal Finder — Main Frontend Controller */
(function () {
  const cfg = window.APP_CONFIG || {};

  let state = {
    operator: "Jio",
    language: "en",
    radiusM: 1000,
    includeDemo: false,
    candidates: [],
    recommendedId: null,
    selectedCandidate: null,
    lastSearchResponse: null,
    lastRouteResult: null,
    nativeSimVerified: false, // NEVER set true without trusted native bridge!
  };

  let map = null;
  let userMarker = null;
  let accuracyCircle = null;
  let searchRadiusCircle = null;
  let candidateLayer = null;
  let routeLayer = null;

  // ---------------------------------------------------------------------------
  // UI Helpers
  // ---------------------------------------------------------------------------
  function showAlert(text, kind = "warning", onRetry = null) {
    const box = document.getElementById("globalAlert");
    const txt = document.getElementById("globalAlertText");
    const retry = document.getElementById("globalAlertRetry");
    box.className = `alert alert-${kind}`;
    txt.textContent = text;
    if (onRetry) {
      retry.classList.remove("hidden");
      retry.onclick = onRetry;
    } else {
      retry.classList.add("hidden");
      retry.onclick = null;
    }
    box.classList.remove("hidden");
  }

  function hideAlert() {
    document.getElementById("globalAlert").classList.add("hidden");
  }

  function setLoading(show, text = "Loading...") {
    const bar = document.getElementById("loadingBar");
    document.getElementById("loadingText").textContent = text;
    bar.classList.toggle("hidden", !show);
  }

  function updateOnlineBadge() {
    const badge = document.getElementById("onlineStatusBadge");
    if (navigator.onLine) {
      badge.textContent = "Online";
      badge.className = "badge badge-info";
    } else {
      badge.textContent = "Offline";
      badge.className = "badge badge-warning";
    }
  }

  async function updateSavedBadge() {
    const summary = await OfflineStore.getSummary();
    const badge = document.getElementById("offlineSavedBadge");
    if (summary.total_records > 0) {
      const dt = summary.last_save?.saved_at
        ? new Date(summary.last_save.saved_at).toLocaleDateString()
        : "";
      badge.textContent = `Saved: ${summary.total_records}${dt ? ` (${dt})` : ""}`;
      badge.className = "badge badge-success";
    } else {
      badge.textContent = "Saved: None";
      badge.className = "badge badge-neutral";
    }
  }

  function updateGpsUI(pos) {
    const statusEl = document.getElementById("gpsStatusText");
    const coordsEl = document.getElementById("gpsCoordsText");
    if (!pos) return;
    const acc = Math.round(pos.accuracy || 0);
    const poorThreshold = cfg.thresholds?.poor_gps_accuracy_m || 40;
    statusEl.textContent = acc > poorThreshold ? `Poor accuracy (±${acc} m)` : `Active (±${acc} m)`;
    statusEl.className = acc > poorThreshold ? "status-value sim-unavailable" : "status-value sim-live-ok";
    coordsEl.textContent = `${pos.latitude.toFixed(5)}, ${pos.longitude.toFixed(5)}`;
    updateUserMarker(pos);
  }

  // ---------------------------------------------------------------------------
  // Leaflet Map
  // ---------------------------------------------------------------------------
  function initMap() {
    if (typeof L === "undefined") {
      document.getElementById("map").innerHTML =
        "<p style='padding:16px'>Map library unavailable (possibly offline). Use distance & direction panel.</p>";
      return;
    }
    map = L.map("map", { zoomControl: true }).setView([20.5937, 78.9629], 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);
    candidateLayer = L.layerGroup().addTo(map);
    routeLayer = L.layerGroup().addTo(map);
  }

  function updateUserMarker(pos) {
    if (!map) return;
    const ll = [pos.latitude, pos.longitude];
    if (!userMarker) {
      userMarker = L.circleMarker(ll, {
        radius: 9,
        color: "#ffffff",
        weight: 3,
        fillColor: "#0b5ed7",
        fillOpacity: 1,
      })
        .bindPopup("Your Browser GPS Position (not SIM status)")
        .addTo(map);
      accuracyCircle = L.circle(ll, {
        radius: pos.accuracy || 20,
        color: "#0b5ed7",
        weight: 1,
        fillOpacity: 0.12,
      }).addTo(map);
      searchRadiusCircle = L.circle(ll, {
        radius: state.radiusM,
        color: "#15803d",
        weight: 1.5,
        dashArray: "6 6",
        fillOpacity: 0.04,
      }).addTo(map);
      map.fitBounds(searchRadiusCircle.getBounds(), { padding: [24, 24], maxZoom: 16 });
    } else {
      userMarker.setLatLng(ll);
      accuracyCircle.setLatLng(ll).setRadius(pos.accuracy || 20);
      if (searchRadiusCircle) {
        searchRadiusCircle.setLatLng(ll).setRadius(state.radiusM);
      }
    }
  }

  function updateActionHint() {
    const el = document.getElementById("actionHintText");
    if (!el) return;
    if (NavEngine.getState().active) {
      el.textContent = I18N.t("hint_nav_active");
    } else if (state.selectedCandidate) {
      el.textContent = I18N.t("hint_ready_nav");
    } else if (state.candidates.length > 0) {
      el.textContent = I18N.t("hint_select_point");
    } else if (state.lastSearchResponse && state.lastSearchResponse.status === "no_data") {
      el.textContent = I18N.t("hint_no_data");
    } else {
      el.textContent = I18N.t("hint_step1_find");
    }
  }

  async function checkGpsNow() {
    hideAlert();
    setLoading(true, "Reading browser GPS...");
    try {
      const pos = await LocationHelper.getCurrentPosition();
      updateGpsUI(pos);
      if (map && searchRadiusCircle) {
        map.fitBounds(searchRadiusCircle.getBounds(), { padding: [24, 24], maxZoom: 16 });
      }
      showAlert(
        `GPS active (±${Math.round(pos.accuracy || 0)} m). Tap "Find Nearby Signal" to search coverage around you.`,
        "success"
      );
      updateActionHint();
    } catch (err) {
      showAlert(err.message, "error", checkGpsNow);
    } finally {
      setLoading(false);
    }
  }

  function markerColor(c) {
    if (c.is_demo) return "#d97706";
    if (c.coverage_type === "measured") return "#15803d";
    if (c.coverage_type === "predicted") return "#0b5ed7";
    return "#64748b";
  }

  function renderCandidateMarkers(candidates) {
    if (!map || !candidateLayer) return;
    candidateLayer.clearLayers();
    const bounds = [];
    const userPos = LocationHelper.getLastPosition();
    if (userPos) bounds.push([userPos.latitude, userPos.longitude]);

    candidates.forEach((c) => {
      const color = markerColor(c);
      const isSelected = state.selectedCandidate && state.selectedCandidate.id === c.id;
      const m = L.circleMarker([c.latitude, c.longitude], {
        radius: isSelected ? 12 : 9,
        color: isSelected ? "#0f172a" : "#ffffff",
        weight: isSelected ? 3 : 2,
        fillColor: color,
        fillOpacity: 0.92,
      }).addTo(candidateLayer);

      const safeTitle = `${c.operator} — ${c.confidence_label || c.coverage_type}`;
      m.bindPopup(
        `<strong>${escapeHtml(safeTitle)}</strong><br/>` +
          `Source: ${escapeHtml(c.source || "")}<br/>` +
          `Straight-line: ${Math.round(c.straight_line_distance_m || 0)} m`
      );
      m.on("click", () => selectCandidate(c));
      bounds.push([c.latitude, c.longitude]);
    });

    if (bounds.length >= 2) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 16 });
    }
  }

  function renderRouteOnMap(routeResult) {
    if (!map || !routeLayer) return;
    routeLayer.clearLayers();
    if (routeResult && routeResult.status === "ok" && Array.isArray(routeResult.geometry_latlon)) {
      const line = L.polyline(routeResult.geometry_latlon, {
        color: "#15803d",
        weight: 6,
        opacity: 0.88,
      }).addTo(routeLayer);
      map.fitBounds(line.getBounds(), { padding: [40, 40], maxZoom: 17 });
    }
  }

  function escapeHtml(str) {
    return String(str || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  // ---------------------------------------------------------------------------
  // Coverage Search (Online & Offline)
  // ---------------------------------------------------------------------------
  function renderCandidatesList(candidates) {
    const listEl = document.getElementById("candidatesList");
    const emptyEl = document.getElementById("candidatesEmpty");
    const helpEl = document.getElementById("noDataHelpBox");
    listEl.innerHTML = "";

    if (!candidates.length) {
      emptyEl.classList.remove("hidden");
      emptyEl.querySelector("p").textContent = I18N.t("no_data_found", {
        operator: state.operator,
        radius: state.radiusM,
      });
      if (helpEl) helpEl.classList.remove("hidden");
      return;
    }

    emptyEl.classList.add("hidden");
    if (helpEl) helpEl.classList.add("hidden");
    candidates.forEach((c) => {
      const card = document.createElement("article");
      const isRec = c.id === state.recommendedId;
      const isSel = state.selectedCandidate && state.selectedCandidate.id === c.id;
      card.className = `candidate-card${isRec ? " recommended" : ""}${isSel ? " selected" : ""}`;

      const top = document.createElement("div");
      top.className = "candidate-top";
      const opBadge = document.createElement("strong");
      opBadge.textContent = `${c.operator} · ${NavEngine.formatDist(c.straight_line_distance_m)} (${c.direction || ""})`;
      top.appendChild(opBadge);

      const badge = document.createElement("span");
      badge.className = c.is_demo
        ? "badge badge-warning"
        : c.coverage_type === "measured" && c.service_status === "IN_SERVICE"
        ? "badge badge-success"
        : c.coverage_type === "predicted"
        ? "badge badge-info"
        : "badge badge-neutral";
      badge.textContent = c.confidence_label || c.coverage_type;
      top.appendChild(badge);
      card.appendChild(top);

      if (isRec) {
        const rec = document.createElement("span");
        rec.className = "badge badge-success";
        rec.textContent = I18N.t("recommended_badge");
        card.appendChild(rec);
      }

      const meta = document.createElement("div");
      meta.className = "candidate-meta";
      const dateStr = c.recorded_at ? new Date(c.recorded_at).toLocaleString() : "Unknown date";
      meta.textContent =
        `Source: ${c.source}\nUpdated: ${dateStr}` +
        (c.signal_dbm != null ? `\nHistorical signal: ${c.signal_dbm} dBm` : "") +
        (c.is_stale ? " [OLD DATA]" : "") +
        (c.from_offline_cache ? " [OFFLINE SAVED]" : "");
      meta.style.whiteSpace = "pre-line";
      card.appendChild(meta);

      if (c.landmark) {
        const lm = document.createElement("div");
        lm.className = "small-note";
        lm.textContent = `Near landmark: ${c.landmark} (walking reference only, not proof of coverage).`;
        card.appendChild(lm);
      }

      const lim = document.createElement("div");
      lim.className = "small-note muted";
      lim.textContent = c.limitations || "";
      card.appendChild(lim);

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = isSel ? "btn btn-sm btn-success" : "btn btn-sm btn-primary";
      btn.textContent = isSel ? I18N.t("selected_badge") : I18N.t("select_candidate");
      btn.addEventListener("click", () => selectCandidate(c));
      card.appendChild(btn);

      listEl.appendChild(card);
    });
  }

  function selectCandidate(candidate) {
    state.selectedCandidate = candidate;
    document.getElementById("startNavBtn").disabled = false;
    renderCandidatesList(state.candidates);
    renderCandidateMarkers(state.candidates);
    document.getElementById("straightDistanceText").textContent = NavEngine.formatDist(
      candidate.straight_line_distance_m
    );
    document.getElementById("bearingText").textContent =
      candidate.bearing_deg != null ? `${Math.round(candidate.bearing_deg)}° (${candidate.direction || ""})` : "--";
    document.getElementById("nextInstructionText").textContent =
      `Selected: ${candidate.landmark || candidate.source}. Tap Start Navigation.`;
    updateActionHint();
  }

  async function findNearbySignal() {
    hideAlert();
    setLoading(true, "Requesting GPS location...");
    try {
      const pos = await LocationHelper.getCurrentPosition();
      updateGpsUI(pos);

      if (!navigator.onLine) {
        await searchOfflineRecords(pos);
        return;
      }

      setLoading(true, `Searching ${state.operator} coverage data...`);
      const resp = await fetch("/api/coverage/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          operator: state.operator,
          latitude: pos.latitude,
          longitude: pos.longitude,
          radius_m: state.radiusM,
          include_demo: state.includeDemo,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.message || "Coverage search failed.");

      state.lastSearchResponse = data;
      state.candidates = data.candidates || [];
      state.recommendedId = data.recommended_id;
      state.selectedCandidate = null;
      document.getElementById("startNavBtn").disabled = true;

      document.getElementById("dataModeText").textContent = data.is_demo_mode
        ? "DEMO ONLY (not real!)"
        : `Real (${data.provider})`;

      renderCandidatesList(state.candidates);
      renderCandidateMarkers(state.candidates);

      if (data.recommended_id) {
        const rec = state.candidates.find((c) => c.id === data.recommended_id);
        if (rec) selectCandidate(rec);
      }

      if (data.status === "no_data") {
        showAlert(data.message, "warning", findNearbySignal);
      } else if (data.warnings && data.warnings.length) {
        showAlert(data.warnings.join(" "), data.is_demo_mode ? "warning" : "info");
      }
      updateActionHint();
    } catch (err) {
      showAlert(err.message, "error", findNearbySignal);
    } finally {
      setLoading(false);
    }
  }

  async function searchOfflineRecords(posArg = null) {
    const pos = posArg || LocationHelper.getLastPosition();
    const matches = await OfflineStore.searchSavedCoverage(
      state.operator,
      pos?.latitude,
      pos?.longitude,
      Math.max(state.radiusM, 5000)
    );
    state.candidates = matches;
    state.recommendedId = matches[0]?.id || null;
    state.selectedCandidate = matches[0] || null;
    renderCandidatesList(matches);
    renderCandidateMarkers(matches);
    if (!matches.length) {
      showAlert(I18N.t("offline_no_saved", { operator: state.operator }), "warning");
      document.getElementById("startNavBtn").disabled = true;
    } else {
      showAlert(I18N.t("offline_loaded", { count: matches.length }), "warning");
      document.getElementById("startNavBtn").disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Walking Navigation
  // ---------------------------------------------------------------------------
  async function requestWalkingRoute(startPos, target) {
    if (!navigator.onLine) {
      const saved = await OfflineStore.getSavedRoute(target.id);
      if (saved && saved.status === "ok") return saved;
      return {
        status: "route_unavailable",
        message: "Offline: no saved walking route for this destination.",
      };
    }

    const resp = await fetch("/api/route/walk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        start_lat: startPos.latitude,
        start_lon: startPos.longitude,
        end_lat: target.latitude,
        end_lon: target.longitude,
      }),
    });
    const data = await resp.json();
    if (data.status === "ok") {
      await OfflineStore.saveRoute(target.id, data).catch(() => {});
    }
    return data;
  }

  async function startNavigation() {
    if (!state.selectedCandidate) return;
    hideAlert();
    setLoading(true, "Requesting pedestrian walking route...");
    try {
      const pos = LocationHelper.getLastPosition() || (await LocationHelper.getCurrentPosition());
      updateGpsUI(pos);
      await LocationHelper.enableCompass();

      const routeRes = await requestWalkingRoute(pos, state.selectedCandidate);
      state.lastRouteResult = routeRes;
      renderRouteOnMap(routeRes);

      if (routeRes.status !== "ok") {
        showAlert(
          `${routeRes.message || "Walking route unavailable."} ${routeRes.warning || ""}`,
          "warning"
        );
      }

      NavEngine.start(state.selectedCandidate, routeRes, pos);
      document.getElementById("startNavBtn").disabled = true;
      document.getElementById("stopNavBtn").disabled = false;
      updateActionHint();

      LocationHelper.startWatch(
        (updatedPos) => {
          updateGpsUI(updatedPos);
          NavEngine.updatePosition(updatedPos, async (recalcPos, target) => {
            const refreshed = await requestWalkingRoute(recalcPos, target);
            if (refreshed.status === "ok") {
              state.lastRouteResult = refreshed;
              renderRouteOnMap(refreshed);
              NavEngine.start(target, refreshed, recalcPos);
            }
          });
        },
        (err) => showAlert(err.message, "error")
      );
    } catch (err) {
      showAlert(err.message, "error", startNavigation);
    } finally {
      setLoading(false);
    }
  }

  function stopNavigation() {
    LocationHelper.stopWatch();
    NavEngine.stop();
    if (routeLayer) routeLayer.clearLayers();
    document.getElementById("stopNavBtn").disabled = true;
    document.getElementById("startNavBtn").disabled = !state.selectedCandidate;
    updateActionHint();
    VoiceHelper.speak(I18N.t("nav_stopped"), { priority: 2, key: "nav_stop", cooldownMs: 1000 });
  }

  // ---------------------------------------------------------------------------
  // Offline Save Area
  // ---------------------------------------------------------------------------
  async function saveAreaOffline() {
    setLoading(true, "Saving area data for offline use...");
    try {
      let recordsToSave = state.candidates;
      if (navigator.onLine) {
        const pos = LocationHelper.getLastPosition();
        const params = new URLSearchParams({ operator: state.operator });
        if (pos) {
          params.set("latitude", pos.latitude);
          params.set("longitude", pos.longitude);
          params.set("radius_m", String(Math.max(state.radiusM, 5000)));
        }
        if (state.includeDemo) params.set("include_demo", "true");
        const resp = await fetch(`/api/coverage/saved?${params.toString()}`);
        const data = await resp.json();
        if (resp.ok && Array.isArray(data.records)) {
          recordsToSave = data.records;
        }
      }
      await OfflineStore.savePreferences(state.operator, state.language);
      const res = await OfflineStore.saveCoverageRecords(recordsToSave, state.operator);
      await updateSavedBadge();
      showAlert(
        res.count > 0
          ? `Saved ${res.count} ${state.operator} coverage record(s) offline (${new Date(res.saved_at).toLocaleString()}). Note: map tiles are not bulk-downloaded.`
          : "Preferences saved offline, but no coverage records were available to cache yet.",
        res.count > 0 ? "success" : "warning"
      );
    } catch (err) {
      showAlert(`Offline save failed: ${err.message}`, "error");
    } finally {
      setLoading(false);
    }
  }

  // ---------------------------------------------------------------------------
  // Recharge Plans
  // ---------------------------------------------------------------------------
  async function loadPlans() {
    const listEl = document.getElementById("plansList");
    const planType = document.getElementById("planTypeFilter").value;
    const circle = document.getElementById("planCircleFilter").value.trim();

    if (!navigator.onLine) {
      listEl.innerHTML = "<p class='muted small-note'>Offline: recharge plan lookup requires internet.</p>";
      return;
    }
    const params = new URLSearchParams({ operator: state.operator });
    if (planType !== "all") params.set("plan_type", planType);
    if (circle) params.set("circle", circle);

    try {
      const resp = await fetch(`/api/plans?${params.toString()}`);
      const data = await resp.json();
      listEl.innerHTML = "";

      (data.plans || []).forEach((p) => {
        const div = document.createElement("div");
        div.className = "plan-item";

        const head = document.createElement("div");
        head.className = "plan-head";
        const title = document.createElement("strong");
        title.textContent = `${p.operator} — ${p.plan_name}`;
        head.appendChild(title);

        const badge = document.createElement("span");
        badge.className =
          p.verification_status === "verified" && !p.is_stale
            ? "badge badge-success"
            : p.is_stale
            ? "badge badge-danger"
            : "badge badge-warning";
        badge.textContent = p.is_stale ? "STALE" : p.verification_status.replaceAll("_", " ");
        head.appendChild(badge);
        div.appendChild(head);

        const details = document.createElement("div");
        details.className = "small-note muted";
        if (p.price_inr != null) {
          details.textContent = `₹${p.price_inr} · Validity: ${p.validity_days ?? "?"} days · Circle: ${p.circle} · Verified: ${p.last_verified_at ? new Date(p.last_verified_at).toLocaleDateString() : "No"}`;
        } else {
          details.textContent = `Circle: ${p.circle} · ${p.tech_tags || ""} · ${p.notes || "Check official site for current pricing."}`;
        }
        div.appendChild(details);

        if (p.source_url && p.source_url.startsWith("https://")) {
          const link = document.createElement("a");
          link.href = p.source_url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.className = "plan-link";
          link.textContent = "Open official operator page ↗";
          div.appendChild(link);
        }

        listEl.appendChild(div);
      });
    } catch (err) {
      listEl.innerHTML = `<p class='muted small-note'>Failed to load plans: ${escapeHtml(err.message)}</p>`;
    }
  }

  // ---------------------------------------------------------------------------
  // Admin CSV Import
  // ---------------------------------------------------------------------------
  function initAdminImport() {
    const form = document.getElementById("csvImportForm");
    const resultEl = document.getElementById("csvImportResult");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const token = document.getElementById("adminTokenInput").value.trim();
      const file = document.getElementById("csvFileInput").files[0];
      const isDemo = document.getElementById("csvIsDemoCheckbox").checked;
      if (!token || !file) return;

      const fd = new FormData();
      fd.append("file", file);
      fd.append("is_demo", isDemo ? "true" : "false");

      resultEl.textContent = "Validating and importing...";
      try {
        const resp = await fetch("/api/admin/coverage/import", {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          body: fd,
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.message || "Import failed.");
        resultEl.textContent =
          `Imported: ${data.imported}, Duplicates skipped: ${data.skipped_duplicates}, Errors: ${(data.errors || []).length}`;
        if ((data.errors || []).length) {
          resultEl.textContent += ` (First error row ${data.errors[0].row}: ${data.errors[0].error})`;
        }
      } catch (err) {
        resultEl.textContent = `Error: ${err.message}`;
      }
    });
  }

  // ---------------------------------------------------------------------------
  // Health & Provider Status
  // ---------------------------------------------------------------------------
  async function loadBackendHealth() {
    const provEl = document.getElementById("providerStatusText");
    const aiBadge = document.getElementById("aiModeBadge");
    if (!navigator.onLine) {
      provEl.textContent = "Offline (local saved data only)";
      aiBadge.textContent = "Offline";
      return;
    }
    try {
      const resp = await fetch("/api/health");
      const data = await resp.json();
      const cov = data.providers?.coverage?.provider || "database";
      const covNote = cov === "database" ? "DB only (no API key)" : cov;
      const rte = data.providers?.routing?.configured ? data.providers.routing.provider : "not configured (add ORS_API_KEY)";
      provEl.textContent = `Coverage: ${covNote} · Routing: ${rte}`;
      if (data.providers?.llm?.configured) {
        aiBadge.textContent = `LLM: ${data.providers.llm.provider}`;
        aiBadge.className = "badge badge-success";
      } else {
        aiBadge.textContent = "Local FAQ Fallback";
        aiBadge.className = "badge badge-warning";
      }
    } catch (_) {
      provEl.textContent = "Backend unreachable";
    }
  }

  // ---------------------------------------------------------------------------
  // Optional Trusted Native Android Bridge Hook
  // Only called by the Android Companion WebView/Bridge when REAL TelephonyManager
  // confirms service transitions. Never called by GPS arrival!
  // ---------------------------------------------------------------------------
  window.SmartSimNativeCallback = function (payload) {
    if (!payload || payload.source !== "android_telephony_verified") return;
    const simEl = document.getElementById("simStatusText");
    const serviceState = payload.service_state;
    const op = payload.operator || state.operator;

    if (serviceState === "IN_SERVICE") {
      simEl.textContent = `Live: IN_SERVICE (${op})`;
      simEl.className = "status-value sim-live-ok";
      if (!state.nativeSimVerified && payload.transitioned_from_no_service === true) {
        state.nativeSimVerified = true;
        VoiceHelper.speak(I18N.t("native_signal_detected", { operator: op }), {
          priority: 3,
          force: true,
        });
        showAlert(I18N.t("native_signal_detected", { operator: op }), "success");
      }
    } else {
      state.nativeSimVerified = false;
      simEl.textContent = `Live: ${serviceState} (${op})`;
      simEl.className = "status-value sim-unavailable";
    }
  };

  // ---------------------------------------------------------------------------
  // Bootstrap
  // ---------------------------------------------------------------------------
  async function init() {
    await OfflineStore.init();
    I18N.setLang("en");
    VoiceHelper.init();
    initMap();
    initAdminImport();

    if (cfg.demo_mode_enabled) {
      document.getElementById("demoToggleRow").classList.remove("hidden");
    }
    if (cfg.thresholds) {
      NavEngine.setThresholds(cfg.thresholds);
    }

    // Restore saved operator/language preferences
    const prefs = await OfflineStore.loadPreferences();
    if (prefs) {
      if (prefs.operator) state.operator = prefs.operator;
      if (prefs.language) {
        state.language = prefs.language;
        document.getElementById("languageSelect").value = prefs.language;
        I18N.setLang(prefs.language);
        VoiceHelper.refreshVoices();
      }
      document.querySelectorAll(".pill[data-operator]").forEach((p) => {
        p.classList.toggle("active", p.getAttribute("data-operator") === state.operator);
      });
    }

    // Operator pills
    document.querySelectorAll(".pill[data-operator]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.operator = btn.getAttribute("data-operator");
        document.getElementById("operatorSelect").value = state.operator;
        document.querySelectorAll(".pill[data-operator]").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        OfflineStore.savePreferences(state.operator, state.language);
        loadPlans();
      });
    });

    // Language select
    document.getElementById("languageSelect").addEventListener("change", (e) => {
      state.language = e.target.value;
      I18N.setLang(state.language);
      VoiceHelper.refreshVoices();
      updateActionHint();
      OfflineStore.savePreferences(state.operator, state.language);
    });

    document.getElementById("radiusSelect").addEventListener("change", (e) => {
      state.radiusM = parseInt(e.target.value, 10) || 1000;
      if (searchRadiusCircle && map) {
        searchRadiusCircle.setRadius(state.radiusM);
        map.fitBounds(searchRadiusCircle.getBounds(), { padding: [24, 24], maxZoom: 16 });
      }
    });

    document.getElementById("includeDemoCheckbox").addEventListener("change", (e) => {
      state.includeDemo = e.target.checked;
      document.getElementById("dataModeText").textContent = state.includeDemo
        ? "DEMO mode requested (synthetic)"
        : "Real data only";
    });

    document.getElementById("checkGpsNowBtn").addEventListener("click", checkGpsNow);
    document.getElementById("enableCompassBtn").addEventListener("click", async () => {
      const ok = await LocationHelper.enableCompass();
      showAlert(
        ok
          ? "Compass enabled! Arrow will rotate when navigation starts."
          : "Compass sensor unavailable or denied on this device. Use map and text directions.",
        ok ? "success" : "warning"
      );
    });
    document.getElementById("findSignalBtn").addEventListener("click", findNearbySignal);
    document.getElementById("startNavBtn").addEventListener("click", startNavigation);
    document.getElementById("stopNavBtn").addEventListener("click", stopNavigation);
    document.getElementById("saveOfflineBtn").addEventListener("click", saveAreaOffline);
    document.getElementById("loadOfflineCandidatesBtn").addEventListener("click", () => searchOfflineRecords());
    document.getElementById("refreshPlansBtn").addEventListener("click", loadPlans);
    document.getElementById("planTypeFilter").addEventListener("change", loadPlans);

    const toggleVoiceBtn = document.getElementById("toggleVoiceBtn");
    toggleVoiceBtn.addEventListener("click", () => {
      const next = !VoiceHelper.isEnabled();
      VoiceHelper.setEnabled(next);
      toggleVoiceBtn.textContent = I18N.t(next ? "mute_voice" : "enable_voice");
      toggleVoiceBtn.className = next ? "btn btn-success btn-lg" : "btn btn-outline btn-lg";
      if (next) {
        VoiceHelper.speak(I18N.t("voice_test_phrase"), { priority: 2, force: true });
      }
    });

    document.getElementById("testVoiceBtn").addEventListener("click", () => {
      const spoke = VoiceHelper.speak(I18N.t("voice_test_phrase"), { priority: 3, force: true });
      if (!spoke) {
        showAlert(I18N.t("voice_missing", { locale: I18N.getLocale() }), "warning");
      }
    });

    AIChat.init(() => ({
      operator: state.operator,
      circle: document.getElementById("planCircleFilter").value.trim(),
      coverage_context: state.candidates.length ? { candidates: state.candidates.slice(0, 5) } : null,
      nav_context: NavEngine.getState(),
    }));

    window.addEventListener("online", () => {
      updateOnlineBadge();
      loadBackendHealth();
      loadPlans();
    });
    window.addEventListener("offline", updateOnlineBadge);

    updateOnlineBadge();
    updateActionHint();
    await updateSavedBadge();
    await loadBackendHealth();
    await loadPlans();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
