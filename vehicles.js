// Vehicle photos: img/<model-slug>.png (card size) and img/<model-slug>-sm.png (small, for lists).
const vehSlug = (m) => String(m).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const vehImg = (model, small, cls = "vthumb") =>
    `<img class="${cls}" src="img/${vehSlug(model)}${small ? "-sm" : ""}.png" alt="" loading="lazy" onerror="this.style.display='none'">`;
