/* Real-time walking navigation progress, off-route detection & arrow guidance */
(function () {
  let state = {
    active: false,
    target: null,
    route: null, // null if straight-line-only fallback
    remainingDistanceM: null,
    straightDistanceM: null,
    remainingDurationS: null,
    offRoute: false,
    arrived: false,
    nextInstruction: "",
    lastRecalcAt: 0,
    thresholds: {
      off_route_m: 45,
      recalc_cooldown_s: 25,
      arrival_m: 25,
      poor_gps_accuracy_m: 40,
    },
  };

  function pointToSegmentDistM(lat, lon, aLat, aLon, bLat, bLon) {
    const R = 6371000;
    const toRad = (d) => (d * Math.PI) / 180;
    const cosLat = Math.cos(toRad(aLat));
    const px = toRad(lon - aLon) * cosLat * R;
    const py = toRad(lat - aLat) * R;
    const bx = toRad(bLon - aLon) * cosLat * R;
    const by = toRad(bLat - aLat) * R;
    const lenSq = bx * bx + by * by;
    if (lenSq <= 1e-6) return Math.hypot(px, py);
    const t = Math.max(0, Math.min(1, (px * bx + py * by) / lenSq));
    return Math.hypot(px - t * bx, py - t * by);
  }

  function distanceToPolylineM(lat, lon, poly) {
    if (!poly || poly.length < 2) return Infinity;
    let best = Infinity;
    for (let i = 0; i < poly.length - 1; i++) {
      const d = pointToSegmentDistM(lat, lon, poly[i][0], poly[i][1], poly[i + 1][0], poly[i + 1][1]);
      if (d < best) best = d;
    }
    return best;
  }

  function formatDist(m) {
    if (m == null || !Number.isFinite(m)) return "--";
    if (m < 1000) return `${Math.round(m)} m`;
    return `${(m / 1000).toFixed(2)} km`;
  }

  function formatDuration(s) {
    if (s == null || !Number.isFinite(s)) return "--";
    const mins = Math.max(1, Math.round(s / 60));
    return `${mins} min`;
  }

  function cardinal(deg) {
    const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
    return dirs[Math.round(deg / 45) % 8];
  }

  function localizeStepInstruction(raw) {
    if (!raw) return I18N.t("nav_continue_straight");
    const low = raw.toLowerCase();
    if (low.includes("left")) return `${I18N.t("nav_turn_left")} (${raw})`;
    if (low.includes("right")) return `${I18N.t("nav_turn_right")} (${raw})`;
    if (low.includes("straight") || low.includes("continue") || low.includes("depart")) {
      return `${I18N.t("nav_continue_straight")} (${raw})`;
    }
    return raw;
  }

  function nearestStep(lat, lon, steps) {
    if (!steps || !steps.length) return null;
    let best = steps[0];
    let bestDist = Infinity;
    for (const s of steps) {
      if (!s.location) continue;
      const d = LocationHelper.haversineMeters(lat, lon, s.location[0], s.location[1]);
      if (d < bestDist) {
        bestDist = d;
        best = s;
      }
    }
    return best;
  }

  function renderUI(targetBearing, headingInfo, gpsAccuracy) {
    const arrowEl = document.getElementById("directionArrow");
    const noHeadingEl = document.getElementById("noHeadingNotice");
    const instrEl = document.getElementById("nextInstructionText");
    const badgeEl = document.getElementById("routeKindBadge");
    const straightEl = document.getElementById("straightDistanceText");
    const routeEl = document.getElementById("routeDistanceText");
    const timeEl = document.getElementById("walkingTimeText");
    const bearEl = document.getElementById("bearingText");
    const warnEl = document.getElementById("navWarningBox");
    const arrivalEl = document.getElementById("arrivalBanner");

    straightEl.textContent = formatDist(state.straightDistanceM);
    routeEl.textContent = state.route ? formatDist(state.remainingDistanceM) : "Unavailable";
    timeEl.textContent = state.route ? formatDuration(state.remainingDurationS) : "--";
    bearEl.textContent =
      targetBearing != null ? `${Math.round(targetBearing)}° (${cardinal(targetBearing)})` : "--";

    if (state.route) {
      badgeEl.textContent = I18N.t("walking_route_label");
      badgeEl.className = "badge badge-success";
    } else if (state.active) {
      badgeEl.textContent = I18N.t("straight_line_only_label");
      badgeEl.className = "badge badge-warning";
    } else {
      badgeEl.textContent = "No active route";
      badgeEl.className = "badge badge-neutral";
    }

    // Only rotate the big arrow when heading is genuinely available!
    if (state.active && targetBearing != null && headingInfo && headingInfo.heading != null) {
      const relativeDeg = (targetBearing - headingInfo.heading + 360) % 360;
      arrowEl.style.transform = `rotate(${Math.round(relativeDeg)}deg)`;
      arrowEl.classList.remove("hidden");
      noHeadingEl.classList.add("hidden");
    } else {
      arrowEl.classList.add("hidden");
      noHeadingEl.classList.remove("hidden");
      noHeadingEl.textContent = state.active
        ? I18N.t("heading_unavailable")
        : I18N.t("heading_unavailable_idle");
    }

    instrEl.textContent = state.nextInstruction || "--";

    const warnings = [];
    if (gpsAccuracy != null && gpsAccuracy > state.thresholds.poor_gps_accuracy_m) {
      warnings.push(I18N.t("nav_poor_gps", { acc: Math.round(gpsAccuracy) }));
    }
    if (state.offRoute) {
      warnings.push(I18N.t("nav_off_route"));
    }
    if (state.active && !state.route) {
      warnings.push(I18N.t("straight_line_only_label"));
    }

    if (warnings.length) {
      warnEl.textContent = warnings.join(" ");
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }

    if (state.arrived) {
      arrivalEl.textContent = I18N.t("nav_arrived");
      arrivalEl.classList.remove("hidden");
    } else {
      arrivalEl.classList.add("hidden");
    }
  }

  window.NavEngine = {
    getState: () => ({ ...state }),
    setThresholds(t) {
      if (t) state.thresholds = { ...state.thresholds, ...t };
    },
    start(target, routeResult, currentPos) {
      state.active = true;
      state.target = target;
      state.route = routeResult && routeResult.status === "ok" ? routeResult : null;
      state.offRoute = false;
      state.arrived = false;
      if (routeResult && routeResult.thresholds) {
        state.thresholds = { ...state.thresholds, ...routeResult.thresholds };
      }
      VoiceHelper.speak(I18N.t("nav_started"), { priority: 2, key: "nav_start", cooldownMs: 4000 });
      if (currentPos) this.updatePosition(currentPos, null);
    },
    stop() {
      state.active = false;
      state.offRoute = false;
      state.arrived = false;
      state.nextInstruction = "";
      renderUI(null, null, null);
    },
    updatePosition(pos, onNeedRecalc) {
      if (!state.active || !state.target || !pos) return;

      const straightM = LocationHelper.haversineMeters(
        pos.latitude,
        pos.longitude,
        state.target.latitude,
        state.target.longitude
      );
      const bearing = LocationHelper.toBearingDeg(
        pos.latitude,
        pos.longitude,
        state.target.latitude,
        state.target.longitude
      );
      state.straightDistanceM = straightM;

      // Poor GPS warning (rate-limited)
      if (pos.accuracy != null && pos.accuracy > state.thresholds.poor_gps_accuracy_m) {
        VoiceHelper.speak(I18N.t("nav_poor_gps", { acc: Math.round(pos.accuracy) }), {
          priority: 2,
          key: "poor_gps",
          cooldownMs: 30000,
        });
      }

      // Arrival check — NEVER announce "Signal detected" from GPS arrival!
      if (straightM <= state.thresholds.arrival_m) {
        state.arrived = true;
        state.offRoute = false;
        state.remainingDistanceM = state.route ? Math.min(straightM, state.remainingDistanceM || straightM) : null;
        state.remainingDurationS = state.route ? 0 : null;
        state.nextInstruction = I18N.t("nav_arrived");
        VoiceHelper.speak(I18N.t("nav_arrived"), { priority: 3, key: "arrived", cooldownMs: 60000 });
        renderUI(bearing, LocationHelper.getCurrentHeading(), pos.accuracy);
        return;
      }

      state.arrived = false;

      if (state.route && state.route.geometry_latlon) {
        const offDist = distanceToPolylineM(pos.latitude, pos.longitude, state.route.geometry_latlon);
        state.offRoute = offDist > state.thresholds.off_route_m;

        // Estimate remaining route distance (proportional/straight floor)
        const baseStraight = state.route.straight_line_distance_m || straightM;
        const ratio = baseStraight > 1 ? straightM / baseStraight : 1;
        state.remainingDistanceM = Math.max(straightM, (state.route.distance_m || straightM) * Math.min(1.5, ratio));
        state.remainingDurationS = state.remainingDistanceM / 1.25; // ~1.25 m/s walking pace

        const step = nearestStep(pos.latitude, pos.longitude, state.route.steps);
        if (state.offRoute) {
          state.nextInstruction = I18N.t("nav_off_route");
          VoiceHelper.speak(I18N.t("nav_off_route"), {
            priority: 3,
            key: "off_route",
            cooldownMs: 18000,
          });
          const now = Date.now();
          if (onNeedRecalc && now - state.lastRecalcAt > state.thresholds.recalc_cooldown_s * 1000) {
            state.lastRecalcAt = now;
            onNeedRecalc(pos, state.target);
          }
        } else {
          const instr = localizeStepInstruction(step ? step.instruction : "");
          state.nextInstruction = instr;
          const shortKey = instr.toLowerCase().includes("left")
            ? "turn_left"
            : instr.toLowerCase().includes("right")
            ? "turn_right"
            : "continue";
          VoiceHelper.speak(instr, { priority: 2, key: shortKey, cooldownMs: 16000 });
        }
      } else {
        state.offRoute = false;
        state.remainingDistanceM = null;
        state.remainingDurationS = null;
        state.nextInstruction = `${I18N.t("straight_line_only_label")} — ${Math.round(bearing)}° (${cardinal(bearing)})`;
      }

      renderUI(bearing, LocationHelper.getCurrentHeading(), pos.accuracy);
    },
    formatDist,
    formatDuration,
  };
})();
