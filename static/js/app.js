/* app.js — Live Map, Place Search (Nominatim), Real Road Routing (OSRM) & Dynamic Simulator */

let authToken = localStorage.getItem("bus_token") || null;
let currentUser = null;
let pendingOtpEmail = "";
let pollTimer = null;

// Live Map instances
let studentMap = null;
let studentMarkers = {};
let studentStopLayer = null;
let studentRouteLine = null;

let driverMap = null;
let driverMarkers = {};
let driverStopLayer = null;
let driverRouteLine = null;
let searchPreviewMarker = null;

// Cached Real Road Route (OSRM) so we only fetch when stops/destination change
const roadRouteCache = {};
let lastDriverRoadKey = "";
let lastStudentRoadKey = "";
let currentDriverRoadCoords = []; // [[lat, lng], ...] along actual roads

// Driver interactive map-click mode: null | "destination" | "stop" | "bus"
let mapPickMode = null;

// Driver GPS & Dynamic Demo Simulator state
let gpsWatchId = null;
let simTimer = null;
let simPath = [];
let simStepIndex = 0;
let driverStopsCache = [];
let driverRouteCache = null;
let seenNotifIds = new Set();

// ------------------------------------------------------------------
// Generic API Helper & Toast Notifications
// ------------------------------------------------------------------
async function api(url, method = "GET", body = null) {
  const headers = { "Content-Type": "application/json" };
  if (authToken) headers["Authorization"] = `Bearer ${authToken}`;

  const res = await fetch(url, {
    method,
    headers,
    body: body ? JSON.stringify(body) : null,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

function showToast(message, type = "info") {
  const box = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

function makeEmojiIcon(emoji) {
  return L.divIcon({
    html: `<div style="font-size:24px;line-height:1;filter:drop-shadow(0 2px 3px rgba(0,0,0,0.6))">${emoji}</div>`,
    className: "",
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });
}

function makeLiveBusIcon() {
  return L.divIcon({
    html: `<div class="bus-live-pin">🚌</div>`,
    className: "",
    iconSize: [36, 36],
    iconAnchor: [18, 18],
  });
}

function makeStopPinIcon(orderNum, status) {
  return L.divIcon({
    html: `<div class="stop-pin ${status || ""}">${orderNum}</div>`,
    className: "",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });
}

// ------------------------------------------------------------------
// Free Real-Road Routing via OSRM (traces exact streets & turns)
// ------------------------------------------------------------------
function buildWaypoints(stops, route) {
  const pts = stops.map((s) => ({ lat: s.lat, lng: s.lng }));
  if (route && route.destination_lat && route.destination_lng) {
    const last = pts[pts.length - 1];
    const sameAsLast =
      last &&
      Math.abs(last.lat - route.destination_lat) < 0.0005 &&
      Math.abs(last.lng - route.destination_lng) < 0.0005;
    if (!sameAsLast) {
      pts.push({ lat: route.destination_lat, lng: route.destination_lng });
    }
  }
  return pts;
}

async function fetchRealRoadRoute(waypoints) {
  if (waypoints.length < 2) {
    return {
      coords: waypoints.map((p) => [p.lat, p.lng]),
      distanceKm: 0,
      durationMin: 0,
      isRoad: false,
    };
  }

  const key = waypoints.map((p) => `${p.lng.toFixed(5)},${p.lat.toFixed(5)}`).join(";");
  if (roadRouteCache[key]) return roadRouteCache[key];

  const osrmUrl = `https://router.project-osrm.org/route/v1/driving/${key}?overview=full&geometries=geojson`;
  try {
    const res = await fetch(osrmUrl);
    const data = await res.json();
    if (data.code === "Ok" && data.routes && data.routes.length > 0) {
      const r = data.routes[0];
      // OSRM returns [lng, lat]; Leaflet expects [lat, lng]
      const coords = r.geometry.coordinates.map(([lng, lat]) => [lat, lng]);
      const result = {
        coords,
        distanceKm: (r.distance / 1000).toFixed(1),
        durationMin: Math.max(1, Math.round(r.duration / 60)),
        isRoad: true,
      };
      roadRouteCache[key] = result;
      return result;
    }
  } catch (err) {
    console.warn("OSRM road lookup fallback to straight line:", err);
  }

  return {
    coords: waypoints.map((p) => [p.lat, p.lng]),
    distanceKm: 0,
    durationMin: 0,
    isRoad: false,
  };
}

// ------------------------------------------------------------------
// 1. Auth, Strict Live Validation & OTP Verification
// ------------------------------------------------------------------
function switchAuthTab(tab) {
  document.getElementById("login-form").classList.toggle("hidden", tab !== "login");
  document.getElementById("signup-form").classList.toggle("hidden", tab !== "signup");
  document.getElementById("otp-form").classList.add("hidden");
  document.getElementById("tab-login").classList.toggle("active", tab === "login");
  document.getElementById("tab-signup").classList.toggle("active", tab === "signup");
}

function updatePasswordChecklist(pw) {
  document.getElementById("chk-len").classList.toggle("ok", pw.length >= 8 && !pw.includes(" "));
  document.getElementById("chk-upper").classList.toggle("ok", /[A-Z]/.test(pw));
  document.getElementById("chk-lower").classList.toggle("ok", /[a-z]/.test(pw));
  document.getElementById("chk-num").classList.toggle("ok", /[0-9]/.test(pw));
  document.getElementById("chk-sym").classList.toggle("ok", /[!@#$%^&*()\-_=+\[\]{}|;:,.<>?/]/.test(pw));
}

async function handleSignup(event) {
  event.preventDefault();
  const payload = {
    role: document.getElementById("signup-role").value,
    name: document.getElementById("signup-name").value.trim(),
    email: document.getElementById("signup-email").value.trim(),
    password: document.getElementById("signup-password").value,
  };

  try {
    const res = await api("/api/signup", "POST", payload);
    pendingOtpEmail = res.email;
    showOtpScreen(res.email, res.demo_otp || null);
    showToast(res.message, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function showOtpScreen(email, demoOtp) {
  document.getElementById("login-form").classList.add("hidden");
  document.getElementById("signup-form").classList.add("hidden");
  document.getElementById("otp-form").classList.remove("hidden");
  document.getElementById("otp-email-display").textContent = email;

  const box = document.getElementById("demo-otp-box");
  if (demoOtp) {
    box.classList.remove("hidden");
    document.getElementById("demo-otp-code").textContent = demoOtp;
  } else {
    box.classList.add("hidden");
  }
}

async function handleVerifyOtp(event) {
  event.preventDefault();
  const otp = document.getElementById("otp-input").value.trim();
  try {
    const res = await api("/api/verify-otp", "POST", { email: pendingOtpEmail, otp });
    showToast(res.message, "success");
    switchAuthTab("login");
    document.getElementById("login-email").value = pendingOtpEmail;
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleResendOtp() {
  try {
    const res = await api("/api/resend-otp", "POST", { email: pendingOtpEmail });
    showOtpScreen(pendingOtpEmail, res.demo_otp || null);
    showToast(res.message, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleLogin(event) {
  event.preventDefault();
  const email = document.getElementById("login-email").value.trim();
  const password = document.getElementById("login-password").value;

  try {
    const res = await api("/api/login", "POST", { email, password });
    authToken = res.token;
    localStorage.setItem("bus_token", authToken);
    enterApp(res.user);
    showToast(`Welcome, ${res.user.name}!`, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function logout() {
  stopDriverLiveGps();
  stopBusSimulation();
  setMapPickMode(null);
  if (pollTimer) clearInterval(pollTimer);
  authToken = null;
  currentUser = null;
  localStorage.removeItem("bus_token");

  document.getElementById("nav-user").classList.add("hidden");
  document.getElementById("student-section").classList.add("hidden");
  document.getElementById("driver-section").classList.add("hidden");
  document.getElementById("auth-section").classList.remove("hidden");
  switchAuthTab("login");
}

function enterApp(user) {
  currentUser = user;
  document.getElementById("auth-section").classList.add("hidden");
  document.getElementById("nav-user").classList.remove("hidden");
  document.getElementById("nav-user-name").textContent = user.name;

  const badge = document.getElementById("nav-role-badge");
  badge.textContent = user.role;
  badge.className = `badge badge-${user.role}`;

  if (pollTimer) clearInterval(pollTimer);

  if (user.role === "student") {
    document.getElementById("student-section").classList.remove("hidden");
    document.getElementById("driver-section").classList.add("hidden");
    refreshStudentDashboard();
    pollTimer = setInterval(refreshStudentDashboard, 3000);
  } else {
    document.getElementById("driver-section").classList.remove("hidden");
    document.getElementById("student-section").classList.add("hidden");
    refreshDriverDashboard();
    pollTimer = setInterval(refreshDriverDashboard, 3000);
  }
}

// ------------------------------------------------------------------
// 2. Student Dashboard & Live Road Map
// ------------------------------------------------------------------
async function loadAvailableRoutes() {
  const data = await api("/api/routes");
  const container = document.getElementById("routes-list");
  container.innerHTML = data.routes
    .map(
      (r) => `
      <div class="route-card">
        <h3>${r.route_name}</h3>
        <p class="muted">Bus: <strong>${r.bus_number}</strong> • Driver: <strong>${r.driver_name}</strong></p>
        <p class="muted">Destination: ${r.destination_name}</p>
        <p class="muted">Students Enrolled: <strong>${r.enrolled_count} / ${r.max_capacity}</strong></p>
        <button class="btn btn-primary btn-full" onclick="selectBusRoute(${r.id})">
          Request to Join This Bus
        </button>
      </div>`
    )
    .join("");
}

async function selectBusRoute(routeId) {
  try {
    const res = await api("/api/student/select-route", "POST", { route_id: routeId });
    showToast(res.message, "success");
    refreshStudentDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function refreshStudentDashboard() {
  try {
    const data = await api("/api/student/dashboard");
    const enr = data.enrollment;

    alertNewNotifications(data.notifications || []);

    if (!enr || enr.status === "rejected") {
      document.getElementById("student-route-picker").classList.remove("hidden");
      document.getElementById("student-pending-box").classList.add("hidden");
      document.getElementById("student-approved-view").classList.add("hidden");
      await loadAvailableRoutes();
      return;
    }

    if (enr.status === "pending") {
      document.getElementById("student-route-picker").classList.add("hidden");
      document.getElementById("student-pending-box").classList.remove("hidden");
      document.getElementById("student-approved-view").classList.add("hidden");
      document.getElementById("student-pending-text").textContent =
        `Your request for ${data.route_summary.route_name} (${data.route_summary.bus_number}) has been sent to the driver.`;
      return;
    }

    document.getElementById("student-route-picker").classList.add("hidden");
    document.getElementById("student-pending-box").classList.add("hidden");
    document.getElementById("student-approved-view").classList.remove("hidden");

    const route = data.route;
    document.getElementById("stu-driver-name").textContent = route.driver_name;
    document.getElementById("stu-bus-number").textContent = `${route.bus_number} • ${route.route_name}`;
    document.getElementById("stu-pickup-name").textContent = enr.pickup_point_name || "Assigned by driver";
    document.getElementById("stu-dest-name").textContent = route.destination_name;
    document.getElementById("stu-gps-status").textContent = route.is_sharing_location ? "🟢 LIVE" : "⚪ Offline";
    document.getElementById("stu-last-updated").textContent = `Updated: ${route.last_updated || "—"}`;

    await renderStudentMap(route, enr, data.student_location, data.stops);
    renderStudentStops(data.stops);
    renderStudentWaitHistory(data.wait_requests || []);
    renderNotifications("stu-notifications", data.notifications || []);
  } catch (err) {
    console.error("Student dashboard refresh failed:", err);
  }
}

async function renderStudentMap(route, enrollment, studentLoc, stops) {
  if (!studentMap) {
    studentMap = L.map("student-map").setView([route.bus_lat || 28.65, route.bus_lng || 77.38], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(studentMap);
    studentStopLayer = L.layerGroup().addTo(studentMap);
  }

  // Trace real road path via OSRM whenever stops or destination change
  const waypoints = buildWaypoints(stops, route);
  const roadKey = waypoints.map((p) => `${p.lat.toFixed(4)},${p.lng.toFixed(4)}`).join("|");
  if (roadKey !== lastStudentRoadKey) {
    lastStudentRoadKey = roadKey;
    const road = await fetchRealRoadRoute(waypoints);
    if (studentRouteLine) studentMap.removeLayer(studentRouteLine);
    if (road.coords.length > 1) {
      studentRouteLine = L.polyline(road.coords, {
        color: "#3b82f6",
        weight: 5,
        opacity: 0.85,
      }).addTo(studentMap);
    }
    const pill = document.getElementById("stu-route-stats");
    if (pill) {
      pill.textContent = road.isRoad
        ? `🛣️ Real Road: ${road.distanceKm} km • ~${road.durationMin} min`
        : "🛣️ Direct route shown";
    }
  }

  // Separate numbered Bus Stop pins
  studentStopLayer.clearLayers();
  stops.forEach((s) => {
    L.marker([s.lat, s.lng], { icon: makeStopPinIcon(s.stop_order, s.status) })
      .bindPopup(
        `<b>Stop #${s.stop_order}: ${s.stop_name}</b><br/>Status: ${s.status}<br/>Arrival: ${s.arrival_time || "—"} | Departure: ${s.departure_time || "—"}`
      )
      .addTo(studentStopLayer);
  });

  // Separate Live Bus marker
  if (route.bus_lat && route.bus_lng) {
    if (!studentMarkers.bus) {
      studentMarkers.bus = L.marker([route.bus_lat, route.bus_lng], {
        icon: makeLiveBusIcon(),
        zIndexOffset: 1000,
      }).addTo(studentMap);
    } else {
      studentMarkers.bus.setLatLng([route.bus_lat, route.bus_lng]);
    }
    studentMarkers.bus.bindPopup(
      `<b>Live Bus (${route.bus_number})</b><br/>Driver: ${route.driver_name}<br/>Lat: ${route.bus_lat.toFixed(4)}, Lng: ${route.bus_lng.toFixed(4)}`
    );
  }

  // Pickup Point marker
  if (enrollment.pickup_lat && enrollment.pickup_lng) {
    if (!studentMarkers.pickup) {
      studentMarkers.pickup = L.marker([enrollment.pickup_lat, enrollment.pickup_lng], {
        icon: makeEmojiIcon("🟢"),
        zIndexOffset: 500,
      }).addTo(studentMap);
    } else {
      studentMarkers.pickup.setLatLng([enrollment.pickup_lat, enrollment.pickup_lng]);
    }
    studentMarkers.pickup.bindPopup(`<b>Your Pickup Point</b><br/>${enrollment.pickup_point_name}`);
  }

  // Destination marker
  if (route.destination_lat && route.destination_lng) {
    if (!studentMarkers.dest) {
      studentMarkers.dest = L.marker([route.destination_lat, route.destination_lng], {
        icon: makeEmojiIcon("🏁"),
        zIndexOffset: 700,
      }).addTo(studentMap);
    } else {
      studentMarkers.dest.setLatLng([route.destination_lat, route.destination_lng]);
    }
    studentMarkers.dest.bindPopup(`<b>Destination</b><br/>${route.destination_name}`);
  }

  // Student's own live location marker
  if (studentLoc && studentLoc.lat && studentLoc.lng) {
    if (!studentMarkers.me) {
      studentMarkers.me = L.marker([studentLoc.lat, studentLoc.lng], {
        icon: makeEmojiIcon("📍"),
        zIndexOffset: 800,
      }).addTo(studentMap);
    } else {
      studentMarkers.me.setLatLng([studentLoc.lat, studentLoc.lng]);
    }
    studentMarkers.me.bindPopup("<b>Your Current Location</b>");
  }
}

function renderStudentStops(stops) {
  document.getElementById("stu-stops-table").innerHTML = stops
    .map(
      (s) => `
      <tr>
        <td>${s.stop_order}</td>
        <td><strong>${s.stop_name}</strong></td>
        <td><span class="badge badge-${s.status}">${s.status}</span></td>
        <td>${s.arrival_time || "—"}</td>
        <td>${s.departure_time || "—"}</td>
      </tr>`
    )
    .join("");
}

function renderStudentWaitHistory(list) {
  const el = document.getElementById("stu-wait-history");
  if (!list.length) {
    el.innerHTML = `<p class="muted">No wait requests sent yet.</p>`;
    return;
  }
  el.innerHTML = list
    .map(
      (w) => `
      <div class="item-box">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>ETA: ${w.expected_time}</strong>
          <span class="badge badge-${w.status}">${w.status}</span>
        </div>
        ${w.message ? `<p class="muted">${w.message}</p>` : ""}
      </div>`
    )
    .join("");
}

function shareStudentLocation() {
  if (!navigator.geolocation) {
    showToast("Geolocation is not supported by this browser.", "error");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      try {
        await api("/api/student/location", "POST", {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
        });
        showToast("Your live location is now pinned on the map!", "success");
        refreshStudentDashboard();
      } catch (err) {
        showToast(err.message, "error");
      }
    },
    () => showToast("Location permission denied. Enable GPS in your browser.", "error")
  );
}

function setWaitEta(val) {
  document.getElementById("wait-eta-input").value = val;
}

async function sendWaitRequest() {
  const expected_time = document.getElementById("wait-eta-input").value.trim();
  const message = document.getElementById("wait-msg-input").value.trim();
  if (!expected_time) {
    showToast("Please select or enter the time you will reach the bus.", "error");
    return;
  }
  try {
    const res = await api("/api/student/wait-request", "POST", { expected_time, message });
    document.getElementById("wait-eta-input").value = "";
    document.getElementById("wait-msg-input").value = "";
    showToast(res.message, "success");
    refreshStudentDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------------------------------------------------------------
// 3. Driver Map Place Search (like Google Maps)
// ------------------------------------------------------------------
let lastSearchResults = [];

async function searchMapPlace(event) {
  event.preventDefault();
  const query = document.getElementById("map-search-input").value.trim();
  const box = document.getElementById("map-search-results");
  if (query.length < 2) {
    showToast("Type at least 2 letters to search a place.", "error");
    return;
  }

  box.classList.remove("hidden");
  box.innerHTML = `<p class="muted">🔍 Searching "${query}" on OpenStreetMap...</p>`;

  try {
    const data = await api(`/api/search-place?q=${encodeURIComponent(query)}`);
    lastSearchResults = data.results || [];
    if (!lastSearchResults.length) {
      box.innerHTML = `<p class="muted">No locations found for "${query}". Try adding the city name.</p>`;
      return;
    }

    // Automatically preview the top match on the map right away!
    previewSearchResult(0);

    box.innerHTML = lastSearchResults
      .map(
        (item, idx) => `
        <div class="search-result-item">
          <div class="search-result-text" onclick="previewSearchResult(${idx})">
            <strong>📍 ${item.name}</strong>
            <small>${item.display_name}</small>
          </div>
          <div class="btn-group">
            <button type="button" class="btn btn-warning btn-sm" onclick="applySearchAsDestination(${idx})">🏁 Set Destination</button>
            <button type="button" class="btn btn-primary btn-sm" onclick="applySearchAsStop(${idx})">🚏 Add Stop</button>
          </div>
        </div>`
      )
      .join("");
  } catch (err) {
    box.innerHTML = `<p class="muted">Search failed: ${err.message}</p>`;
  }
}

function previewSearchResult(idx) {
  const item = lastSearchResults[idx];
  if (!item || !driverMap) return;

  driverMap.setView([item.lat, item.lng], 14);
  if (searchPreviewMarker) driverMap.removeLayer(searchPreviewMarker);
  searchPreviewMarker = L.marker([item.lat, item.lng], {
    icon: makeEmojiIcon("🔍"),
    zIndexOffset: 900,
  })
    .addTo(driverMap)
    .bindPopup(`<b>${item.name}</b><br/><small>${item.display_name}</small>`)
    .openPopup();
}

async function applySearchAsDestination(idx) {
  const item = lastSearchResults[idx];
  if (!item) return;
  document.getElementById("map-search-results").classList.add("hidden");
  if (searchPreviewMarker && driverMap) {
    driverMap.removeLayer(searchPreviewMarker);
    searchPreviewMarker = null;
  }
  await saveDestinationCoords(item.name, item.lat, item.lng);
}

async function applySearchAsStop(idx) {
  const item = lastSearchResults[idx];
  if (!item) return;
  document.getElementById("map-search-results").classList.add("hidden");
  if (searchPreviewMarker && driverMap) {
    driverMap.removeLayer(searchPreviewMarker);
    searchPreviewMarker = null;
  }
  try {
    const res = await api("/api/driver/add-stop", "POST", {
      stop_name: item.name,
      lat: item.lat,
      lng: item.lng,
    });
    showToast(res.message, "success");
    await refreshDriverDashboard();
    restartSimulationIfActive("Bus stop added — Live Demo switched to updated road path!");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------------------------------------------------------------
// 4. Driver Dashboard, Interactive Map Picking & Road-Following Simulator
// ------------------------------------------------------------------
function toggleMapPickMode(mode) {
  setMapPickMode(mapPickMode === mode ? null : mode);
}

function setMapPickMode(mode) {
  mapPickMode = mode;
  const banner = document.getElementById("map-pick-banner");
  const mapEl = document.getElementById("driver-map");

  if (!mode) {
    banner.classList.add("hidden");
    if (mapEl) mapEl.classList.remove("map-crosshair");
    return;
  }

  banner.classList.remove("hidden");
  if (mapEl) mapEl.classList.add("map-crosshair");

  if (mode === "destination") {
    banner.textContent = "🏁 Destination Pick Mode ON: Click anywhere on the map to set the new Destination point.";
  } else if (mode === "stop") {
    banner.textContent = "🚏 Add Bus Stop Mode ON: Click anywhere on the map to drop a new Bus Stop point.";
  } else if (mode === "bus") {
    banner.textContent = "🚌 Move Live Bus Mode ON: Click anywhere on the map to immediately place the live bus there.";
  }
}

async function handleDriverMapClick(e) {
  if (!mapPickMode) return;
  const lat = Number(e.latlng.lat.toFixed(5));
  const lng = Number(e.latlng.lng.toFixed(5));

  if (mapPickMode === "destination") {
    const currentName = document.getElementById("dest-name-input").value.trim() || "Custom Destination";
    const chosenName = prompt("Enter a name for this Destination point:", currentName);
    if (chosenName === null) {
      setMapPickMode(null);
      return;
    }
    const finalName = chosenName.trim() || "Custom Destination";
    setMapPickMode(null);
    await saveDestinationCoords(finalName, lat, lng);
  } else if (mapPickMode === "stop") {
    const defaultName = `Bus Stop ${driverStopsCache.length + 1}`;
    const stopName = prompt("Enter a name for this new Bus Stop:", defaultName);
    if (stopName === null) {
      setMapPickMode(null);
      return;
    }
    setMapPickMode(null);
    try {
      const res = await api("/api/driver/add-stop", "POST", {
        stop_name: stopName.trim() || defaultName,
        lat,
        lng,
      });
      showToast(res.message, "success");
      await refreshDriverDashboard();
      restartSimulationIfActive("Route stops changed — Live Demo switched to updated road path!");
    } catch (err) {
      showToast(err.message, "error");
    }
  } else if (mapPickMode === "bus") {
    setMapPickMode(null);
    try {
      const res = await api("/api/driver/location", "POST", { lat, lng });
      showToast("🚌 Live Bus point moved!", "success");
      if (res.auto_events && res.auto_events.length) {
        res.auto_events.forEach((ev) => showToast(`🔔 Auto: ${ev}`, "success"));
      }
      await refreshDriverDashboard();
      restartSimulationIfActive("Bus moved — Live Demo continuing along road path!");
    } catch (err) {
      showToast(err.message, "error");
    }
  }
}

async function refreshDriverDashboard() {
  try {
    const data = await api("/api/driver/dashboard");
    const route = data.route;
    driverRouteCache = route;
    driverStopsCache = data.stops || [];

    alertNewNotifications(data.notifications || []);

    document.getElementById("drv-student-count").textContent = `${data.student_count} / ${data.max_capacity}`;
    document.getElementById("drv-bus-info").textContent = `${route.bus_number} • ${route.route_name}`;
    document.getElementById("drv-pending-count").textContent = data.pending_students.length;
    document.getElementById("drv-wait-count").textContent = data.wait_requests.filter((w) => w.status === "pending").length;
    document.getElementById("drv-gps-status").textContent = route.is_sharing_location ? "🟢 LIVE" : "⚪ Paused";
    document.getElementById("drv-last-updated").textContent = `Updated: ${route.last_updated || "—"}`;

    const activeEl = document.activeElement;
    if (activeEl?.id !== "dest-name-input" && activeEl?.id !== "dest-lat-input" && activeEl?.id !== "dest-lng-input") {
      document.getElementById("dest-name-input").value = route.destination_name;
      document.getElementById("dest-lat-input").value = route.destination_lat;
      document.getElementById("dest-lng-input").value = route.destination_lng;
    }

    await renderDriverMap(route, data.stops);
    renderDriverStops(data.stops);
    renderPendingStudents(data.pending_students);
    renderApprovedStudents(data.approved_students, data.stops);
    renderDriverWaitRequests(data.wait_requests);
  } catch (err) {
    console.error("Driver dashboard refresh failed:", err);
  }
}

async function renderDriverMap(route, stops) {
  if (!driverMap) {
    driverMap = L.map("driver-map").setView([route.bus_lat || 28.65, route.bus_lng || 77.38], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(driverMap);
    driverStopLayer = L.layerGroup().addTo(driverMap);
    driverMap.on("click", handleDriverMapClick);
  }

  // Trace exact real-road route via OSRM whenever stops or destination change
  const waypoints = buildWaypoints(stops, route);
  const roadKey = waypoints.map((p) => `${p.lat.toFixed(4)},${p.lng.toFixed(4)}`).join("|");
  if (roadKey !== lastDriverRoadKey) {
    lastDriverRoadKey = roadKey;
    const road = await fetchRealRoadRoute(waypoints);
    currentDriverRoadCoords = road.coords;

    if (driverRouteLine) driverMap.removeLayer(driverRouteLine);
    if (road.coords.length > 1) {
      driverRouteLine = L.polyline(road.coords, {
        color: "#10b981",
        weight: 5,
        opacity: 0.85,
      }).addTo(driverMap);
    }
    const pill = document.getElementById("drv-route-stats");
    if (pill) {
      pill.textContent = road.isRoad
        ? `🛣️ Real Road: ${road.distanceKm} km • ~${road.durationMin} min`
        : "🛣️ Direct route shown";
    }
  }

  // Separate numbered Bus Stop markers
  driverStopLayer.clearLayers();
  stops.forEach((s) => {
    L.marker([s.lat, s.lng], { icon: makeStopPinIcon(s.stop_order, s.status) })
      .bindPopup(`<b>Bus Stop #${s.stop_order}: ${s.stop_name}</b><br/>Status: ${s.status}`)
      .addTo(driverStopLayer);
  });

  // Separate Live Bus marker
  if (route.bus_lat && route.bus_lng) {
    if (!driverMarkers.bus) {
      driverMarkers.bus = L.marker([route.bus_lat, route.bus_lng], {
        icon: makeLiveBusIcon(),
        zIndexOffset: 1000,
      }).addTo(driverMap);
    } else {
      driverMarkers.bus.setLatLng([route.bus_lat, route.bus_lng]);
    }
    driverMarkers.bus.bindPopup(
      `<b>Live Bus Position (${route.bus_number})</b><br/>Lat: ${route.bus_lat.toFixed(4)}, Lng: ${route.bus_lng.toFixed(4)}`
    );
  }

  // Draggable Destination marker
  if (!driverMarkers.dest) {
    driverMarkers.dest = L.marker([route.destination_lat, route.destination_lng], {
      icon: makeEmojiIcon("🏁"),
      draggable: true,
      zIndexOffset: 700,
    }).addTo(driverMap);

    driverMarkers.dest.on("dragend", async (ev) => {
      const pos = ev.target.getLatLng();
      const lat = Number(pos.lat.toFixed(5));
      const lng = Number(pos.lng.toFixed(5));
      const destName = document.getElementById("dest-name-input").value.trim() || route.destination_name;
      await saveDestinationCoords(destName, lat, lng);
    });
  } else {
    driverMarkers.dest.setLatLng([route.destination_lat, route.destination_lng]);
  }
  driverMarkers.dest.bindPopup(`<b>Destination:</b> ${route.destination_name}<br/><small>Search above or drag flag to move</small>`);
}

function renderDriverStops(stops) {
  document.getElementById("drv-stops-table").innerHTML = stops
    .map(
      (s) => `
      <tr>
        <td>${s.stop_order}</td>
        <td><strong>${s.stop_name}</strong></td>
        <td><span class="badge badge-${s.status}">${s.status}</span></td>
        <td>${s.arrival_time || "—"}</td>
        <td>${s.departure_time || "—"}</td>
        <td>
          <button class="btn btn-success btn-sm" onclick="markStop(${s.id}, 'arrived')">Arrived</button>
          <button class="btn btn-outline btn-sm" onclick="markStop(${s.id}, 'departed')">Departed</button>
          <button class="btn btn-danger btn-sm" onclick="deleteStop(${s.id})">✗</button>
        </td>
      </tr>`
    )
    .join("");
}

async function deleteStop(stopId) {
  try {
    const res = await api("/api/driver/delete-stop", "POST", { stop_id: stopId });
    showToast(res.message, "success");
    await refreshDriverDashboard();
    restartSimulationIfActive("Bus stop removed — Live Demo switched to updated road path!");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderPendingStudents(list) {
  const el = document.getElementById("drv-pending-list");
  if (!list.length) {
    el.innerHTML = `<p class="muted">No pending student requests.</p>`;
    return;
  }
  el.innerHTML = list
    .map(
      (s) => `
      <div class="item-box">
        <h4>${s.name}</h4>
        <p class="muted">${s.email}</p>
        <div class="item-actions">
          <button class="btn btn-success btn-sm" onclick="reviewStudent(${s.request_id}, 'approved')">✓ Approve</button>
          <button class="btn btn-danger btn-sm" onclick="reviewStudent(${s.request_id}, 'rejected')">✗ Reject</button>
        </div>
      </div>`
    )
    .join("");
}

function renderApprovedStudents(students, stops) {
  const tbody = document.getElementById("drv-approved-table");
  if (!students.length) {
    tbody.innerHTML = `<tr><td colspan="3" class="muted">No approved students yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = students
    .map((s) => {
      const options = stops
        .map(
          (st) =>
            `<option value="${st.id}" ${st.stop_name === s.pickup_point_name ? "selected" : ""}>${st.stop_name}</option>`
        )
        .join("");
      return `
        <tr>
          <td><strong>${s.name}</strong></td>
          <td class="muted">${s.email}</td>
          <td>
            <select onchange="setStudentPickup(${s.student_id}, this.value)">
              ${options}
            </select>
          </td>
        </tr>`;
    })
    .join("");
}

function renderDriverWaitRequests(list) {
  const el = document.getElementById("drv-wait-list");
  if (!list.length) {
    el.innerHTML = `<p class="muted">No late-student WAIT requests yet.</p>`;
    return;
  }
  el.innerHTML = list
    .map(
      (w) => `
      <div class="item-box">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <h4>${w.student_name}</h4>
          <span class="badge badge-${w.status}">${w.status}</span>
        </div>
        <p class="muted">Will arrive: <strong>${w.expected_time}</strong> ${w.message ? `— "${w.message}"` : ""}</p>
        ${
          w.status === "pending"
            ? `<div class="item-actions">
                 <button class="btn btn-success btn-sm" onclick="respondWait(${w.id}, 'approved')">✓ OK (Will Wait)</button>
                 <button class="btn btn-danger btn-sm" onclick="respondWait(${w.id}, 'denied')">✗ Deny</button>
               </div>`
            : ""
        }
      </div>`
    )
    .join("");
}

async function reviewStudent(requestId, decision) {
  try {
    const res = await api("/api/driver/review-student", "POST", { request_id: requestId, decision });
    showToast(res.message, "success");
    refreshDriverDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function setStudentPickup(studentId, stopId) {
  try {
    const res = await api("/api/driver/set-pickup", "POST", { student_id: studentId, stop_id: Number(stopId) });
    showToast(res.message, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function saveDestinationCoords(destination_name, destination_lat, destination_lng) {
  try {
    const res = await api("/api/driver/set-destination", "POST", {
      destination_name,
      destination_lat,
      destination_lng,
    });
    showToast(res.message, "success");
    await refreshDriverDashboard();
    restartSimulationIfActive("🏁 Destination changed — Live Demo switched to the new real road route!");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function updateDestination() {
  const destination_name = document.getElementById("dest-name-input").value.trim();
  const destination_lat = Number(document.getElementById("dest-lat-input").value);
  const destination_lng = Number(document.getElementById("dest-lng-input").value);
  await saveDestinationCoords(destination_name, destination_lat, destination_lng);
}

async function respondWait(waitId, decision) {
  try {
    const res = await api("/api/driver/respond-wait", "POST", { wait_id: waitId, decision });
    showToast(res.message, "success");
    refreshDriverDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function markStop(stopId, action) {
  try {
    const res = await api("/api/driver/mark-stop", "POST", { stop_id: stopId, action });
    showToast(res.message, "success");
    refreshDriverDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function resetTripTimings() {
  try {
    const res = await api("/api/driver/reset-trip", "POST", {});
    showToast(res.message, "success");
    refreshDriverDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// Real Browser GPS Sharing
function toggleDriverLiveGps() {
  if (gpsWatchId !== null) {
    stopDriverLiveGps();
    api("/api/driver/stop-sharing", "POST", {}).then(() => refreshDriverDashboard());
    showToast("Live GPS sharing paused.");
    return;
  }
  if (!navigator.geolocation) {
    showToast("Browser GPS not available. Use 'Demo: Simulate Driving' instead!", "error");
    return;
  }
  stopBusSimulation();
  gpsWatchId = navigator.geolocation.watchPosition(
    async (pos) => {
      const res = await api("/api/driver/location", "POST", {
        lat: pos.coords.latitude,
        lng: pos.coords.longitude,
      });
      if (res.auto_events && res.auto_events.length) {
        res.auto_events.forEach((ev) => showToast(`🔔 Auto: ${ev}`, "success"));
      }
      refreshDriverDashboard();
    },
    () => showToast("Could not read GPS. Try HTTPS or use Demo Simulator.", "error"),
    { enableHighAccuracy: true, maximumAge: 3000 }
  );
  document.getElementById("btn-live-gps").textContent = "⏹ Stop Live GPS";
  showToast("Live GPS sharing started!", "success");
}

function stopDriverLiveGps() {
  if (gpsWatchId !== null) {
    navigator.geolocation.clearWatch(gpsWatchId);
    gpsWatchId = null;
    const btn = document.getElementById("btn-live-gps");
    if (btn) btn.textContent = "▶ Start Live GPS";
  }
}

// ------------------------------------------------------------------
// Road-Following Dynamic Live Demo Simulator
// ------------------------------------------------------------------
function sampleRoadPath(coords, maxSteps = 32) {
  if (!coords || coords.length <= maxSteps) {
    return (coords || []).map(([lat, lng]) => ({ lat, lng }));
  }
  const sampled = [];
  const stride = (coords.length - 1) / (maxSteps - 1);
  for (let i = 0; i < maxSteps; i++) {
    const [lat, lng] = coords[Math.round(i * stride)];
    sampled.push({ lat, lng });
  }
  return sampled;
}

async function buildRoadSimPath(startFromCurrentBus = false) {
  if (!startFromCurrentBus && currentDriverRoadCoords.length > 1) {
    return sampleRoadPath(currentDriverRoadCoords, 32);
  }

  const waypoints = [];
  if (startFromCurrentBus && driverRouteCache && driverRouteCache.bus_lat && driverRouteCache.bus_lng) {
    waypoints.push({ lat: driverRouteCache.bus_lat, lng: driverRouteCache.bus_lng });
  }
  driverStopsCache.forEach((s) => {
    if (!startFromCurrentBus || s.status !== "departed") {
      waypoints.push({ lat: s.lat, lng: s.lng });
    }
  });
  if (driverRouteCache && driverRouteCache.destination_lat && driverRouteCache.destination_lng) {
    waypoints.push({ lat: driverRouteCache.destination_lat, lng: driverRouteCache.destination_lng });
  }

  const road = await fetchRealRoadRoute(waypoints);
  return sampleRoadPath(road.coords, 28);
}

async function restartSimulationIfActive(reasonMsg) {
  if (!simTimer) return;
  simPath = await buildRoadSimPath(true);
  simStepIndex = 1;
  if (reasonMsg) showToast(reasonMsg, "success");
}

async function toggleBusSimulation() {
  if (simTimer) {
    stopBusSimulation();
    showToast("Demo simulation stopped.");
    return;
  }

  simPath = await buildRoadSimPath(false);
  if (!simPath.length) {
    showToast("Add at least one stop or destination to simulate.", "error");
    return;
  }
  stopDriverLiveGps();

  simStepIndex = 0;
  document.getElementById("btn-sim-bus").textContent = "⏹ Stop Simulation";
  showToast("Demo Bus Simulation started along the real road path!", "success");

  simTimer = setInterval(async () => {
    if (simStepIndex >= simPath.length) {
      stopBusSimulation();
      showToast("🏁 Bus reached the Destination!", "success");
      return;
    }
    const pt = simPath[simStepIndex++];
    try {
      const res = await api("/api/driver/location", "POST", pt);
      if (res.auto_events && res.auto_events.length) {
        res.auto_events.forEach((ev) => showToast(`🔔 Auto: ${ev}`, "success"));
      }
      refreshDriverDashboard();
    } catch (err) {
      console.error(err);
    }
  }, 1400);
}

function stopBusSimulation() {
  if (simTimer) {
    clearInterval(simTimer);
    simTimer = null;
    const btn = document.getElementById("btn-sim-bus");
    if (btn) btn.textContent = "🚌 Demo: Simulate Driving";
  }
}

// ------------------------------------------------------------------
// 5. Notifications Helper
// ------------------------------------------------------------------
function alertNewNotifications(list) {
  list.forEach((n) => {
    if (!n.is_read && !seenNotifIds.has(n.id)) {
      seenNotifIds.add(n.id);
      showToast(`${n.title}: ${n.message}`, n.category === "danger" ? "error" : "success");
    }
  });
}

function renderNotifications(containerId, list) {
  const el = document.getElementById(containerId);
  if (!list.length) {
    el.innerHTML = `<p class="muted">No notifications yet.</p>`;
    return;
  }
  el.innerHTML = list
    .map(
      (n) => `
      <div class="item-box ${n.is_read ? "" : "unread"}">
        <h4>${n.title}</h4>
        <p class="muted">${n.message}</p>
        <small class="muted">${n.created_at}</small>
      </div>`
    )
    .join("");
}

async function markNotificationsRead() {
  try {
    await api("/api/notifications/mark-read", "POST", {});
    refreshStudentDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------------------------------------------------------------
// Auto-restore session on page reload
// ------------------------------------------------------------------
window.addEventListener("DOMContentLoaded", async () => {
  if (!authToken) return;
  try {
    const res = await api("/api/me");
    enterApp(res.user);
  } catch {
    logout();
  }
});
