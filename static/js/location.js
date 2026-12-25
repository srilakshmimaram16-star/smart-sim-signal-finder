/* Browser Geolocation (getCurrentPosition, watchPosition, clearWatch) & Compass */
(function () {
  let watchId = null;
  let lastPosition = null;
  let compassHeading = null;
  let compassReliable = false;
  let orientationListener = null;

  function toBearingDeg(lat1, lon1, lat2, lon2) {
    const toRad = (d) => (d * Math.PI) / 180;
    const toDeg = (r) => (r * 180) / Math.PI;
    const dLon = toRad(lon2 - lon1);
    const y = Math.sin(dLon) * Math.cos(toRad(lat2));
    const x =
      Math.cos(toRad(lat1)) * Math.sin(toRad(lat2)) -
      Math.sin(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.cos(dLon);
    return (toDeg(Math.atan2(y, x)) + 360) % 360;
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

  function normalizePos(pos) {
    const c = pos.coords;
    return {
      latitude: c.latitude,
      longitude: c.longitude,
      accuracy: c.accuracy,
      heading: Number.isFinite(c.heading) && c.heading >= 0 ? c.heading : null,
      speed: Number.isFinite(c.speed) ? c.speed : null,
      timestamp: pos.timestamp || Date.now(),
    };
  }

  function describeGeoError(err) {
    if (!err) return I18N.t("gps_unavailable");
    if (err.code === 1) return I18N.t("gps_denied");
    if (err.code === 2) return I18N.t("gps_unavailable");
    if (err.code === 3) return "GPS request timed out. Move to an open area and retry.";
    return err.message || I18N.t("gps_unavailable");
  }

  async function enableCompass() {
    if (orientationListener) return compassReliable;
    if (typeof DeviceOrientationEvent === "undefined") {
      compassReliable = false;
      return false;
    }
    try {
      if (typeof DeviceOrientationEvent.requestPermission === "function") {
        const res = await DeviceOrientationEvent.requestPermission();
        if (res !== "granted") {
          compassReliable = false;
          return false;
        }
      }
    } catch (_) {
      compassReliable = false;
      return false;
    }

    orientationListener = (ev) => {
      if (typeof ev.webkitCompassHeading === "number" && !Number.isNaN(ev.webkitCompassHeading)) {
        compassHeading = ev.webkitCompassHeading;
        compassReliable = true;
      } else if (ev.absolute === true && typeof ev.alpha === "number" && !Number.isNaN(ev.alpha)) {
        compassHeading = (360 - ev.alpha) % 360;
        compassReliable = true;
      }
    };
    window.addEventListener("deviceorientationabsolute", orientationListener, true);
    window.addEventListener("deviceorientation", orientationListener, true);
    return true;
  }

  function disableCompass() {
    if (orientationListener) {
      window.removeEventListener("deviceorientationabsolute", orientationListener, true);
      window.removeEventListener("deviceorientation", orientationListener, true);
      orientationListener = null;
    }
    compassHeading = null;
    compassReliable = false;
  }

  window.LocationHelper = {
    haversineMeters,
    toBearingDeg,
    getLastPosition: () => lastPosition,
    getCurrentHeading() {
      // Prefer GPS course when actively moving (>0.8 m/s)
      if (lastPosition && lastPosition.speed && lastPosition.speed > 0.8 && lastPosition.heading != null) {
        return { heading: lastPosition.heading, source: "gps_course" };
      }
      if (compassReliable && compassHeading != null) {
        return { heading: compassHeading, source: "compass" };
      }
      return { heading: null, source: "unavailable" };
    },
    enableCompass,
    disableCompass,
    getCurrentPosition(options = {}) {
      return new Promise((resolve, reject) => {
        if (!("geolocation" in navigator)) {
          reject(new Error(I18N.t("gps_unavailable")));
          return;
        }
        navigator.geolocation.getCurrentPosition(
          (pos) => {
            lastPosition = normalizePos(pos);
            resolve(lastPosition);
          },
          (err) => reject(new Error(describeGeoError(err))),
          {
            enableHighAccuracy: true,
            timeout: 15000,
            maximumAge: 5000,
            ...options,
          }
        );
      });
    },
    startWatch(onUpdate, onError) {
      if (!("geolocation" in navigator)) {
        onError && onError(new Error(I18N.t("gps_unavailable")));
        return false;
      }
      this.stopWatch();
      watchId = navigator.geolocation.watchPosition(
        (pos) => {
          lastPosition = normalizePos(pos);
          onUpdate && onUpdate(lastPosition);
        },
        (err) => onError && onError(new Error(describeGeoError(err))),
        {
          enableHighAccuracy: true,
          timeout: 20000,
          maximumAge: 2000,
        }
      );
      return true;
    },
    stopWatch() {
      if (watchId !== null && "geolocation" in navigator) {
        navigator.geolocation.clearWatch(watchId);
        watchId = null;
      }
      disableCompass();
    },
    isWatching: () => watchId !== null,
  };
})();
