/* global initSqlJs, configurePreviewEquipment */
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const els = {
  loading: $("#loading"),
  workspace: $("#workspace"),
  sidebar: $("#sidebar"),
  sidebarToggle: $("#sidebar-toggle"),
  mainPane: $("#main-pane"),
  topbarStats: $("#topbar-stats"),
  exerciseControls: $("#exercise-controls"),
  tableControls: $("#table-controls"),
  search: $("#search"),
  filterEquipment: $("#filter-equipment"),
  filterCategory: $("#filter-category"),
  filterMuscle: $("#filter-muscle"),
  filterStatus: $("#filter-status"),
  filterRegion: $("#filter-region"),
  filterMechanic: $("#filter-mechanic"),
  filterDifficulty: $("#filter-difficulty"),
  filterModality: $("#filter-modality"),
  resetFilters: $("#reset-filters"),
  resultCount: $("#result-count"),
  results: $("#results"),
  tableList: $("#table-list"),
  exercisesView: $("#exercises-view"),
  tablesView: $("#tables-view"),
  exerciseEmpty: $("#exercise-empty"),
  exerciseDetail: $("#exercise-detail"),
  detailTitle: $("#detail-title"),
  detailSubtitle: $("#detail-subtitle"),
  detailBadges: $("#detail-badges"),
  detailBody: $("#detail-body"),
  stageSection: $("#stage-section"),
  stageShell: $(".stage-shell"),
  panelToggle: $("#panel-toggle"),
  viewerIframe: $("#viewer-iframe"),
  stageStatus: $("#stage-status"),
  stageMeta: $("#stage-meta"),
  btnPlay: $("#btn-play"),
  iconPause: $("#icon-pause"),
  iconPlay: $("#icon-play"),
  keyframeMarkers: $("#keyframe-markers"),
  scrubber: $("#timeline-scrubber"),
  timeReadout: $("#time-readout"),
  btnLoop: $("#btn-loop"),
  rowBodyfat: $("#row-bodyfat"),
  rowOpacity: $("#row-opacity"),
  optBodyfat: $("#opt-bodyfat"),
  valBodyfat: $("#val-bodyfat"),
  optOpacity: $("#opt-opacity"),
  valOpacity: $("#val-opacity"),
  optCom: $("#opt-com"),
  optUse: $("#opt-use"),
  optStretch: $("#opt-stretch"),
  optMirror: $("#opt-mirror"),
  optBarbell: $("#opt-barbell"),
  optStack: $("#opt-stack"),
  optDbDia: $("#opt-db-dia"),
  optDbLen: $("#opt-db-len"),
  valBarbell: $("#val-barbell"),
  valStack: $("#val-stack"),
  valDbDia: $("#val-db-dia"),
  valDbLen: $("#val-db-len"),
  tableTitle: $("#table-title"),
  tableCount: $("#table-count"),
  tableView: $("#table-view"),
};

const CAMERAS = {
  threequarter: { az: 38, el: 14 },
  front: { az: 0, el: 10 },
  right: { az: 90, el: 10 },
  left: { az: -90, el: 10 },
  back: { az: 180, el: 12 },
  top: { az: 0, el: 75 },
};

const darkMedia = window.matchMedia("(prefers-color-scheme: dark)");

const state = {
  db: null,
  animationIndex: null,
  animatedIds: new Set(),
  view: "exercises",
  selectedId: null,
  selectedTable: null,
  selectedLang: "en",
  animFilter: "all",
  // 3D viewer state (warm iframe reused across selections)
  hmr: null,
  viewerBooting: null,
  sex: "male",
  viewMode: "anatomy",
  preset: "athletic",
  bodyFat: 14,
  opacity: 0.25,
  centre: "off",
  floor: "grid",
  useShown: true,
  stretchShown: false,
  mirror: false,
  camera: "threequarter",
  // Timeline player state
  playing: true,
  loop: true,
  speed: 1,
  clipTime: 0,
  clipDuration: 0,
  clipKeys: [],
  scrubbing: false,
  lastRafTs: 0,
  rafId: null,
  loadToken: 0,
};

const escapeHtml = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" })[c]);
const display = (v) => (v === null || v === undefined || v === "" ? "—" : escapeHtml(v));
const prettyLabel = (v) => String(v ?? "").replace(/_/g, " ");

function query(sql, params = []) {
  const stmt = state.db.prepare(sql);
  stmt.bind(params);
  const rows = [];
  while (stmt.step()) rows.push(stmt.getAsObject());
  stmt.free();
  return rows;
}
const scalar = (sql, params = []) => query(sql, params)[0]?.value;

/* ── Summary & Filter Options ──────────────────────────────────────────── */
function renderTopbarStats() {
  const total = scalar("SELECT COUNT(*) AS value FROM exercises WHERE status = 'active'") || 0;
  const animCount = state.animatedIds.size;
  const version = scalar("SELECT value FROM metadata WHERE key = 'version'") || "";
  const parts = [`${total} exercises`];
  if (animCount) parts.push(`${animCount} 3D`);
  if (version) parts.push(`v${version}`);
  els.topbarStats.textContent = parts.join(" · ");
}

function populateSelect(selectEl, values, placeholder) {
  const opts = [`<option value="">${escapeHtml(placeholder)}</option>`];
  for (const item of values) {
    const val = typeof item === "string" ? item : item.value;
    const label = typeof item === "string" ? prettyLabel(item) : item.label;
    opts.push(`<option value="${escapeHtml(val)}">${escapeHtml(label)}</option>`);
  }
  selectEl.innerHTML = opts.join("");
}

function populateFilters() {
  const distinctCol = (col) =>
    query(`SELECT DISTINCT ${col} AS v FROM exercises WHERE ${col} IS NOT NULL AND ${col} != '' ORDER BY v COLLATE NOCASE`).map(
      (r) => r.v,
    );

  populateSelect(els.filterEquipment, distinctCol("primary_equipment"), "All equipment");
  populateSelect(els.filterCategory, distinctCol("category_name"), "All categories");
  populateSelect(els.filterRegion, distinctCol("body_region"), "All body regions");
  populateSelect(els.filterMechanic, distinctCol("mechanic"), "All mechanics");
  populateSelect(els.filterDifficulty, distinctCol("difficulty"), "All difficulties");
  populateSelect(els.filterModality, distinctCol("modality"), "All modalities");

  const muscles = query(`
    SELECT DISTINCT em.muscle_id AS value, COALESCE(mt.name, em.muscle_id) AS label
    FROM exercise_muscles em
    LEFT JOIN muscle_translations mt ON mt.muscle_id = em.muscle_id AND mt.language_code = 'en'
    ORDER BY label COLLATE NOCASE
  `);
  populateSelect(els.filterMuscle, muscles, "All muscles");
}

function hasActiveFilters() {
  return Boolean(
    els.search.value.trim() ||
      state.animFilter !== "all" ||
      els.filterEquipment.value ||
      els.filterCategory.value ||
      els.filterMuscle.value ||
      els.filterStatus.value !== "active" ||
      els.filterRegion.value ||
      els.filterMechanic.value ||
      els.filterDifficulty.value ||
      els.filterModality.value,
  );
}

function resetAllFilters() {
  els.search.value = "";
  state.animFilter = "all";
  $$("[data-anim]").forEach((b) => {
    const active = b.dataset.anim === "all";
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
  els.filterEquipment.value = "";
  els.filterCategory.value = "";
  els.filterMuscle.value = "";
  els.filterStatus.value = "active";
  els.filterRegion.value = "";
  els.filterMechanic.value = "";
  els.filterDifficulty.value = "";
  els.filterModality.value = "";
  findExercises();
}

/* ── Exercise Search & Filtering ───────────────────────────────────────── */
function findExercises() {
  const term = els.search.value.trim();
  const where = [];
  const params = [];

  if (els.filterStatus.value) {
    where.push("e.status = ?");
    params.push(els.filterStatus.value);
  }
  if (els.filterEquipment.value) {
    where.push("e.primary_equipment = ?");
    params.push(els.filterEquipment.value);
  }
  if (els.filterCategory.value) {
    where.push("e.category_name = ?");
    params.push(els.filterCategory.value);
  }
  if (els.filterRegion.value) {
    where.push("e.body_region = ?");
    params.push(els.filterRegion.value);
  }
  if (els.filterMechanic.value) {
    where.push("e.mechanic = ?");
    params.push(els.filterMechanic.value);
  }
  if (els.filterDifficulty.value) {
    where.push("e.difficulty = ?");
    params.push(els.filterDifficulty.value);
  }
  if (els.filterModality.value) {
    where.push("e.modality = ?");
    params.push(els.filterModality.value);
  }
  if (els.filterMuscle.value) {
    where.push("EXISTS (SELECT 1 FROM exercise_muscles em WHERE em.exercise_id = e.id AND em.muscle_id = ?)");
    params.push(els.filterMuscle.value);
  }
  if (term) {
    const like = `%${term}%`;
    where.push(
      "(e.id = ? OR lower(e.slug) LIKE lower(?) OR EXISTS (SELECT 1 FROM exercise_translations t2 WHERE t2.exercise_id = e.id AND (lower(t2.name) LIKE lower(?) OR lower(COALESCE(t2.search_terms, '')) LIKE lower(?))))",
    );
    params.push(term, like, like, like);
  }

  const whereSql = where.length ? `WHERE ${where.join(" AND ")}` : "";
  let rows = query(
    `SELECT e.id, e.slug, e.status, e.primary_equipment, e.category_name,
      COALESCE(MAX(CASE WHEN t.language_code = 'en' THEN t.name END), MIN(t.name), e.slug) AS title
     FROM exercises e
     LEFT JOIN exercise_translations t ON t.exercise_id = e.id
     ${whereSql}
     GROUP BY e.id
     ORDER BY title COLLATE NOCASE`,
    params,
  );

  if (state.animFilter === "has") {
    rows = rows.filter((r) => state.animatedIds.has(String(r.id)));
  } else if (state.animFilter === "none") {
    rows = rows.filter((r) => !state.animatedIds.has(String(r.id)));
  }

  const totalMatches = rows.length;
  const shown = rows.slice(0, 250);
  els.resultCount.textContent = `${totalMatches} exercise${totalMatches === 1 ? "" : "s"}${totalMatches > 250 ? " (showing 250)" : ""}`;
  els.resetFilters.hidden = !hasActiveFilters();

  if (!shown.length) {
    els.results.innerHTML = `<div class="result-empty">No matching exercises.</div>`;
    return rows;
  }

  els.results.innerHTML = shown
    .map((r) => {
      const id = String(r.id);
      const has3d = state.animatedIds.has(id);
      const sub = [`#${id}`, prettyLabel(r.primary_equipment), r.category_name].filter(Boolean).join(" · ");
      return `<button class="result-item ${id === state.selectedId ? "selected" : ""}" data-id="${escapeHtml(id)}" role="option" aria-selected="${id === state.selectedId}">
        <span class="result-top">
          <span class="result-title">${escapeHtml(r.title)}</span>
          ${has3d ? '<span class="badge-3d">3D</span>' : ""}
        </span>
        <span class="result-sub">${escapeHtml(sub)}</span>
      </button>`;
    })
    .join("");

  els.results.querySelectorAll(".result-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      showExercise(btn.dataset.id);
      closeMobileSidebar();
    });
  });
  return rows;
}

/* ── Warm 3D Viewer Bridge & OLED Theme Sync ───────────────────────────── */
function getEquipmentSettings() {
  const plates = Math.round(Math.min(6, Math.max(1, Number(els.optBarbell.value) || 2)));
  const stack = Math.round(Math.min(20, Math.max(1, Number(els.optStack.value) || 6)));
  const dia = Math.min(32, Math.max(12, Number(els.optDbDia.value) || 18));
  const len = Math.min(18, Math.max(4, Number(els.optDbLen.value) || 7.5));
  return {
    barbellPlates: plates,
    stackPlates: stack,
    dumbbellRadius: dia / 200,
    dumbbellLength: len / 100,
  };
}

function updateEquipmentLabels() {
  const plates = Number(els.optBarbell.value) || 2;
  els.valBarbell.textContent = `${plates} (${20 + plates * 40} kg)`;
  els.valStack.textContent = `${els.optStack.value} plates`;
  els.valDbDia.textContent = `${els.optDbDia.value} cm`;
  els.valDbLen.textContent = `${Number(els.optDbLen.value).toFixed(1)} cm`;
}

async function syncViewerThemeAndScene() {
  const hmr = state.hmr;
  if (!hmr) return;
  const theme = darkMedia.matches ? "dark" : "light";
  try {
    await hmr.setState({
      theme,
      scene: {
        floor: state.floor,
        background: "plain",
        centre: state.centre,
      },
    });
    hmr.setTransparent?.(true);
    hmr.render?.();
  } catch {
    hmr.setTransparent?.(true);
  }
}

async function ensureViewer() {
  if (state.hmr) return state.hmr;
  if (state.viewerBooting) return state.viewerBooting;

  const entryUrl = state.animationIndex?.viewer?.bundled ? state.animationIndex.viewer.entry : null;
  if (!entryUrl) return null;

  state.viewerBooting = new Promise((resolve, reject) => {
    const iframe = els.viewerIframe;
    iframe.onload = async () => {
      try {
        const win = iframe.contentWindow;
        let hmr = null;
        for (let i = 0; i < 120; i++) {
          if (win?.hmr) {
            hmr = win.hmr;
            break;
          }
          await new Promise((r) => setTimeout(r, 50));
        }
        if (!hmr) throw new Error("3D viewer API did not initialize");
        await hmr.ready;
        // Force pure transparent background inside iframe too (Safari fix)
        const doc = iframe.contentDocument;
        if (doc) {
          doc.documentElement.style.background = "transparent";
          doc.body.style.background = "transparent";
        }
        state.hmr = hmr;
        await syncViewerThemeAndScene();
        resolve(hmr);
      } catch (err) {
        reject(err);
      }
    };
    iframe.onerror = () => reject(new Error("Could not load 3D viewer"));
    iframe.src = `${entryUrl}?embed=1&bare=1&bg=transparent&sex=${encodeURIComponent(state.sex)}`;
  });

  try {
    return await state.viewerBooting;
  } finally {
    state.viewerBooting = null;
  }
}

async function applyViewMode() {
  const hmr = state.hmr;
  els.rowBodyfat.hidden = state.viewMode === "anatomy";
  els.rowOpacity.hidden = state.viewMode === "anatomy";
  if (!hmr) return;
  if (state.viewMode === "anatomy") {
    await hmr.setSurface(false);
    hmr.setMode("normal");
  } else if (state.viewMode === "skin") {
    hmr.setDynamicSkin(true);
    await hmr.setSurface(true);
    hmr.setBodyFat?.(state.bodyFat, false);
    hmr.setSkinOpacity?.("normal", state.opacity);
    hmr.setMode("normal");
  } else if (state.viewMode === "xray") {
    hmr.setDynamicSkin(true);
    await hmr.setSurface(true);
    hmr.setBodyFat?.(state.bodyFat, false);
    hmr.setSkinOpacity?.("xray", state.opacity);
    hmr.setMode("xray", state.opacity);
  }
  hmr.render?.();
}

async function applyCamera(presetKey) {
  const hmr = state.hmr;
  if (!hmr || !state.selectedId) return;
  state.camera = presetKey;
  $$("[data-cam]").forEach((b) => b.classList.toggle("active", b.dataset.cam === presetKey));
  const entry = state.animationIndex?.exercises?.[state.selectedId];
  const cam = entry?.camera || { span: 2.75, targetY: 0.92 };
  const { az, el } = CAMERAS[presetKey] || CAMERAS.threequarter;
  const fov = 36;
  const dist = cam.span / 2 / Math.tan((fov * Math.PI) / 360);
  const azRad = (az * Math.PI) / 180;
  const elRad = (el * Math.PI) / 180;
  const horiz = dist * Math.cos(elRad);
  const target = [0, cam.targetY, 0];
  const position = [horiz * Math.sin(azRad), target[1] + dist * Math.sin(elRad), horiz * Math.cos(azRad)];
  await hmr.setState({ camera: { type: "perspective", position, target, fov } });
}

/* ── Custom Timeline, Speed, Loop & Keyframe Markers ───────────────────── */
function updatePlayUI() {
  els.iconPause.hidden = !state.playing;
  els.iconPlay.hidden = state.playing;
  els.btnPlay.setAttribute("aria-label", state.playing ? "Pause" : "Play");
  els.btnPlay.setAttribute("aria-pressed", String(state.playing));
}

function updateTimeUI(t) {
  const dur = state.clipDuration || 0;
  const clamped = dur > 0 ? Math.max(0, Math.min(dur, t)) : 0;
  state.clipTime = clamped;
  if (!state.scrubbing) {
    els.scrubber.max = String(dur || 1);
    els.scrubber.value = String(clamped);
  }
  els.timeReadout.textContent = `${clamped.toFixed(2)} / ${dur.toFixed(2)} s`;
  // Highlight nearest keyframe marker
  els.keyframeMarkers.querySelectorAll(".kf-dot").forEach((btn) => {
    const kt = Number(btn.dataset.kfTime);
    btn.classList.toggle("active", Math.abs(kt - clamped) < 0.08);
  });
}

function renderKeyframeMarkers(keys, duration) {
  state.clipKeys = keys || [];
  state.clipDuration = duration || (keys?.length ? keys[keys.length - 1].time : 0);
  els.scrubber.max = String(state.clipDuration || 1);
  if (!keys || !keys.length || !state.clipDuration) {
    els.keyframeMarkers.innerHTML = "";
    return;
  }
  els.keyframeMarkers.innerHTML = keys
    .map((k, i) => {
      const pct = Math.max(2, Math.min(98, (k.time / state.clipDuration) * 100));
      return `<button class="kf-dot" type="button" style="left:${pct.toFixed(2)}%" data-kf-time="${k.time}" title="${escapeHtml(k.pose || `Key ${i + 1}`)} (${k.time.toFixed(2)} s)">${i + 1}</button>`;
    })
    .join("");

  els.keyframeMarkers.querySelectorAll(".kf-dot").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!state.hmr) return;
      state.playing = false;
      updatePlayUI();
      const t = Number(btn.dataset.kfTime);
      state.hmr.pause();
      state.hmr.seek(t);
      state.hmr.render?.();
      updateTimeUI(t);
    });
  });
}

function startPlaybackLoop() {
  if (state.rafId != null) cancelAnimationFrame(state.rafId);
  state.lastRafTs = performance.now();

  const tick = (now) => {
    const dt = Math.min(0.1, (now - state.lastRafTs) / 1000);
    state.lastRafTs = now;
    if (state.hmr && state.clipDuration > 0 && !els.stageSection.hidden && !state.scrubbing) {
      if (state.playing) {
        let next = state.clipTime + dt * state.speed;
        if (next >= state.clipDuration) {
          if (state.loop) {
            next = next % state.clipDuration;
          } else {
            next = state.clipDuration;
            state.playing = false;
            updatePlayUI();
          }
        }
        state.hmr.seek(next);
        state.hmr.render?.();
        updateTimeUI(next);
      }
    }
    state.rafId = requestAnimationFrame(tick);
  };
  state.rafId = requestAnimationFrame(tick);
}

async function loadExerciseAnimation(id, resetCam = true) {
  const entry = state.animationIndex?.exercises?.[id];
  const bundled = Boolean(state.animationIndex?.viewer?.bundled);
  if (!entry || !bundled) {
    els.stageSection.hidden = true;
    state.hmr?.pause?.();
    return;
  }

  const token = ++state.loadToken;
  els.stageSection.hidden = false;
  els.stageStatus.textContent = "Loading 3D animation…";
  els.stageStatus.hidden = false;

  const file = state.sex === "female" && entry.female_file ? entry.female_file : entry.clip_file;
  const fullParams = new URLSearchParams({
    exercise: id,
    clip: entry.clip_name,
    motion: `../animations/${file}`,
    sex: state.sex,
    use: state.useShown ? "1" : "0",
  });
  const fullUrl = `${state.animationIndex.viewer.entry}?${fullParams.toString()}`;
  const rigAttr = state.animationIndex.rig?.attribution;
  els.stageMeta.innerHTML = `
    <span>Clip: <code>${escapeHtml(entry.clip_name)}</code> · Setup: <code>${escapeHtml(entry.setup || "floor")}</code></span>
    <span><a href="${escapeHtml(fullUrl)}" target="_blank" rel="noopener">Open standalone viewer ↗</a>${rigAttr ? ` · ${escapeHtml(rigAttr)}` : ""}</span>
  `;

  try {
    const hmr = await ensureViewer();
    if (!hmr || token !== state.loadToken) return;

    const resp = await fetch(`animations/${file}`);
    if (!resp.ok) throw new Error(`Clip HTTP ${resp.status}`);
    const rawMotion = await resp.json();
    const adjusted =
      typeof configurePreviewEquipment === "function"
        ? configurePreviewEquipment(rawMotion, getEquipmentSettings())
        : rawMotion;

    const blobUrl = URL.createObjectURL(new Blob([JSON.stringify(adjusted)], { type: "application/json" }));
    try {
      hmr.pause?.();
      if (hmr.setPose) await hmr.setPose({ pose: "stand" });
      await hmr.loadExercise(blobUrl, entry.clip_name, state.useShown);
    } finally {
      URL.revokeObjectURL(blobUrl);
    }

    if (token !== state.loadToken) return;
    // Pause native player because our rAF loop drives exact speed + loop + timeline sync
    hmr.pause?.();
    hmr.setBodyComposition?.(state.preset);
    await applyViewMode();
    await syncViewerThemeAndScene();
    hmr.setUseShown?.(state.useShown);
    hmr.setStretchShown?.(state.stretchShown);
    hmr.setOtherSide?.(state.mirror);
    if (resetCam) await applyCamera(state.camera);

    const keys = hmr.state()?.file?.motion?.clips?.[entry.clip_name]?.keys || [];
    const duration = keys.length ? keys[keys.length - 1].time : 0;
    renderKeyframeMarkers(keys, duration);
    state.clipTime = 0;
    hmr.seek(0);
    hmr.render?.();
    updateTimeUI(0);
    startPlaybackLoop();
    els.stageStatus.hidden = true;
  } catch (err) {
    if (token !== state.loadToken) return;
    els.stageStatus.textContent = `Could not load 3D animation: ${err.message}`;
  }
}

/* ── Exercise Detail Rendering ─────────────────────────────────────────── */
function renderTranslationCard(translations) {
  if (!translations.length) return "<p class='detail-subtitle'>No translations available.</p>";
  const active =
    translations.find((t) => t.language_code === state.selectedLang) ||
    translations.find((t) => t.language_code === "en") ||
    translations[0];
  state.selectedLang = active.language_code;

  const tabs = translations
    .map(
      (t) =>
        `<button class="lang-tab ${t.language_code === active.language_code ? "active" : ""}" data-lang="${escapeHtml(t.language_code)}" type="button">${escapeHtml(t.language_code)}</button>`,
    )
    .join("");

  const block = (title, text) =>
    text ? `<div class="translation-block"><h4>${escapeHtml(title)}</h4><p>${escapeHtml(text)}</p></div>` : "";

  return `
    <div class="lang-tabs" role="tablist" aria-label="Translation language">${tabs}</div>
    <div class="translation-card">
      <h3>${escapeHtml(active.name)}</h3>
      <p class="translation-meta">${escapeHtml(active.language_code.toUpperCase())} · status: ${display(active.status)} · license: ${display(active.license)}${active.license_author ? ` (${escapeHtml(active.license_author)})` : ""}</p>
      ${block("Description", active.description)}
      ${block("Instructions", active.instructions)}
      ${block("Cues", active.cues)}
      ${block("Common mistakes", active.common_mistakes)}
      ${block("Search terms", active.search_terms)}
    </div>
  `;
}

function showExercise(id) {
  id = String(id);
  const exercise = query("SELECT * FROM exercises WHERE id = ?", [id])[0];
  if (!exercise) return;

  state.selectedId = id;
  els.exerciseEmpty.hidden = true;
  els.exerciseDetail.hidden = false;

  const url = new URL(location.href);
  url.searchParams.set("exercise", id);
  history.replaceState(null, "", url);

  els.results.querySelectorAll(".result-item").forEach((btn) => {
    const sel = btn.dataset.id === id;
    btn.classList.toggle("selected", sel);
    btn.setAttribute("aria-selected", String(sel));
  });

  const translations = query("SELECT * FROM exercise_translations WHERE exercise_id = ? ORDER BY language_code", [id]);
  const enName = translations.find((t) => t.language_code === "en")?.name || exercise.slug;
  const deName = translations.find((t) => t.language_code === "de")?.name;

  els.detailTitle.textContent = enName;
  els.detailSubtitle.textContent = [deName && deName !== enName ? deName : null, `#${id}`, exercise.slug]
    .filter(Boolean)
    .join(" · ");

  const badges = [
    state.animatedIds.has(id) ? `<span class="pill-tag solid">3D</span>` : "",
    exercise.primary_equipment ? `<span class="pill-tag">${escapeHtml(prettyLabel(exercise.primary_equipment))}</span>` : "",
    exercise.category_name ? `<span class="pill-tag">${escapeHtml(exercise.category_name)}</span>` : "",
    exercise.difficulty ? `<span class="pill-tag">${escapeHtml(prettyLabel(exercise.difficulty))}</span>` : "",
    exercise.status && exercise.status !== "active" ? `<span class="pill-tag">${escapeHtml(exercise.status)}</span>` : "",
  ].filter(Boolean);
  els.detailBadges.innerHTML = badges.join("");

  loadExerciseAnimation(id, true);

  const muscles = query(
    `SELECT em.role, COALESCE(mt.name, em.muscle_id) AS name
     FROM exercise_muscles em
     LEFT JOIN muscle_translations mt ON mt.muscle_id = em.muscle_id AND mt.language_code = 'en'
     WHERE em.exercise_id = ?
     ORDER BY CASE em.role WHEN 'primary' THEN 0 ELSE 1 END, name`,
    [id],
  );
  const equipment = query("SELECT equipment_id, kind FROM exercise_equipment WHERE exercise_id = ? ORDER BY kind, equipment_id", [id]);
  const tags = query("SELECT tag FROM exercise_tags WHERE exercise_id = ? ORDER BY tag", [id]);

  const primaryMuscles = muscles.filter((m) => m.role === "primary").map((m) => m.name).join(", ");
  const secondaryMuscles = muscles.filter((m) => m.role !== "primary").map((m) => m.name).join(", ");
  const primaryEquip = equipment.filter((e) => e.kind === "primary").map((e) => prettyLabel(e.equipment_id)).join(", ");
  const setupEquip = equipment.filter((e) => e.kind !== "primary").map((e) => prettyLabel(e.equipment_id)).join(", ");
  const tagText = tags.map((t) => `#${t.tag}`).join(" ");

  const factKeys = [
    "id", "slug", "status", "merged_into", "modality", "mechanic", "force_vector",
    "movement_pattern", "laterality", "difficulty", "tracking_type", "load_mode",
    "supports_added_weight", "primary_equipment", "body_region", "category_name",
    "source", "upstream_source", "upstream_id", "upstream_license", "upstream_license_author",
  ];

  els.detailBody.innerHTML = `
    <section class="detail-section">
      <h2 class="section-title">Muscles &amp; Equipment</h2>
      <div class="data-grid">
        <div class="field"><small>Primary muscles</small>${display(primaryMuscles)}</div>
        <div class="field"><small>Secondary muscles</small>${display(secondaryMuscles)}</div>
        <div class="field"><small>Primary equipment</small>${display(primaryEquip)}</div>
        <div class="field"><small>Setup / Optional</small>${display(setupEquip)}</div>
        <div class="field"><small>Usage tags</small>${display(tagText)}</div>
      </div>
    </section>

    <section class="detail-section" id="translations-section">
      <h2 class="section-title">Translations (${translations.length})</h2>
      <div id="translation-container">${renderTranslationCard(translations)}</div>
    </section>

    <section class="detail-section">
      <details class="record-details" open>
        <summary>Complete database record (${factKeys.length} fields)</summary>
        <div class="data-grid">
          ${factKeys.map((k) => `<div class="field"><small>${escapeHtml(k)}</small>${display(exercise[k])}</div>`).join("")}
        </div>
      </details>
    </section>
  `;

  const bindLangTabs = () => {
    els.detailBody.querySelectorAll(".lang-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedLang = btn.dataset.lang;
        $("#translation-container").innerHTML = renderTranslationCard(translations);
        bindLangTabs();
      });
    });
  };
  bindLangTabs();
  els.mainPane.scrollTo({ top: 0 });
}

/* ── Tables View ───────────────────────────────────────────────────────── */
function initTables() {
  const tables = query("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name").map(
    (r) => r.name,
  );
  els.tableList.innerHTML = tables
    .map((name) => {
      const count = scalar(`SELECT COUNT(*) AS value FROM "${name}"`);
      return `<button class="result-item" data-table="${escapeHtml(name)}" role="option">
        <span class="result-top"><span class="result-title">${escapeHtml(name)}</span></span>
        <span class="result-sub">${count} rows</span>
      </button>`;
    })
    .join("");

  els.tableList.querySelectorAll(".result-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      showTable(btn.dataset.table);
      closeMobileSidebar();
    });
  });

  if (tables.length) showTable(tables[0]);
}

function showTable(name) {
  state.selectedTable = name;
  els.tableList.querySelectorAll(".result-item").forEach((btn) => {
    btn.classList.toggle("selected", btn.dataset.table === name);
  });
  const columns = query(`PRAGMA table_info("${name}")`).map((r) => r.name);
  const count = scalar(`SELECT COUNT(*) AS value FROM "${name}"`);
  const rows = query(`SELECT * FROM "${name}" LIMIT 300`);
  els.tableTitle.textContent = name;
  els.tableCount.textContent = `${count} row${count === 1 ? "" : "s"}${count > 300 ? " · showing first 300" : ""}`;
  els.tableView.innerHTML = `<table class="data-table"><thead><tr>${columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead><tbody>${rows
    .map((r) => `<tr>${columns.map((c) => `<td>${display(r[c])}</td>`).join("")}</tr>`)
    .join("")}</tbody></table>`;
  els.mainPane.scrollTo({ top: 0 });
}

/* ── View Switching & Mobile Sidebar ───────────────────────────────────── */
function switchView(view) {
  state.view = view;
  $$("[data-view]").forEach((b) => {
    const active = b.dataset.view === view;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
  const isEx = view === "exercises";
  els.exerciseControls.hidden = !isEx;
  els.results.hidden = !isEx;
  els.exercisesView.hidden = !isEx;
  els.tableControls.hidden = isEx;
  els.tableList.hidden = isEx;
  els.tablesView.hidden = isEx;
}

function closeMobileSidebar() {
  els.sidebar.classList.remove("open");
  els.sidebarToggle.setAttribute("aria-expanded", "false");
}

/* ── Event Bindings ────────────────────────────────────────────────────── */
function bindEvents() {
  darkMedia.addEventListener("change", () => syncViewerThemeAndScene());

  $$("[data-view]").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));

  els.sidebarToggle.addEventListener("click", () => {
    const open = els.sidebar.classList.toggle("open");
    els.sidebarToggle.setAttribute("aria-expanded", String(open));
  });

  els.panelToggle.addEventListener("click", () => {
    const collapsed = els.stageShell.classList.toggle("panel-collapsed");
    els.panelToggle.setAttribute("aria-expanded", String(!collapsed));
  });

  els.search.addEventListener("input", findExercises);
  [
    els.filterEquipment,
    els.filterCategory,
    els.filterMuscle,
    els.filterStatus,
    els.filterRegion,
    els.filterMechanic,
    els.filterDifficulty,
    els.filterModality,
  ].forEach((sel) => sel.addEventListener("change", findExercises));

  $$("[data-anim]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.animFilter = btn.dataset.anim;
      $$("[data-anim]").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      findExercises();
    });
  });

  els.resetFilters.addEventListener("click", resetAllFilters);

  // Player controls
  els.btnPlay.addEventListener("click", () => {
    if (!state.playing && state.clipTime >= state.clipDuration && state.clipDuration > 0) {
      state.clipTime = 0;
    }
    state.playing = !state.playing;
    updatePlayUI();
  });

  els.scrubber.addEventListener("pointerdown", () => {
    state.scrubbing = true;
  });
  els.scrubber.addEventListener("pointerup", () => {
    state.scrubbing = false;
  });
  els.scrubber.addEventListener("input", () => {
    if (!state.hmr) return;
    const t = Number(els.scrubber.value);
    state.playing = false;
    updatePlayUI();
    state.hmr.seek(t);
    state.hmr.render?.();
    updateTimeUI(t);
  });

  $$("[data-speed]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.speed = Number(btn.dataset.speed) || 1;
      $$("[data-speed]").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  els.btnLoop.addEventListener("click", () => {
    state.loop = !state.loop;
    els.btnLoop.classList.toggle("active", state.loop);
    els.btnLoop.setAttribute("aria-pressed", String(state.loop));
  });

  // Viewer Sidebar Controls
  $$("[data-sex]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (btn.dataset.sex === state.sex) return;
      state.sex = btn.dataset.sex;
      $$("[data-sex]").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      els.optBodyfat.max = state.sex === "female" ? "42" : "35";
      if (state.hmr) {
        await state.hmr.setBody(state.sex);
        if (state.selectedId) await loadExerciseAnimation(state.selectedId, false);
      }
    });
  });

  $$("[data-view-mode]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.viewMode = btn.dataset.viewMode;
      $$("[data-view-mode]").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      if (state.viewMode === "skin") {
        state.opacity = 1.0;
        els.optOpacity.value = "100";
        els.valOpacity.textContent = "100%";
      } else if (state.viewMode === "xray") {
        state.opacity = 0.25;
        els.optOpacity.value = "25";
        els.valOpacity.textContent = "25%";
      }
      await applyViewMode();
    });
  });

  els.optBodyfat.addEventListener("input", () => {
    state.bodyFat = Number(els.optBodyfat.value);
    els.valBodyfat.textContent = `${state.bodyFat}%`;
    state.hmr?.setBodyFat?.(state.bodyFat, false);
    state.hmr?.render?.();
  });

  els.optOpacity.addEventListener("input", () => {
    state.opacity = Number(els.optOpacity.value) / 100;
    els.valOpacity.textContent = `${els.optOpacity.value}%`;
    applyViewMode();
  });

  $$("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.preset = btn.dataset.preset;
      $$("[data-preset]").forEach((b) => b.classList.toggle("active", b === btn));
      state.hmr?.setBodyComposition?.(state.preset);
      state.hmr?.render?.();
    });
  });

  els.optCom.addEventListener("change", () => {
    state.centre = els.optCom.checked ? "on" : "off";
    syncViewerThemeAndScene();
  });

  els.optUse.addEventListener("change", () => {
    state.useShown = els.optUse.checked;
    state.hmr?.setUseShown?.(state.useShown);
    state.hmr?.render?.();
  });

  els.optStretch.addEventListener("change", () => {
    state.stretchShown = els.optStretch.checked;
    state.hmr?.setStretchShown?.(state.stretchShown);
    state.hmr?.render?.();
  });

  els.optMirror.addEventListener("change", () => {
    state.mirror = els.optMirror.checked;
    state.hmr?.setOtherSide?.(state.mirror);
    state.hmr?.render?.();
  });

  $$("[data-floor]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.floor = btn.dataset.floor;
      $$("[data-floor]").forEach((b) => b.classList.toggle("active", b === btn));
      syncViewerThemeAndScene();
    });
  });

  $$("[data-cam]").forEach((btn) => btn.addEventListener("click", () => applyCamera(btn.dataset.cam)));

  let equipTimer = null;
  const onEquipmentChange = () => {
    updateEquipmentLabels();
    clearTimeout(equipTimer);
    equipTimer = setTimeout(() => {
      if (state.selectedId && state.animatedIds.has(state.selectedId)) {
        loadExerciseAnimation(state.selectedId, false);
      }
    }, 180);
  };
  [els.optBarbell, els.optStack, els.optDbDia, els.optDbLen].forEach((input) =>
    input.addEventListener("input", onEquipmentChange),
  );
  updateEquipmentLabels();
  updatePlayUI();
}

/* ── Boot ──────────────────────────────────────────────────────────────── */
async function loadAnimationIndex() {
  try {
    const res = await fetch("animations/animations-index.json");
    if (res.ok) {
      state.animationIndex = await res.json();
      state.animatedIds = new Set(Object.keys(state.animationIndex?.exercises || {}));
    }
  } catch {
    state.animationIndex = null;
    state.animatedIds = new Set();
  }
}

async function start() {
  const [SQL, dbRes] = await Promise.all([
    initSqlJs({ locateFile: (file) => `https://cdn.jsdelivr.net/npm/sql.js@1.12.0/dist/${file}` }),
    fetch("catalog.db"),
    loadAnimationIndex(),
  ]);
  if (!dbRes.ok) throw new Error(`catalog.db could not be loaded (${dbRes.status})`);
  state.db = new SQL.Database(new Uint8Array(await dbRes.arrayBuffer()));

  renderTopbarStats();
  populateFilters();
  initTables();
  bindEvents();

  const params = new URLSearchParams(location.search);
  if (params.get("anim") === "has" || params.get("anim") === "only") {
    state.animFilter = "has";
    $$("[data-anim]").forEach((b) => {
      const active = b.dataset.anim === "has";
      b.classList.toggle("active", active);
      b.setAttribute("aria-pressed", String(active));
    });
  }

  const rows = findExercises();
  const initialId =
    params.get("exercise") ||
    rows.find((r) => state.animatedIds.has(String(r.id)))?.id ||
    rows[0]?.id;

  els.loading.hidden = true;
  els.workspace.hidden = false;
  if (initialId) showExercise(initialId);
}

start().catch((err) => {
  els.loading.classList.add("error");
  els.loading.textContent = `Could not load the database: ${err.message}`;
});
