const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Scenario comes from the dashboard link (?vehicles=&deliveries=&seed=&temp=); same defaults as index.html
const qs = new URLSearchParams(location.search);
const P = {
    vehicles: qs.get("vehicles") || 20,
    deliveries: qs.get("deliveries") || 6,
    seed: qs.get("seed") || 42,
    temp: qs.get("temp") || 30
};

const map = L.map("map").setView([12.9716, 77.5946], 11);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
    className: "dark-tiles"
}).addTo(map);

let depots = [];
let destinations = [];
let DATA = null;
let routeLine = null;
let requestId = 0;
let activeIdx = null;

const ICONS = {   // warehouse for depots, pin for drop locations
    depot: '<svg viewBox="0 0 24 24"><path d="M3 21V9l9-5 9 5v12"/><path d="M7 21v-7h10v7"/><path d="M7 17.5h10"/></svg>',
    dest: '<svg viewBox="0 0 24 24"><path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/></svg>'
};
const mkIcon = (kind) => L.divIcon({ className: "", html: `<div class="mk ${kind}">${ICONS[kind]}</div>`,
                                     iconSize: [34, 34], iconAnchor: [17, 17], popupAnchor: [0, -18] });

function plotLocations() {
    const coords = [];
    const add = (list, label, kind) => list.forEach((p) => {
        coords.push([p.lat, p.lon]);
        L.marker([p.lat, p.lon], { icon: mkIcon(kind), title: p.name })
            .bindPopup(`<strong>${label} #${p.id}:</strong> ${esc(p.name)}`)
            .addTo(map);
    });
    add(depots, "Depot", "depot");
    add(destinations, "Destination", "dest");
    if (coords.length) map.fitBounds(coords, { padding: [35, 35] });
}

function renderCards(S) {
    const veh = Object.fromEntries(S.fleet.map((v) => [v.id, v]));
    $("dels").innerHTML = S.deliveries.map((d, i) => {
        const s = d.sel;
        const head = `<div class="top"><b>${d.id}</b><span class="pills"><span class="pill ${d.sla === "express" ? "ex" : ""}">${d.sla}</span><span class="pill">${d.size}</span></span></div>
            <div class="route-line">${esc(d.depot)} → ${esc(d.drop)}</div>
            <div class="meta">${d.km} km · ${d.kg} kg · ${d.l} L<br>window ${d.from}–${d.to} · gradient ${d.grad}%</div>`;
        const body = s
            ? `<div class="pick">${vehImg(veh[s.v].model, false, "vthumb card")}<div class="pick-text"><b>${s.v}</b> · ${esc(veh[s.v].model)}<div>${s.kwh} kWh · SoC ${s.soc0}% → ${s.soc1}%</div><div>${s.slack} min slack · cost ${s.cost}</div></div></div>`
            : `<div class="q"><b>No vehicle assigned.</b> ${esc(d.queue)}</div>`;
        const send = s ? `<button type="button" data-send="${i}">Dispatch ${s.v}</button>` : "";
        return `<div class="dcard ${s ? "sel" : "no"}" data-card="${i}">${head}${body}
            <div class="actions"><button type="button" class="route" data-route="${i}">Route</button>${send}<span class="meta" id="ok${i}"></span></div></div>`;
    }).join("");
}

function markActive() {
    document.querySelectorAll(".dcard").forEach((c) => c.classList.toggle("active", Number(c.dataset.card) === activeIdx));
}

// Draw the pickup depot -> drop location of one delivery. Road geometry comes from the public OSRM demo
// server; if it cannot be reached a straight dashed line is drawn instead.
async function showRoute(i) {
    const d = DATA.deliveries[i];
    const from = depots.find((x) => x.name === d.depot);
    const to = destinations.find((x) => x.name === d.drop);
    if (!from || !to) return;
    activeIdx = i;
    markActive();
    const mine = ++requestId;

    let latlngs = [[from.lat, from.lon], [to.lat, to.lon]];
    let road = null;
    try {
        const url = `https://router.project-osrm.org/route/v1/driving/${from.lon},${from.lat};${to.lon},${to.lat}?overview=full&geometries=geojson`;
        const res = await fetch(url);
        const j = await res.json();
        if (!res.ok || j.code !== "Ok") throw new Error(j.message || "routing failed");
        const rt = j.routes[0];
        latlngs = rt.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
        road = { km: (rt.distance / 1000).toFixed(1), min: Math.round(rt.duration / 60) };
    } catch (err) {
        console.warn("Road routing unavailable, drawing a straight line:", err);
    }
    if (mine !== requestId) return;                       // a newer Route click replaced this one

    if (routeLine) routeLine.remove();
    routeLine = L.polyline(latlngs, { color: "#2ed178", weight: 5, opacity: 0.9, interactive: false,
                                      dashArray: road ? null : "8 10" }).addTo(map);
    map.fitBounds(routeLine.getBounds(), { padding: [35, 35] });

    const parts = [`${d.id}`, `${d.depot} → ${d.drop}`, `${d.km} km (dispatch estimate)`];
    parts.push(road ? `${road.km} km by road · ~${road.min} min drive` : "straight line shown (road routing unavailable)");
    const box = $("route-stats");
    box.innerHTML = parts.map(esc).join('<span class="divider">|</span>');
    box.classList.remove("hidden");
}

document.addEventListener("click", async (e) => {
    const t = e.target.closest("button");
    if (!t || !DATA) return;
    if (t.dataset.route !== undefined) showRoute(Number(t.dataset.route));
    if (t.dataset.send !== undefined) {
        const d = DATA.deliveries[t.dataset.send];
        t.disabled = true;
        try {
            const res = await fetch("/api/dispatch/send", { method: "POST", headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify({ vehicle_id: d.sel.v, delivery_id: d.id }) });
            const j = await res.json();
            $("ok" + t.dataset.send).textContent = res.ok ? "Sent " + j.sent_at.slice(11) : "Failed";
        } catch (err) {
            $("ok" + t.dataset.send).textContent = "Failed";
        }
    }
});

async function init() {
    $("scen").textContent = `${P.vehicles} vehicles · ${P.deliveries} deliveries · seed ${P.seed} · ${P.temp} °C`;
    try {
        const [lr, dr] = await Promise.all([fetch("/api/locations"), fetch("/api/dispatch?" + new URLSearchParams(P))]);
        if (!lr.ok || !dr.ok) throw new Error("HTTP " + (lr.ok ? dr.status : lr.status));
        const loc = await lr.json();
        depots = loc.depots;
        destinations = loc.destinations;
        DATA = await dr.json();
    } catch (err) {
        console.error(err);
        $("dels").innerHTML = '<p class="meta">Could not load deliveries. Is <code>python app.py serve</code> running (with the updated app.py)?</p>';
        return;
    }
    plotLocations();
    renderCards(DATA);
}
init();
