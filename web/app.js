"use strict";
/* ===== Launcher de Juegos - interfaz ===== */

const ZOOM = 1.06;                       // zoom fijo al pasar el mouse
const BG_PRESETS = [                     // 5 opciones de color de fondo
  ["#0f1115", "Oscuro"],
  ["#0b1530", "Azul noche"],
  ["#1b1033", "Morado"],
  ["#0c2019", "Verde bosque"],
  ["#2a0f14", "Rojo vino"],
];
const RATIOS = { "2/3": 2 / 3, "3/4": 3 / 4, "1/1": 1, "16/9": 16 / 9 };

const S = { config: null, games: [], folder: "", search: "", filter: "all", category: "", tags: new Set(), version: "", update: null };
const $ = (s) => document.querySelector(s);

async function api(path, body, method) {
  const opts = body === undefined ? {} : {
    method: method || "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const r = await fetch(path, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch (e) {}
    throw new Error(msg);
  }
  return r.json();
}

function toast(msg, ms = 2200) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}

/* ---------- carga y tema ---------- */
async function load() {
  S.config = await api("/api/config");
  const d = await api("/api/games");
  S.games = d.games; S.folder = d.folder;
  applyTheme(S.config);
  render();
  if (d.searching) waitDescriptions();
}

// Mientras se buscan descripciones, las va poniendo sin redibujar las caratulas.
function waitDescriptions() {
  clearTimeout(waitDescriptions.t);
  waitDescriptions.t = setTimeout(async () => {
    const d = await api("/api/games").catch(() => null);
    if (!d) return;
    d.games.forEach((n) => { const g = S.games.find((x) => x.id === n.id); if (g) g.description = n.description; });
    renderPick();
    if (d.searching) waitDescriptions();
  }, 3000);
}

function applyTheme(c) {
  const r = document.documentElement.style;
  r.setProperty("--bg", c.theme.background);
  r.setProperty("--card-w", c.card_width + "px");
  r.setProperty("--card-h", c.card_height + "px");
  r.setProperty("--gap", c.gap + "px");
  r.setProperty("--radius", c.radius + "px");
  r.setProperty("--zoom", ZOOM);
  $("#title").textContent = c.title;
  document.title = c.title;
  $("#sort").value = ["name", "last_played", "favorites"].includes(c.sort) ? c.sort : "name";
}

/* ---------- categorias y etiquetas ---------- */
const uniqueSorted = (list) => [...new Map(list.filter(Boolean).map((x) => [x.toLowerCase(), x])).values()]
  .sort((a, b) => a.localeCompare(b, "es", { sensitivity: "base" }));
const splitList = (text) => text.split(",").map((t) => t.trim().replace(/\.+$/, "").trim()).filter(Boolean);   // "Terror, Estrategia"
const allCategories = () => uniqueSorted(S.games.flatMap((g) => splitList(g.category)));
const allTags = () => uniqueSorted(S.games.flatMap((g) => g.tags));
const hasTag = (g, tag) => g.tags.some((t) => t.toLowerCase() === tag);   // tag en minusculas

function renderFilters() {
  const cats = allCategories(), tags = allTags();
  // Si ya no existe lo que estaba filtrado, se quita el filtro.
  if (!cats.some((c) => c.toLowerCase() === S.category)) S.category = "";
  S.tags.forEach((t) => { if (!tags.some((x) => x.toLowerCase() === t)) S.tags.delete(t); });
  $("#filterbar").hidden = !tags.length;
  const sel = $("#category"), chips = $("#chips");
  sel.hidden = !cats.length;
  const sig = JSON.stringify([cats, tags]);
  if (sig !== renderFilters.sig) {             // solo se redibuja si cambian: el mando no pierde su seleccion
    renderFilters.sig = sig;
    sel.innerHTML = "";
    sel.add(new Option("Todas las categorías", ""));
    cats.forEach((c) => sel.add(new Option(c, c.toLowerCase())));
    chips.innerHTML = "";
    tags.forEach((t) => {
      const b = document.createElement("button");
      b.className = "chip"; b.textContent = t; b.dataset.tag = t.toLowerCase();
      b.addEventListener("click", () => {
        if (!S.tags.delete(b.dataset.tag)) S.tags.add(b.dataset.tag);
        render();
      });
      chips.appendChild(b);
    });
  }
  sel.value = S.category;
  [...chips.children].forEach((b) => b.setAttribute("aria-pressed", S.tags.has(b.dataset.tag)));
  $("#btnClear").hidden = !S.tags.size;
}

function clearFilters() {
  S.category = ""; S.tags.clear(); render();
}
$("#category").addEventListener("change", (e) => { S.category = e.target.value; render(); });
$("#btnClear").addEventListener("click", () => { clearFilters(); $("#search").focus(); });

/* ---------- "Prueba este juego" ---------- */
// Candidatos: los que nunca has jugado (ni desde el launcher ni en Steam). Si quedan menos de 3,
// se completa con los de Steam con menos horas y despues con los que llevan mas tiempo sin abrirse.
function pickPool() {
  const played = (g) => g.last_played || g.steam_last || g.minutes > 0;
  const games = S.games.filter((g) => !g.hidden);
  const never = games.filter((g) => !played(g));
  const rest = games.filter(played).sort((a, b) =>
    (a.minutes ?? Infinity) - (b.minutes ?? Infinity) || a.last_played - b.last_played);
  const extra = Math.max(0, Math.min(3, games.length - 1) - never.length);
  return never.concat(rest.slice(0, extra));
}

function renderPick(another) {
  const pool = pickPool();
  const filtering = S.search.trim() || S.filter !== "all" || S.category || S.tags.size;
  $("#pick").hidden = S.config.show_pick === false || !!filtering || !pool.length;
  $("#libHead").hidden = $("#pick").hidden;
  if (!pool.length) return;
  let g = pool.find((x) => x.id === S.pickId);
  if (!g || another) {
    const others = pool.filter((x) => x.id !== S.pickId);
    const from = others.length ? others : pool;
    g = from[Math.floor(Math.random() * from.length)];
    S.pickId = g.id;
  }
  const img = $("#pickCover");
  img.hidden = !g.cover;
  $("#pickNoCover").hidden = g.cover;
  if (g.cover && img.getAttribute("src") !== mediaUrl(g, "cover")) img.src = mediaUrl(g, "cover");
  $("#pickName").textContent = g.name;
  $("#pickDesc").textContent = g.description || "Sin descripción todavía. Agrégala al editar el juego.";
  $("#pickCats").textContent = splitList(g.category).slice(0, 5).join(" · ");
}
$("#pickOther").addEventListener("click", () => renderPick(true));
$("#pickPlay").addEventListener("click", () => {
  const g = S.games.find((x) => x.id === S.pickId);
  if (g) play(g);
});

/* ---------- juego en ejecucion (borde verde) ---------- */
// Solo cuentan los juegos visibles: uno oculto no debe dejar los videos bloqueados sin que se note.
const runningNow = () => S.games.filter((g) => !g.hidden && S.running && S.running.includes(g.id));
const gameRunning = () => runningNow().length > 0;
const stopVideos = () => document.querySelectorAll(".card").forEach((c) => c.dispatchEvent(new Event("stopvideo")));

function markRunning() {
  const names = runningNow().map((g) => g.name).join(", ");
  $("#nowPlaying").hidden = !names;
  $("#nowPlaying").textContent = names ? "▶ Ejecutando: " + names : "";
  if (gameRunning()) stopVideos();
  document.querySelectorAll(".slot").forEach((s) => s.classList.toggle("running", !!S.running && S.running.includes(s.dataset.id)));
}
setInterval(async () => {
  const d = await api("/api/running").catch(() => null);
  if (d) { S.running = d.ids; markRunning(); }
}, 2000);

/* ---------- lista ---------- */
function visibleGames() {
  const c = S.config;
  const q = S.search.trim().toLowerCase();
  let list = S.games.filter((g) => !g.hidden || S.filter === "hidden");
  if (S.filter === "hidden") list = S.games.filter((g) => g.hidden);
  if (S.filter === "fav") list = list.filter((g) => g.favorite);
  if (q) list = list.filter((g) => g.name.toLowerCase().includes(q));
  if (S.category) list = list.filter((g) => splitList(g.category).some((c) => c.toLowerCase() === S.category));
  S.tags.forEach((t) => { list = list.filter((g) => hasTag(g, t)); });   // debe tener todas las marcadas
  list.sort((a, b) => {
    if (c.sort === "favorites" && a.favorite !== b.favorite) return a.favorite ? -1 : 1;
    if (c.sort === "last_played" && a.last_played !== b.last_played) return b.last_played - a.last_played;
    return a.name.localeCompare(b.name, "es", { sensitivity: "base" });
  });
  return list;
}

function mediaUrl(g, kind) {
  return `/media?id=${encodeURIComponent(g.id)}&kind=${kind}&v=${g[kind + "_v"]}`;
}

function render() {
  renderFilters();
  renderPick();
  const grid = $("#grid");
  grid.innerHTML = "";
  const list = visibleGames();
  const empty = $("#empty");
  if (!list.length) {
    empty.hidden = false;
    empty.innerHTML = S.games.length
      ? "No hay juegos que coincidan."
      : `Todavía no hay juegos.<br>Pon tus accesos directos en esta carpeta:<br><code></code><br>y pulsa ⟳ para recargar.`;
    if (!S.games.length) empty.querySelector("code").textContent = S.folder;
    return;
  }
  empty.hidden = true;
  list.forEach((g) => grid.appendChild(makeCard(g)));
  if (window.gpAfterRender) window.gpAfterRender();   // el mando recupera su seleccion
  markRunning();
}

function makeCard(g) {
  const slot = document.createElement("div");
  slot.className = "slot";
  slot.dataset.id = g.id;
  const card = document.createElement("div");
  card.className = "card" + (g.hidden ? " hidden-game" : "");
  card.tabIndex = 0;
  card.setAttribute("aria-label", g.name);   // sin atributo title: evita el globo de texto junto al mouse
  slot.appendChild(card);

  if (g.cover) {
    const img = document.createElement("img");
    img.src = mediaUrl(g, "cover"); img.alt = ""; img.loading = "lazy"; img.draggable = false;
    card.appendChild(img);
  } else {
    const ph = document.createElement("div");
    ph.className = "ph"; ph.textContent = (g.name[0] || "?").toUpperCase();
    card.appendChild(ph);
  }

  let video = null, timer = null;

  // Ensancha la tarjeta (mismo alto) hasta la proporcion del video para verlo completo, sin cortes.
  const expand = () => {
    if (!video || !video.videoWidth || !video.videoHeight) return;
    const h = slot.clientHeight, w0 = slot.clientWidth;
    const vw = document.documentElement.clientWidth;
    const margin = 28;                                   // deja sitio al zoom y al borde de la ventana
    const w = Math.min(Math.round(h * video.videoWidth / video.videoHeight), vw - margin * 2);
    if (w <= w0) return;                                 // video mas angosto que la caratula: no hace falta
    const rect = slot.getBoundingClientRect();
    let left = -(w - w0) / 2;                            // centrada sobre su sitio original
    if (rect.left + left < margin) left = margin - rect.left;
    if (rect.left + left + w > vw - margin) left = vw - margin - w - rect.left;
    card.style.width = w + "px";
    card.style.left = left + "px";
    card.classList.add("expanded");
  };
  const collapse = () => {
    card.style.width = ""; card.style.left = "";
    card.classList.remove("expanded");
  };

  const start = () => {
    clearTimeout(timer);
    if (!g.video || gameRunning()) return;     // con un juego abierto no hay videos
    timer = setTimeout(() => {
      if (!video) {
        video = document.createElement("video");
        video.loop = true; video.playsInline = true; video.preload = "none";
        video.addEventListener("playing", () => { card.classList.add("playing"); expand(); });
        card.insertBefore(video, card.querySelector(".name"));
        video.src = mediaUrl(g, "video");
      }
      video.muted = !!S.config.video_muted;
      video.volume = Math.min(1, Math.max(0, Number(S.config.video_volume)));
      video.play().catch(() => { video.muted = true; video.play().catch(() => {}); });
    }, Number(S.config.video_delay_ms) || 0);
  };
  const stop = () => {
    clearTimeout(timer);
    if (video) { video.pause(); video.currentTime = 0; }
    card.classList.remove("playing");
    collapse();
  };
  card.addEventListener("mouseenter", start);
  card.addEventListener("mouseleave", stop);
  card.addEventListener("focus", () => { S.focusId = g.id; start(); });
  card.addEventListener("blur", stop);
  card.addEventListener("stopvideo", stop);

  const name = document.createElement("div");
  name.className = "name"; name.textContent = g.name;
  card.appendChild(name);

  if (g.favorite) {
    const st = document.createElement("div");
    st.className = "star"; st.textContent = "★"; card.appendChild(st);
  }
  const more = document.createElement("button");
  more.className = "more"; more.textContent = "⋮"; more.setAttribute("aria-label", "Editar juego");
  more.addEventListener("click", (e) => { e.stopPropagation(); editGame(g); });
  card.appendChild(more);

  card.addEventListener("click", () => play(g));
  card.addEventListener("keydown", (e) => { if (e.key === "Enter") play(g); });
  card.addEventListener("contextmenu", (e) => { e.preventDefault(); editGame(g); });
  return slot;
}

async function play(g) {
  const gamepad = !!window.gpLaunching;   // true si se abrio con el mando
  stopVideos();                             // que no siga sonando mientras abre el juego
  try {
    toast("Abriendo " + g.name + "…");
    await api("/api/launch", { id: g.id, gamepad });
    if (S.config.close_on_launch) document.body.innerHTML = "<p style='padding:40px'>Juego iniciado. Ya puedes cerrar esta ventana.</p>";
    else setTimeout(() => load().catch(() => {}), 800); // refresca "ultimo jugado"
  } catch (e) { toast("No se pudo abrir: " + e.message, 4000); }
}

/* ---------- modal ---------- */
function openModal(title, body, actions) {
  $("#modalTitle").textContent = title;
  const b = $("#modalBody"); b.innerHTML = ""; b.appendChild(body);
  const a = $("#modalActions"); a.innerHTML = "";
  actions.forEach(({ label, primary, onClick }) => {
    const btn = document.createElement("button");
    btn.className = "btn" + (primary ? " primary" : ""); btn.textContent = label;
    btn.addEventListener("click", onClick); a.appendChild(btn);
  });
  $("#modal").hidden = false;
  return [...a.children];
}
function closeModal() { $("#modal").hidden = true; }
$("#modal").addEventListener("mousedown", (e) => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });

function row(label, input, extra) {
  const r = document.createElement("div"); r.className = "row";
  const l = document.createElement("label"); l.textContent = label;
  r.append(l, input);
  r.appendChild(extra || document.createElement("span"));
  return r;
}

/* ---------- editar un juego ---------- */
function editGame(g) {
  const body = document.createElement("div");
  const name = Object.assign(document.createElement("input"), { type: "text", value: g.name });
  const fav = Object.assign(document.createElement("input"), { type: "checkbox", checked: g.favorite });
  const hid = Object.assign(document.createElement("input"), { type: "checkbox", checked: g.hidden });
  body.append(row("Nombre", name), row("Favorito ★", fav), row("Ocultar de la lista", hid));

  // Categoria (una) y etiquetas (varias). Las ya usadas salen como botones, sirven tambien con el mando.
  const cat = Object.assign(document.createElement("input"), { type: "text", value: g.category, placeholder: "Ej: Terror, Estrategia" });
  const tagsIn = Object.assign(document.createElement("input"), { type: "text", value: g.tags.join(", "), placeholder: "Ej: 2 jugadores, retro" });
  const readTags = () => splitList(tagsIn.value);
  body.append(row("Categorías", cat), row("Etiquetas", tagsIn));
  const desc = Object.assign(document.createElement("textarea"), { value: g.description, rows: 3, maxLength: 200, placeholder: "Una pequeña descripción del juego" });
  body.appendChild(row("Descripción", desc));
  const help = document.createElement("div"); help.className = "note";
  help.textContent = "Separa las categorías y las etiquetas con comas.";
  body.appendChild(help);

  const sep = document.createElement("div"); sep.className = "sep"; body.appendChild(sep);
  const mk = (kind, label, accept, exts) => {
    const inp = Object.assign(document.createElement("input"), { type: "file", accept });
    inp.addEventListener("change", async () => {
      const f = inp.files[0]; if (!f) return;
      const ext = "." + f.name.split(".").pop().toLowerCase();
      if (!exts.includes(ext)) return toast("Formato no válido (" + exts.join(", ") + ")", 3500);
      try {
        toast("Subiendo…", 60000);
        const r = await fetch(`/api/upload?id=${encodeURIComponent(g.id)}&kind=${kind}&ext=${ext}`, { method: "POST", body: f });
        if (!r.ok) throw new Error((await r.json()).error);
        toast(label + " actualizada ✔");
        await load();
      } catch (e) { toast("Error: " + e.message, 4000); }
    });
    return row(label, inp);
  };
  body.append(
    mk("cover", "Cambiar carátula", "image/*", [".jpg", ".jpeg", ".png", ".webp", ".gif"]),
    mk("video", "Cambiar video", "video/*", [".mp4", ".webm", ".m4v", ".ogv"])
  );
  const note = document.createElement("div"); note.className = "note";
  note.textContent = "Las carátulas se guardan en la carpeta Caratulas y los videos en Videos, con el mismo nombre que el acceso directo.";
  body.appendChild(note);

  openModal("Editar: " + g.name, body, [
    { label: "Cancelar", onClick: closeModal },
    { label: "Guardar", primary: true, onClick: async () => {
        await api("/api/game_meta", { id: g.id, name: name.value.trim(), favorite: fav.checked, hidden: hid.checked, category: cat.value, tags: readTags(), description: desc.value });
        closeModal(); await load();
    } },
  ]);
}

/* ---------- actualizaciones ---------- */
const UPDATE_ERRORS = {
  no_repo: "Las actualizaciones todavía no están configuradas en este programa.",
  offline: "No se pudo conectar. Revisa tu conexión a internet.",
  http_404: "No se encontró el sitio de actualizaciones.",
  http_403: "GitHub limitó las consultas por ahora. Inténtalo de nuevo más tarde.",
};
const updateError = (code) => UPDATE_ERRORS[code] || "No se pudo buscar actualizaciones (" + code + ").";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Busca una versión nueva. manual=false: silencioso (solo muestra el botón ⬆ si hay una).
async function checkUpdates(beta) {
  let info;
  try {
    info = await api("/api/update/check" + (beta === undefined ? "" : "?beta=" + (beta ? 1 : 0)));
  } catch (e) { info = { error: "offline" }; }
  S.update = info;
  $("#btnUpdate").hidden = !info.available;
  return info;
}

function openUpdate(info, back) {
  const body = document.createElement("div");
  const head = document.createElement("div"); head.className = "upd-head";
  head.textContent = "Versión " + info.latest + (info.prerelease ? " (beta)" : "") + " disponible";
  const cur = document.createElement("div"); cur.className = "note"; cur.textContent = "Tienes la versión " + info.current + ".";
  body.append(head, cur);
  if (info.prerelease) {
    const n = document.createElement("div"); n.className = "note";
    n.textContent = "Es una versión beta: puede tener errores.";
    body.appendChild(n);
  }
  if (info.notes) { const pre = document.createElement("div"); pre.className = "upd-notes"; pre.textContent = info.notes; body.appendChild(pre); }
  const bar = document.createElement("progress"); bar.className = "upd-bar"; bar.max = 100; bar.value = 0; bar.hidden = true;
  const status = document.createElement("div"); status.className = "upd-status";
  if (!info.can_install) status.textContent = "Las actualizaciones solo funcionan con el programa compilado (.exe) en Windows.";
  body.append(status, bar);

  const buttons = openModal("Actualización disponible", body, [
    { label: "Más tarde", onClick: () => { closeModal(); if (back) back(); } },
    { label: "Actualizar ahora", primary: true, onClick: () => installUpdate(info, status, bar, buttons) },
  ]);
  if (!info.can_install) buttons[1].disabled = true;
}

async function installUpdate(info, status, bar, buttons) {
  buttons.forEach((b) => (b.disabled = true));
  bar.hidden = false; bar.value = 0; status.textContent = "Descargando… 0%";
  try {
    await api("/api/update/install", { beta: !!info.beta });
    for (;;) {
      await sleep(500);
      const st = await api("/api/update/status");
      if (st.state === "downloading") { bar.value = st.progress; status.textContent = "Descargando… " + st.progress + "%"; continue; }
      if (st.state === "ready") break;
      throw new Error(st.error || "Error desconocido");
    }
    bar.value = 100; status.textContent = "Listo. El programa se reiniciará en un momento…";
    await api("/api/update/apply", {});
  } catch (e) {
    status.textContent = "No se pudo actualizar: " + e.message;
    buttons[0].disabled = false;
    bar.hidden = true;
  }
}

/* ---------- importar desde Steam ---------- */
async function importSteam() {
  closeModal();
  try {
    await api("/api/steam/import", {});
    let st;
    do {
      await sleep(700);
      st = await api("/api/steam/status");
      if (st.running) toast("Importando de Steam… " + (st.total ? st.done + " de " + st.total : ""), 5000);
    } while (st.running);
    await load();
    toast(st.error || `Steam: ${st.added} juegos nuevos, ${st.updated} completados`, 5000);
  } catch (e) { toast("No se pudo importar: " + e.message, 5000); }
}

/* ---------- ajustes ---------- */
const SETTINGS = [
  { key: "games_folder", label: "Carpeta de juegos", type: "text", note: "Ruta relativa o completa, ej: D:\\Juegos. Pulsa ⟳ después de guardar." },
  { sep: true },
  { key: "theme.background", label: "Color de fondo", type: "swatches" },
  { sep: true },
  { key: "card_width", label: "Ancho de carátula", type: "range", min: 120, max: 460, step: 10, unit: "px" },
  { key: "card_height", label: "Alto de carátula", type: "range", min: 60, max: 800, step: 5, unit: "px" },
  { key: "card_ratio", label: "Formato de carátula", type: "select",
    options: [["2/3", "Vertical 2:3"], ["3/4", "Vertical 3:4"], ["1/1", "Cuadrada"], ["16/9", "Horizontal 16:9"], ["custom", "Personalizado"]],
    note: "Al elegir un formato, el alto se ajusta solo. Si cambias el alto a mano pasa a «Personalizado»." },
  { key: "gap", label: "Separación", type: "range", min: 4, max: 50, step: 1, unit: "px" },
  { key: "radius", label: "Bordes redondeados", type: "range", min: 0, max: 40, step: 1, unit: "px" },
  { sep: true },
  { key: "video_delay_ms", label: "Retraso del video", type: "range", min: 0, max: 2000, step: 50, unit: "ms" },
  { key: "video_muted", label: "Video sin sonido", type: "checkbox" },
  { key: "video_volume", label: "Volumen del video", type: "range", min: 0, max: 1, step: 0.05 },
  { sep: true },
  { key: "auto_descriptions", label: "Buscar descripciones solo", type: "checkbox", note: "Busca en Steam y Wikipedia por el nombre de cada juego. Lo que tú escribas no se reemplaza." },
  { key: "show_pick", label: "Mostrar «Prueba este juego»", type: "checkbox" },
  { key: "close_on_launch", label: "Cerrar launcher al abrir un juego", type: "checkbox" },
  { key: "fullscreen", label: "Iniciar en pantalla completa", type: "checkbox", note: "Se aplica al reiniciar el launcher." },
  { sep: true },
  { key: "update_beta", label: "Recibir versiones beta", type: "checkbox", note: "Las betas pueden tener errores. Déjalo apagado si solo quieres versiones estables." },
  { type: "updates" },
];
const getPath = (o, p) => p.split(".").reduce((a, k) => a && a[k], o);
const setPath = (o, p, v) => { const ks = p.split("."); const last = ks.pop(); ks.reduce((a, k) => a[k], o)[last] = v; };

function openSettings(keep) {
  const draft = keep || JSON.parse(JSON.stringify(S.config));
  // Si el alto no coincide con el formato guardado, el formato es "Personalizado".
  const r0 = RATIOS[draft.card_ratio];
  if (!r0 || Math.abs(draft.card_width / r0 - draft.card_height) > 2) draft.card_ratio = "custom";

  const body = document.createElement("div");
  const refs = {};   // key -> { input, valEl, spec }

  const setRange = (key, v) => {
    const r = refs[key]; v = Math.round(Math.max(r.spec.min, Math.min(r.spec.max, v)));
    r.input.value = v; r.valEl.textContent = v + (r.spec.unit || "");
    setPath(draft, key, v);
  };

  SETTINGS.forEach((s) => {
    if (s.sep) { const d = document.createElement("div"); d.className = "sep"; return body.appendChild(d); }
    if (s.type === "updates") {
      const btn = document.createElement("button");
      btn.type = "button"; btn.className = "btn"; btn.textContent = "Buscar actualizaciones";
      btn.addEventListener("click", async () => {
        btn.disabled = true; btn.textContent = "Buscando…";
        const info = await checkUpdates(!!draft.update_beta);
        btn.disabled = false; btn.textContent = "Buscar actualizaciones";
        if (info.error) toast(updateError(info.error), 4500);
        else if (info.available) openUpdate(info, () => openSettings(draft));
        else toast("Ya tienes la última versión (" + info.current + ")");
      });
      return body.appendChild(row("Versión instalada: " + (S.version || "?"), btn));
    }
    const val = getPath(draft, s.key);

    if (s.type === "swatches") {
      const wrap = document.createElement("div"); wrap.className = "swatches";
      BG_PRESETS.forEach(([hex, nombre]) => {
        const b = document.createElement("button");
        b.type = "button"; b.className = "swatch" + (hex === String(val).toLowerCase() ? " sel" : "");
        b.style.background = hex; b.title = nombre; b.setAttribute("aria-label", nombre);
        b.addEventListener("click", () => {
          setPath(draft, s.key, hex);
          wrap.querySelectorAll(".swatch").forEach((x) => x.classList.toggle("sel", x === b));
          applyTheme(draft);
        });
        wrap.appendChild(b);
      });
      return body.appendChild(row(s.label, wrap));
    }

    let input, valEl = null;
    if (s.type === "select") {
      input = document.createElement("select");
      s.options.forEach(([v, t]) => input.add(new Option(t, v, false, String(v) === String(val))));
    } else {
      input = document.createElement("input"); input.type = s.type;
      if (s.type === "range") { input.min = s.min; input.max = s.max; input.step = s.step; }  // antes que el valor
      if (s.type === "checkbox") input.checked = !!val; else input.value = val;
    }
    if (s.type === "range") { valEl = document.createElement("span"); valEl.className = "val"; valEl.textContent = val + (s.unit || ""); }
    refs[s.key] = { input, valEl, spec: s };

    const onChange = () => {
      let v = s.type === "checkbox" ? input.checked : input.value;
      if (s.type === "range") { v = Number(v); valEl.textContent = v + (s.unit || ""); }
      setPath(draft, s.key, v);
      if (s.key === "card_width" && RATIOS[draft.card_ratio]) setRange("card_height", v / RATIOS[draft.card_ratio]);
      if (s.key === "card_ratio" && RATIOS[v]) setRange("card_height", draft.card_width / RATIOS[v]);
      if (s.key === "card_height") { draft.card_ratio = "custom"; refs.card_ratio.input.value = "custom"; }
      applyTheme(draft); S.config.video_muted = draft.video_muted; // vista previa en vivo
    };
    input.addEventListener("input", onChange); input.addEventListener("change", onChange);
    body.appendChild(row(s.label, input, valEl));
    if (s.note) { const n = document.createElement("div"); n.className = "note"; n.textContent = s.note; body.appendChild(n); }
  });

  const steam = document.createElement("button");
  steam.type = "button"; steam.className = "btn"; steam.textContent = "Importar ahora";
  steam.addEventListener("click", importSteam);
  body.appendChild(row("Juegos de Steam", steam));
  const showHidden = document.createElement("button");
  showHidden.className = "btn"; showHidden.textContent = "Ver juegos ocultos";
  showHidden.onclick = () => { closeModal(); load().then(() => { S.filter = "hidden"; render(); document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active")); }); };
  body.appendChild(showHidden);

  openModal("Ajustes", body, [
    { label: "Cancelar", onClick: () => { closeModal(); load(); } },
    { label: "Restaurar", onClick: async () => {
        if (!confirm("¿Restaurar todos los ajustes a los valores originales?")) return;
        const d = await fetch("/api/config").then((r) => r.json());
        await api("/api/config", RESET(d)); closeModal(); load();
    } },
    { label: "Guardar", primary: true, onClick: async () => {
        await api("/api/config", draft); closeModal(); await load(); toast("Ajustes guardados ✔");
    } },
  ]);
}
const RESET = (d) => ({
  games_folder: d.games_folder,
  theme: { background: "#0f1115" },
  card_width: 220, card_height: 330, card_ratio: "2/3", gap: 18, radius: 12,
  video_delay_ms: 300, video_muted: true, video_volume: 0.5,
  auto_descriptions: true, show_pick: true, close_on_launch: false, fullscreen: false, update_beta: false,
});

/* ---------- barra superior ---------- */
$("#search").addEventListener("input", (e) => { S.search = e.target.value; render(); });
document.querySelectorAll(".tab").forEach((t) =>
  t.addEventListener("click", () => {
    S.filter = t.dataset.filter;
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
    render();
  })
);
$("#sort").addEventListener("change", async (e) => {
  S.config.sort = e.target.value; render();
  try { await api("/api/config", { sort: e.target.value }); }
  catch (err) { toast("No se pudo guardar el orden", 3000); }
});
$("#btnReload").addEventListener("click", () => load().then(() => toast("Lista actualizada")));
$("#btnSettings").addEventListener("click", () => openSettings());
$("#btnUpdate").addEventListener("click", () => { if (S.update && S.update.available) openUpdate(S.update); });
$("#btnFolder").addEventListener("click", () => api("/api/open_folder", {}).catch((e) => toast(e.message)));

/* ---------- arranque ---------- */
setInterval(() => fetch("/api/ping").catch(() => {}), 5000);
fetch("/api/ping").catch(() => {});
load().catch((e) => toast("Error al cargar: " + e.message, 6000));
api("/api/version").then((v) => { S.version = v.version; }).catch(() => {});
checkUpdates().catch(() => {});          // al abrir: muestra el boton ⬆ si hay una version nueva
