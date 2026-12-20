// Road routing for the Route buttons (map.js and station.js). Tries several public OSRM servers in turn and
// returns { coords: [[lat, lon], ...], km, min, via } or null if none of them answers (callers then draw a straight line).
const ROUTE_SERVERS = [
    ["OSRM demo", (a, b) => `https://router.project-osrm.org/route/v1/driving/${a[1]},${a[0]};${b[1]},${b[0]}?overview=full&geometries=geojson`],
    ["OpenStreetMap.de", (a, b) => `https://routing.openstreetmap.de/routed-car/route/v1/driving/${a[1]},${a[0]};${b[1]},${b[0]}?overview=full&geometries=geojson`]
];

async function fetchRoadRoute(from, to, timeoutMs = 12000) {
    for (const [name, url] of ROUTE_SERVERS) {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), timeoutMs);
        try {
            const res = await fetch(url(from, to), { signal: ctrl.signal });
            const j = await res.json();
            if (!res.ok || j.code !== "Ok" || !j.routes || !j.routes.length) throw new Error(j.message || j.code || res.status);
            const rt = j.routes[0];
            return {
                coords: rt.geometry.coordinates.map(([lon, lat]) => [lat, lon]),
                km: rt.distance / 1000,
                min: Math.round(rt.duration / 60),
                via: name
            };
        } catch (err) {
            console.warn(`Road routing via ${name} failed:`, err);
        } finally {
            clearTimeout(timer);
        }
    }
    return null;
}
