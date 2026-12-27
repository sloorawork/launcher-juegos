"use strict";
/* ===== Control con mando =====
   Funciona con mandos estandar (Xbox, PlayStation, Switch Pro...). "A" es el boton de abajo.
     Cruceta o palanca izquierda ... moverse
     A ... abrir juego / aceptar          B ... atras / cancelar
     X ... favorito                       Y ... buscar (teclado en pantalla)
     LB / RB ... filtro Todos / Favoritos Start ... Ajustes
   Usa la API Gamepad del navegador: no necesita instalar nada.                              */

const GP = { active: false, zone: "grid", kb: false, kbDisplay: null, prev: [], dirs: {}, wasModal: false, remember: null, topEl: null };
const GP_DEAD = 0.6;

const gpVisible = (el) => el.getClientRects().length > 0;
const gpModalOpen = () => !$("#modal").hidden;
const gpSlots = () => [...document.querySelectorAll("#grid .slot")];
const gpTopItems = () => [...document.querySelectorAll("#search, #topbar .tab, #sort, #btnUpdate, #btnFolder, #btnReload, #btnSettings, #category, #filterbar .chip, #pick button")].filter(gpVisible);
const gpModalItems = () => [...document.querySelectorAll("#modal button, #modal input, #modal select")]
  .filter((el) => !el.disabled && gpVisible(el) && !["text", "file", "search"].includes(el.type));
const gpIn = (el, sel) => !!(el && el.closest && el.closest(sel));

function gpFocus(el) {
  if (!el) return;
  el.focus({ preventScroll: true });
  (el.closest(".slot") || el).scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
}

// Elemento mas cercano en una direccion (por posicion en pantalla).
function gpNearest(from, list, dir) {
  const a = from.getBoundingClientRect();
  const cx = a.left + a.width / 2, cy = a.top + a.height / 2;
  const horizontal = dir === "left" || dir === "right";
  let best = null, bestScore = Infinity;
  for (const el of list) {
    if (el === from) continue;
    const b = el.getBoundingClientRect();
    const dx = b.left + b.width / 2 - cx, dy = b.top + b.height / 2 - cy;
    const main = dir === "right" ? dx : dir === "left" ? -dx : dir === "down" ? dy : -dy;
    const cross = horizontal ? Math.abs(dy) : Math.abs(dx);
    if (main <= 4) continue;
    if (horizontal && cross > Math.max(a.height, b.height) * 0.6) continue;   // izquierda/derecha: misma fila
    const score = main + cross * (horizontal ? 4 : 2);
    if (score < bestScore) { bestScore = score; best = el; }
  }
  return best;
}

function gpStepSelect(sel, delta, wrap) {
  const n = sel.options.length;
  let i = sel.selectedIndex + delta;
  i = wrap ? (i + n) % n : Math.max(0, Math.min(n - 1, i));
  if (i === sel.selectedIndex) return;
  sel.selectedIndex = i;
  sel.dispatchEvent(new Event("input", { bubbles: true }));
  sel.dispatchEvent(new Event("change", { bubbles: true }));
}

/* ---------- cuadricula de juegos ---------- */
function gpCurrentSlot() {
  const s = gpIn(document.activeElement, "#grid .slot") ? document.activeElement.closest(".slot") : null;
  return s || gpSlots().find((x) => x.dataset.id === S.focusId) || null;
}
function gpFocusSlot(slot) { GP.zone = "grid"; if (slot) gpFocus(slot.firstElementChild); }

function gpGridMove(dir) {
  const slots = gpSlots();
  if (!slots.length) { if (dir === "up") gpEnterTop(); return; }
  const cur = gpCurrentSlot();
  if (!cur) return gpFocusSlot(slots[0]);
  const next = gpNearest(cur, slots, dir);
  if (next) gpFocusSlot(next);
  else if (dir === "up") {
    const pick = $("#pickPlay");                          // primero "Prueba este juego", si se ve
    if (!gpVisible(pick)) return gpEnterTop();
    GP.zone = "top"; GP.topEl = pick; gpFocus(pick);
  }
}

/* ---------- barra superior ---------- */
function gpEnterTop() {
  const items = gpTopItems();
  if (!items.length) return;
  GP.zone = "top";
  GP.topEl = items.includes(GP.topEl) ? GP.topEl : (items.find((x) => x.classList.contains("active")) || items[0]);
  gpFocus(GP.topEl);
}
function gpTopMove(dir) {
  const items = gpTopItems();
  const i = items.indexOf(document.activeElement);
  if (i < 0) return gpEnterTop();
  // Filas, de arriba hacia abajo: barra superior, etiquetas y "Prueba este juego".
  const rowOf = (el) => gpIn(el, "#pick") ? 2 : gpIn(el, "#filterbar") ? 1 : 0;
  const row = rowOf(items[i]);
  let next;
  if (dir === "down") {
    next = items.find((x) => rowOf(x) > row);
    if (!next) return gpFocusSlot(gpCurrentSlot() || gpSlots()[0]);
  } else if (dir === "up") {
    const above = items.filter((x) => rowOf(x) < row);
    next = above.find((x) => rowOf(x) === rowOf(above[above.length - 1]));
  } else {
    next = items[i + (dir === "right" ? 1 : -1)];
    if (next && rowOf(next) !== row) next = null;
  }
  if (next) { GP.topEl = next; gpFocus(next); }
}

/* ---------- ventanas (ajustes, editar, actualizar, teclado) ---------- */
function gpFocusModalDefault() {
  // Primero el contenido de la ventana (la 1a opcion); si no hay, el boton principal (ej. "Actualizar ahora").
  const el = gpModalItems().find((x) => gpIn(x, "#modalBody")) || document.querySelector("#modalActions .primary:not(:disabled)") || gpModalItems()[0];
  if (el) gpFocus(el);
}
function gpModalMove(dir) {
  const items = gpModalItems();
  if (!items.length) return;
  const cur = items.includes(document.activeElement) ? document.activeElement : null;
  if (!cur) return gpFocus(items[0]);
  const horizontal = dir === "left" || dir === "right";
  if (horizontal && cur.type === "range") {              // deslizadores: izquierda/derecha cambian el valor
    if (dir === "right") cur.stepUp(); else cur.stepDown();
    cur.dispatchEvent(new Event("input", { bubbles: true }));
    cur.dispatchEvent(new Event("change", { bubbles: true }));
    return;
  }
  if (horizontal && cur.tagName === "SELECT") return gpStepSelect(cur, dir === "right" ? 1 : -1, false);
  const next = gpNearest(cur, items, dir);
  if (next) gpFocus(next);
}
function gpModalAccept() {
  const items = gpModalItems();
  const cur = items.includes(document.activeElement) ? document.activeElement : null;
  if (!cur) return gpFocus(items[0]);
  if (cur.tagName === "SELECT") return gpStepSelect(cur, 1, true);
  if (cur.type === "range") return;
  cur.click();
}
function gpModalBack() {
  const cancel = [...document.querySelectorAll("#modalActions button")]
    .find((b) => /cancelar|más tarde|cerrar/i.test(b.textContent) && !b.disabled);
  if (cancel) cancel.click(); else if (!document.querySelector("#modalActions button:disabled")) closeModal();
}

/* ---------- teclado en pantalla (buscar) ---------- */
function gpSetSearch(v) {
  S.search = v;
  $("#search").value = v;
  if (GP.kb && GP.kbDisplay) GP.kbDisplay.textContent = v || "…";
  render();
}
function gpOpenKeyboard() {
  const body = document.createElement("div");
  const disp = document.createElement("div"); disp.className = "kb-text"; disp.textContent = S.search || "…";
  GP.kbDisplay = disp;
  const grid = document.createElement("div"); grid.className = "kb";
  const key = (label, fn, extra) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "key" + (extra ? " " + extra : ""); b.textContent = label;
    b.addEventListener("click", fn); return b;
  };
  ["1234567890", "ABCDEFGHIJ", "KLMNOPQRST", "UVWXYZÑ-.'"].forEach((chars) => {
    const row = document.createElement("div"); row.className = "kb-row";
    [...chars].forEach((ch) => row.appendChild(key(ch, () => gpSetSearch(S.search + ch.toLowerCase()))));
    grid.appendChild(row);
  });
  const last = document.createElement("div"); last.className = "kb-row";
  last.append(
    key("Espacio", () => gpSetSearch(S.search + " "), "wide"),
    key("⌫ Borrar", () => gpSetSearch(S.search.slice(0, -1)), "wide"),
    key("Limpiar", () => gpSetSearch(""), "wide")
  );
  grid.appendChild(last);
  const tip = document.createElement("div"); tip.className = "note";
  tip.textContent = "A: escribir letra · B: borrar · X: espacio · Y o Start: listo";
  body.append(disp, grid, tip);
  GP.kb = true;
  openModal("Buscar juego", body, [{ label: "Listo", primary: true, onClick: closeModal }]);
  gpFocus(grid.querySelectorAll(".key")[10]);            // empieza en la "A"
}

/* ---------- acciones ---------- */
function gpAccept() {
  if (gpIn(document.activeElement, "#topbar, #pick")) {
    const el = document.activeElement;
    if (el.id === "search") return gpOpenKeyboard();
    if (el.tagName === "SELECT") return gpStepSelect(el, 1, true);
    window.gpLaunching = true;                            // "Jugar" tambien minimiza con el mando
    el.click();
    window.gpLaunching = false;
    return;
  }
  const slot = gpCurrentSlot();
  if (slot) {
    window.gpLaunching = true;                            // avisa que se abre con el mando
    slot.firstElementChild.click();                       // abre el juego
    window.gpLaunching = false;
  }
}
function gpBack() {
  if (S.search) return gpSetSearch("");
  if (S.category || S.tags.size) {
    clearFilters();
    if (gpIn(document.activeElement, "#topbar, #pick") || document.activeElement === document.body) gpFocusSlot(gpSlots()[0]);
    return;
  }
  if (S.filter !== "all") {
    const all = document.querySelector('.tab[data-filter="all"]');
    all.click();
    if (gpIn(document.activeElement, "#topbar, #pick")) { GP.topEl = all; gpFocus(all); }
    return;
  }
  if (gpIn(document.activeElement, "#topbar, #pick")) gpFocusSlot(gpCurrentSlot() || gpSlots()[0]);
}
async function gpToggleFav() {
  if (!gpIn(document.activeElement, "#grid .slot")) return;   // solo sobre el juego que estas mirando
  const slot = gpCurrentSlot();
  const g = slot && S.games.find((x) => x.id === slot.dataset.id);
  if (!g) return;
  const now = !g.favorite;
  try {
    await api("/api/game_meta", { id: g.id, favorite: now });
    S.focusId = g.id;
    await load();
    toast(now ? "★ Añadido a favoritos" : "Quitado de favoritos");
  } catch (e) { toast("No se pudo cambiar: " + e.message, 3000); }
}
function gpSwitchTab(delta) {
  const tabs = [...document.querySelectorAll(".tab")];
  const i = Math.max(0, tabs.findIndex((t) => t.classList.contains("active")));
  const next = tabs[Math.max(0, Math.min(tabs.length - 1, i + delta))];
  if (next) next.click();
}

function gpDir(d) {
  if (gpModalOpen()) return gpModalMove(d);
  if (gpIn(document.activeElement, "#topbar, #pick")) return gpTopMove(d);
  gpGridMove(d);
}
function gpButton(i) {
  if (gpModalOpen()) {
    if (GP.kb) {                                          // teclado en pantalla
      if (i === 0) return gpModalAccept();
      if (i === 1) return gpSetSearch(S.search.slice(0, -1));
      if (i === 2) return gpSetSearch(S.search + " ");
      if (i === 3 || i === 9) return closeModal();
      return;
    }
    if (i === 0) return gpModalAccept();
    if (i === 1) return gpModalBack();
    return;
  }
  if (i === 0) return gpAccept();
  if (i === 1) return gpBack();
  if (i === 2) return gpToggleFav();
  if (i === 3) return gpOpenKeyboard();
  if (i === 4) return gpSwitchTab(-1);
  if (i === 5) return gpSwitchTab(1);
  if (i === 9) return $("#btnSettings").click();
}

/* ---------- lectura del mando ---------- */
function gpActivate() {
  GP.active = true;
  document.body.classList.add("gp");
  if (gpModalOpen()) return gpFocusModalDefault();
  const slot = gpCurrentSlot() || gpSlots()[0];
  if (slot) gpFocusSlot(slot); else gpEnterTop();
}
function gpHandle(pad) {
  const now = performance.now();
  const b = pad.buttons.map((x) => !!(x.pressed || x.value > 0.6));
  const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0;
  const dirsNow = { up: b[12] || ay < -GP_DEAD, down: b[13] || ay > GP_DEAD, left: b[14] || ax < -GP_DEAD, right: b[15] || ax > GP_DEAD };
  const events = [];
  for (const d of Object.keys(dirsNow)) {                // repeticion al mantener pulsado
    const st = GP.dirs[d];
    if (!dirsNow[d]) { GP.dirs[d] = null; continue; }
    if (!st) { GP.dirs[d] = { next: now + 380 }; events.push(["dir", d]); }
    else if (now >= st.next) { st.next = now + 110; events.push(["dir", d]); }
  }
  b.forEach((down, i) => { if (down && !GP.prev[i] && (i < 12 || i > 15)) events.push(["btn", i]); });
  GP.prev = b;
  // Solo responde si esta ventana esta al frente (no mientras juegas otro juego).
  if (!events.length || !document.hasFocus() || document.visibilityState !== "visible") return;
  if (!GP.active) return gpActivate();                    // el primer toque solo muestra la seleccion
  events.forEach(([kind, v]) => (kind === "dir" ? gpDir(v) : gpButton(v)));
}
function gpWatchModal() {
  const open = gpModalOpen();
  if (open && !GP.wasModal) {
    GP.remember = gpIn(document.activeElement, "#topbar, #pick") ? document.activeElement : null;
    if (GP.active && !gpIn(document.activeElement, "#modal")) gpFocusModalDefault();
  }
  if (!open && GP.wasModal) {
    GP.kb = false;
    if (GP.active) {
      if (GP.remember && GP.remember.isConnected) gpFocus(GP.remember);
      else gpFocusSlot(gpCurrentSlot() || gpSlots()[0]);
    }
  }
  GP.wasModal = open;
}
function gpPoll() {
  const pads = navigator.getGamepads ? [...navigator.getGamepads()] : [];
  const pad = pads.find((p) => p && p.connected);
  if (pad) gpHandle(pad);
  gpWatchModal();
  requestAnimationFrame(gpPoll);
}

// Al terminar de dibujar la lista, el mando recupera su seleccion.
window.gpAfterRender = () => {
  if (!GP.active || gpModalOpen() || gpIn(document.activeElement, "#topbar, #pick")) return;
  const slots = gpSlots();
  const slot = slots.find((s) => s.dataset.id === S.focusId) || slots[0];
  if (slot) gpFocusSlot(slot);
};

// Si mueves el mouse de verdad, se oculta la seleccion del mando.
window.addEventListener("mousemove", (e) => {
  if (GP.active && (e.movementX || e.movementY)) { GP.active = false; document.body.classList.remove("gp"); }
});
window.addEventListener("gamepadconnected", () => toast("🎮 Mando conectado", 2500));
window.addEventListener("gamepaddisconnected", () => toast("Mando desconectado", 2500));
requestAnimationFrame(gpPoll);
