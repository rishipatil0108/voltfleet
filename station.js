// 1. Fallback depots & destinations (live ones come from /api/locations so they match the Python config)
let depots = [
    { id: 1, name: "Peenya Depot", lat: 13.0285, lon: 77.5197 },
    { id: 2, name: "Electronic City Depot", lat: 12.8452, lon: 77.6602 },
    { id: 3, name: "Whitefield Depot", lat: 12.9698, lon: 77.75 }
];

let destinations = [
    { id: 1, name: "Koramangala", lat: 12.9352, lon: 77.6245 },
    { id: 2, name: "Indiranagar", lat: 12.9784, lon: 77.6408 },
    { id: 3, name: "Jayanagar", lat: 12.925, lon: 77.5938 },
    { id: 4, name: "HSR Layout", lat: 12.9116, lon: 77.6474 },
    { id: 5, name: "Hebbal", lat: 13.0358, lon: 77.597 },
    { id: 6, name: "Yelahanka", lat: 13.1007, lon: 77.5963 }
];

// 2. Fallback copy of the 38 on-route stations (the live list, with simulated availability, comes from /api/dispatch)
let stations = [
    { external_id: "osm-node-9202909866", name: "Ather Charging Grid", lat: 12.975668, lon: 77.6413089, operator: "Ather Energy", power_kw: 22, ports: 8, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-9527967749", name: "Unnamed charging station", lat: 13.0415766, lon: 77.6204588, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-9796873472", name: "BESCOM", lat: 12.9947371, lon: 77.6993007, operator: "BESCOM", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-9811396097", name: "Unnamed charging station", lat: 12.9775829, lon: 77.6389895, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-9917415768", name: "Unnamed charging station", lat: 12.9733967, lon: 77.6357561, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-9917415769", name: "Unnamed charging station", lat: 12.9733738, lon: 77.6357554, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-10177662896", name: "Unnamed charging station", lat: 12.9137732, lon: 77.6441735, operator: null, power_kw: 22, ports: 1, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-10293872605", name: "inGO", lat: 12.9712776, lon: 77.6078832, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-10294506356", name: "Unnamed charging station", lat: 12.9764825, lon: 77.6268299, operator: "Yulu", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-10763275239", name: "Magenta ChargeGrid Charging Station", lat: 12.9154635, lon: 77.6158909, operator: "Magenta Group", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11178123519", name: "Ather", lat: 12.9576825, lon: 77.5684466, operator: "Ather", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11214889013", name: "Pulse", lat: 12.9805484, lon: 77.5978893, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11283405698", name: "Ola Hypercharger", lat: 12.9322172, lon: 77.6142725, operator: null, power_kw: 22, ports: 4, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-11286212936", name: "BESCOM", lat: 12.916907, lon: 77.6102709, operator: "BESCOM", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-11297781805", name: "Unnamed charging station", lat: 12.9710109, lon: 77.597788, operator: "Hero Vida", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11408768738", name: "Unnamed charging station", lat: 12.9736666, lon: 77.5830855, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11463172582", name: "Unnamed charging station", lat: 12.9302614, lon: 77.614821, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11542817290", name: "Unnamed charging station", lat: 12.9362684, lon: 77.6076884, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11927677057", name: "Ola Hyper Charger", lat: 12.9337755, lon: 77.6236693, operator: "ChargePoint", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-11927677058", name: "Battery Swap", lat: 12.9285835, lon: 77.6241904, operator: "ChargePoint", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-11936564076", name: "Ather Charging Station", lat: 12.9311453, lon: 77.6238461, operator: "ChargePoint", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12002046035", name: "Unnamed charging station", lat: 12.977855, lon: 77.5812757, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12016136802", name: "Unnamed charging station", lat: 13.027001, lon: 77.5425776, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12078138004", name: "Unnamed charging station", lat: 12.9810756, lon: 77.5966804, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12100028686", name: "Honda e:swap", lat: 13.0000143, lon: 77.5499059, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12101733050", name: "Unnamed charging station", lat: 12.965406, lon: 77.6002473, operator: "Ola Hypercharger", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12125802596", name: "Honda e:swap", lat: 12.9781045, lon: 77.6389105, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12492566397", name: "Honda e:swap", lat: 12.9383537, lon: 77.5802162, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12492581619", name: "Honda e:swap", lat: 12.9217078, lon: 77.5805052, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12519643346", name: "Honda e:swap", lat: 13.0330528, lon: 77.533757, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12534145133", name: "Honda e:swap", lat: 12.993427, lon: 77.7043141, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12788139581", name: "Honda e:swap", lat: 12.9861844, lon: 77.6156891, operator: "Honda e:swap", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-12968864355", name: "Unnamed charging station", lat: 13.020096, lon: 77.6929133, operator: null, power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-node-13277046524", name: "Honda e:swap", lat: 13.0235213, lon: 77.5497316, operator: "Honda e:swap", power_kw: 22, ports: 12, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-13277046525", name: "Honda e:swap", lat: 13.0235317, lon: 77.5497115, operator: "Honda e:swap", power_kw: 22, ports: 12, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-node-13566426890", name: "Sun Mobility", lat: 13.0001758, lon: 77.6869647, operator: "Sun Mobility", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] },
    { external_id: "osm-way-1150511285", name: "Shell", lat: 12.9725414, lon: 77.7078105, operator: "Shell", power_kw: 22, ports: 4, is_assumed: true, assumed_fields: ["power_kw"] },
    { external_id: "osm-way-1334165085", name: "Jio BP", lat: 12.9517505, lon: 77.7024581, operator: "Jio BP", power_kw: 22, ports: 2, is_assumed: true, assumed_fields: ["ports", "power_kw"] }
];

// Escape helper for safe HTML strings
const esc = s => String(s).replace(/[&<>"]/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"
}[c]));

// Scenario (same query string the Dashboard / Deliveries pages use)
const urlParams = new URLSearchParams(location.search);
const scenarioQuery = new URLSearchParams({
    vehicles: urlParams.get("vehicles") || 20,
    deliveries: urlParams.get("deliveries") || 6,
    seed: urlParams.get("seed") || 42,
    temp: urlParams.get("temp") || 30
});
const navMap = document.getElementById("navmap");
if (navMap) navMap.href = "map.html?" + scenarioQuery;

let plan = [];          // low-battery vehicles with their assigned station (from the server)
let planSummary = null;
let activeVehicle = null;

// 3. Initialize map centered on Bengaluru (OpenStreetMap — no API key needed)
const map = L.map("map").setView([12.9716, 77.5946], 11);

L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19
}).addTo(map);

// Layers for easy toggling & filtering
const refLayer = L.layerGroup().addTo(map);
const stationLayer = L.layerGroup().addTo(map);
const routeLayer = L.layerGroup().addTo(map);
const markerMap = new Map();

// 4. Custom SVG Charging Pointer Icon
const chargingIcon = L.divIcon({
    className: "",
    html: `
        <div class="station-pin">
            <svg width="28" height="36" viewBox="0 0 28 36" xmlns="http://www.w3.org/2000/svg">
                <path d="M14 1C6.8 1 1 6.8 1 14c0 9.5 13 21 13 21s13-11.5 13-21C27 6.8 21.2 1 14 1z"
                      fill="#fbbf24" stroke="#101510" stroke-width="2"/>
                <circle cx="14" cy="14" r="8" fill="#171917"/>
                <path d="M15 7.5L10.5 14.5H14L13 20.5L17.5 13.5H14L15 7.5Z" fill="#fbbf24"/>
            </svg>
        </div>
    `,
    iconSize: [28, 36],
    iconAnchor: [14, 36],
    popupAnchor: [0, -34]
});

// 5. Plot reference Depots (green) & Destinations (red)
const depotIcon = L.divIcon({
    className: "reference-icon",
    html: `<span class="reference-marker depot-marker">
        <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 11 12 4l9 7M5 10v10h14V10M9 20v-6h6v6" />
        </svg>
    </span>`,
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    popupAnchor: [0, -18]
});

const destinationIcon = L.divIcon({
    className: "reference-icon",
    html: `<span class="reference-marker dest-marker">
        <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 22s8-7.5 8-13a8 8 0 1 0-16 0c0 5.5 8 13 8 13Z" />
            <circle cx="12" cy="9" r="2.5" />
        </svg>
    </span>`,
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    popupAnchor: [0, -18]
});

function drawReferences() {
    refLayer.clearLayers();
    depots.forEach(d => {
        L.marker([d.lat, d.lon], { icon: depotIcon })
            .bindPopup(`<strong>Depot #${d.id}:</strong> ${esc(d.name)}`)
            .addTo(refLayer);
    });
    destinations.forEach(d => {
        L.marker([d.lat, d.lon], { icon: destinationIcon })
            .bindPopup(`<strong>Destination #${d.id}:</strong> ${esc(d.name)}`)
            .addTo(refLayer);
    });
}

// 6. Charging stations on the map (simulated availability shown when the server supplied it)
const hasAvail = s => typeof s.free === "number";
const freeLeft = s => Math.max(s.free - (s.reserved || 0), 0);

function renderStations(fitView = true) {
    stationLayer.clearLayers();
    markerMap.clear();
    const bounds = [];

    stations.forEach(s => {
        const operatorText = s.operator || "Unknown operator";
        const assumedNote = s.is_assumed && s.assumed_fields.length
            ? `Assumed: ${s.assumed_fields.join(", ")}`
            : "";
        const availText = hasAvail(s)
            ? `<br><span>Free ports: <strong>${freeLeft(s)} / ${s.ports}</strong>${s.reserved ? ` (${s.reserved} reserved for fleet)` : ""}</span>`
            : "";

        const marker = L.marker([s.lat, s.lon], { icon: chargingIcon })
            .bindPopup(`
                <strong>${esc(s.name)}</strong><br>
                <span>Operator: ${esc(operatorText)}</span><br>
                <span>Ports: ${s.ports} · Power: ${s.power_kw} kW</span>
                ${availText}
                ${assumedNote ? `<span class="popup-note">${esc(assumedNote)}</span>` : ""}
                <span class="popup-id">${esc(s.external_id)}</span>
            `)
            .addTo(stationLayer);
        markerMap.set(s.external_id, marker);
        bounds.push([s.lat, s.lon]);
    });

    if (fitView && bounds.length > 0) map.fitBounds(bounds, { padding: [35, 35], maxZoom: 15 });
}

// 9. Low-battery vehicles -> assigned station: horizontal bars with Route buttons
const planList = document.getElementById("plan-list");
const planSummaryEl = document.getElementById("plan-summary");
const routeStats = document.getElementById("route-stats");
const vehPic = model => typeof vehImg === "function"
    ? vehImg(model, true)
    : `<span class="veh-fallback">EV</span>`;

function renderPlan() {
    if (planSummary) {
        planSummaryEl.innerHTML = `
            <span class="chip"><strong>${planSummary.flagged}</strong> low-battery vehicle(s)</span>
            <span class="chip"><strong>${planSummary.free_ports}</strong> / ${planSummary.total_ports} ports free (simulated)</span>
            <span class="chip"><strong>${planSummary.kwh}</strong> kWh · ₹<strong>${planSummary.cost}</strong></span>`;
    } else {
        planSummaryEl.innerHTML = "";
    }

    if (!plan.length) {
        planList.innerHTML = planSummary
            ? `<p class="empty-msg">No undispatched vehicle is low on battery in this scenario. Try another seed or more vehicles on the Dashboard.</p>`
            : `<p class="empty-msg">Assignments need the server. Run <code>python app.py serve</code> and open this page from http://127.0.0.1:5000/station.html.</p>`;
        return;
    }

    planList.innerHTML = "";
    plan.forEach(p => {
        const row = document.createElement("div");
        row.className = "plan-row" + (p.station_id ? "" : " no-station") + (p.vehicle_id === activeVehicle ? " active" : "");
        row.dataset.vid = p.vehicle_id;
        const socCls = p.soc < 15 ? "crit" : (p.soc >= 45 ? "ok" : "");
        const target = p.target_soc;

        const stationCell = p.station_id ? `
            <span class="plan-station">
                <strong>${esc(p.station)}</strong>
                <small>nearest with a free port · ${p.dist_km} km · ~${p.eta_min} min</small>
            </span>` : `
            <span class="plan-station">
                <strong>No station assigned</strong>
                <small>${esc(p.reason)}</small>
            </span>`;

        row.innerHTML = `
            <span class="plan-veh">
                <span class="veh-pic">${vehPic(p.model)}</span>
                <span><strong>${esc(p.model)}</strong><small>${esc(p.vehicle_id)} · ${esc(p.cls)}</small></span>
            </span>
            <span class="plan-soc">
                <div class="soc-bar"><i class="${socCls}" style="width:${Math.max(p.soc, 2)}%"></i></div>
                <div class="soc-text"><b>${p.soc}%</b>${p.station_id ? ` → ${p.soc_on_arrival}% on arrival → ${target}%` : ""}</div>
            </span>
            ${stationCell}
            <button type="button" class="route-btn" ${p.station_id ? "" : "disabled"}>${p.vehicle_id === activeVehicle ? "Hide" : "Route"}</button>`;
        const btn = row.querySelector(".route-btn");
        if (p.station_id) btn.addEventListener("click", () => toggleRoute(p.vehicle_id));
        planList.appendChild(row);
    });
}

function clearRoute() {
    routeLayer.clearLayers();
    routeStats.classList.add("hidden");
    routeStats.innerHTML = "";
    activeVehicle = null;
}

const vehicleIcon = id => L.divIcon({
    className: "reference-icon",
    html: `<span class="veh-marker">${esc(id.replace("V-", ""))}</span>`,
    iconSize: [30, 30], iconAnchor: [15, 15], popupAnchor: [0, -15]
});

async function fetchRoad(p) {
    // Road geometry from the public OSRM demo server; falls back to a straight dashed line if unreachable.
    try {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), 5000);
        const url = `https://router.project-osrm.org/route/v1/driving/${p.lon},${p.lat};${p.slon},${p.slat}?overview=full&geometries=geojson`;
        const res = await fetch(url, { signal: ctrl.signal });
        clearTimeout(timer);
        const j = await res.json();
        if (j.code === "Ok" && j.routes && j.routes.length) {
            return { coords: j.routes[0].geometry.coordinates.map(c => [c[1], c[0]]), km: j.routes[0].distance / 1000 };
        }
    } catch (_) { /* fall through */ }
    return null;
}

async function toggleRoute(vid) {
    if (activeVehicle === vid) {
        clearRoute();
        renderPlan();
        return;
    }
    const p = plan.find(x => x.vehicle_id === vid);
    if (!p || !p.station_id) return;
    clearRoute();
    activeVehicle = vid;
    renderPlan();

    const station = stations.find(s => s.external_id === p.station_id);
    const from = [p.lat, p.lon], to = [p.slat, p.slon];
    L.marker(from, { icon: vehicleIcon(p.vehicle_id) })
        .bindPopup(`<strong>${esc(p.vehicle_id)}</strong> · ${esc(p.model)}<br>SoC ${p.soc}% · near ${esc(p.depot)} depot`)
        .addTo(routeLayer);

    routeStats.classList.remove("hidden");
    routeStats.innerHTML = `<span>Routing ${esc(p.vehicle_id)}…</span>`;
    document.getElementById("map").scrollIntoView({ behavior: "smooth", block: "center" });

    const road = await fetchRoad(p);
    if (activeVehicle !== vid) return;           // another vehicle was selected meanwhile
    const line = road
        ? L.polyline(road.coords, { color: "#fbbf24", weight: 5, opacity: 0.9 })
        : L.polyline([from, to], { color: "#fbbf24", weight: 4, dashArray: "8 8", opacity: 0.9 });
    line.addTo(routeLayer);
    map.fitBounds(line.getBounds(), { padding: [60, 60], maxZoom: 15 });

    if (station && markerMap.has(station.external_id)) {
        markerMap.get(station.external_id).openPopup();
    }
    routeStats.innerHTML = `
        <span><strong>${esc(p.vehicle_id)}</strong> → <strong>${esc(p.station)}</strong></span>
        <span>${p.dist_km} km est.${road ? ` (map route ${road.km.toFixed(1)} km)` : " (straight-line view, road route unavailable)"}</span>
        <span>ETA ~${p.eta_min} min</span>
        <span>${p.soc}% → ${p.soc_on_arrival}% on arrival</span>
        <span>Charge +${p.kwh} kWh in ${p.charge_min} min at ${p.charge_kw} kW · ₹${p.cost}</span>`;
}

// 10. Initial load: live data from the Python server, static fallback when it is not running
async function init() {
    const getJSON = async url => { const r = await fetch(url); if (!r.ok) throw new Error(r.status); return r.json(); };
    try {
        const loc = await getJSON("/api/locations");
        if (loc.depots && loc.destinations) { depots = loc.depots; destinations = loc.destinations; }
    } catch (_) { /* keep fallback depots / destinations */ }
    drawReferences();
    renderStations(true);
    try {
        const data = await getJSON("/api/dispatch?" + scenarioQuery);
        if (data.stations) {
            stations = data.stations.list;
            plan = data.stations.plan;
            planSummary = data.stations.summary;
            const p = data.params;
            document.getElementById("plan-sub").textContent =
                `Scenario: ${p.vehicles} vehicles · ${p.deliveries} deliveries · seed ${p.seed} · ${p.temp} °C. ` +
                `Low-battery vehicles that were not dispatched are routed to the nearest station with a free port (availability is simulated).`;
            renderStations(false);
        } else {
            document.getElementById("plan-sub").textContent = "Restart the server with the updated dispatch.py and stations.py to see assignments.";
        }
    } catch (_) { /* no server -> plan stays empty */ }
    renderPlan();
}
init();
