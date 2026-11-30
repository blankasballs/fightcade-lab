/* Shared Application State, Config Adapter (Local vs Hosted), API Helpers, Auth, Capabilities, Theme & Takeover Launcher */
const BOOT = window.__FC_BOOTSTRAP__ || {};
const APP_MODE = BOOT.mode || "local_companion";
const API_BASE = String(BOOT.apiBase || "").replace(/\/+$/, "");
const COMPANION_BASE = String(
  BOOT.companionBase !== undefined
    ? BOOT.companionBase
    : (APP_MODE === "hosted_web" ? (localStorage.getItem("fc_companion_base") || "http://127.0.0.1:8765") : ""),
).replace(/\/+$/, "");
const GITHUB_REPO_URL = BOOT.githubRepoUrl || "https://github.com/blankasballs/fightcade-lab";
const DMCA_CONTACT_EMAIL = BOOT.dmcaContactEmail || "dmca@fightcadelab.com";
const MIN_COMPANION_VERSION = String(BOOT.minCompanionVersion || "").trim();
const LATEST_COMPANION_VERSION = String(BOOT.latestCompanionVersion || "").trim();
const LATEST_INSTALLER_URL = String(BOOT.latestInstallerUrl || "").trim();

const PRESET_TAGS = Array.isArray(BOOT.presetTags) ? BOOT.presetTags : [
  "Mistake", "Question", "Good Play", "Opp Habit",
  "Anti-Air", "Whiff Punish", "Throw / Tech", "Wakeup / Oki",
  "Corner", "Parry", "Meter / Super", "Footsies", "Combo / Confirm",
];
const DEFAULT_USER = BOOT.defaultUsername || "";

const LEGACY_KIND_TO_TAG = {
  mistake: "Mistake",
  question: "Question",
  good_play: "Good Play",
  opp_habit: "Opp Habit",
};

const KINDS = [
  { id: "mistake", label: "Mistake" },
  { id: "question", label: "Question" },
  { id: "good_play", label: "Good Play" },
  { id: "opp_habit", label: "Opp Habit" },
  { id: "note", label: "Note" },
];

const KIND_LABELS = {
  mistake: "Mistake",
  question: "Question",
  good_play: "Good Play",
  opp_habit: "Opp Habit",
  note: "Note",
  response: "Labbed Answer",
  select_mark: "Bookmark",
  set_takeaway: "Set Takeaway",
  pro_clip: "Top-Rank Clip",
};

const state = {
  apiBase: API_BASE,
  companionBase: COMPANION_BASE,
  username: localStorage.getItem("fc_mobile_user") || DEFAULT_USER,
  auth: {
    authenticated: false,
    user: null,
    quota: null,
    has_byoc: false,
    has_companion: false,
  },
  capabilities: {
    mode: APP_MODE,
    owner: DEFAULT_USER,
    can_takeover: APP_MODE === "local_companion",
    interactive_desktop: APP_MODE === "local_companion",
    can_render: APP_MODE === "local_companion",
    can_generate_overlays: APP_MODE === "local_companion",
    has_grouflon: APP_MODE === "local_companion",
    grouflon_dir: null,
    watcher_active: false,
    has_gemini: false,
    has_pro_corpus: false,
    pro_corpus_sets: 0,
    pro_corpus_enabled: false,
    companion_paired: false,
    has_cloud_token: false,
    cloud_base_url: "https://fightcadelab.com",
    byoc: {
      connected: false,
      bucket_name: null,
      account_id_masked: null,
      access_key_id_masked: null,
      has_separate_read_token: false,
      auto_sync: true,
      cap_gb: 9.0,
      used_bytes: 0,
      synced_count: 0,
      synced_quark_ids: [],
      syncing: false,
      last_error: null,
    },
    disk_cache: { total_bytes: 0, total_gb: 0, match_count: 0, protected_count: 0, cap_gb: 5.0 },
    environment: null,
  },
  watcher: { phase: "idle", message: "Watching Fightcade", running: false },
  jobs: [],
  companionConnected: false,
  companionBridge: { connected: false, reachable: false, install_id: null, cloud_user_id: null },
  companionAccountMismatch: false,
  companionTokenStale: false,
  companionVersion: null,
  companionOutdated: false,
  companionUpdateAvailable: false,
  companionUriRegistered: true,
  companionUpdate: { status: "idle", progress_pct: 0, target_version: null, error: null, busy: false },

  // Navigation & Browser History
  activeView: "home", // home | matches | notes | insights | studio | report | shared_moment | shared_playlist
  notesSubView: "notebook", // notebook | playlists
  returnView: "home",
  _historyDepth: 0,
  _routingFromPopstate: false,
  _modalStack: [], // stack of active modal keys ("watch", "mobile_menu", "share", "byoc", ...)
  _activeModalHistory: null, // synced mirror of top of _modalStack
  _suppressNextPopstate: false,
  _lastRoutedUrl: "",
  manifestFetchedAt: 0,

  // Home Workbench
  homeData: null,

  // Focus Goals & Playlists
  focusGoals: [],
  graduatedGoals: [],
  playlists: [],
  editingGoalId: null,
  editingPlaylistId: null,
  pendingGoalSeedMoments: null,

  // Matches Catalog
  filter: "all",
  selfCharFilter: "",
  oppCharFilter: "",
  availableChars: { self: [], opp: [] },
  matches: [],
  counts: {},
  lastRefreshed: null,

  // Remote Replay Lookup & PC Processing (Hosted/Mobile BYOC + Linked Companion)
  remoteCatalog: null,
  remoteJobs: [],
  remoteCompanionOnline: false,
  remoteCompanionLastSeen: null,
  remoteDefaultUsername: "",
  remoteLookupUsername: "",
  remotePollTimer: null,

  // Replay Studio
  activeManifest: null,
  activeMatchId: 1,
  activeRoundIdx: 0,
  annotations: [],
  selectMarks: [],
  setNoteObj: null,
  studioSidebarTab: "moments", // moments | set_notes | pro_search
  noteScope: "round", // round | match | set
  currentFrameOffset: 0,
  studioRate: 1,
  composerOpen: false,
  rangeStartGf: null,
  rangeEndGf: null,
  loopPreviewActive: false,
  loopInputMode: (() => {
    try {
      return localStorage.getItem("fc_loop_input_mode") === "tap" ? "tap" : "slider";
    } catch (_) {
      return "slider";
    }
  })(),
  loopPendingStartGf: null,
  studioEditId: null,
  studioEditSource: "annotation", // annotation | select_mark | takeover_response
  studioEditKind: "note",
  studioEditTags: new Set(),
  studioEditCustomTags: "",
  studioEditText: "",
  studioEditShowMeta: false,
  studioEditHasRange: false,
  selectedKind: "note",
  selectedTags: new Set(),
  selectedCollectionIds: new Set(),
  composerInitialCollectionIds: new Set(),
  playStopGf: null,
  proSearchResults: null,
  proSearchLoading: false,
  pollTimer: null,

  // Overlays (shared by Studio + Watch Mode + Shared Moment/Playlist Views)
  overlayOpts: (() => {
    try {
      return {
        hitboxes: true,
        inputs: true,
        sticks: true,
        gauges: true,
        ...JSON.parse(localStorage.getItem("fc_overlay_opts") || "{}"),
      };
    } catch (_) {
      return { hitboxes: true, inputs: true, sticks: true, gauges: true };
    }
  })(),
  timelineFilters: (() => {
    const defaults = {
      self_hp: true,
      opp_hp: true,
      dmg_self: true,
      dmg_opp: true,
      super: true,
      notes: true,
    };
    try {
      return { ...defaults, ...JSON.parse(localStorage.getItem("fc_timeline_filters") || "{}") };
    } catch (_) {
      return defaults;
    }
  })(),
  overlayCache: {},
  activeOverlay: null,

  // Notes Hub
  hubNotes: [],
  hubCounts: {},
  hubAvailableChars: { self: [], opp: [] },
  hubLoaded: false,
  notesFilter: "all",
  notesSelfChar: "",
  notesOppChar: "",
  notesTags: [],
  notesTagFilterOpen: false,
  notesSearch: "",
  previewNoteId: null,
  previewRate: 1,
  previewRaf: null,
  hubEditId: null,
  hubEditKind: "note",
  hubEditTags: new Set(),
  hubOpenMenuId: null,

  // Insights
  insightsData: null,
  includeLegacyInsights: false,
  insightsFilter: "all",
  insightsSearch: "",

  // Watch Mode / Moment Viewer
  watchPlaylistId: null,
  watchAdhocItems: null,
  watchAdhocTitle: "",
  watchIndex: 0,
  watchRate: 1,
  watchRaf: null,
  watchOverlay: null,
  watchEditingNote: false,
  watchEditDraft: "",

  // Shared Moment / Shared Playlist Views (/m/:id, /p/:id)
  sharedMoment: null,
  sharedReplies: [],
  sharedPlaylist: null,
  sharedPlaylistIndex: 0,
  sharedPerspective: 1,
  sharedRate: 1,
  sharedOverlay: null,
  sharedRaf: null,

  // Report, Share Moment & BYOC Modals
  reportTarget: null,
  addToPlPayload: null,
  shareModal: null,
  byocModal: null,
  hostedByocConnected: false,
  hostedByocBucket: "",
  hostedByocUsedBytes: 0,
  hostedByocCapGb: 9.0,
};

function apiUrl(path) {
  if (!path) return API_BASE || "";
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path.startsWith("/") ? path : "/" + path}`;
}

function companionUrl(path) {
  if (!path) return COMPANION_BASE || "";
  if (/^https?:\/\//i.test(path)) return path;
  return `${COMPANION_BASE}${path.startsWith("/") ? path : "/" + path}`;
}

function isHostedMode() {
  return (state.capabilities && state.capabilities.mode === "hosted_web") || APP_MODE === "hosted_web";
}

function isCompanionBound() {
  return Boolean(
    isHostedMode() &&
    state.auth && state.auth.authenticated &&
    state.companionConnected &&
    getCompanionToken() &&
    !state.companionAccountMismatch
  );
}

function isLocalWorkbenchActive() {
  return !isHostedMode() || isCompanionBound();
}

const _WORKBENCH_API_PREFIXES = [
  "/api/home",
  "/api/matches",
  "/api/jobs",
  "/api/replays/",
  "/api/annotations",
  "/api/set-notes",
  "/api/notes",
  "/api/playlists",
  "/api/focus-goals",
  "/api/queue",
  "/api/takeover",
  "/api/training/",
  "/api/share/",
  "/api/byoc/",
  "/api/cloud/sync",
  "/api/diagnostics/preview",
  "/api/diagnostics/send",
  "/api/companion/update-status",
  "/api/companion/update",
  "/api/status",
  "/api/capabilities",
  "/api/settings",
  "/api/watcher/pause",
  "/api/onboarding",
];

function _isWorkbenchApiPath(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return false;
  const path = rawUrl.split("?")[0];
  return _WORKBENCH_API_PREFIXES.some(pref =>
    pref.endsWith("/") ? path.startsWith(pref) : (path === pref || path.startsWith(pref + "/"))
  );
}

const _mediaBlobSlots = new Map();

function _isCompanionLocalMediaUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return false;
  const clean = rawUrl.split("#")[0];
  if (/^blob:/i.test(clean) || /^data:/i.test(clean)) return false;
  if (/^https?:\/\//i.test(clean)) {
    return Boolean(COMPANION_BASE && clean.startsWith(COMPANION_BASE + "/"));
  }
  return (
    clean.startsWith("/replays/") ||
    clean.startsWith("/responses/") ||
    clean.startsWith("/clips/") ||
    clean.startsWith("/share_exports/")
  );
}

function revokeMediaBlob(slotKey) {
  if (!slotKey || !_mediaBlobSlots.has(slotKey)) return;
  const prev = _mediaBlobSlots.get(slotKey);
  _mediaBlobSlots.delete(slotKey);
  if (prev && prev.blobUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    try { URL.revokeObjectURL(prev.blobUrl); } catch (_) {}
  }
}

function revokeAllMediaBlobs() {
  for (const key of Array.from(_mediaBlobSlots.keys())) {
    revokeMediaBlob(key);
  }
}

async function resolveMediaSrc(rawUrl, slotKey = "default") {
  if (!rawUrl) return "";
  const str = String(rawUrl);
  const hashIdx = str.indexOf("#");
  const basePart = hashIdx >= 0 ? str.slice(0, hashIdx) : str;
  const hashPart = hashIdx >= 0 ? str.slice(hashIdx + 1) : "";
  if (!isCompanionBound() || !_isCompanionLocalMediaUrl(basePart)) {
    const resolved = apiUrl(basePart);
    return hashPart ? `${resolved}#${hashPart}` : resolved;
  }
  const existing = _mediaBlobSlots.get(slotKey);
  if (existing && existing.rawUrl === basePart && existing.blobUrl) {
    return hashPart ? `${existing.blobUrl}#${hashPart}` : existing.blobUrl;
  }
  const targetUrl = companionUrl(basePart);
  const tok = getCompanionToken();
  const headers = tok ? { "X-Fightcade-Lab-Token": tok } : {};
  const resp = await fetch(targetUrl, { headers });
  if (!resp.ok) {
    throw new Error(`Local media load failed (HTTP ${resp.status})`);
  }
  const blob = await resp.blob();
  const blobUrl = URL.createObjectURL(blob);
  revokeMediaBlob(slotKey);
  _mediaBlobSlots.set(slotKey, { rawUrl: basePart, blobUrl });
  return hashPart ? `${blobUrl}#${hashPart}` : blobUrl;
}

function getAllCollections() {
  const byId = new Map();
  (state.playlists || []).forEach(p => { if (p && p.id) byId.set(p.id, p); });
  (state.focusGoals || []).forEach(g => {
    if (g && g.id && !byId.has(g.id)) {
      byId.set(g.id, { ...g, name: g.name || g.title, is_focus: true, focus_status: g.focus_status || g.status || "active" });
    }
  });
  (state.graduatedGoals || []).forEach(g => {
    if (g && g.id && !byId.has(g.id)) {
      byId.set(g.id, { ...g, name: g.name || g.title, is_focus: true, focus_status: "graduated" });
    }
  });
  if (state.homeData) {
    ((state.homeData.focus_goals && state.homeData.focus_goals.active) || []).forEach(g => {
      if (g && g.id && !byId.has(g.id)) {
        byId.set(g.id, { ...g, name: g.name || g.title, is_focus: true, focus_status: "active" });
      }
    });
    (state.homeData.playlists || []).forEach(p => {
      if (p && p.id && !byId.has(p.id)) byId.set(p.id, p);
    });
  }
  return [...byId.values()];
}

function getActiveFocuses() {
  const fromPl = (state.playlists || []).filter(p => p.is_focus && p.focus_status === "active");
  if (fromPl.length || (state.playlists || []).length) return fromPl;
  return (state.focusGoals || []).filter(g => (g.focus_status || g.status || "active") === "active");
}

function getReferencePlaylists() {
  return (state.playlists || []).filter(p => !p.is_focus);
}

function getGraduatedFocuses() {
  const fromPl = (state.playlists || []).filter(p => p.is_focus && p.focus_status === "graduated");
  if (fromPl.length || (state.playlists || []).length) return fromPl;
  return state.graduatedGoals || [];
}

function findCollectionById(id) {
  if (!id) return null;
  return getAllCollections().find(c => c.id === id) || null;
}

function collectionHasItem(col, itemId) {
  if (!col || !itemId) return false;
  return (col.items || []).some(it => it.item_id === itemId);
}

function dismissToast() {
  const el = document.getElementById("toast");
  if (!el) return;
  clearTimeout(window._toastT);
  el.classList.remove("show", "actionable", "toast-emerald");
}

function toast(msg, opts = null) {
  const el = document.getElementById("toast");
  if (!el) return;
  clearTimeout(window._toastT);
  el.classList.remove("actionable", "toast-emerald");
  el.innerHTML = "";

  const textSpan = document.createElement("span");
  textSpan.className = "toast-msg";
  textSpan.textContent = String(msg ?? "");
  el.appendChild(textSpan);

  let durationMs = 2800;
  if (opts && typeof opts === "object") {
    if (opts.variant === "emerald") el.classList.add("toast-emerald");
    if (opts.durationMs) durationMs = Number(opts.durationMs);
    if (opts.actionLabel && typeof opts.onAction === "function") {
      el.classList.add("actionable");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = opts.variant === "emerald" ? "emerald sm" : "primary sm";
      btn.textContent = opts.actionLabel;
      btn.onclick = () => {
        dismissToast();
        opts.onAction();
      };
      el.appendChild(btn);

      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "toast-close";
      closeBtn.setAttribute("aria-label", "Dismiss notification");
      closeBtn.textContent = "✕";
      closeBtn.onclick = dismissToast;
      el.appendChild(closeBtn);
    }
  }

  el.classList.add("show");
  window._toastT = setTimeout(dismissToast, durationMs);
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function escJsAttr(s) {
  return esc(
    JSON.stringify(String(s ?? ""))
      .replace(/\u2028/g, "\\u2028")
      .replace(/\u2029/g, "\\u2029"),
  );
}

function safeHref(url) {
  const raw = String(url ?? "").trim();
  if (!raw) return "#";
  if (raw.startsWith("/") || raw.startsWith("#")) {
    if (raw.startsWith("//")) return "#";
    return raw;
  }
  if (/^https?:\/\//i.test(raw)) return raw;
  return "#";
}

// ---------- CANONICAL MATCH LABEL HELPERS (REPLAY STUDIO CONVENTION) ----------
function _isPlaceholderPlayerName(name) {
  const s = String(name || "").trim();
  return !s || /^P[12]$/i.test(s);
}

function _dedupMatchChars(arr, singleFallback) {
  const raw = (Array.isArray(arr) && arr.length) ? arr : (singleFallback ? [singleFallback] : []);
  const out = [];
  const seen = new Set();
  for (const c of raw) {
    const clean = String(c || "").trim();
    if (!clean || clean === "?") continue;
    if (!seen.has(clean)) {
      seen.add(clean);
      out.push(clean);
    }
  }
  return out;
}

function _resolveMatchLabelParts(item, opts = {}) {
  const it = item || {};
  const allowPh = Boolean(opts.allowPlaceholders);
  const showRank = opts.showRank !== false;

  const ownSelf = String(it.self_player_name || "").trim();
  const fallbackSelf = String(opts.defaultSelfName || "").trim();
  const selfName = allowPh
    ? (ownSelf || fallbackSelf)
    : (!_isPlaceholderPlayerName(ownSelf)
        ? ownSelf
        : (!_isPlaceholderPlayerName(fallbackSelf) ? fallbackSelf : ""));

  const ownOpp = String(it.opp_player_name || "").trim();
  const oppName = allowPh
    ? ownOpp
    : (_isPlaceholderPlayerName(ownOpp) ? "" : ownOpp);

  const selfChars = _dedupMatchChars(it.self_chars, it.self_char_name);
  const oppChars = _dedupMatchChars(it.opp_chars, it.opp_char_name);

  const selfRank = showRank ? String(it.self_rank_letter || "").trim() : "";
  const oppRank = showRank ? String(it.opp_rank_letter || "").trim() : "";

  return {
    selfName,
    oppName,
    selfChars,
    oppChars,
    selfRank,
    oppRank,
    quarkId: String(it.quark_id || "").trim(),
  };
}

function formatMatchLabelText(item, opts = {}) {
  const { selfName, oppName, selfChars, oppChars, selfRank, oppRank, quarkId } = _resolveMatchLabelParts(item, opts);
  const hasNames = Boolean(selfName || oppName);
  const hasChars = Boolean(selfChars.length || oppChars.length);

  if (!hasNames && !hasChars) {
    return quarkId || "Match";
  }
  if (!hasNames) {
    return `${selfChars.length ? selfChars.join("/") : "?"} vs ${oppChars.length ? oppChars.join("/") : "?"}`;
  }

  const left = selfName
    ? `${selfName}${selfRank ? ` [${selfRank}]` : ""}${selfChars.length ? ` (${selfChars.join("/")})` : ""}`
    : (selfChars.length ? selfChars.join("/") : "P1");
  const right = oppName
    ? `${oppName}${oppRank ? ` [${oppRank}]` : ""}${oppChars.length ? ` (${oppChars.join("/")})` : ""}`
    : (oppChars.length ? oppChars.join("/") : "Opponent");
  return `${left} vs ${right}`;
}

function formatJobMatchLabel(job, opts = {}) {
  const fallback = String(opts.fallbackLabel || "").trim();
  if (!job || typeof job !== "object") return fallback || "Replay processing";
  const qid = String(job.quark_id || "").trim();
  const shortId = qid ? qid.split("-").pop() : "";

  let matchRec = null;
  if (qid) {
    const candidates = [
      ...(Array.isArray(state.matches) ? state.matches : []),
      ...(state.homeData && state.homeData.latest_match ? [state.homeData.latest_match] : []),
      ...((state.homeData && Array.isArray(state.homeData.recent_matches)) ? state.homeData.recent_matches : []),
      ...(state.activeManifest && String(state.activeManifest.quark_id || "") === qid ? [state.activeManifest] : []),
    ];
    matchRec = candidates.find(m => m && String(m.quark_id || "") === qid) || null;
  }

  const persp = Number((matchRec && matchRec.perspective) || job.perspective || 1) === 2 ? 2 : 1;
  const pickName = (...vals) => {
    for (const v of vals) {
      const s = String(v || "").trim();
      if (s && !_isPlaceholderPlayerName(s)) return s;
    }
    return "";
  };
  const pickChars = (...lists) => {
    const out = [];
    const seen = new Set();
    for (const lst of lists) {
      const arr = Array.isArray(lst) ? lst : (lst ? [lst] : []);
      for (const c of arr) {
        const clean = String(c || "").trim();
        if (!clean || clean === "?") continue;
        if (!seen.has(clean)) {
          seen.add(clean);
          out.push(clean);
        }
      }
    }
    return out;
  };

  const mfP1 = matchRec && matchRec.p1 && typeof matchRec.p1 === "object" ? matchRec.p1 : null;
  const mfP2 = matchRec && matchRec.p2 && typeof matchRec.p2 === "object" ? matchRec.p2 : null;

  const p1Name = pickName(matchRec && matchRec.p1_name, mfP1 && mfP1.name, job.p1_name);
  const p2Name = pickName(matchRec && matchRec.p2_name, mfP2 && mfP2.name, job.p2_name);

  const selfName = pickName(
    matchRec && matchRec.self_player_name,
    job.self_player_name,
    persp === 1 ? p1Name : p2Name,
  );
  const oppName = pickName(
    matchRec && matchRec.opp_player_name,
    job.opp_player_name,
    job.opp_name,
    persp === 1 ? p2Name : p1Name,
  );

  const p1Chars = pickChars(
    matchRec && matchRec.p1_chars,
    mfP1 && mfP1.chars,
    mfP1 && mfP1.char_name,
    job.p1_chars,
    job.p1_char_name,
  );
  const p2Chars = pickChars(
    matchRec && matchRec.p2_chars,
    mfP2 && mfP2.chars,
    mfP2 && mfP2.char_name,
    job.p2_chars,
    job.p2_char_name,
  );

  const selfChars = pickChars(
    matchRec && matchRec.self_chars,
    matchRec && matchRec.self_char_name,
    job.self_chars,
    job.self_char_name,
    persp === 1 ? p1Chars : p2Chars,
  );
  const oppChars = pickChars(
    matchRec && matchRec.opp_chars,
    matchRec && matchRec.opp_char_name,
    job.opp_chars,
    job.opp_char_name,
    persp === 1 ? p2Chars : p1Chars,
  );

  const hasExplicitSelf = Boolean(selfName);
  const hasAnyNames = Boolean(selfName || oppName);
  const hasAnyChars = Boolean(selfChars.length || oppChars.length);

  if (!hasAnyNames && !hasAnyChars) {
    return fallback || shortId || "Replay processing";
  }

  // Only fall back to signed-in username when no explicit P1/self name exists (never misattribute third-party replays!)
  const defaultSelf = (!hasExplicitSelf && !p1Name && !p2Name && state.username && String(state.username).trim().toLowerCase() !== oppName.toLowerCase())
    ? String(state.username).trim()
    : "";

  return formatMatchLabelText(
    {
      quark_id: qid,
      self_player_name: selfName,
      opp_player_name: oppName,
      self_chars: selfChars,
      opp_chars: oppChars,
    },
    { defaultSelfName: defaultSelf, showRank: false },
  );
}

function renderRankBadgeHtml(rankLetter) {
  const raw = String(rankLetter ?? "").trim().toUpperCase();
  if (!raw) return "";
  const map = {
    S: { cls: "s", norm: "S", glyph: "S", tip: "Rank S" },
    A: { cls: "a", norm: "A", glyph: "A", tip: "Rank A" },
    B: { cls: "b", norm: "B", glyph: "B", tip: "Rank B" },
    C: { cls: "c", norm: "C", glyph: "C", tip: "Rank C" },
    D: { cls: "d", norm: "D", glyph: "D", tip: "Rank D" },
    E: { cls: "e", norm: "E", glyph: "E", tip: "Rank E" },
    U: { cls: "u", norm: "U", glyph: "?", tip: "Unranked" },
    "?": { cls: "u", norm: "U", glyph: "?", tip: "Unranked" },
  };
  const info = map[raw];
  if (!info) return "";
  return `<span class="rank rank-${info.cls}" data-rank="${esc(info.norm)}" data-tip="Fightcade ${esc(info.tip)}" aria-label="Fightcade ${esc(info.tip)}">${esc(info.glyph)}</span>`;
}

function formatMatchLabelHtml(item, opts = {}) {
  const { selfName, oppName, selfChars, oppChars, selfRank, oppRank, quarkId } = _resolveMatchLabelParts(item, opts);
  const hasNames = Boolean(selfName || oppName);
  const hasChars = Boolean(selfChars.length || oppChars.length);

  if (!hasNames && !hasChars) {
    const fallback = esc(quarkId || "Match");
    return opts.stackedMobile
      ? `<span class="match-side self"><span class="match-player-name">${fallback}</span></span>`
      : fallback;
  }

  const rawFn = String(opts.charFilterFn || "").trim();
  const filterFn = /^[A-Za-z_$][A-Za-z0-9_$]*$/.test(rawFn) ? rawFn : "";
  const stopStr = opts.stopPropagation ? "event.stopPropagation(); " : "";

  const activeCharsSet = opts.activeChars
    ? new Set((Array.isArray(opts.activeChars) ? opts.activeChars : [...opts.activeChars]).filter(Boolean))
    : null;

  const renderChars = (side, chars) => {
    if (!chars.length) return "?";
    if (!filterFn) return esc(chars.join("/"));
    const activeVal = side === "self" ? opts.activeSelfChar : opts.activeOppChar;
    return chars.map(ch => {
      const isAct = activeCharsSet ? activeCharsSet.has(ch) : (activeVal === ch);
      const tip = activeCharsSet ? `Filter by ${ch}` : (side === "self" ? `Filter by ${ch}` : `Filter vs ${ch}`);
      const callExpr = `${filterFn}(${escJsAttr(side)}, ${escJsAttr(ch)})`;
      return `<span class="match-char-filter${isAct ? " active-f" : ""}" role="button" tabindex="0" data-tip="${esc(tip)}" onclick="${stopStr}${callExpr}" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();${stopStr}${callExpr}}">${esc(ch)}</span>`;
    }).join(`<span class="match-char-sep">/</span>`);
  };

  if (!hasNames) {
    if (opts.stackedMobile) {
      return `<span class="match-side self"><span class="match-char self">${renderChars("self", selfChars)}</span></span><span class="match-side opp"><span class="match-vs">vs</span><span class="match-char opp">${renderChars("opp", oppChars)}</span></span>`;
    }
    return `<span class="match-char self">${renderChars("self", selfChars)}</span> <span class="match-vs">vs</span> <span class="match-char opp">${renderChars("opp", oppChars)}</span>`;
  }

  const selfRankBadge = renderRankBadgeHtml(selfRank);
  const oppRankBadge = renderRankBadgeHtml(oppRank);

  if (opts.stackedMobile) {
    const leftSide = selfName
      ? `<span class="match-player-name" title="${esc(selfName)}">${esc(selfName)}</span>${selfRankBadge}${selfChars.length ? `<span class="match-char self">(${renderChars("self", selfChars)})</span>` : ""}`
      : (selfChars.length ? `<span class="match-char self">${renderChars("self", selfChars)}</span>` : `<span class="match-player-name">P1</span>`);
    const rightSide = oppName
      ? `<span class="match-player-name" title="${esc(oppName)}">${esc(oppName)}</span>${oppRankBadge}${oppChars.length ? `<span class="match-char opp">(${renderChars("opp", oppChars)})</span>` : ""}`
      : (oppChars.length ? `<span class="match-char opp">${renderChars("opp", oppChars)}</span>` : `<span class="match-player-name">Opponent</span>`);
    return `<span class="match-side self">${leftSide}</span><span class="match-side opp"><span class="match-vs">vs</span>${rightSide}</span>`;
  }

  const leftHtml = selfName
    ? `${esc(selfName)}${selfRankBadge ? ` ${selfRankBadge}` : ""}${selfChars.length ? ` <span class="match-char self">(${renderChars("self", selfChars)})</span>` : ""}`
    : (selfChars.length ? `<span class="match-char self">${renderChars("self", selfChars)}</span>` : "P1");
  const rightHtml = oppName
    ? `${esc(oppName)}${oppRankBadge ? ` ${oppRankBadge}` : ""}${oppChars.length ? ` <span class="match-char opp">(${renderChars("opp", oppChars)})</span>` : ""}`
    : (oppChars.length ? `<span class="match-char opp">${renderChars("opp", oppChars)}</span>` : "Opponent");
  return `${leftHtml} <span class="match-vs">vs</span> ${rightHtml}`;
}

// ---------- HUMAN-READABLE TIME FORMATTING HELPERS ----------
function formatRoundClock(seconds) {
  const num = Number(seconds);
  const total = Math.max(0, Math.floor(Number.isFinite(num) ? num : 0));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function formatClipDuration(startGf, endGf, fps = 60) {
  if (startGf == null || endGf == null || startGf === "" || endGf === "") return "";
  const s = Number(startGf);
  const e = Number(endGf);
  const f = Number(fps) > 0 ? Number(fps) : 60;
  if (!Number.isFinite(s) || !Number.isFinite(e) || e <= s) return "";
  const sec = (e - s) / f;
  return `${Math.max(0.1, sec).toFixed(1)}s`;
}

function formatRelativeClipTime(gameFrame, startGf, fps = 60) {
  const gf = Number(gameFrame);
  const s = Number(startGf);
  const f = Number(fps) > 0 ? Number(fps) : 60;
  if (!Number.isFinite(gf)) return "0.0s";
  const base = Number.isFinite(s) ? s : 0;
  const sec = Math.max(0, (gf - base) / f);
  return `${sec.toFixed(1)}s`;
}

// ---------- LEGACY KIND BRIDGING & SYSTEM-ORIGIN BADGES ----------
function normalizeTagList(rawTags) {
  const arr = Array.isArray(rawTags)
    ? rawTags
    : (typeof rawTags === "string" ? rawTags.split(",") : []);
  const out = [];
  const seen = new Set();
  for (const t of arr) {
    const clean = String(t || "").trim().replace(/\s+/g, " ").slice(0, 40);
    if (!clean) continue;
    const key = clean.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(clean);
    if (out.length >= 12) break;
  }
  return out;
}

function getDisplayTagsForItem(item) {
  if (!item || typeof item !== "object") return [];
  const base = Array.isArray(item.tags) ? [...item.tags] : [];
  const kindKey = String(item.kind || "").trim().toLowerCase();
  const legacyLabel = LEGACY_KIND_TO_TAG[kindKey];
  if (legacyLabel && !base.some(t => String(t || "").trim().toLowerCase() === legacyLabel.toLowerCase())) {
    base.push(legacyLabel);
  }
  return normalizeTagList(base);
}

function getSystemOriginBadge(item) {
  if (!item || typeof item !== "object") return null;
  const src = String(item.source || item.edit_source || "").trim().toLowerCase();
  const entryType = String(item.entry_type || "").trim().toLowerCase();
  const kind = String(item.kind || "").trim().toLowerCase();
  if (src === "takeover_response" || item.is_response_clip || kind === "response") {
    return { cls: "kind-response", label: "Labbed Answer", tip: "Recorded via FBNeo Replay Takeover" };
  }
  if (entryType === "select_mark" || src === "select_mark" || kind === "select_mark") {
    return { cls: "kind-select_mark", label: "Bookmark", tip: "Saved moment bookmark" };
  }
  if (entryType === "set_note" || src === "set_note" || kind === "set_takeaway") {
    return { cls: "kind-set_takeaway", label: "Set Takeaway", tip: "Overall takeaway note for this set" };
  }
  if (src === "pro_clip" || kind === "pro_clip") {
    return { cls: "kind-pro_clip", label: "Top-Rank Clip", tip: "Retrieved from top-rank corpus" };
  }
  return null;
}

function renderSystemOriginBadgeHtml(item) {
  const b = getSystemOriginBadge(item);
  if (!b) return "";
  return `<span class="pill ${esc(b.cls)}" data-tip="${esc(b.tip)}">${esc(b.label)}</span>`;
}

function resolveSavedKindForItem(source, noteText, tagsArr) {
  const src = String(source || "").trim().toLowerCase();
  if (src === "takeover_response" || src === "response") return "response";
  if (src === "select_mark") {
    const hasNote = Boolean(String(noteText || "").trim());
    const hasTags = Array.isArray(tagsArr) && tagsArr.length > 0;
    return (hasNote || hasTags) ? "note" : "select_mark";
  }
  return "note";
}

// ---------- REUSABLE COLLAPSED TAG MULTI-SELECT COMPONENT ----------
const _tagPickers = Object.create(null);

function _ensureTagPicker(pickerId) {
  const id = String(pickerId || "").trim();
  if (!_tagPickers[id]) {
    _tagPickers[id] = {
      id,
      tags: [],
      open: false,
      query: "",
      buttonLabel: "+ Add tags",
      placeholder: "Filter or type new tag… (Enter to add)",
      onChange: null,
    };
  }
  return _tagPickers[id];
}

function initTagPicker(pickerId, initialTags = [], opts = {}) {
  const p = _ensureTagPicker(pickerId);
  p.tags = normalizeTagList(initialTags);
  p.open = false;
  p.query = "";
  if (opts && opts.buttonLabel) p.buttonLabel = String(opts.buttonLabel);
  if (opts && opts.placeholder) p.placeholder = String(opts.placeholder);
  if (opts && typeof opts.onChange === "function") p.onChange = opts.onChange;
  return p;
}

function getTagPickerTags(pickerId) {
  const p = _tagPickers[String(pickerId || "").trim()];
  return p ? [...p.tags] : [];
}

function setTagPickerTags(pickerId, tags, opts = {}) {
  const p = _ensureTagPicker(pickerId);
  p.tags = normalizeTagList(tags);
  if (opts.close) {
    p.open = false;
    p.query = "";
  }
  refreshTagPickerDom(p.id, { focusInput: false });
  return [...p.tags];
}

function _tagPickerOptionPool(p) {
  const pool = [...PRESET_TAGS];
  const seen = new Set(pool.map(t => t.toLowerCase()));
  for (const t of (p.tags || [])) {
    const k = t.toLowerCase();
    if (!seen.has(k)) {
      seen.add(k);
      pool.push(t);
    }
  }
  return pool;
}

function _renderTagPickerListHtml(p) {
  const rawQ = String(p.query || "").trim().replace(/\s+/g, " ").slice(0, 40);
  const qLower = rawQ.toLowerCase();
  const selLower = new Set((p.tags || []).map(t => t.toLowerCase()));
  const pool = _tagPickerOptionPool(p);
  const filtered = qLower
    ? pool.filter(t => t.toLowerCase().includes(qLower))
    : pool;
  const exactMatch = qLower ? pool.some(t => t.toLowerCase() === qLower) : false;

  const optsHtml = filtered.map(t => {
    const isSel = selLower.has(t.toLowerCase());
    return `<button type="button" class="tag-picker-opt${isSel ? " is-selected" : ""}" onclick="event.stopPropagation(); toggleTagPickerTag(${escJsAttr(p.id)}, ${escJsAttr(t)})"><span class="tag-picker-check">${isSel ? "✓" : ""}</span><span class="tag-picker-opt-lbl">${esc(t)}</span></button>`;
  }).join("");

  const createHtml = (rawQ && !exactMatch)
    ? `<button type="button" class="tag-picker-opt is-create" onclick="event.stopPropagation(); addTagPickerCustom(${escJsAttr(p.id)})"><span class="tag-picker-check">+</span><span class="tag-picker-opt-lbl">Create "${esc(rawQ)}"</span></button>`
    : "";

  if (!optsHtml && !createHtml) {
    return `<div class="tag-picker-empty">No matching tags</div>`;
  }
  return optsHtml + createHtml;
}

function _renderTagPickerInnerHtml(p) {
  const chipsHtml = (p.tags || []).map(t =>
    `<span class="tag-chip-sel"><span>${esc(t)}</span><button type="button" class="tag-chip-x" aria-label="Remove ${esc(t)}" onclick="event.stopPropagation(); removeTagPickerTag(${escJsAttr(p.id)}, ${escJsAttr(t)})">×</button></span>`
  ).join("");

  const menuHtml = p.open
    ? `
      <div class="tag-picker-menu" onclick="event.stopPropagation()">
        <input type="text"
               id="tpInput_${esc(p.id)}"
               class="tag-picker-search"
               value="${esc(p.query || "")}"
               placeholder="${esc(p.placeholder)}"
               autocomplete="off"
               oninput="onTagPickerSearchInput(${escJsAttr(p.id)}, this.value)"
               onkeydown="onTagPickerSearchKeydown(${escJsAttr(p.id)}, event)" />
        <div class="tag-picker-list" id="tpList_${esc(p.id)}">${_renderTagPickerListHtml(p)}</div>
      </div>
    `
    : "";

  return `
    <div class="tag-picker-row">
      ${chipsHtml}
      <span class="tag-picker-anchor">
        <button type="button"
                class="tag-picker-toggle${p.open ? " is-open" : ""}"
                aria-expanded="${p.open ? "true" : "false"}"
                onclick="event.stopPropagation(); toggleTagPickerMenu(${escJsAttr(p.id)})">${esc(p.buttonLabel)} ▾</button>
        ${menuHtml}
      </span>
    </div>
  `;
}

function renderTagPickerHtml(pickerId, selectedTags = null, opts = {}) {
  const p = _ensureTagPicker(pickerId);
  if (selectedTags !== null && selectedTags !== undefined) {
    p.tags = normalizeTagList(selectedTags);
  }
  if (opts && opts.buttonLabel) p.buttonLabel = String(opts.buttonLabel);
  if (opts && opts.placeholder) p.placeholder = String(opts.placeholder);
  if (opts && typeof opts.onChange === "function") p.onChange = opts.onChange;
  return `<div class="tag-picker" id="tpWrap_${esc(p.id)}" data-tag-picker="${esc(p.id)}">${_renderTagPickerInnerHtml(p)}</div>`;
}

function refreshTagPickerDom(pickerId, opts = {}) {
  const id = String(pickerId || "").trim();
  const p = _tagPickers[id];
  if (!p || typeof document === "undefined") return;
  const wrap = document.getElementById(`tpWrap_${id}`);
  if (!wrap) return;
  const prevList = document.getElementById(`tpList_${id}`);
  const prevScrollTop = prevList ? Number(prevList.scrollTop || 0) : 0;
  wrap.innerHTML = _renderTagPickerInnerHtml(p);
  const nextList = document.getElementById(`tpList_${id}`);
  if (nextList && prevScrollTop > 0) {
    nextList.scrollTop = prevScrollTop;
  }
  if (opts.focusInput && p.open) {
    const inp = document.getElementById(`tpInput_${id}`);
    if (inp) {
      inp.focus({ preventScroll: true });
      const len = inp.value.length;
      try { inp.setSelectionRange(len, len); } catch (_) {}
    }
  }
}

function hasOpenTagPicker() {
  return Object.keys(_tagPickers).some(k => _tagPickers[k] && _tagPickers[k].open);
}

function closeAllTagPickers(exceptId = null) {
  let closed = false;
  for (const k of Object.keys(_tagPickers)) {
    if (exceptId && k === exceptId) continue;
    const p = _tagPickers[k];
    if (p && p.open) {
      p.open = false;
      p.query = "";
      closed = true;
      refreshTagPickerDom(k, { focusInput: false });
    }
  }
  return closed;
}

function toggleTagPickerMenu(pickerId) {
  const p = _ensureTagPicker(pickerId);
  const nextOpen = !p.open;
  closeAllTagPickers(p.id);
  if (typeof closeAllCollectionPickers === "function") closeAllCollectionPickers();
  if (typeof closeAllHubCardMenus === "function") closeAllHubCardMenus();
  if (typeof closeNotesTagFilterMenu === "function") closeNotesTagFilterMenu();
  p.open = nextOpen;
  if (!nextOpen) p.query = "";
  const isMob = typeof isMobileDevice === "function" && isMobileDevice();
  refreshTagPickerDom(p.id, { focusInput: nextOpen && !isMob });
}

function toggleTagPickerTag(pickerId, tag) {
  const p = _ensureTagPicker(pickerId);
  const clean = String(tag || "").trim().replace(/\s+/g, " ").slice(0, 40);
  if (!clean) return;
  const key = clean.toLowerCase();
  const idx = p.tags.findIndex(t => t.toLowerCase() === key);
  if (idx >= 0) {
    p.tags.splice(idx, 1);
  } else {
    p.tags = normalizeTagList([...p.tags, clean]);
  }
  if (typeof p.onChange === "function") p.onChange([...p.tags]);
  refreshTagPickerDom(p.id, { focusInput: false });
}

function removeTagPickerTag(pickerId, tag) {
  const p = _ensureTagPicker(pickerId);
  const key = String(tag || "").trim().toLowerCase();
  p.tags = p.tags.filter(t => t.toLowerCase() !== key);
  if (typeof p.onChange === "function") p.onChange([...p.tags]);
  refreshTagPickerDom(p.id, { focusInput: false });
}

function addTagPickerCustom(pickerId, explicitVal = null) {
  const p = _ensureTagPicker(pickerId);
  const raw = explicitVal != null ? String(explicitVal) : String(p.query || "");
  const clean = raw.trim().replace(/\s+/g, " ").slice(0, 40);
  if (!clean) return false;
  const key = clean.toLowerCase();
  // Match canonical preset casing if user typed an existing preset in different case
  const canonical = PRESET_TAGS.find(t => t.toLowerCase() === key) || clean;
  if (!p.tags.some(t => t.toLowerCase() === key)) {
    p.tags = normalizeTagList([...p.tags, canonical]);
  }
  p.query = "";
  if (typeof p.onChange === "function") p.onChange([...p.tags]);
  refreshTagPickerDom(p.id, { focusInput: p.open });
  return true;
}

function onTagPickerSearchInput(pickerId, value) {
  const p = _ensureTagPicker(pickerId);
  p.query = String(value || "");
  if (typeof document === "undefined") return;
  const listEl = document.getElementById(`tpList_${p.id}`);
  if (listEl) {
    listEl.innerHTML = _renderTagPickerListHtml(p);
  }
}

function onTagPickerSearchKeydown(pickerId, ev) {
  if (!ev) return;
  const p = _ensureTagPicker(pickerId);
  if (ev.key === "Escape") {
    ev.preventDefault();
    ev.stopPropagation();
    p.open = false;
    p.query = "";
    refreshTagPickerDom(p.id, { focusInput: false });
    return;
  }
  if (ev.key === "Enter") {
    ev.preventDefault();
    ev.stopPropagation();
    const rawQ = String(p.query || "").trim();
    if (!rawQ) return;
    const pool = _tagPickerOptionPool(p);
    const exact = pool.find(t => t.toLowerCase() === rawQ.toLowerCase());
    if (exact) {
      // If exact match exists and isn't selected, select it; otherwise clear query
      const key = exact.toLowerCase();
      if (!p.tags.some(t => t.toLowerCase() === key)) {
        p.tags = normalizeTagList([...p.tags, exact]);
        if (typeof p.onChange === "function") p.onChange([...p.tags]);
      }
      p.query = "";
      refreshTagPickerDom(p.id, { focusInput: true });
    } else {
      addTagPickerCustom(p.id, rawQ);
    }
  }
}

if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  document.addEventListener("click", ev => {
    if (!hasOpenTagPicker()) return;
    const target = ev && ev.target;
    if (target && typeof target.closest === "function" && target.closest(".tag-picker")) return;
    closeAllTagPickers();
  });
}

// ---------- REUSABLE COLLAPSED COLLECTION (+ PLAYLIST) MULTI-SELECT COMPONENT ----------
const _colPickers = Object.create(null);

function _ensureColPicker(pickerId) {
  const id = String(pickerId || "").trim();
  if (!_colPickers[id]) {
    _colPickers[id] = {
      id,
      selectedIds: [],
      open: false,
      buttonLabel: "+ Playlist",
      onToggle: null,
      onCreate: null,
    };
  }
  return _colPickers[id];
}

function _normalizeColIds(ids) {
  const out = [];
  const seen = new Set();
  for (const raw of (ids || [])) {
    const s = String(raw || "").trim();
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
}

function _renderColPickerInnerHtml(p) {
  const selectedSet = new Set(p.selectedIds || []);
  const activeFocuses = getActiveFocuses();
  const refPlaylists = getReferencePlaylists();

  const assignedFocusChips = activeFocuses
    .filter(g => selectedSet.has(g.id))
    .map(g => {
      const lbl = g.name || g.title || "Focus";
      return `<span class="col-chip is-focus" data-col-id="${esc(g.id)}" data-tip="Active Focus: ${esc(lbl)}"><span class="col-chip-lbl">📌 ${esc(lbl)}</span><button type="button" class="col-chip-x" aria-label="Remove ${esc(lbl)}" onclick="event.stopPropagation(); triggerColPickerToggle(${escJsAttr(p.id)}, ${escJsAttr(g.id)}, false)">×</button></span>`;
    })
    .join("");

  const assignedPlChips = refPlaylists
    .filter(pl => selectedSet.has(pl.id))
    .map(pl => {
      const lbl = pl.name || "Playlist";
      return `<span class="col-chip" data-col-id="${esc(pl.id)}" data-tip="Playlist: ${esc(lbl)}"><span class="col-chip-lbl">▶ ${esc(lbl)}</span><button type="button" class="col-chip-x" aria-label="Remove ${esc(lbl)}" onclick="event.stopPropagation(); triggerColPickerToggle(${escJsAttr(p.id)}, ${escJsAttr(pl.id)}, false)">×</button></span>`;
    })
    .join("");

  let menuHtml = "";
  if (p.open) {
    const focusSectionHtml = activeFocuses.length
      ? `
        <div class="col-picker-sec-lbl">ACTIVE FOCUSES</div>
        ${activeFocuses.map(g => {
          const isSel = selectedSet.has(g.id);
          const lbl = g.name || g.title || "Focus";
          return `<button type="button" class="col-picker-opt is-focus${isSel ? " is-selected" : ""}" onclick="event.stopPropagation(); triggerColPickerToggle(${escJsAttr(p.id)}, ${escJsAttr(g.id)}, true)"><span class="col-picker-mark">${isSel ? "✓" : "○"}</span><span class="col-picker-icon" aria-hidden="true">📌</span><span class="col-picker-opt-lbl">${esc(lbl)}</span></button>`;
        }).join("")}
      `
      : "";

    const plSectionHtml = refPlaylists.length
      ? `
        <div class="col-picker-sec-lbl">PLAYLISTS</div>
        ${refPlaylists.map(pl => {
          const isSel = selectedSet.has(pl.id);
          const lbl = pl.name || "Playlist";
          return `<button type="button" class="col-picker-opt${isSel ? " is-selected" : ""}" onclick="event.stopPropagation(); triggerColPickerToggle(${escJsAttr(p.id)}, ${escJsAttr(pl.id)}, true)"><span class="col-picker-mark">${isSel ? "✓" : "○"}</span><span class="col-picker-icon" aria-hidden="true">▶</span><span class="col-picker-opt-lbl">${esc(lbl)}</span></button>`;
        }).join("")}
      `
      : "";

    const emptyHtml = (!activeFocuses.length && !refPlaylists.length)
      ? `<div class="col-picker-empty">No focuses or playlists yet</div>`
      : "";

    const createHtml = `<button type="button" class="col-picker-opt is-create" onclick="event.stopPropagation(); triggerColPickerCreate(${escJsAttr(p.id)})"><span class="col-picker-mark">+</span><span class="col-picker-opt-lbl">New Playlist…</span></button>`;

    menuHtml = `
      <div class="col-picker-menu" onclick="event.stopPropagation()">
        <div class="col-picker-list">
          ${focusSectionHtml}
          ${plSectionHtml}
          ${emptyHtml}
        </div>
        ${createHtml}
      </div>
    `;
  }

  return `
    <div class="col-picker-row">
      ${assignedFocusChips}
      ${assignedPlChips}
      <span class="col-picker-anchor">
        <button type="button"
                class="col-picker-toggle${p.open ? " is-open" : ""}"
                aria-expanded="${p.open ? "true" : "false"}"
                data-tip="Add or remove from Active Focuses &amp; Playlists"
                onclick="event.stopPropagation(); toggleColPickerMenu(${escJsAttr(p.id)})">${esc(p.buttonLabel)} ▾</button>
        ${menuHtml}
      </span>
    </div>
  `;
}

function renderCollectionPickerHtml(pickerId, selectedIds = [], opts = {}) {
  const p = _ensureColPicker(pickerId);
  if (selectedIds !== null && selectedIds !== undefined) {
    p.selectedIds = _normalizeColIds(selectedIds);
  }
  if (opts && opts.buttonLabel) p.buttonLabel = String(opts.buttonLabel);
  if (opts && typeof opts.onToggle === "function") p.onToggle = opts.onToggle;
  if (opts && typeof opts.onCreate === "function") p.onCreate = opts.onCreate;
  return `<div class="col-picker" id="cpWrap_${esc(p.id)}" data-col-picker="${esc(p.id)}">${_renderColPickerInnerHtml(p)}</div>`;
}

function refreshColPickerDom(pickerId) {
  const id = String(pickerId || "").trim();
  const p = _colPickers[id];
  if (!p || typeof document === "undefined") return;
  const wrap = document.getElementById(`cpWrap_${id}`);
  if (!wrap) return;
  const prevList = typeof wrap.querySelector === "function" ? wrap.querySelector(".col-picker-list") : null;
  const prevScrollTop = prevList ? Number(prevList.scrollTop || 0) : 0;
  wrap.innerHTML = _renderColPickerInnerHtml(p);
  const nextList = typeof wrap.querySelector === "function" ? wrap.querySelector(".col-picker-list") : null;
  if (nextList && prevScrollTop > 0) {
    nextList.scrollTop = prevScrollTop;
  }
}

function hasOpenCollectionPicker() {
  return Object.keys(_colPickers).some(k => _colPickers[k] && _colPickers[k].open);
}

function closeAllCollectionPickers(exceptId = null) {
  let closed = false;
  for (const k of Object.keys(_colPickers)) {
    if (exceptId && k === exceptId) continue;
    const p = _colPickers[k];
    if (p && p.open) {
      p.open = false;
      closed = true;
      refreshColPickerDom(k);
    }
  }
  return closed;
}

function toggleColPickerMenu(pickerId) {
  const p = _ensureColPicker(pickerId);
  const nextOpen = !p.open;
  closeAllCollectionPickers(p.id);
  if (typeof closeAllTagPickers === "function") closeAllTagPickers();
  if (typeof closeAllHubCardMenus === "function") closeAllHubCardMenus();
  if (typeof closeNotesTagFilterMenu === "function") closeNotesTagFilterMenu();
  p.open = nextOpen;
  refreshColPickerDom(p.id);
}

function triggerColPickerToggle(pickerId, colId, keepOpen = true) {
  const p = _ensureColPicker(pickerId);
  if (keepOpen) p.open = true;
  if (typeof p.onToggle === "function") {
    p.onToggle(colId, p.id);
  }
}

function triggerColPickerCreate(pickerId) {
  const p = _ensureColPicker(pickerId);
  p.open = false;
  refreshColPickerDom(p.id);
  if (typeof p.onCreate === "function") {
    p.onCreate(p.id);
  }
}

if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  document.addEventListener("click", ev => {
    if (!hasOpenCollectionPicker()) return;
    const target = ev && ev.target;
    if (target && typeof target.closest === "function" && target.closest(".col-picker")) return;
    closeAllCollectionPickers();
  });
}

function mergeCapabilities(patch) {
  if (!patch || typeof patch !== "object") return state.capabilities;
  state.capabilities = {
    ...state.capabilities,
    ...patch,
    mode: isHostedMode() ? APP_MODE : (patch.mode || state.capabilities.mode || APP_MODE),
  };
  return state.capabilities;
}

function _isLocalSetupMissingState(caps) {
  const env = caps && caps.environment;
  if (!env || typeof env !== "object") return false;
  if (!("fbneo_found" in env) && !("rom_found" in env) && !("ffmpeg_found" in env)) return false;
  return !env.fbneo_found || !env.rom_found || env.ffmpeg_found === false;
}

function getCompanionLinkState() {
  const caps = state.capabilities || {};
  const isLocal = isLocalWorkbenchActive() || caps.mode === "local_companion";
  if (isLocal) {
    const w = state.watcher || {};
    const phase = String(w.phase || "idle");
    const activeJobs = (state.jobs || []).filter(j => j && ["queued", "running", "paused"].includes(j.state));
    if (phase === "error") return "bound_error";
    if (_isLocalSetupMissingState(caps)) return "bound_needs_setup";
    if (isHostedMode() && caps.mode !== "local_companion" && !caps.has_cloud_token) return "bound_cloud_unlinked";
    if (w.paused || phase === "paused") return "bound_paused";
    if (activeJobs.length > 0 || ["in_match", "waiting_replay", "scanning"].includes(phase)) return "bound_busy";
    return "bound_healthy";
  }
  if (isHostedMode() && isMobileDevice()) {
    return "mobile_cloud";
  }
  if (isHostedMode() && (!state.auth || !state.auth.authenticated)) {
    return "signed_out";
  }
  if (state.companionOutdated) return "outdated";
  if (state.companionAccountMismatch) return "mismatch";
  if (state.companionTokenStale) return "stale_token";
  const reachable = Boolean(state.companionBridge && state.companionBridge.reachable);
  if (reachable) return "reachable_unbound";
  const hasCompanion = Boolean(
    (state.auth && state.auth.has_companion) ||
    (state.auth && state.auth.user && state.auth.user.has_companion) ||
    (state.homeData && state.homeData.has_companion)
  );
  return hasCompanion ? "offline_linked" : "offline_new";
}

function renderParentQuoteBarHtml(item, opts = {}) {
  let rawNote = String((item && item.parent_note) || (opts && opts.parentNote) || "").trim();
  if (!rawNote && item && item.parent_moment_id) {
    const pid = String(item.parent_moment_id);
    const pool = [
      ...(Array.isArray(state.annotations) ? state.annotations : []),
      ...(Array.isArray(state.hubNotes) ? state.hubNotes : []),
    ];
    const parent = pool.find(p => p && (String(p.id || "") === pid || String(p.cloud_moment_id || "") === pid));
    if (parent && parent.note) {
      rawNote = String(parent.note).trim();
    }
  }
  if (!rawNote) return "";
  const compact = rawNote.replace(/\s+/g, " ");
  return `
    <div class="parent-quote-bar" title="${esc(compact)}">
      <span class="parent-quote-bar-arrow" aria-hidden="true">↳</span>
      <span class="parent-quote-bar-text">"${esc(compact)}"</span>
    </div>
  `;
}

function _closeLocalOnlyModalsOnTeardown() {
  if (state.byocModal && typeof closeByocModal === "function") {
    try { closeByocModal({ fromPopstate: true }); } catch (_) {}
  }
  if (state.shareModal && typeof closeShareBundleModal === "function") {
    try { closeShareBundleModal({ fromPopstate: true }); } catch (_) {}
  }
  if (typeof document !== "undefined") {
    const watchVid = document.getElementById("watchVideo");
    const src = watchVid ? String(watchVid.currentSrc || watchVid.src || "") : "";
    if (src.startsWith("blob:") && typeof closeWatchModal === "function") {
      try { closeWatchModal({ fromPopstate: true }); } catch (_) {}
    }
  }
}

function resetCompanionBindingState({ keepStaleFlag = false, keepReachable = false } = {}) {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
  state.jobs = [];
  if (typeof document !== "undefined") {
    const jb = document.getElementById("jobBanner");
    if (jb) jb.classList.remove("show");
  }
  state.watcher = {};
  state.companionConnected = false;
  state.companionAccountMismatch = false;
  if (!keepStaleFlag) state.companionTokenStale = false;
  if (!keepReachable) {
    state.companionVersion = null;
    state.companionOutdated = false;
    state.companionUpdateAvailable = false;
    state.companionUriRegistered = true;
    state.companionBridge = { connected: false, reachable: false, install_id: null, cloud_user_id: null };
  } else {
    state.companionBridge = {
      connected: false,
      reachable: true,
      install_id: (state.companionBridge && state.companionBridge.install_id) || null,
      cloud_user_id: (state.companionBridge && state.companionBridge.cloud_user_id) || null,
    };
  }
  mergeCapabilities({
    can_takeover: false,
    interactive_desktop: false,
    can_render: false,
    can_generate_overlays: false,
    has_cloud_token: false,
    companion_paired: false,
    byoc: { connected: false, mode: "none" },
    disk_cache: { total_bytes: 0, total_gb: 0, match_count: 0, protected_count: 0, cap_gb: 5.0 },
    environment: null,
  });
  revokeAllMediaBlobs();
  _closeLocalOnlyModalsOnTeardown();
}

function resetSessionState() {
  setCompanionToken("");
  resetCompanionBindingState({ keepStaleFlag: false, keepReachable: false });
  _clearLocalSessionUserState();
  state.auth = { authenticated: false, user: null, quota: null, has_byoc: false, has_companion: false };
  state.hostedByocConnected = false;
  state.hubLoaded = false;
  state.hubNotes = [];
  state.hubCounts = {};
  state.hubAvailableChars = { self: [], opp: [] };
  state.playlists = [];
  state.focusGoals = [];
  state.graduatedGoals = [];
  state.matches = [];
  state.counts = {};
  if (state.remotePollTimer) {
    try { clearInterval(state.remotePollTimer); } catch (_) {}
    state.remotePollTimer = null;
  }
  state.remoteCatalog = null;
  state.remoteJobs = [];
  state.remoteCompanionOnline = false;
  state.remoteCompanionLastSeen = null;
  state.remoteDefaultUsername = "";
  state.remoteLookupUsername = "";
  if (state.activeView === "studio" && typeof navigateTo === "function") {
    navigateTo("home");
  }
}

async function disconnectCompanionFromUi() {
  if (!confirm("Disconnect this PC's Fightcade Lab Companion from your account?")) return;
  try {
    if (isLocalWorkbenchActive()) {
      await companionApi("/api/companion/unpair", { method: "POST", body: JSON.stringify({}) }).catch(() => {});
    }
    if (isHostedMode() && state.auth && state.auth.authenticated) {
      const revRes = await api("/api/auth/companion-token/revoke", {
        method: "POST",
        cloudOnly: true,
        body: JSON.stringify({ all: true }),
      }).catch(() => null);
      if (state.auth && revRes && typeof revRes.has_companion === "boolean") {
        state.auth.has_companion = revRes.has_companion;
      } else if (state.auth) {
        state.auth.has_companion = false;
      }
    }
  } finally {
    setCompanionToken("");
    resetCompanionBindingState({ keepStaleFlag: false, keepReachable: Boolean(state.companionBridge && state.companionBridge.reachable) });
    syncModeAndStatusChrome();
    if (state.activeView === "home" && typeof loadHomeWorkbench === "function") loadHomeWorkbench();
    else if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
    else if (state.activeView === "notes" && typeof loadHubNotes === "function") loadHubNotes(true);
    toast("Desktop Companion disconnected.");
  }
}

function _handleCompanionDisconnect() {
  if (!isHostedMode() || !state.companionConnected) return;
  resetCompanionBindingState({ keepStaleFlag: false, keepReachable: false });
  syncModeAndStatusChrome();
  toast("Local Companion disconnected. Showing cloud view.");
  if (state.activeView === "home" && typeof loadHomeWorkbench === "function") {
    loadHomeWorkbench();
  } else if (state.activeView === "matches" && typeof loadMatches === "function") {
    loadMatches();
  } else if (state.activeView === "notes") {
    if (typeof loadHubNotes === "function") loadHubNotes(true);
    if (typeof loadPlaylists === "function") loadPlaylists(state.notesSubView === "playlists");
  } else if (state.activeView === "studio" && typeof navigateTo === "function") {
    navigateTo("matches");
  }
}

const _COMPANION_ONLY_API_PREFIXES = [
  "/api/share/",
  "/api/takeover",
  "/api/matches/process",
  "/api/matches/refresh",
  "/api/queue/",
  "/api/watcher/",
  "/api/onboarding",
  "/api/companion/",
];

function _isCompanionOnlyApiPath(url) {
  const clean = String(url || "").split("?")[0].trim();
  if (!clean) return false;
  return _COMPANION_ONLY_API_PREFIXES.some(p =>
    p.endsWith("/") ? clean.startsWith(p) : (clean === p || clean.startsWith(`${p}/`))
  );
}

async function api(url, opts = {}) {
  const { cloudOnly = false, ...fetchOpts } = opts || {};
  if (!cloudOnly && isCompanionBound() && _isWorkbenchApiPath(url)) {
    return companionApi(url, fetchOpts);
  }
  if (!cloudOnly && !isLocalWorkbenchActive() && _isCompanionOnlyApiPath(url)) {
    const err = new Error("This action requires the Fightcade Lab Windows Companion to be running and connected.");
    err.status = 400;
    err.code = "companion_required";
    throw err;
  }
  const cleanPath = String(url || "").split("?")[0];
  const res = await fetch(apiUrl(url), {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(fetchOpts.headers || {}) },
    ...fetchOpts,
  });
  const data = await res.json().catch(() => ({ ok: false, error: "Invalid server response" }));
  if (!res.ok || data.ok === false) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.code = data.code || "";
    if (cleanPath && cleanPath !== "/api/diagnostics" && cleanPath !== "/api/diagnostics/send") {
      recordDiagEvent("api_error", `${cleanPath} HTTP ${res.status}`);
      if (res.status >= 500) {
        sendAutoWebDiagnostic("api_5xx", {
          path: cleanPath,
          status: res.status,
          message: String(data.error || `HTTP ${res.status}`).slice(0, 200),
        });
      }
    }
    throw err;
  }
  return data;
}

async function companionApi(url, opts = {}) {
  const tok = getCompanionToken();
  const extraHeaders = tok ? { "X-Fightcade-Lab-Token": tok } : {};
  const cleanPath = String(url || "").split("?")[0];
  let res;
  try {
    res = await fetch(companionUrl(url), {
      headers: { "Content-Type": "application/json", ...extraHeaders, ...(opts.headers || {}) },
      ...opts,
    });
  } catch (netErr) {
    if (isHostedMode() && state.companionConnected && !String(url || "").startsWith("/api/companion/ping")) {
      _handleCompanionDisconnect();
    }
    throw netErr;
  }
  const data = await res.json().catch(() => ({ ok: false, error: "Invalid Companion response" }));
  if (!res.ok || data.ok === false) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.code = data.code || "";
    if (
      res.status === 401 &&
      isHostedMode() &&
      state.companionConnected &&
      !String(url || "").startsWith("/api/companion/ping") &&
      !String(url || "").startsWith("/api/companion/pair")
    ) {
      if (data.code === "cloud_not_connected") {
        // Upstream Cloud Bearer token expired/missing: keep local Companion session intact!
        if (state.capabilities) state.capabilities.has_cloud_token = false;
        syncModeAndStatusChrome();
        if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
        toast("Cloud account needs reconnecting. Open the status menu to reconnect.");
      } else {
        setCompanionToken("");
        state.companionTokenStale = true;
        resetCompanionBindingState({ keepStaleFlag: true, keepReachable: true });
        syncModeAndStatusChrome();
        if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
        if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
        toast("Companion pairing expired. Reconnect to restore local access.");
      }
    }
    if (cleanPath && cleanPath !== "/api/diagnostics/send") {
      recordDiagEvent("companion_api_error", `${cleanPath} HTTP ${res.status}`);
      if (res.status >= 500) {
        sendAutoWebDiagnostic("api_5xx", {
          path: cleanPath,
          status: res.status,
          target: "companion",
          message: String(data.error || `HTTP ${res.status}`).slice(0, 200),
        });
      }
    }
    throw err;
  }
  return data;
}

function getCompanionToken() {
  try { return localStorage.getItem("fc_companion_token") || ""; } catch (_) { return ""; }
}

function setCompanionToken(tok) {
  try {
    if (tok) localStorage.setItem("fc_companion_token", tok);
    else localStorage.removeItem("fc_companion_token");
  } catch (_) {}
}

function buildTakeoverUri(payload) {
  const qs = new URLSearchParams();
  if (payload && payload.quark_id) qs.set("quark_id", String(payload.quark_id));
  if (payload && payload.frame) qs.set("frame", String(payload.frame));
  if (payload && payload.round_id) qs.set("round_id", String(payload.round_id));
  if (payload && payload.start_gf) qs.set("start_gf", String(payload.start_gf));
  if (payload && payload.end_gf) qs.set("end_gf", String(payload.end_gf));
  if (payload && payload.player) qs.set("player", String(payload.player));
  if (payload && payload.label) qs.set("label", String(payload.label).slice(0, 100));
  if (payload && payload.parent_moment_id) qs.set("parent_moment_id", String(payload.parent_moment_id));
  if (payload && payload.note) qs.set("note", String(payload.note).slice(0, 600));
  return `fightcadelab://takeover?${qs.toString()}`;
}

function buildCompanionTakeoverUri(payload) {
  return buildTakeoverUri(payload);
}

function syncModeAndStatusChrome() {
  const statusWrap = document.querySelector(".status-wrap");
  if (statusWrap) {
    const showStatus = !isHostedMode() || Boolean(state.auth && state.auth.authenticated);
    statusWrap.classList.toggle("hidden", !showStatus);
  }
  if (typeof updateStatusPillUi === "function") updateStatusPillUi();
  if (typeof isStatusPopoverOpen === "function" && isStatusPopoverOpen() && typeof renderStatusPopover === "function") {
    renderStatusPopover();
  }
}

function parseSemver(raw) {
  const s = String(raw || "").trim().replace(/^v/i, "");
  const m = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.exec(s);
  if (!m) return null;
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

function compareSemver(a, b) {
  const pa = parseSemver(a);
  const pb = parseSemver(b);
  if (!pa || !pb) return null;
  for (let i = 0; i < 3; i++) {
    if (pa[i] !== pb[i]) return pa[i] < pb[i] ? -1 : 1;
  }
  return 0;
}

function getCompanionReleasesUrl() {
  return `${GITHUB_REPO_URL.replace(/\/+$/, "")}/releases`;
}

function getCompanionUpdateDownloadUrl() {
  return LATEST_INSTALLER_URL || getCompanionReleasesUrl();
}

function formatCompanionUpdateRange() {
  const cur = state.companionVersion ? `v${String(state.companionVersion).replace(/^v/i, "")}` : "";
  const latest = LATEST_COMPANION_VERSION ? `v${LATEST_COMPANION_VERSION.replace(/^v/i, "")}` : "";
  if (cur && latest) return `${cur} -> ${latest}`;
  if (latest) return latest;
  return "";
}

let _companionUpdatePollTimer = null;
let _companionRestartProbeTimer = null;

function _clearCompanionUpdateTimers() {
  if (_companionUpdatePollTimer) {
    clearTimeout(_companionUpdatePollTimer);
    _companionUpdatePollTimer = null;
  }
  if (_companionRestartProbeTimer) {
    clearTimeout(_companionRestartProbeTimer);
    _companionRestartProbeTimer = null;
  }
}

function _syncCompanionUpdateUi() {
  if (typeof updateStatusPillUi === "function") updateStatusPillUi();
  if (typeof isStatusPopoverOpen === "function" && isStatusPopoverOpen() && typeof renderStatusPopover === "function") {
    renderStatusPopover();
  }
}

function _startCompanionRestartReprobe(attempt = 0) {
  if (_companionRestartProbeTimer) clearTimeout(_companionRestartProbeTimer);
  if (attempt >= 40) {
    state.companionUpdate = {
      ...state.companionUpdate,
      status: "error",
      busy: false,
      error: "Companion did not reconnect yet. Open Fightcade Lab Companion from the Start Menu or refresh.",
    };
    _syncCompanionUpdateUi();
    return;
  }
  _companionRestartProbeTimer = setTimeout(async () => {
    const ok = await probeLocalCompanion({ forceHydrate: true });
    if (ok && !state.companionUpdateAvailable && !state.companionOutdated) {
      _clearCompanionUpdateTimers();
      state.companionUpdate = { status: "idle", progress_pct: 100, target_version: null, error: null, busy: false };
      _syncCompanionUpdateUi();
      toast("Fightcade Lab Companion updated!");
      return;
    }
    _startCompanionRestartReprobe(attempt + 1);
  }, 1500);
}

function _pollCompanionUpdateStatus() {
  if (_companionUpdatePollTimer) clearTimeout(_companionUpdatePollTimer);
  _companionUpdatePollTimer = setTimeout(async () => {
    try {
      const st = await (isHostedMode() ? companionApi("/api/companion/update-status") : api("/api/companion/update-status"));
      const phase = String((st && st.status) || "idle");
      state.companionUpdate = {
        status: phase,
        progress_pct: Number((st && st.progress_pct) || 0),
        target_version: (st && st.target_version) || LATEST_COMPANION_VERSION || null,
        error: (st && st.error) || null,
        busy: ["checking", "verifying", "downloading", "installing"].includes(phase),
      };
      _syncCompanionUpdateUi();
      if (phase === "installing") {
        state.companionUpdate.status = "restarting";
        state.companionUpdate.busy = true;
        _syncCompanionUpdateUi();
        _startCompanionRestartReprobe(0);
        return;
      }
      if (phase === "ready_manual") {
        state.companionUpdate.busy = false;
        _syncCompanionUpdateUi();
        toast("Verified installer downloaded locally. Run it to install, or pull the latest source.");
        return;
      }
      if (phase === "error") {
        state.companionUpdate.busy = false;
        _syncCompanionUpdateUi();
        toast("Update failed: " + (state.companionUpdate.error || "Please download manually."));
        return;
      }
      if (state.companionUpdate.busy) {
        _pollCompanionUpdateStatus();
      }
    } catch (_) {
      // Companion likely closed to allow Inno Setup to replace binaries
      state.companionUpdate = {
        ...state.companionUpdate,
        status: "restarting",
        busy: true,
        error: null,
      };
      _syncCompanionUpdateUi();
      _startCompanionRestartReprobe(0);
    }
  }, 750);
}

async function triggerCompanionUpdateNow() {
  if (state.companionUpdate && state.companionUpdate.busy) return null;
  _clearCompanionUpdateTimers();
  state.companionUpdate = {
    status: "checking",
    progress_pct: 0,
    target_version: LATEST_COMPANION_VERSION || null,
    error: null,
    busy: true,
  };
  _syncCompanionUpdateUi();
  try {
    const reqOpts = { method: "POST", body: JSON.stringify({ confirm: true }) };
    const res = await (isHostedMode() ? companionApi("/api/companion/update", reqOpts) : api("/api/companion/update", reqOpts));
    const phase = String((res && res.status) || "verifying");
    state.companionUpdate = {
      status: phase,
      progress_pct: 0,
      target_version: (res && res.target_version) || LATEST_COMPANION_VERSION || null,
      error: null,
      busy: true,
    };
    _syncCompanionUpdateUi();
    _pollCompanionUpdateStatus();
    return res;
  } catch (err) {
    state.companionUpdate = {
      status: "idle",
      progress_pct: 0,
      target_version: LATEST_COMPANION_VERSION || null,
      error: null,
      busy: false,
    };
    if (err && err.status === 404) {
      const dlUrl = getCompanionUpdateDownloadUrl();
      if (typeof window !== "undefined" && typeof window.open === "function") {
        window.open(dlUrl, "_blank", "noopener");
      }
      _syncCompanionUpdateUi();
      toast("Your current Companion needs a manual update once. Opened the latest installer download.");
      return { ok: false, fallback_manual: true, url: dlUrl };
    }
    state.companionUpdate.status = "error";
    state.companionUpdate.error = (err && err.message) ? err.message : "Could not start update";
    _syncCompanionUpdateUi();
    toast("Update could not start: " + state.companionUpdate.error);
    return null;
  }
}

let _probeInFlightPromise = null;

async function probeLocalCompanion({ forceHydrate = false } = {}) {
  if (_probeInFlightPromise && !forceHydrate) {
    return _probeInFlightPromise;
  }
  const run = _probeLocalCompanionImpl({ forceHydrate });
  _probeInFlightPromise = run;
  try {
    return await run;
  } finally {
    if (_probeInFlightPromise === run) _probeInFlightPromise = null;
  }
}

async function _probeLocalCompanionImpl({ forceHydrate = false } = {}) {
  if (!isHostedMode()) return false;
  if (isMobileDevice()) {
    state.companionBridge = { connected: false, reachable: false, install_id: null, cloud_user_id: null };
    state.companionConnected = false;
    state.companionAccountMismatch = false;
    state.companionTokenStale = false;
    state.companionVersion = null;
    state.companionOutdated = false;
    state.companionUpdateAvailable = false;
    state.companionUriRegistered = true;
    syncModeAndStatusChrome();
    return false;
  }
  if (!state.auth || !state.auth.authenticated) {
    state.companionBridge = { connected: false, reachable: false, install_id: null, cloud_user_id: null };
    state.companionConnected = false;
    state.companionAccountMismatch = false;
    state.companionTokenStale = false;
    state.companionVersion = null;
    state.companionOutdated = false;
    state.companionUpdateAvailable = false;
    state.companionUriRegistered = true;
    syncModeAndStatusChrome();
    return false;
  }
  const wasBound = isCompanionBound();
  const wasReachable = Boolean(state.companionBridge && state.companionBridge.reachable);
  try {
    const res = await companionApi("/api/companion/ping");
    const myUid = (state.auth.user && state.auth.user.user_id) ? String(state.auth.user.user_id) : "";
    const pingUid = res.cloud_user_id ? String(res.cloud_user_id) : "";
    const mismatch = Boolean(pingUid && myUid && pingUid !== myUid);
    state.companionAccountMismatch = mismatch;

    const pingVer = String(res.version || res.companion_version || "").trim() || null;
    state.companionVersion = pingVer;
    state.companionUriRegistered = res.uri_scheme_registered !== false;
    const minVer = String((window.__FC_BOOTSTRAP__ && window.__FC_BOOTSTRAP__.minCompanionVersion) || MIN_COMPANION_VERSION || "").trim();
    const latestVer = String((window.__FC_BOOTSTRAP__ && window.__FC_BOOTSTRAP__.latestCompanionVersion) || LATEST_COMPANION_VERSION || "").trim();
    const cmpMin = (pingVer && minVer) ? compareSemver(pingVer, minVer) : null;
    const cmpLatest = (pingVer && latestVer) ? compareSemver(pingVer, latestVer) : null;
    state.companionOutdated = Boolean(cmpMin !== null && cmpMin < 0);
    state.companionUpdateAvailable = Boolean(cmpLatest !== null && cmpLatest < 0);

    if (state.companionOutdated) {
      state.companionBridge = {
        connected: false,
        reachable: true,
        install_id: res.install_id || null,
        cloud_user_id: pingUid || null,
      };
      state.companionConnected = false;
      state.companionTokenStale = false;
      state.capabilities.can_takeover = false;
      syncModeAndStatusChrome();
      if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
      if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
      return false;
    }

    if (mismatch) {
      state.companionBridge = {
        connected: false,
        reachable: true,
        install_id: res.install_id || null,
        cloud_user_id: pingUid,
      };
      state.companionConnected = false;
      state.companionTokenStale = false;
      state.capabilities.can_takeover = false;
      syncModeAndStatusChrome();
      if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
      if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
      return false;
    }

    const tok = getCompanionToken();
    if (res.ok && tok && res.token_valid) {
      try {
        const localCaps = await companionApi("/api/capabilities");
        mergeCapabilities({ ...localCaps, companion_paired: true });
        if (localCaps.owner && !state.username) {
          state.username = localCaps.owner;
          if (typeof document !== "undefined") {
            const uInp = document.getElementById("usernameInput");
            if (uInp && !String(uInp.value || "").trim()) uInp.value = localCaps.owner;
          }
        }
        state.companionBridge = {
          connected: true,
          reachable: true,
          install_id: res.install_id || null,
          cloud_user_id: pingUid || myUid || null,
        };
        state.companionConnected = true;
        state.companionTokenStale = false;
        if (typeof syncProCorpusGateUi === "function") syncProCorpusGateUi();
        syncModeAndStatusChrome();
        if (!wasBound || forceHydrate) {
          if (typeof loadFocusGoals === "function") loadFocusGoals();
          if (typeof loadPlaylists === "function") loadPlaylists(false);
          if (typeof loadHubNotes === "function") loadHubNotes(true);
          if (state.activeView === "home" && typeof loadHomeWorkbench === "function") loadHomeWorkbench();
          else if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
          else if (state.activeView === "studio" && typeof renderStudioView === "function") renderStudioView();
          else if (state.activeView === "shared_moment" && typeof renderSharedMomentView === "function") renderSharedMomentView();
          else if (state.activeView === "shared_playlist" && typeof renderSharedPlaylistView === "function") renderSharedPlaylistView();
          if (typeof renderWatchModal === "function" && typeof document !== "undefined") {
            const wm = document.getElementById("watchModal");
            if (wm && !wm.classList.contains("hidden")) renderWatchModal();
          }
          if (typeof pollJobs === "function") pollJobs();
          if (typeof checkForNewTakeoverResponses === "function") checkForNewTakeoverResponses(true);
        }
        return true;
      } catch (capErr) {
        if (capErr && (capErr.status === 401 || capErr.status === 403)) {
          setCompanionToken("");
          state.companionTokenStale = true;
        }
        state.companionBridge = {
          connected: false,
          reachable: true,
          install_id: res.install_id || null,
          cloud_user_id: pingUid || null,
        };
        state.companionConnected = false;
        state.capabilities.can_takeover = false;
        syncModeAndStatusChrome();
        if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
        if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
        return false;
      }
    }

    if (tok && !res.token_valid) {
      setCompanionToken("");
      state.companionTokenStale = true;
    } else {
      state.companionTokenStale = false;
    }
    state.companionBridge = {
      connected: false,
      reachable: Boolean(res.ok),
      install_id: res.install_id || null,
      cloud_user_id: pingUid || null,
    };
    state.companionConnected = false;
    state.capabilities.can_takeover = false;
    syncModeAndStatusChrome();
    if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
    if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
    return false;
  } catch (_) {
    if (wasBound) {
      _handleCompanionDisconnect();
      return false;
    }
    state.companionBridge = { connected: false, reachable: false, install_id: null, cloud_user_id: null };
    state.companionConnected = false;
    state.companionAccountMismatch = false;
    state.companionTokenStale = false;
    state.companionVersion = null;
    state.companionOutdated = false;
    state.companionUpdateAvailable = false;
    state.companionUriRegistered = true;
    state.capabilities.can_takeover = false;
    syncModeAndStatusChrome();
    if (wasReachable) {
      if (state.activeView === "home" && typeof renderHomeWorkbench === "function") renderHomeWorkbench();
      if (state.activeView === "matches" && typeof loadMatches === "function") loadMatches();
    }
    return false;
  }
}

async function handleBrowserPairRoute(code) {
  const cleanCode = String(code || "").trim();
  if (!cleanCode) {
    toast("Missing Companion pairing code.");
    navigateTo("home");
    return;
  }
  if (isHostedMode() && !state.auth.authenticated) {
    const nextPath = `/pair?code=${encodeURIComponent(cleanCode)}`;
    toast("Sign in with Discord to connect your Fightcade Lab Companion...");
    window.location.href = apiUrl(`/api/auth/discord/start?next=${encodeURIComponent(nextPath)}`);
    return;
  }
  // Security Precaution 1: strip one-time pairing code from URL immediately before network calls
  // Preserve { fcApp: true, depth: 0 } so SPA Back-button depth stays intact after pairing.
  if (typeof window !== "undefined" && window.history && typeof window.history.replaceState === "function") {
    state._historyDepth = 0;
    window.history.replaceState({ fcApp: true, depth: 0 }, "", "/");
  }
  try {
    let cloudToken = "";
    const cloudUserId = (state.auth && state.auth.user && state.auth.user.user_id)
      ? String(state.auth.user.user_id)
      : "";
    if (isHostedMode()) {
      const tokRes = await api("/api/auth/companion-token", {
        method: "POST",
        cloudOnly: true,
        body: JSON.stringify({ label: "Windows Companion" }),
      });
      cloudToken = String((tokRes && tokRes.token) || "").trim();
      if (!cloudToken) {
        throw new Error("Could not create cloud Companion token. Try signing in again.");
      }
    }
    const pairPayload = { code: cleanCode, origin: window.location.origin };
    if (cloudToken) pairPayload.cloud_token = cloudToken;
    if (cloudUserId) pairPayload.cloud_user_id = cloudUserId;
    const res = await companionApi("/api/companion/pair", {
      method: "POST",
      body: JSON.stringify(pairPayload),
    });
    if (res.token) {
      setCompanionToken(res.token);
      state.companionAccountMismatch = false;
      state.companionTokenStale = false;
      state.companionBridge = {
        connected: true,
        reachable: true,
        install_id: res.install_id || null,
        cloud_user_id: cloudUserId || res.cloud_user_id || null,
      };
      state.companionConnected = true;
      state.capabilities.can_takeover = true;
      state.capabilities.has_cloud_token = Boolean(cloudToken || state.capabilities.has_cloud_token);
      if (isHostedMode()) {
        await probeLocalCompanion({ forceHydrate: true });
      }
      toast("Companion connected!");
    }
  } catch (err) {
    const msg = String((err && err.message) || "");
    if (/expired|invalid/i.test(msg)) {
      toast("Pairing code expired or already used. Click Connect Companion again to generate a fresh link.");
    } else {
      toast("Pairing failed: " + msg + ". Make sure Fightcade Lab Companion is running locally.");
    }
  }
  navigateTo("home");
}

function copyText(text, successMsg = "Copied to clipboard") {
  if (!text) return;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => toast(successMsg)).catch(() => _fallbackCopy(text, successMsg));
  } else {
    _fallbackCopy(text, successMsg);
  }
}

function _fallbackCopy(text, successMsg) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand("copy"); } catch (_) {}
  document.body.removeChild(ta);
  toast(successMsg);
}

function formatDuration(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return m > 0 ? `${m}m ${rem}s` : `${rem}s`;
}

function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function formatRelativeTime(epochMs, fallbackStr = "") {
  const val = Number(epochMs || 0);
  if (!val || val <= 0) return fallbackStr || "";
  const ms = val > 10_000_000_000 ? val : val * 1000;
  const diffS = Math.max(0, Math.floor((Date.now() - ms) / 1000));
  if (diffS < 60) return "just now";
  if (diffS < 3600) return `${Math.floor(diffS / 60)} min ago`;
  if (diffS < 86400) return `${Math.floor(diffS / 3600)}h ago`;
  const days = Math.floor(diffS / 86400);
  if (days === 1) return "yesterday";
  if (days < 14) return `${days}d ago`;
  return fallbackStr || new Date(ms).toISOString().slice(0, 10);
}

function formatTimestampWithTz(epochOrIso, fallbackStr = "") {
  let dt = null;
  if (typeof epochOrIso === "number" && epochOrIso > 0) {
    dt = new Date(epochOrIso > 10_000_000_000 ? epochOrIso : epochOrIso * 1000);
  } else if (typeof epochOrIso === "string" && epochOrIso.trim()) {
    const s = epochOrIso.trim();
    if (/^\d{4}-\d{2}-\d{2}T/.test(s)) {
      const parsed = new Date(s);
      if (!Number.isNaN(parsed.getTime())) dt = parsed;
    }
  }
  if (!dt || Number.isNaN(dt.getTime())) {
    return fallbackStr || "";
  }
  const pad = n => String(n).padStart(2, "0");
  const ymd = `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`;
  const hm = `${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  let tz = "";
  try {
    const parts = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" }).formatToParts(dt);
    tz = (parts.find(p => p.type === "timeZoneName") || {}).value || "";
  } catch (_) {}
  return tz ? `${ymd} ${hm} ${tz}` : `${ymd} ${hm}`;
}

function canTakeoverNow() {
  return Boolean(state.capabilities && state.capabilities.can_takeover);
}

function isProCorpusEnabled() {
  return Boolean(state.capabilities && state.capabilities.pro_corpus_enabled);
}

function isTouchDevice() {
  return Boolean(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
}

function isMobileDevice() {
  const nav = typeof navigator !== "undefined" ? navigator : null;
  const ua = String((nav && nav.userAgent) || "");
  if (/Android|iPhone|iPad|iPod|IEMobile|Opera Mini|Mobile\b/i.test(ua)) {
    return true;
  }
  const coarse = Boolean(
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(pointer: coarse)").matches
  );
  const maxTouch = Number((nav && nav.maxTouchPoints) || 0);
  return Boolean(coarse && maxTouch > 1);
}

function isMobileMode() {
  const narrow = Boolean(window.matchMedia && window.matchMedia("(max-width: 899px)").matches);
  return narrow || isTouchDevice();
}

function syncProCorpusGateUi() {
  const enabled = isProCorpusEnabled();
  const tip = "On the roadmap";
  const applyTip = (el, txt) => {
    el.removeAttribute("title");
    el.dataset.tip = txt;
  };
  const navIns = document.getElementById("navInsights");
  if (navIns) {
    navIns.disabled = false;
    navIns.setAttribute("aria-disabled", enabled ? "false" : "true");
    navIns.classList.toggle("pro-gated", !enabled);
    navIns.classList.toggle("hidden", !enabled);
    applyTip(navIns, enabled ? "AI & Top-Rank Insights" : tip);
  }
  const proTab = document.getElementById("sideTabProSearch");
  if (proTab) {
    proTab.disabled = false;
    proTab.setAttribute("aria-disabled", enabled ? "false" : "true");
    proTab.classList.toggle("pro-gated", !enabled);
    proTab.classList.toggle("hidden", !enabled);
    applyTip(proTab, enabled ? "Search similar top-rank sequences" : tip);
  }
  const runProBtn = document.getElementById("btnRunProSearch");
  if (runProBtn) {
    runProBtn.disabled = false;
    runProBtn.setAttribute("aria-disabled", enabled ? "false" : "true");
    runProBtn.classList.toggle("pro-gated", !enabled);
    applyTip(runProBtn, enabled ? "Search top-rank sets" : tip);
  }
}

async function loadCapabilities() {
  try {
    const caps = await api("/api/capabilities");
    mergeCapabilities(caps);
    syncProCorpusGateUi();
    syncModeAndStatusChrome();
    renderAuthControls();
  } catch (_) {}
}

async function loadAuthState() {
  if (!isHostedMode()) {
    renderAuthControls();
    return;
  }
  try {
    const res = await api("/api/auth/me", { cloudOnly: true });
    state.auth = {
      authenticated: Boolean(res.authenticated && res.user),
      user: res.user || null,
      quota: res.quota || null,
      has_byoc: Boolean(res.has_byoc),
      has_companion: Boolean(res.has_companion || (res.user && res.user.has_companion)),
    };
    if (state.auth.user && state.auth.user.fightcade_username && !state.username) {
      state.username = state.auth.user.fightcade_username;
    }
  } catch (_) {
    state.auth = { authenticated: false, user: null, quota: null, has_byoc: false, has_companion: false };
  }
  syncModeAndStatusChrome();
  renderAuthControls();
}

let _accountMenuOpen = false;

function renderAuthControls() {
  const host = document.getElementById("authControls");
  const menu = document.getElementById("accountMenu");
  if (!host) return;
  if (!isHostedMode()) {
    host.classList.add("hidden");
    closeAccountMenu();
    if (menu) menu.innerHTML = "";
    return;
  }
  host.classList.remove("hidden");
  if (!state.auth.authenticated || !state.auth.user) {
    closeAccountMenu();
    if (menu) menu.innerHTML = "";
    const next = encodeURIComponent(window.location.pathname + window.location.search + window.location.hash);
    host.innerHTML = `<a class="btn-link primary sm" href="${esc(safeHref(apiUrl(`/api/auth/discord/start?next=${next}`)))}">Sign in with Discord</a>`;
    return;
  }
  const u = state.auth.user;
  host.innerHTML = `
    <div class="auth-pill-wrap">
      <button id="btnAccountMenu" type="button" class="sm" aria-expanded="${_accountMenuOpen ? "true" : "false"}" aria-controls="accountMenu" onclick="toggleAccountMenu()" title="Account, data export &amp; settings">
        ${esc(u.discord_username || "Account")} ▾
      </button>
    </div>
  `;
  if (menu) {
    menu.innerHTML = `
      <div style="font-size:12px; color:var(--muted); margin-bottom:8px;">
        Signed in as <strong>${esc(u.discord_username)}</strong>
        ${state.auth.quota ? `<div style="margin-top:2px;">Clip Storage: ${formatBytes(state.auth.quota.user_used_bytes)} / ${formatBytes(state.auth.quota.user_cap_bytes)}</div>` : ""}
      </div>
      <button type="button" class="sm" style="width:100%; margin-bottom:6px;" onclick="closeAccountMenu(); exportMyAccountData()">⬇ Export My Data (JSON)</button>
      <button type="button" class="sm" style="width:100%; margin-bottom:6px;" onclick="closeAccountMenu(); logoutAccount()">Sign Out</button>
      <button type="button" class="sm danger" style="width:100%;" onclick="closeAccountMenu(); deleteMyAccount()">Delete Account &amp; Clips</button>
    `;
  }
}

function positionAccountMenu() {
  const menu = document.getElementById("accountMenu");
  const btn = document.getElementById("btnAccountMenu");
  if (!menu || !_accountMenuOpen) return;
  const vw = window.innerWidth || document.documentElement.clientWidth || 360;
  const vh = window.innerHeight || document.documentElement.clientHeight || 640;
  const rect = btn && typeof btn.getBoundingClientRect === "function" ? btn.getBoundingClientRect() : { bottom: 0, right: vw - 12, height: 0 };
  let anchorBottom = rect.bottom;
  if (vw < 900 || rect.height === 0) {
    const bar = document.getElementById("appTopbar");
    anchorBottom = bar && typeof bar.getBoundingClientRect === "function" ? bar.getBoundingClientRect().bottom : 54;
  }
  const topPx = Math.max(12, Math.min(Math.round(anchorBottom + 8), Math.max(12, vh - 180)));

  menu.style.top = `${topPx}px`;
  menu.style.maxHeight = `${Math.max(160, vh - topPx - 16)}px`;

  if (vw < 900) {
    menu.style.left = "12px";
    menu.style.right = "12px";
    menu.style.width = "auto";
  } else {
    const popW = Math.min(260, vw - 24);
    const rightEdge = Math.min(vw - 12, rect.right || vw - 12);
    const leftPx = Math.max(12, Math.round(rightEdge - popW));
    menu.style.left = `${leftPx}px`;
    menu.style.right = "auto";
    menu.style.width = `${popW}px`;
  }
}

function closeAccountMenu() {
  _accountMenuOpen = false;
  const menu = document.getElementById("accountMenu");
  if (menu) menu.classList.add("hidden");
  const btn = document.getElementById("btnAccountMenu");
  if (btn && typeof btn.setAttribute === "function") btn.setAttribute("aria-expanded", "false");
}

function toggleAccountMenu() {
  const menu = document.getElementById("accountMenu");
  if (!menu) return;
  _accountMenuOpen = !_accountMenuOpen;
  if (_accountMenuOpen) {
    if (typeof closeMobileNavMenu === "function") closeMobileNavMenu();
    if (typeof closeStatusPopover === "function") closeStatusPopover();
    if (typeof setTopbarHidden === "function") setTopbarHidden(false);
  }
  menu.classList.toggle("hidden", !_accountMenuOpen);
  const btn = document.getElementById("btnAccountMenu");
  if (btn && typeof btn.setAttribute === "function") btn.setAttribute("aria-expanded", _accountMenuOpen ? "true" : "false");
  if (_accountMenuOpen) {
    positionAccountMenu();
  }
}

if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  document.addEventListener("click", e => {
    if (!_accountMenuOpen) return;
    const authWrap = document.getElementById("authControls");
    const menu = document.getElementById("accountMenu");
    const inAuth = authWrap && typeof authWrap.contains === "function" && authWrap.contains(e.target);
    const inMenu = menu && typeof menu.contains === "function" && menu.contains(e.target);
    if (!inAuth && !inMenu) closeAccountMenu();
  });
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("resize", () => {
    if (_accountMenuOpen) positionAccountMenu();
  });
}

function exportMyAccountData() {
  window.location.href = apiUrl("/api/account/export");
}

function _clearLocalSessionUserState() {
  state.username = "";
  try { localStorage.removeItem("fc_mobile_user"); } catch (_) {}
  const userInp = typeof document !== "undefined" ? document.getElementById("usernameInput") : null;
  if (userInp) userInp.value = "";
  const firstInp = typeof document !== "undefined" ? document.getElementById("homeFirstUser") : null;
  if (firstInp) firstInp.value = "";
  state.filter = "all";
  state.selfCharFilter = "";
  state.oppCharFilter = "";
  state.homeData = null;
  state.watcher = {};
}

async function logoutAccount() {
  try {
    await api("/api/auth/logout", { method: "POST", cloudOnly: true, body: JSON.stringify({}) });
    resetSessionState();
    syncModeAndStatusChrome();
    renderAuthControls();
    if (state.activeView === "home" && typeof loadHomeWorkbench === "function") {
      loadHomeWorkbench();
    } else if (state.activeView === "matches" && typeof loadMatches === "function") {
      loadMatches();
    } else if (state.activeView === "notes" && typeof renderHubNotes === "function") {
      renderHubNotes();
    }
    toast("Signed out");
  } catch (err) {
    toast("Sign out failed: " + err.message);
  }
}

async function deleteMyAccount() {
  if (!confirm("Permanently delete your account, notes, playlists, and all uploaded clips? This cannot be undone.")) return;
  try {
    if (isCompanionBound()) {
      await companionApi("/api/companion/unpair", { method: "POST", body: JSON.stringify({}) }).catch(() => {});
    }
    await api("/api/account", { method: "DELETE", cloudOnly: true });
    resetSessionState();
    syncModeAndStatusChrome();
    renderAuthControls();
    toast("Account and all uploaded clips permanently deleted.");
    navigateTo("home");
  } catch (err) {
    toast("Delete failed: " + err.message);
  }
}

async function runPracticeButton(btnEl, asyncFn) {
  if (btnEl && btnEl.dataset && btnEl.dataset.busy === "1") return null;
  let prevHtml = "";
  let prevMinW = "";
  if (btnEl) {
    btnEl.dataset.busy = "1";
    prevHtml = btnEl.innerHTML;
    prevMinW = btnEl.style ? (btnEl.style.minWidth || "") : "";
    const rect = typeof btnEl.getBoundingClientRect === "function" ? btnEl.getBoundingClientRect() : null;
    if (rect && rect.width > 0 && btnEl.style) {
      btnEl.style.minWidth = `${Math.ceil(rect.width)}px`;
    }
    btnEl.disabled = true;
    btnEl.classList.add("is-busy");
    btnEl.innerHTML = `<span class="btn-spin" aria-hidden="true"></span>Preparing...`;
  }
  try {
    return await asyncFn();
  } finally {
    if (btnEl) {
      delete btnEl.dataset.busy;
      btnEl.innerHTML = prevHtml;
      if (btnEl.style) btnEl.style.minWidth = prevMinW;
      btnEl.classList.remove("is-busy");
      btnEl.disabled = false;
    }
  }
}

async function launchDrill(selectionId, extraOpts = {}, btnEl = null) {
  if (extraOpts && typeof extraOpts === "object" && "nodeType" in extraOpts) {
    btnEl = extraOpts;
    extraOpts = {};
  }
  if (isMobileMode()) {
    toast("Practice / Replay Takeover is only available on desktop.");
    return null;
  }
  if (!canTakeoverNow()) {
    openCompanionModal("Replay Takeover");
    return null;
  }
  return runPracticeButton(btnEl, async () => {
    try {
      const res = await companionApi("/api/takeover", {
        method: "POST",
        body: JSON.stringify({ selection_id: selectionId, ...(extraOpts || {}) }),
      });
      if (res.warning) {
        toast("Launched (note: " + res.warning + ")");
      } else {
        toast(res.player ? `Opened Replay Takeover (P${res.player})` : "Opened Replay Takeover");
      }
      return res;
    } catch (err) {
      toast("Launch failed: " + err.message);
      return null;
    }
  });
}

async function launchTakeoverPayload(payload, btnEl = null) {
  if (isMobileMode()) {
    toast("Practice / Replay Takeover is only available on desktop.");
    return null;
  }
  if (!canTakeoverNow()) {
    openCompanionModal(payload && payload.label ? payload.label : "Replay Takeover");
    return null;
  }
  return runPracticeButton(btnEl, async () => {
    try {
      const res = await companionApi("/api/takeover", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (res.warning) {
        toast("Launched (note: " + res.warning + ")");
      } else {
        toast(`Opened Replay Takeover (P${res.player})`);
      }
      return res;
    } catch (err) {
      toast("Launch failed: " + err.message);
      return null;
    }
  });
}

// ---------- CALM COMPANION EXPLAINER, SIGN-IN ONBOARDING, REPORT, TERMS & SHARE MOMENT MODALS ----------
function openCompanionModal(contextLabel = "", takeoverPayload = null, opts = null) {
  const modal = document.getElementById("companionModal");
  if (!modal) return;
  const linkState = getCompanionLinkState();
  const signInMode = Boolean(
    (opts && opts.signInRequired) || linkState === "signed_out"
  );
  const titleEl = document.getElementById("companionModalTitle");
  const ctxEl = document.getElementById("companionModalContext");
  const subEl = document.getElementById("companionModalSubtext");
  const dismissBtn = document.getElementById("btnCompanionDismiss");
  const signInBtn = document.getElementById("btnCompanionSignIn");
  const uriBtn = document.getElementById("btnCompanionUriFallback");
  const dlBtn = document.getElementById("btnCompanionDownload");
  const releasesHref = getCompanionReleasesUrl();

  if (dlBtn) {
    dlBtn.href = releasesHref;
    dlBtn.textContent = "Get Windows Companion →";
  }

  if (signInMode) {
    if (titleEl) titleEl.textContent = "▶ Practice in Replay Takeover";
    if (ctxEl) {
      ctxEl.textContent = "Practice this exact moment inside FBNeo with 1-frame retry and slow-mo. Sign in with Discord to pair the free Windows Companion.";
    }
    if (subEl) {
      subEl.textContent = "Watching clips, overlays, and replies never requires an account. You'll return right back to this page after signing in.";
    }
    if (dismissBtn) dismissBtn.textContent = "Keep Watching";
    if (signInBtn) {
      const next = encodeURIComponent(window.location.pathname + window.location.search + window.location.hash);
      signInBtn.href = apiUrl(`/api/auth/discord/start?next=${next}`);
      signInBtn.classList.remove("hidden");
    }
    if (uriBtn) {
      uriBtn.href = "#";
      uriBtn.classList.add("hidden");
    }
    if (dlBtn) dlBtn.classList.add("hidden");
  } else if (linkState === "outdated") {
    const rangeTxt = formatCompanionUpdateRange();
    if (titleEl) titleEl.textContent = "Update Windows Companion";
    if (ctxEl) {
      ctxEl.textContent = "Your installed Windows Companion is outdated. Update once to restore Replay Takeover and local Replay Studio.";
    }
    if (subEl) {
      subEl.textContent = "Download and run the latest Windows installer. Your matches, notes, and settings stay intact.";
    }
    if (dismissBtn) dismissBtn.textContent = "Keep Studying on Web";
    if (signInBtn) signInBtn.classList.add("hidden");
    if (uriBtn) {
      uriBtn.href = "#";
      uriBtn.classList.add("hidden");
    }
    if (dlBtn) {
      dlBtn.href = releasesHref;
      dlBtn.textContent = rangeTxt ? `Update Windows Companion (${rangeTxt}) →` : "Update Windows Companion →";
      dlBtn.classList.remove("hidden");
    }
  } else {
    if (titleEl) titleEl.textContent = "▶ Practice in Replay Takeover";
    if (ctxEl) {
      ctxEl.textContent = contextLabel
        ? `Practice "${contextLabel}" straight inside FBNeo using your own local Fightcade ROMs.`
        : "Practice any shared clip straight inside FBNeo with instant 1-frame retry and slow-mo.";
    }
    if (subEl) {
      if (linkState === "mismatch" || linkState === "stale_token" || linkState === "reachable_unbound") {
        subEl.textContent = "Fightcade Lab Companion is running on this PC. Click Connect Companion below to pair with your browser, then click Allow if prompted.";
      } else {
        subEl.textContent = "Install or pair the free Windows Desktop Companion alongside Fightcade. Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.";
      }
    }
    if (dismissBtn) dismissBtn.textContent = "Keep Studying on Web";
    if (signInBtn) signInBtn.classList.add("hidden");
    if (dlBtn) {
      if (linkState === "mismatch" || linkState === "stale_token" || linkState === "reachable_unbound") {
        dlBtn.href = "fightcadelab://pair";
        dlBtn.removeAttribute("target");
        dlBtn.textContent = linkState === "reachable_unbound" ? "Connect Companion" : "Reconnect Companion";
      } else {
        dlBtn.href = releasesHref;
        dlBtn.setAttribute("target", "_blank");
        dlBtn.textContent = "Get Windows Companion →";
      }
      dlBtn.classList.remove("hidden");
    }
    if (uriBtn) {
      if (takeoverPayload && takeoverPayload.quark_id) {
        uriBtn.href = buildTakeoverUri(takeoverPayload);
        uriBtn.classList.remove("hidden");
      } else {
        uriBtn.href = "#";
        uriBtn.classList.add("hidden");
      }
    }
  }
  modal.classList.remove("hidden");
  if (typeof pushModalHistory === "function") pushModalHistory("companion");
}

function closeCompanionModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("companionModal");
  const wasOpen = Boolean(modal && !modal.classList.contains("hidden"));
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("companion");
  }
}

// ---------- EXPLICIT CLOUDFLARE TURNSTILE LIFECYCLE (SPA-SAFE) ----------
const _turnstileWidgets = {};
const _turnstileTokens = {};
const _turnstileTimers = {};

function getTurnstileSiteKey() {
  const capKey = state.capabilities && state.capabilities.turnstile_site_key;
  const bootKey = BOOT && BOOT.turnstileSiteKey;
  return String(capKey || bootKey || "").trim();
}

function getTurnstileToken(surfaceKey) {
  return String(_turnstileTokens[surfaceKey] || "").trim();
}

function removeTurnstileWidget(surfaceKey) {
  if (_turnstileTimers[surfaceKey]) {
    clearTimeout(_turnstileTimers[surfaceKey]);
    delete _turnstileTimers[surfaceKey];
  }
  const wid = _turnstileWidgets[surfaceKey];
  delete _turnstileWidgets[surfaceKey];
  delete _turnstileTokens[surfaceKey];
  if (wid !== undefined && wid !== null && window.turnstile && typeof window.turnstile.remove === "function") {
    try { window.turnstile.remove(wid); } catch (_) {}
  }
}

function resetTurnstileWidget(surfaceKey) {
  delete _turnstileTokens[surfaceKey];
  const wid = _turnstileWidgets[surfaceKey];
  if (wid !== undefined && wid !== null && window.turnstile && typeof window.turnstile.reset === "function") {
    try { window.turnstile.reset(wid); } catch (_) {}
  }
}

function mountTurnstileWidget(surfaceKey, containerId, action, attempt = 0) {
  const el = document.getElementById(containerId);
  const sitekey = getTurnstileSiteKey();
  if (!el) return;
  if (!isHostedMode() || !sitekey) {
    el.classList.add("hidden");
    el.innerHTML = "";
    return;
  }
  el.classList.remove("hidden");
  removeTurnstileWidget(surfaceKey);
  el.innerHTML = "";

  if (!window.turnstile || typeof window.turnstile.render !== "function") {
    if (attempt < 40) {
      _turnstileTimers[surfaceKey] = setTimeout(() => {
        mountTurnstileWidget(surfaceKey, containerId, action, attempt + 1);
      }, 150);
    }
    return;
  }

  try {
    _turnstileWidgets[surfaceKey] = window.turnstile.render(el, {
      sitekey,
      action,
      theme: isLightTheme() ? "light" : "dark",
      callback: (token) => {
        _turnstileTokens[surfaceKey] = String(token || "");
      },
      "expired-callback": () => {
        delete _turnstileTokens[surfaceKey];
      },
      "error-callback": () => {
        delete _turnstileTokens[surfaceKey];
      },
    });
  } catch (_) {}
}

function openReportModal(targetType, targetId) {
  state.reportTarget = { target_type: targetType, target_id: targetId };
  const modal = document.getElementById("reportModal");
  if (!modal) return;
  const rSel = document.getElementById("reportReasonSelect");
  const dInp = document.getElementById("reportDetailsInput");
  if (rSel) rSel.value = "inappropriate_content";
  if (dInp) dInp.value = "";
  modal.classList.remove("hidden");
  if (typeof pushModalHistory === "function") pushModalHistory("report");
  mountTurnstileWidget("report", "reportTurnstileBox", "report");
}

function closeReportModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("reportModal");
  const wasOpen = Boolean(modal && !modal.classList.contains("hidden"));
  state.reportTarget = null;
  removeTurnstileWidget("report");
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("report");
  }
}

async function submitContentReport() {
  if (!state.reportTarget) return;
  const reason = (document.getElementById("reportReasonSelect")?.value || "other").trim();
  const details = (document.getElementById("reportDetailsInput")?.value || "").trim();
  const sitekey = getTurnstileSiteKey();
  const tsToken = getTurnstileToken("report");
  if (isHostedMode() && sitekey && !tsToken) {
    toast("Please complete the human verification check first.");
    return;
  }
  const btn = document.getElementById("btnSubmitReport");
  if (btn) btn.disabled = true;
  try {
    const payload = {
      target_type: state.reportTarget.target_type,
      target_id: state.reportTarget.target_id,
      reason,
      details,
    };
    if (tsToken) {
      payload["cf-turnstile-response"] = tsToken;
    }
    await api("/api/reports", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    closeReportModal();
    toast("Report submitted to the moderation queue. Thank you.");
  } catch (err) {
    resetTurnstileWidget("report");
    toast("Report failed: " + err.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function openTermsModal() {
  const modal = document.getElementById("termsModal");
  if (!modal) return;
  const emailEl = document.getElementById("termsDmcaEmail");
  if (emailEl) {
    emailEl.textContent = DMCA_CONTACT_EMAIL;
    emailEl.href = `mailto:${DMCA_CONTACT_EMAIL}`;
  }
  modal.classList.remove("hidden");
  if (typeof pushModalHistory === "function") pushModalHistory("terms");
}

function closeTermsModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("termsModal");
  const wasOpen = Boolean(modal && !modal.classList.contains("hidden"));
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("terms");
  }
}

function closeShareBundleModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("shareBundleModal");
  const body = document.getElementById("shareBundleBody");
  const wasOpen = Boolean(state.shareModal || (modal && !modal.classList.contains("hidden")));
  state.shareModal = null;
  if (body) body.innerHTML = "";
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("share");
  }
}

function _buildLocalMp4Filename(item, { hideNames = false, isResp = false, roundId = 0, startGf = 0 } = {}) {
  const it = item || {};
  const mf = (typeof state !== "undefined" && state.activeManifest && state.activeManifest.quark_id === it.quark_id)
    ? state.activeManifest
    : null;
  const enriched = mf
    ? {
        ...it,
        self_player_name: it.self_player_name || mf.self_player_name || (mf.self && mf.self.name) || "",
        opp_player_name: it.opp_player_name || mf.opp_player_name || (mf.opp && mf.opp.name) || "",
        self_char_name: it.self_char_name || mf.self_char_name || (mf.self && mf.self.char_name) || "",
        opp_char_name: it.opp_char_name || mf.opp_char_name || (mf.opp && mf.opp.char_name) || "",
        date_str: it.date_str || mf.date_str || "",
      }
    : it;
  const parts = _resolveMatchLabelParts(enriched, { defaultSelfName: state.username, showRank: false });
  const selfChar = parts.selfChars.join("/");
  const oppChar = parts.oppChars.join("/");
  const useNames = !hideNames && Boolean(parts.selfName || parts.oppName);
  let matchup = "";
  if (useNames) {
    const left = parts.selfName ? `${parts.selfName}${selfChar ? ` (${selfChar})` : ""}` : (selfChar || "P1");
    const right = parts.oppName ? `${parts.oppName}${oppChar ? ` (${oppChar})` : ""}` : (oppChar || "P2");
    matchup = `${left} vs ${right}`;
  } else if (selfChar || oppChar) {
    matchup = `${selfChar || "P1"} vs ${oppChar || "P2"}`;
  } else {
    matchup = "3rd Strike";
  }

  let dateStr = String(enriched.date_str || "").trim().slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
    const rawTs = enriched.played_at || enriched.date || enriched.created_at || "";
    if (typeof rawTs === "number" && rawTs > 0) {
      const ms = rawTs > 10_000_000_000 ? rawTs : rawTs * 1000;
      const d = new Date(ms);
      if (!Number.isNaN(d.getTime())) dateStr = d.toISOString().slice(0, 10);
    } else if (typeof rawTs === "string" && /^\d{4}-\d{2}-\d{2}/.test(rawTs)) {
      dateStr = rawTs.slice(0, 10);
    } else {
      dateStr = "";
    }
  }

  const effRound = Number(roundId || enriched.round_id || 0);
  const roundPart = effRound > 0
    ? (isResp ? `R${effRound} Labbed` : `R${effRound}`)
    : (isResp ? "Labbed" : "");

  const idSeed = String(enriched.id || enriched.item_id || enriched.quark_id || startGf || "clip")
    .replace(/[^A-Za-z0-9]/g, "");
  const tail = (idSeed.slice(-4) || "clip").toLowerCase();

  const segments = [matchup, dateStr, roundPart, tail].filter(Boolean);
  let base = segments.join(" - ");
  base = base
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, "")
    .replace(/\s+/g, " ")
    .replace(/[\s.]+$/g, "")
    .trim();
  if (base.length > 110) {
    base = base.slice(0, 110).replace(/[\s.-]+$/g, "").trim();
  }
  return `${base || "fightcade_lab_clip"}.mp4`;
}

function renderCoachingReplyBadgeHtml(item) {
  const replies = item && Array.isArray(item.coaching_replies) ? item.coaching_replies : [];
  if (!replies.length) return "";
  return `<span class="pill reply-count-pill" data-tip="${replies.length} coaching repl${replies.length === 1 ? "y" : "ies"}">💬 ${replies.length}</span>`;
}

function renderCoachingRepliesThreadHtml(item, opts = {}) {
  const replies = item && Array.isArray(item.coaching_replies) ? item.coaching_replies : [];
  if (!replies.length) return "";
  const surface = opts.surface || "studio";
  const roundId = Number(opts.roundId ?? item.round_id ?? 1);
  const startGf = Number(opts.startGf ?? item.start_gf ?? 0);
  const endGf = Number(opts.endGf ?? item.end_gf ?? 0);
  const noteId = String(opts.noteId ?? item.id ?? "");
  const shareUrl = String(
    item.cloud_share_url ||
    item.share_url ||
    (item.cloud_share_token ? `/m/${item.cloud_share_token}` : (item.share_token ? `/m/${item.share_token}` : ""))
  ).trim();
  const threadLinkHtml = shareUrl
    ? `<a class="coaching-thread-link" href="${esc(safeHref(shareUrl))}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Open thread ↗</a>`
    : "";

  const rowsHtml = replies.map(rep => {
    const author = String(rep.author_name || "Coach").trim() || "Coach";
    const body = String(rep.body || "").trim();
    const gf = rep.game_frame != null && rep.game_frame !== "" ? Number(rep.game_frame) : null;
    let pinHtml = "";
    if (gf != null && Number.isFinite(gf)) {
      const rel = formatRelativeClipTime(gf, startGf);
      const clickJs = surface === "notes"
        ? `event.stopPropagation(); openMatchFromNoteAtFrame(${escJsAttr(noteId)}, ${gf})`
        : `event.stopPropagation(); jumpToMoment(${roundId}, ${startGf}, ${endGf}, ${gf}, false)`;
      pinHtml = `<button type="button" class="coaching-reply-frame-chip mono" data-tip="Jump to pinned frame (gf${gf})" onclick="${clickJs}">@ +${esc(rel)}</button>`;
    }
    return `
      <div class="coaching-reply-item">
        <div class="coaching-reply-head">
          <strong class="coaching-reply-author">${esc(author)}</strong>
          ${pinHtml}
        </div>
        <div class="coaching-reply-body">${esc(body)}</div>
      </div>
    `;
  }).join("");

  return `
    <div class="coaching-replies-thread">
      <div class="coaching-replies-head">
        <span>💬 Coaching Replies (${replies.length})</span>
        ${threadLinkHtml}
      </div>
      ${rowsHtml}
    </div>
  `;
}

function _formatShareModalSubtitle(it) {
  if (!it) return "";
  const muPart = formatMatchLabelText(it, { defaultSelfName: state.username, showRank: false });
  const rPart = it.round_label || (it.round_id ? `R${it.round_id}` : "");
  let durPart = "";
  const frameCnt = Number(it.frame_count || 0);
  const sGf = Number(it.start_gf || 0);
  const eGf = Number(it.end_gf || 0);
  if (frameCnt > 1) {
    durPart = `${((frameCnt - 1) / 60).toFixed(1)}s`;
  } else if (eGf > sGf) {
    durPart = `${((eGf - sGf) / 60).toFixed(1)}s`;
  } else if (it.clip_end_s != null && it.clip_start_s != null && Number(it.clip_end_s) > Number(it.clip_start_s)) {
    durPart = `${(Number(it.clip_end_s) - Number(it.clip_start_s)).toFixed(1)}s`;
  }
  return [muPart, rPart, durPart].filter(Boolean).join(" · ");
}

function _syncShareModalInputsToState() {
  if (!state.shareModal) return;
  const capEl = document.getElementById("shareCaptionInput");
  if (capEl) state.shareModal.caption = capEl.value;
  const incEl = document.getElementById("shareIncludeNoteCheck");
  if (incEl) state.shareModal.includeNote = Boolean(incEl.checked);
  const hideEl = document.getElementById("shareHideNamesCheck");
  if (hideEl) state.shareModal.hideNames = Boolean(hideEl.checked);
}

function _propagateCloudShareAcrossState(momentId, patch) {
  if (!momentId || !patch) return;
  const apply = rec => {
    if (!rec) return;
    if ("cloud_moment_id" in patch) rec.cloud_moment_id = patch.cloud_moment_id;
    if ("cloud_share_token" in patch) rec.cloud_share_token = patch.cloud_share_token;
    if ("cloud_share_url" in patch) rec.cloud_share_url = patch.cloud_share_url;
    if ("cloud_visibility" in patch) rec.cloud_visibility = patch.cloud_visibility;
    if ("shared_caption" in patch) rec.shared_caption = patch.shared_caption;
    if ("include_note_on_share" in patch) rec.include_note_on_share = Boolean(patch.include_note_on_share);
    if ("hide_player_names" in patch) rec.hide_player_names = Boolean(patch.hide_player_names);
  };
  if (Array.isArray(state.annotations)) {
    state.annotations.forEach(a => { if (a && a.id === momentId) apply(a); });
  }
  if (Array.isArray(state.selectMarks)) {
    state.selectMarks.forEach(s => { if (s && s.id === momentId) apply(s); });
  }
  if (Array.isArray(state.hubNotes)) {
    state.hubNotes.forEach(n => { if (n && n.id === momentId) apply(n); });
  }
  [state.playlists, state.focusGoals, state.graduatedGoals].forEach(list => {
    if (!Array.isArray(list)) return;
    list.forEach(col => {
      if (col && Array.isArray(col.items)) {
        col.items.forEach(it => { if (it && it.item_id === momentId) apply(it); });
      }
    });
  });
  if (Array.isArray(state.watchAdhocItems)) {
    state.watchAdhocItems.forEach(it => { if (it && it.item_id === momentId) apply(it); });
  }
  if (state.shareModal && state.shareModal.item) {
    const smId = state.shareModal.item.id || state.shareModal.item.item_id;
    if (!smId || smId === momentId) apply(state.shareModal.item);
  }

  if (state.activeView === "studio" && typeof renderNotesList === "function") renderNotesList();
  if (state.activeView === "notes" && state.notesSubView === "notebook" && typeof renderHubNotes === "function") renderHubNotes();
  if (state.watchPlaylistId && typeof renderWatchSidePanel === "function") renderWatchSidePanel();
}

async function _triggerDirectDownload(url, filename = "clip.mp4") {
  if (isCompanionBound() && _isCompanionLocalMediaUrl(url)) {
    const tok = getCompanionToken();
    const headers = tok ? { "X-Fightcade-Lab-Token": tok } : {};
    const resp = await fetch(companionUrl(url), { headers });
    if (!resp.ok) {
      throw new Error(`Local clip download failed (HTTP ${resp.status})`);
    }
    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = filename;
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => {
      try { URL.revokeObjectURL(blobUrl); } catch (_) {}
    }, 1000);
    return;
  }
  const safe = safeHref(url);
  if (!safe || safe === "#") return;
  const a = document.createElement("a");
  a.href = safe;
  a.download = filename;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

function renderShareModal() {
  const modal = document.getElementById("shareBundleModal");
  const titleEl = document.getElementById("shareBundleTitle");
  const body = document.getElementById("shareBundleBody");
  const sm = state.shareModal;
  if (!modal || !body || !sm) return;
  if (titleEl) titleEl.textContent = "Share Moment";

  const it = sm.item || {};
  const subtitle = _formatShareModalSubtitle(it);
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  const connected = Boolean(state.capabilities && state.capabilities.has_cloud_token);
  const hasLiveLink = Boolean(it.cloud_visibility === "unlisted" && it.cloud_share_url);
  const cloudOnlyManage = Boolean(!localWorkbench && hasLiveLink && state.auth && state.auth.authenticated);
  const busy = Boolean(sm.busy);
  const dlBusy = Boolean(sm.downloading);
  const errHtml = sm.error ? `<div class="share-error-box">${esc(sm.error)}</div>` : "";
  const dlLabel = dlBusy ? `<span class="btn-spin" aria-hidden="true"></span>Preparing MP4...` : "Download MP4 locally";

  if (!localWorkbench && !hasLiveLink) {
    const mobile = typeof isMobileDevice === "function" ? isMobileDevice() : false;
    const releasesHref = esc(safeHref(typeof getCompanionReleasesUrl === "function" ? getCompanionReleasesUrl() : `${GITHUB_REPO_URL}/releases`));
    const bodyCopy = mobile
      ? "Create share clips from your Windows PC. Open fightcadelab.com on your PC with the Windows Companion running to clip and share moments."
      : "Requires the Fightcade Lab Windows Companion on your PC to clip and publish shareable links.";
    const actionsRow = mobile
      ? `<div class="row" style="justify-content:flex-end; gap:8px;">
           <button type="button" class="sm" onclick="closeShareBundleModal()">Close</button>
         </div>`
      : `<div class="row" style="gap:8px; flex-wrap:wrap;">
           <a class="btn-link primary sm" href="fightcadelab://pair">Connect Companion</a>
           <a class="btn-link sm" href="${releasesHref}" target="_blank" rel="noopener">Download Windows Companion →</a>
           <button type="button" class="sm" onclick="closeShareBundleModal()">Close</button>
         </div>`;
    body.innerHTML = `
      <div class="share-modal-stack">
        ${subtitle ? `<div class="share-subtitle">${esc(subtitle)}</div>` : ""}
        <p style="margin:0; font-size:13.5px; color:var(--text-body); line-height:1.5;">
          ${esc(bodyCopy)}
        </p>
        ${actionsRow}
      </div>
    `;
    modal.classList.remove("hidden");
    return;
  }

  if (!connected && !cloudOnlyManage) {
    // State C — Cloud Account Not Connected Yet
    body.innerHTML = `
      <div class="share-modal-stack">
        ${subtitle ? `<div class="share-subtitle">${esc(subtitle)}</div>` : ""}
        <p style="margin:0; font-size:13.5px; color:var(--text-body); line-height:1.5;">
          Connect your Fightcade Lab (Discord) account once to publish instant shareable links with toggleable hitboxes &amp; inputs.
        </p>
        ${errHtml}
        <div class="row" style="gap:8px; flex-wrap:wrap;">
          <button id="btnShareConnectAccount" type="button" class="primary sm" onclick="connectCloudAccountFromShareModal()" ${busy ? "disabled" : ""}>
            ${busy ? `<span class="btn-spin" aria-hidden="true"></span>Opening...` : "Connect Account →"}
          </button>
          <button type="button" class="sm" onclick="refreshShareModalConnectionStatus(false)" ${busy ? "disabled" : ""}>Refresh Status</button>
        </div>
        ${localWorkbench ? `<div class="share-footer-row">
          <span>Prefer an offline file?</span>
          <button type="button" class="sm" onclick="downloadShareMomentMp4()" ${dlBusy ? "disabled" : ""}>${dlLabel}</button>
        </div>` : ""}
      </div>
    `;
    modal.classList.remove("hidden");
    return;
  }

  const controlsHtml = `
    <label class="field-lbl">Caption / Question
      <input id="shareCaptionInput" class="input" autocomplete="off" value="${esc(sm.caption || "")}" placeholder="Add a question or caption for viewers (optional)" oninput="if(state.shareModal) state.shareModal.caption = this.value" ${busy ? "disabled" : ""} />
    </label>
    <div class="share-check-list">
      <label class="share-check">
        <input id="shareIncludeNoteCheck" type="checkbox" ${sm.includeNote ? "checked" : ""} onchange="if(state.shareModal) state.shareModal.includeNote = this.checked" ${busy ? "disabled" : ""} />
        <span>Include my personal study note</span>
      </label>
      <label class="share-check">
        <input id="shareHideNamesCheck" type="checkbox" ${sm.hideNames ? "checked" : ""} onchange="if(state.shareModal) state.shareModal.hideNames = this.checked" ${busy ? "disabled" : ""} />
        <span>Hide player names (show P1 vs P2)</span>
      </label>
    </div>
  `;

  if (hasLiveLink) {
    // State B — Live Unlisted Link
    const shareUrl = String(it.cloud_share_url || "");
    body.innerHTML = `
      <div class="share-modal-stack">
        ${subtitle ? `<div class="share-subtitle">${esc(subtitle)}</div>` : ""}
        <div class="share-url-row">
          <input id="shareUrlInput" class="input share-url-input" readonly value="${esc(shareUrl)}" onclick="this.select()" />
          <button type="button" class="sm primary" onclick="copyActiveShareLink()">Copy Link</button>
          <a class="btn-link sm" href="${esc(safeHref(shareUrl))}" target="_blank" rel="noopener">↗ Open</a>
        </div>
        ${controlsHtml}
        ${errHtml}
        <div class="share-lifecycle-row">
          <div class="row" style="gap:6px;">
            <button type="button" class="sm" data-tip="Mint a new link and invalidate the previous URL" onclick="rotateActiveShareLink()" ${busy ? "disabled" : ""}>
              ${busy && sm.busyAction === "rotate" ? `<span class="btn-spin" aria-hidden="true"></span>Rotating...` : "↻ Rotate Link"}
            </button>
            <button type="button" class="sm danger" data-tip="Make this moment private immediately" onclick="revokeActiveShareLink()" ${busy ? "disabled" : ""}>
              ${busy && sm.busyAction === "revoke" ? `<span class="btn-spin" aria-hidden="true"></span>Revoking...` : "🔒 Revoke Link"}
            </button>
          </div>
          <button id="btnSaveShareSettings" type="button" class="sm emerald" data-tip="Save settings and mint a fresh link (invalidates the old URL)" onclick="publishActiveShareMoment(true)" ${busy ? "disabled" : ""}>
            ${busy && sm.busyAction === "save" ? `<span class="btn-spin" aria-hidden="true"></span>Updating...` : "Save &amp; Update Link"}
          </button>
        </div>
        <div class="share-footer-row">
          <span>Unlisted link · Anyone with the link can view</span>
          ${localWorkbench ? `<button type="button" class="link-btn" onclick="downloadShareMomentMp4()" ${dlBusy ? "disabled" : ""}>${dlLabel}</button>` : ""}
        </div>
      </div>
    `;
    modal.classList.remove("hidden");
    return;
  }

  // State A — Ready to Share
  body.innerHTML = `
    <div class="share-modal-stack">
      ${subtitle ? `<div class="share-subtitle">${esc(subtitle)}</div>` : ""}
      ${controlsHtml}
      ${errHtml}
      <div class="row" style="justify-content:flex-end; gap:8px;">
        <button type="button" class="sm" onclick="closeShareBundleModal()" ${busy ? "disabled" : ""}>Cancel</button>
        <button id="btnCreateShareLink" type="button" class="sm primary" onclick="publishActiveShareMoment(false)" ${busy ? "disabled" : ""}>
          ${busy ? `<span class="btn-spin" aria-hidden="true"></span>Publishing...` : "Create Share Link"}
        </button>
      </div>
      <div class="share-footer-row">
        <span>Private until you create a link</span>
        <button type="button" class="link-btn" onclick="downloadShareMomentMp4()" ${dlBusy ? "disabled" : ""}>${dlLabel}</button>
      </div>
    </div>
  `;
  modal.classList.remove("hidden");
}

function shareMomentBundle(itemPayload) {
  if (!itemPayload) return null;
  const isResp = Boolean(
    itemPayload.is_response_clip ||
    itemPayload.source === "takeover_response" ||
    itemPayload.response_clip_url
  );
  if (!isResp && (!String(itemPayload.quark_id || "").trim() || !Number(itemPayload.round_id || 0))) {
    toast("Missing match/round coordinates for this moment.");
    return null;
  }
  const copy = {
    ...itemPayload,
    is_response_clip: isResp,
    id: itemPayload.id || itemPayload.item_id || "",
  };
  const hasActiveShare = Boolean(copy.cloud_visibility === "unlisted" && copy.cloud_share_url);
  state.shareModal = {
    item: copy,
    caption: hasActiveShare ? String(copy.shared_caption || "") : "",
    includeNote: hasActiveShare ? Boolean(copy.include_note_on_share) : false,
    hideNames: hasActiveShare ? Boolean(copy.hide_player_names) : false,
    busy: false,
    busyAction: "",
    downloading: false,
    error: "",
  };
  renderShareModal();
  if (typeof pushModalHistory === "function") pushModalHistory("share");
  if (isLocalWorkbenchActive()) {
    loadCapabilities().then(() => {
      if (state.shareModal) renderShareModal();
    }).catch(() => {});
  }
  return state.shareModal;
}

function copyActiveShareLink() {
  const url = state.shareModal && state.shareModal.item && state.shareModal.item.cloud_share_url;
  if (!url) return;
  copyText(url, "Share link copied!");
}

const _toolDownloadBusy = Object.create(null);

async function installExternalToolFromUi(action, btnEl = null) {
  if (_toolDownloadBusy[action]) return;
  const isFfmpeg = action === "install_ffmpeg";
  const label = isFfmpeg ? "FFmpeg" : "Fast Capture Engine";
  const origHtml = btnEl ? btnEl.innerHTML : "";
  if (btnEl) {
    if (btnEl.disabled) return;
    btnEl.disabled = true;
    btnEl.innerHTML = `<span class="btn-spin"></span> Downloading ${esc(label)}...`;
  }
  _toolDownloadBusy[action] = true;
  try {
    await api("/api/onboarding", {
      method: "POST",
      body: JSON.stringify({ action, consent: true }),
    });
    if (typeof loadCapabilities === "function") {
      await loadCapabilities();
    }
    if (state.activeView === "home" && typeof renderHomeWorkbench === "function") {
      renderHomeWorkbench();
    }
    if (typeof isStatusPopoverOpen === "function" && isStatusPopoverOpen() && typeof renderStatusPopover === "function") {
      renderStatusPopover();
    }
    if (typeof updateStatusPillUi === "function") {
      updateStatusPillUi();
    }
    toast(`${label} installed and verified!`);
  } catch (err) {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.innerHTML = origHtml;
    }
    toast(`Could not download ${label}: ${err.message}`);
  } finally {
    delete _toolDownloadBusy[action];
  }
}

async function pairLocalCompanionWithBrowser() {
  if (isHostedMode()) {
    // Local-initiated pairing only: trigger fightcadelab://pair so the Companion mints
    // a 5-minute single-use code locally (also cleanly switches accounts without a 401 deadlock).
    window.location.href = "fightcadelab://pair";
    return { ok: true, launched_uri: "fightcadelab://pair" };
  }
  try {
    const res = await api("/api/companion/pair-start", { method: "POST", body: JSON.stringify({}) });
    if (res.pair_url) {
      window.open(res.pair_url, "_blank", "noopener");
      toast("Sign in on the opened tab, then return here.");
    }
    return res;
  } catch (err) {
    toast("Could not start account pairing: " + err.message);
    return null;
  }
}

async function connectCloudAccountFromShareModal() {
  if (!state.shareModal) return;
  if (isHostedMode()) {
    return pairLocalCompanionWithBrowser();
  }
  state.shareModal.busy = true;
  state.shareModal.error = "";
  renderShareModal();
  try {
    const res = await api("/api/companion/pair-start", { method: "POST", body: JSON.stringify({}) });
    if (res.pair_url) {
      window.open(res.pair_url, "_blank", "noopener");
      toast("Sign in on the opened tab, then return here.");
    }
  } catch (err) {
    if (state.shareModal) state.shareModal.error = err.message;
    toast("Could not start account pairing: " + err.message);
  } finally {
    if (state.shareModal) {
      state.shareModal.busy = false;
      renderShareModal();
    }
  }
}

async function refreshShareModalConnectionStatus(silent = false) {
  try {
    await loadCapabilities();
    if (state.shareModal) {
      state.shareModal.error = "";
      renderShareModal();
    }
    if (!silent) {
      toast(
        state.capabilities.has_cloud_token
          ? "Account connected! Ready to create share links."
          : "Not connected yet. Finish signing in on the opened browser tab."
      );
    }
  } catch (err) {
    if (!silent) toast("Status refresh failed: " + err.message);
  }
}

async function _postShareJson(path, bodyObj) {
  return api(path, {
    method: "POST",
    body: JSON.stringify(bodyObj),
  });
}

async function publishActiveShareMoment(isSettingsSave = false) {
  const sm = state.shareModal;
  if (!sm || sm.busy) return null;
  _syncShareModalInputsToState();
  const it = sm.item || {};
  const isResp = Boolean(it.is_response_clip || it.source === "takeover_response" || it.response_clip_url);
  const anchorGf = Number(it.anchor_gf || it.press_gf || it.start_gf || 0);
  const startGf = (it.start_gf && Number(it.start_gf) > 0) ? Number(it.start_gf) : Math.max(1, anchorGf - 180);
  const endGf = (it.end_gf && Number(it.end_gf) > startGf)
    ? Number(it.end_gf)
    : (anchorGf > 0 ? anchorGf + 120 : startGf + 180);

  sm.busy = true;
  sm.busyAction = isSettingsSave ? "save" : "publish";
  sm.error = "";
  renderShareModal();

  try {
    const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
    let res = null;
    if (!localWorkbench && isSettingsSave) {
      const cmId = String(it.cloud_moment_id || it.id || it.item_id || "").trim();
      if (!cmId) throw new Error("Missing cloud moment ID.");
      const raw = await api(`/api/moments/${encodeURIComponent(cmId)}`, {
        method: "PATCH",
        cloudOnly: true,
        body: JSON.stringify({
          visibility: "unlisted",
          shared_caption: String(sm.caption || "").trim(),
          include_note_on_share: Boolean(sm.includeNote),
          hide_player_names: Boolean(sm.hideNames),
          rotate_share_token: true,
        }),
      });
      const cm = (raw && raw.moment) || {};
      res = {
        cloud_moment_id: cm.id || cmId,
        cloud_share_token: cm.share_token || it.cloud_share_token || null,
        cloud_share_url: cm.share_url || (cm.share_token ? `${window.location.origin}/m/${cm.share_token}` : it.cloud_share_url || null),
        cloud_visibility: cm.visibility || "unlisted",
        shared_caption: cm.shared_caption ?? sm.caption,
        include_note_on_share: Boolean(cm.include_note_on_share ?? sm.includeNote),
        hide_player_names: Boolean(cm.hide_player_names ?? sm.hideNames),
        local_moment_id: it.id || it.item_id || cmId,
      };
    } else {
      res = await _postShareJson("/api/share/publish", {
        moment_id: it.id || it.item_id || "",
        source: it.source || (isResp ? "takeover_response" : "annotation"),
        is_response_clip: isResp,
        response_clip_url: it.response_clip_url || "",
        response_overlay_url: it.response_overlay_url || "",
        cloud_moment_id: it.cloud_moment_id || "",
        quark_id: it.quark_id || "",
        round_id: Number(it.round_id || 1),
        perspective: Number(it.perspective || 1),
        start_gf: startGf,
        end_gf: endGf,
        anchor_gf: anchorGf || startGf,
        kind: it.kind || "note",
        title: String(it.title || it.label || "").slice(0, 160),
        note: String(it.note || "").slice(0, 2000),
        tags: Array.isArray(it.tags) ? it.tags : [],
        shared_caption: String(sm.caption || "").trim(),
        include_note_on_share: Boolean(sm.includeNote),
        hide_player_names: Boolean(sm.hideNames),
        rotate_share_token: Boolean(isSettingsSave),
      });
    }

    const patch = {
      cloud_moment_id: res.cloud_moment_id,
      cloud_share_token: res.cloud_share_token,
      cloud_share_url: res.cloud_share_url,
      cloud_visibility: res.cloud_visibility || "unlisted",
      shared_caption: res.shared_caption ?? sm.caption,
      include_note_on_share: Boolean(res.include_note_on_share),
      hide_player_names: Boolean(res.hide_player_names),
    };
    const mid = res.local_moment_id || it.id || it.item_id || "";
    if (state.shareModal && state.shareModal.item) {
      Object.assign(state.shareModal.item, patch);
    }
    if (mid) _propagateCloudShareAcrossState(mid, patch);

    if (state.shareModal) {
      state.shareModal.busy = false;
      state.shareModal.busyAction = "";
      renderShareModal();
    }
    if (isSettingsSave) {
      if (res.cloud_share_url) {
        copyText(res.cloud_share_url, "Settings saved and new link copied (old link invalidated)");
      } else {
        toast("Share settings saved");
      }
    } else if (res.cloud_share_url) {
      copyText(res.cloud_share_url, "Share link created & copied!");
    } else {
      toast("Share link created!");
    }
    return res;
  } catch (err) {
    if (err.status === 401 || err.code === "cloud_not_connected") {
      state.capabilities.has_cloud_token = false;
    }
    if (state.shareModal) {
      state.shareModal.busy = false;
      state.shareModal.busyAction = "";
      state.shareModal.error = err.message;
      renderShareModal();
    }
    toast("Share failed: " + err.message);
    return null;
  }
}

async function rotateActiveShareLink() {
  const sm = state.shareModal;
  if (!sm || sm.busy) return null;
  const it = sm.item || {};
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  sm.busy = true;
  sm.busyAction = "rotate";
  sm.error = "";
  renderShareModal();
  try {
    let res = null;
    if (!localWorkbench) {
      const cmId = String(it.cloud_moment_id || it.id || it.item_id || "").trim();
      if (!cmId) throw new Error("Missing cloud moment ID.");
      const raw = await api(`/api/moments/${encodeURIComponent(cmId)}/rotate-share`, {
        method: "POST",
        cloudOnly: true,
        body: JSON.stringify({}),
      });
      const cm = (raw && raw.moment) || {};
      res = {
        cloud_moment_id: cm.id || cmId,
        cloud_share_token: cm.share_token || null,
        cloud_share_url: cm.share_url || (cm.share_token ? `${window.location.origin}/m/${cm.share_token}` : null),
        cloud_visibility: cm.visibility || "unlisted",
        local_moment_id: it.id || it.item_id || cmId,
      };
    } else {
      res = await _postShareJson("/api/share/rotate", {
        moment_id: it.id || it.item_id || "",
        source: it.source || "",
        cloud_moment_id: it.cloud_moment_id || "",
      });
    }
    const patch = {
      cloud_moment_id: res.cloud_moment_id,
      cloud_share_token: res.cloud_share_token,
      cloud_share_url: res.cloud_share_url,
      cloud_visibility: res.cloud_visibility || "unlisted",
    };
    const mid = res.local_moment_id || it.id || it.item_id || "";
    if (state.shareModal && state.shareModal.item) Object.assign(state.shareModal.item, patch);
    if (mid) _propagateCloudShareAcrossState(mid, patch);
    if (state.shareModal) {
      state.shareModal.busy = false;
      state.shareModal.busyAction = "";
      renderShareModal();
    }
    if (res.cloud_share_url) copyText(res.cloud_share_url, "New share link copied (old link invalidated)");
    else toast("Share link rotated");
    return res;
  } catch (err) {
    if (err.status === 401 || err.code === "cloud_not_connected") {
      state.capabilities.has_cloud_token = false;
    }
    if (state.shareModal) {
      state.shareModal.busy = false;
      state.shareModal.busyAction = "";
      state.shareModal.error = err.message;
      renderShareModal();
    }
    toast("Rotate failed: " + err.message);
    return null;
  }
}

async function revokeActiveShareLink() {
  const sm = state.shareModal;
  if (!sm || sm.busy) return null;
  const it = sm.item || {};
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  sm.busy = true;
  sm.busyAction = "revoke";
  sm.error = "";
  renderShareModal();
  try {
    let res = null;
    if (!localWorkbench) {
      const cmId = String(it.cloud_moment_id || it.id || it.item_id || "").trim();
      if (!cmId) throw new Error("Missing cloud moment ID.");
      await api(`/api/moments/${encodeURIComponent(cmId)}`, {
        method: "PATCH",
        cloudOnly: true,
        body: JSON.stringify({
          visibility: "private",
          shared_caption: "",
          include_note_on_share: false,
          hide_player_names: false,
        }),
      });
      res = {
        cloud_moment_id: cmId,
        local_moment_id: it.id || it.item_id || cmId,
      };
    } else {
      res = await _postShareJson("/api/share/revoke", {
        moment_id: it.id || it.item_id || "",
        source: it.source || "",
        cloud_moment_id: it.cloud_moment_id || "",
      });
    }
    const patch = {
      cloud_moment_id: res.cloud_moment_id,
      cloud_share_token: null,
      cloud_share_url: null,
      cloud_visibility: "private",
      shared_caption: "",
      include_note_on_share: false,
      hide_player_names: false,
    };
    const mid = res.local_moment_id || it.id || it.item_id || "";
    if (state.shareModal && state.shareModal.item) Object.assign(state.shareModal.item, patch);
    if (mid) _propagateCloudShareAcrossState(mid, patch);
    if (state.shareModal) {
      state.shareModal.caption = "";
      state.shareModal.includeNote = false;
      state.shareModal.hideNames = false;
      state.shareModal.busy = false;
      state.shareModal.busyAction = "";
      if (!localWorkbench) {
        closeShareBundleModal();
      } else {
        renderShareModal();
      }
    }
    toast("Share link revoked. Moment is now private");
    return res;
  } catch (err) {
    if (err.status === 401 || err.code === "cloud_not_connected") {
      state.capabilities.has_cloud_token = false;
    }
    if (state.shareModal) {
      state.shareModal.busy = false;
      state.shareModal.busyAction = "";
      state.shareModal.error = err.message;
      renderShareModal();
    }
    toast("Revoke failed: " + err.message);
    return null;
  }
}

async function downloadShareMomentMp4() {
  const sm = state.shareModal;
  if (!sm || sm.downloading) return null;
  _syncShareModalInputsToState();
  const it = sm.item || {};
  const hideNames = Boolean(sm.hideNames);
  const isResp = Boolean(it.is_response_clip || it.source === "takeover_response" || it.response_clip_url);
  const respClipUrl = it.response_clip_url || (isResp ? it.video_url : "") || "";
  if (isResp && respClipUrl) {
    try {
      const respFname = _buildLocalMp4Filename(it, {
        hideNames,
        isResp: true,
        roundId: Number(it.round_id || 0),
        startGf: Number(it.start_gf || 0),
      });
      await _triggerDirectDownload(respClipUrl, respFname);
      toast("Downloading MP4...");
      return { ok: true, clip_url: respClipUrl };
    } catch (err) {
      toast("Local MP4 download failed: " + err.message);
      return null;
    }
  }

  const qid = String(it.quark_id || "").trim();
  const roundId = Number(it.round_id || 0);
  if (!qid || !roundId) {
    toast("Missing match/round coordinates for local MP4 export.");
    return null;
  }
  const anchorGf = Number(it.anchor_gf || it.press_gf || it.start_gf || 0);
  const startGf = (it.start_gf && Number(it.start_gf) > 0) ? Number(it.start_gf) : Math.max(1, anchorGf - 180);
  const endGf = (it.end_gf && Number(it.end_gf) > startGf)
    ? Number(it.end_gf)
    : (anchorGf > 0 ? anchorGf + 120 : startGf + 180);

  sm.downloading = true;
  sm.error = "";
  renderShareModal();
  try {
    const res = await api("/api/share/prepare", {
      method: "POST",
      body: JSON.stringify({
        quark_id: qid,
        round_id: roundId,
        start_gf: startGf,
        end_gf: endGf,
        anchor_gf: anchorGf || startGf,
        perspective: Number(it.perspective || 1),
        title: String(it.title || it.label || "").slice(0, 140),
        note: String(it.note || "").slice(0, 600),
      }),
    });
    const clipUrl = res && res.artifacts && res.artifacts.clip && res.artifacts.clip.url;
    if (clipUrl) {
      const mp4Name = _buildLocalMp4Filename(it, { hideNames, isResp: false, roundId, startGf });
      await _triggerDirectDownload(clipUrl, mp4Name);
      toast("MP4 ready. Downloading...");
    } else {
      toast("Local MP4 export completed.");
    }
    return res;
  } catch (err) {
    if (state.shareModal) state.shareModal.error = err.message;
    toast("Local MP4 export failed: " + err.message);
    return null;
  } finally {
    if (state.shareModal) {
      state.shareModal.downloading = false;
      renderShareModal();
    }
  }
}

async function prepareLocalShareBundle(payload) {
  return shareMomentBundle(payload);
}

// ---------- MOBILE REPLAY SYNC MODAL ----------
function closeByocModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("byocModal");
  const wasOpen = Boolean(state.byocModal || (modal && !modal.classList.contains("hidden")));
  state.byocModal = null;
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("byoc");
  }
}

function toggleByocReadTokenDrawer() {
  if (!state.byocModal) return;
  _syncByocModalInputsToState();
  state.byocModal.showReadToken = !state.byocModal.showReadToken;
  renderByocModal();
}

function _syncByocModalInputsToState() {
  const bm = state.byocModal;
  if (!bm) return;
  const getVal = id => {
    const el = document.getElementById(id);
    return el ? el.value : null;
  };
  const acct = getVal("byocAccountId");
  if (acct !== null) bm.accountId = acct;
  const bucket = getVal("byocBucketName");
  if (bucket !== null) bm.bucketName = bucket;
  const ak = getVal("byocAccessKeyId");
  if (ak !== null) bm.accessKeyId = ak;
  const sk = getVal("byocSecretKey");
  if (sk !== null) bm.secretAccessKey = sk;
  const rak = getVal("byocReadAccessKeyId");
  if (rak !== null) bm.readAccessKeyId = rak;
  const rsk = getVal("byocReadSecretKey");
  if (rsk !== null) bm.readSecretAccessKey = rsk;
  const cap = getVal("byocCapGb");
  if (cap !== null) bm.capGb = cap;
  const autoEl = document.getElementById("byocAutoSync");
  if (autoEl) bm.autoSync = Boolean(autoEl.checked);
  const delEl = document.getElementById("byocDeleteRemote");
  if (delEl) bm.deleteRemote = Boolean(delEl.checked);
}

function _parseByocEndpointOrAccountId(raw) {
  const clean = String(raw || "").trim();
  if (/^[a-f0-9]{32}$/i.test(clean)) {
    return { accountId: clean.toLowerCase(), bucketName: "", fromUrl: false };
  }
  const m = /^https:\/\/([a-f0-9]{32})\.[a-z0-9.-]+(?:\/([a-z0-9][a-z0-9-]{1,61}[a-z0-9]))?\/?$/i.exec(clean);
  if (m) {
    return {
      accountId: m[1].toLowerCase(),
      bucketName: m[2] ? m[2].toLowerCase() : "",
      fromUrl: true,
    };
  }
  return { accountId: clean, bucketName: "", fromUrl: false };
}

function handleByocAccountInput(el) {
  const bm = state.byocModal;
  if (!bm || !el) return;
  const raw = String(el.value || "").trim();
  bm.accountId = raw;
  const parsed = _parseByocEndpointOrAccountId(raw);
  if (parsed.fromUrl && parsed.bucketName && (!bm.bucketName || bm.bucketName === "fightcade-replays")) {
    bm.bucketName = parsed.bucketName;
    const bEl = document.getElementById("byocBucketName");
    if (bEl) bEl.value = parsed.bucketName;
  }
  const hint = document.getElementById("byocAcctDetectedHint");
  if (hint) {
    if (parsed.fromUrl) {
      hint.textContent = `✓ Account ID detected (${parsed.accountId.slice(0, 6)}...${parsed.accountId.slice(-4)})`;
      hint.classList.remove("hidden");
    } else {
      hint.textContent = "";
      hint.classList.add("hidden");
    }
  }
}

function toggleByocAdvancedDrawer() {
  const bm = state.byocModal;
  if (!bm) return;
  _syncByocModalInputsToState();
  bm.showAdvanced = !bm.showAdvanced;
  renderByocModal();
}

async function disconnectByocAccountOnly() {
  const bm = state.byocModal;
  if (!confirm("Disconnect cloud storage from your Fightcade Lab account? Your bucket files will not be deleted.")) return;
  if (bm) {
    bm.busy = true;
    bm.error = "";
    renderByocModal();
  }
  try {
    await api("/api/byoc/config", { method: "DELETE", cloudOnly: true });
    if (state.auth) state.auth.has_byoc = false;
    state.hostedByocConnected = false;
    if (state.byocModal) {
      state.byocModal.accountByoc = null;
      state.byocModal.bucketName = "fightcade-replays";
      state.byocModal.busy = false;
      renderByocModal();
    }
    if (typeof renderStatusPopover === "function") renderStatusPopover();
    toast("Disconnected cloud storage from your account.");
  } catch (err) {
    if (state.byocModal) {
      state.byocModal.busy = false;
      state.byocModal.error = err.message;
      renderByocModal();
    }
    toast("Disconnect failed: " + err.message);
  }
}

function renderByocModal() {
  const modal = document.getElementById("byocModal");
  const body = document.getElementById("byocModalBody");
  const bm = state.byocModal;
  if (!modal || !body || !bm) return;

  const caps = state.capabilities || {};
  const byoc = bm.status || caps.byoc || {};
  const hasCloud = Boolean(caps.has_cloud_token);
  const busy = Boolean(bm.busy);
  const errHtml = bm.error ? `<div class="share-error-box">${esc(bm.error)}</div>` : "";
  const footerLinkHtml = `
    <div class="share-footer-row">
      <button type="button" class="link-btn" onclick="closeByocModal(); openAboutExplainer();">Why bring your own cloud storage? How Fightcade Lab stays free →</button>
    </div>
  `;

  if (byoc.connected) {
    const usedGb = (Number(byoc.used_bytes || 0) / 1e9).toFixed(2);
    const capGb = Number(byoc.cap_gb || 9.0).toFixed(1);
    const cnt = Number(byoc.synced_count || 0);
    const syncLabel = byoc.syncing
      ? `<span class="btn-spin" aria-hidden="true"></span>Syncing...`
      : "Sync Recent Sets";
    body.innerHTML = `
      <div class="share-modal-stack">
        <div class="byoc-usage-box">
          <div class="row-between" style="margin-bottom:4px;">
            <strong style="font-size:13.5px;">● ${esc(byoc.bucket_name || "Cloud Storage")}</strong>
            <span class="pill ready mono">${usedGb} / ${capGb} GB</span>
          </div>
          <div style="font-size:12px; color:var(--muted);">
            ${cnt} set${cnt === 1 ? "" : "s"} synced · Account ${esc(byoc.account_id_masked || "")}${byoc.has_separate_read_token ? " · Read-Only cloud token" : ""}
          </div>
          ${byoc.last_error ? `<div style="font-size:12px; color:var(--rose-fg); margin-top:4px;">Last sync error: ${esc(byoc.last_error)}</div>` : ""}
        </div>

        <label class="share-check">
          <input id="byocAutoSync" type="checkbox" ${bm.autoSync ? "checked" : ""} onchange="saveByocSettingsFromModal()" ${busy ? "disabled" : ""} />
          <span>Auto-sync finished matches to cloud storage</span>
        </label>

        <div class="row" style="gap:8px; align-items:flex-end;">
          <label class="field-lbl" style="flex:1; margin:0;">Rolling Cap (GB)
            <input id="byocCapGb" type="number" step="0.5" min="0.5" max="500" class="input mono" value="${esc(bm.capGb ?? capGb)}" ${busy ? "disabled" : ""} />
          </label>
          <button type="button" class="sm" onclick="saveByocSettingsFromModal()" ${busy ? "disabled" : ""}>Save Cap</button>
        </div>

        ${errHtml}

        <label class="share-check">
          <input id="byocDeleteRemote" type="checkbox" ${bm.deleteRemote ? "checked" : ""} ${busy ? "disabled" : ""} />
          <span>Also delete synced replays from my cloud storage</span>
        </label>

        <div class="share-lifecycle-row">
          <button type="button" class="sm danger" onclick="disconnectByocFromModal()" ${busy ? "disabled" : ""}>Disconnect</button>
          <button type="button" class="sm primary" onclick="triggerByocSyncNow()" ${busy || byoc.syncing ? "disabled" : ""}>${syncLabel}</button>
        </div>
        ${footerLinkHtml}
      </div>
    `;
    modal.classList.remove("hidden");
    return;
  }

  const cloudBannerHtml = !hasCloud
    ? `
      <div class="pop-warning" style="margin-top:0;">
        <div class="row-between" style="gap:8px;">
          <span>Connect your Fightcade Lab cloud account first so your phone can sign in.</span>
          <button type="button" class="sm primary" onclick="pairLocalCompanionWithBrowser()">Connect Account →</button>
        </div>
      </div>
    `
    : "";

  const accountLinked = Boolean(
    (bm.accountByoc && bm.accountByoc.connected) ||
    (isHostedMode() && state.auth && state.auth.has_byoc)
  );
  const linkedBucketLabel = (bm.accountByoc && bm.accountByoc.bucket_name) || bm.bucketName || "your bucket";
  const multiPcBannerHtml = accountLinked
    ? `
      <div class="byoc-linked-banner">
        <div style="font-weight:700; font-size:12.5px; color:var(--text);">Cloud storage is already linked on your account (${esc(linkedBucketLabel)}).</div>
        <div style="font-size:12px; color:var(--muted); margin-top:3px; line-height:1.4;">For security, upload keys stay on each PC. Paste your token below to enable uploads from this PC.</div>
        <div style="margin-top:6px;">
          <button type="button" class="link-btn" style="color:var(--rose-fg);" onclick="disconnectByocAccountOnly()" ${busy ? "disabled" : ""}>Disconnect from account</button>
        </div>
      </div>
    `
    : "";

  const dashUrl = byoc.setup_dashboard_url ? safeHref(byoc.setup_dashboard_url) : "";
  const dashLinkHtml = dashUrl
    ? `<a class="btn-link sm" href="${esc(dashUrl)}" target="_blank" rel="noopener">Open Storage Dashboard ↗</a>`
    : "";

  const parsedAcct = _parseByocEndpointOrAccountId(bm.accountId || "");
  const acctHintCls = parsedAcct.fromUrl ? "byoc-detected-hint" : "byoc-detected-hint hidden";
  const acctHintTxt = parsedAcct.fromUrl
    ? `✓ Account ID detected (${parsedAcct.accountId.slice(0, 6)}...${parsedAcct.accountId.slice(-4)})`
    : "";

  const readDrawerHtml = bm.showReadToken
    ? `
      <div class="pop-storage-edit" style="display:flex; flex-direction:column; gap:8px;">
        <label class="field-lbl" style="margin:0;">Read Access Key ID
          <input id="byocReadAccessKeyId" class="input mono" value="${esc(bm.readAccessKeyId || "")}" placeholder="Optional Read-Only token Access Key ID" autocomplete="off" ${busy ? "disabled" : ""} />
        </label>
        <label class="field-lbl" style="margin:0;">Read Secret Access Key
          <input id="byocReadSecretKey" type="password" class="input mono" value="${esc(bm.readSecretAccessKey || "")}" placeholder="Optional Read-Only token Secret Key" autocomplete="off" ${busy ? "disabled" : ""} />
        </label>
      </div>
    `
    : "";

  const advDrawerHtml = bm.showAdvanced
    ? `
      <div class="byoc-adv-body">
        <label class="field-lbl" style="margin:0;">Bucket Name
          <input id="byocBucketName" class="input mono" value="${esc(bm.bucketName || "fightcade-replays")}" placeholder="fightcade-replays" autocomplete="off" ${busy ? "disabled" : ""} />
        </label>
        <div class="row" style="gap:12px; align-items:center; justify-content:space-between;">
          <label class="field-lbl" style="width:130px; margin:0;">Rolling Cap (GB)
            <input id="byocCapGb" type="number" step="0.5" min="0.5" max="500" class="input mono" value="${esc(bm.capGb ?? "9.0")}" ${busy ? "disabled" : ""} />
          </label>
          <label class="share-check" style="margin-top:16px;">
            <input id="byocAutoSync" type="checkbox" ${bm.autoSync !== false ? "checked" : ""} ${busy ? "disabled" : ""} />
            <span>Auto-sync finished matches</span>
          </label>
        </div>
        <div>
          <button type="button" class="pop-disclosure-btn" onclick="toggleByocReadTokenDrawer()">
            <span>${bm.showReadToken ? "▾" : "▸"} Optional: Use a separate Read-Only token for fightcadelab.com</span>
          </button>
          ${readDrawerHtml}
        </div>
      </div>
    `
    : "";

  const busyStepsHtml = busy
    ? `
      <div class="byoc-connect-steps">
        <div>◌ Checking bucket access</div>
        <div>◌ Enabling browser streaming</div>
        <div>◌ Linking account</div>
      </div>
    `
    : "";

  const suggestedBucket = bm.bucketName || "fightcade-replays";
  body.innerHTML = `
    <div class="share-modal-stack">
      <div style="font-size:12px; font-weight:700; color:var(--muted); text-transform:uppercase; letter-spacing:0.04em;">Personal Cloud Storage</div>
      ${multiPcBannerHtml}
      ${cloudBannerHtml}
      <ol class="byoc-stepper">
        <li>
          <div class="byoc-step-row">
            <span>Create a private bucket named <code class="mono">${esc(suggestedBucket)}</code></span>
            <span class="row" style="gap:6px; flex-wrap:nowrap;">
              <button type="button" class="sm" style="padding:2px 8px; font-size:11px;" onclick="copyText(${escJsAttr(suggestedBucket)}, 'Copied bucket name!')">Copy</button>
              ${dashLinkHtml}
            </span>
          </div>
        </li>
        <li>Create an API token scoped to that bucket (Object Read &amp; Write).</li>
        <li>Paste the 3 values from the Token Created screen below:</li>
      </ol>
      <div class="form-stack">
        <label class="field-lbl">S3 Endpoint URL or Account ID
          <input id="byocAccountId" class="input mono" value="${esc(bm.accountId || "")}" placeholder="Paste S3 Endpoint URL or 32-char Account ID" autocomplete="off" oninput="handleByocAccountInput(this)" onblur="handleByocAccountInput(this)" ${busy ? "disabled" : ""} />
          <div id="byocAcctDetectedHint" class="${acctHintCls}">${esc(acctHintTxt)}</div>
        </label>
        <label class="field-lbl">Access Key ID
          <input id="byocAccessKeyId" class="input mono" value="${esc(bm.accessKeyId || "")}" placeholder="API Token Access Key ID" autocomplete="off" ${busy ? "disabled" : ""} />
        </label>
        <label class="field-lbl">Secret Access Key
          <input id="byocSecretKey" type="password" class="input mono" value="${esc(bm.secretAccessKey || "")}" placeholder="API Token Secret Access Key" autocomplete="off" ${busy ? "disabled" : ""} />
        </label>
        <div>
          <button type="button" class="pop-disclosure-btn" aria-expanded="${bm.showAdvanced ? "true" : "false"}" onclick="toggleByocAdvancedDrawer()">
            <span>${bm.showAdvanced ? "▾" : "▸"} Advanced (bucket name, cap, read-only token)</span>
          </button>
          ${advDrawerHtml}
        </div>
      </div>
      ${busyStepsHtml}
      ${errHtml}
      <div class="row" style="justify-content:flex-end; gap:8px;">
        <button type="button" class="sm" onclick="closeByocModal()" ${busy ? "disabled" : ""}>Cancel</button>
        <button id="btnByocConnect" type="button" class="sm primary" onclick="submitByocConnect()" ${busy || !hasCloud ? "disabled" : ""}>
          ${busy ? `<span class="btn-spin" aria-hidden="true"></span>Testing &amp; Connecting...` : "Test &amp; Connect"}
        </button>
      </div>
      ${footerLinkHtml}
    </div>
  `;
  modal.classList.remove("hidden");
}

async function openByocModal() {
  const curByoc = (state.capabilities && state.capabilities.byoc) || {};
  state.byocModal = {
    status: curByoc,
    accountByoc: null,
    accountId: "",
    bucketName: curByoc.bucket_name || "fightcade-replays",
    accessKeyId: "",
    secretAccessKey: "",
    readAccessKeyId: "",
    readSecretAccessKey: "",
    showAdvanced: false,
    showReadToken: false,
    capGb: String(curByoc.cap_gb ?? 9.0),
    autoSync: curByoc.auto_sync !== false,
    deleteRemote: false,
    busy: false,
    error: "",
  };
  renderByocModal();
  if (typeof pushModalHistory === "function") pushModalHistory("byoc");
  if (isLocalWorkbenchActive()) {
    try {
      await loadCapabilities();
      const st = await api("/api/byoc/status");
      if (state.capabilities) state.capabilities.byoc = st;
      if (state.byocModal) {
        _syncByocModalInputsToState();
        state.byocModal.status = st;
        if (st.bucket_name && (!state.byocModal.bucketName || state.byocModal.bucketName === "fightcade-replays")) {
          state.byocModal.bucketName = st.bucket_name;
        }
        state.byocModal.capGb = String(st.cap_gb ?? 9.0);
        state.byocModal.autoSync = st.auto_sync !== false;
        renderByocModal();
      }
      if (!st.connected && isHostedMode() && state.auth && state.auth.has_byoc) {
        try {
          const acctSt = await api("/api/byoc/status", { cloudOnly: true });
          if (state.byocModal && acctSt && acctSt.connected) {
            _syncByocModalInputsToState();
            state.byocModal.accountByoc = acctSt;
            if (acctSt.bucket_name && (!state.byocModal.bucketName || state.byocModal.bucketName === "fightcade-replays")) {
              state.byocModal.bucketName = acctSt.bucket_name;
            }
            renderByocModal();
          }
        } catch (_) {}
      }
    } catch (_) {}
  }
}

async function submitByocConnect() {
  const bm = state.byocModal;
  if (!bm || bm.busy) return;
  _syncByocModalInputsToState();
  const rawAcctInput = String(bm.accountId || "").trim();
  const parsed = _parseByocEndpointOrAccountId(rawAcctInput);
  // Preserve full endpoint URL when pasted (preserves .eu. / .fedramp. jurisdiction in backend!)
  const effectiveAcct = parsed.fromUrl ? rawAcctInput : (parsed.accountId || rawAcctInput);
  const customBucket = String(bm.bucketName || "").trim();
  const effectiveBucket = (parsed.bucketName && (!customBucket || customBucket === "fightcade-replays"))
    ? parsed.bucketName
    : (customBucket || parsed.bucketName || "fightcade-replays");
  bm.busy = true;
  bm.error = "";
  renderByocModal();
  try {
    const payload = {
      account_id: effectiveAcct,
      bucket_name: effectiveBucket,
      access_key_id: String(bm.accessKeyId || "").trim(),
      secret_access_key: String(bm.secretAccessKey || "").trim(),
      cap_gb: Number(bm.capGb || 9.0),
      auto_sync: Boolean(bm.autoSync),
    };
    if (bm.readAccessKeyId || bm.readSecretAccessKey) {
      payload.read_access_key_id = String(bm.readAccessKeyId || "").trim();
      payload.read_secret_access_key = String(bm.readSecretAccessKey || "").trim();
    }
    const res = await api("/api/byoc/connect", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (state.capabilities) state.capabilities.byoc = res;
    if (state.auth) state.auth.has_byoc = true;
    if (state.byocModal) {
      state.byocModal.status = res;
      state.byocModal.accountByoc = null;
      state.byocModal.busy = false;
      state.byocModal.secretAccessKey = "";
      state.byocModal.readSecretAccessKey = "";
      renderByocModal();
    }
    if (typeof renderStatusPopover === "function") renderStatusPopover();
    if (state.activeView === "matches" && typeof renderMatchList === "function") renderMatchList();
    toast("Cloud storage connected! Browser streaming enabled.");
  } catch (err) {
    if (state.byocModal) {
      state.byocModal.busy = false;
      state.byocModal.error = err.message;
      renderByocModal();
    }
    toast("Cloud storage connection failed: " + err.message);
  }
}

async function saveByocSettingsFromModal() {
  const bm = state.byocModal;
  if (!bm || bm.busy) return;
  _syncByocModalInputsToState();
  bm.busy = true;
  bm.error = "";
  renderByocModal();
  try {
    const res = await api("/api/byoc/settings", {
      method: "PATCH",
      body: JSON.stringify({
        auto_sync: Boolean(bm.autoSync),
        cap_gb: Number(bm.capGb || 9.0),
      }),
    });
    if (state.capabilities) state.capabilities.byoc = res;
    if (state.byocModal) {
      state.byocModal.status = res;
      state.byocModal.busy = false;
      renderByocModal();
    }
    if (typeof renderStatusPopover === "function") renderStatusPopover();
    toast("Mobile Replay Sync settings saved");
  } catch (err) {
    if (state.byocModal) {
      state.byocModal.busy = false;
      state.byocModal.error = err.message;
      renderByocModal();
    }
    toast("Could not save settings: " + err.message);
  }
}

async function triggerByocSyncNow(quarkId = null, btnEl = null) {
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "Syncing...";
  }
  try {
    const body = quarkId ? { quark_id: quarkId } : { limit: 5 };
    const res = await api("/api/byoc/sync", {
      method: "POST",
      body: JSON.stringify(body),
    });
    if (res.status && state.capabilities) {
      state.capabilities.byoc = res.status;
    }
    if (state.byocModal && res.status) {
      state.byocModal.status = res.status;
      renderByocModal();
    }
    toast(quarkId ? "Syncing match to your cloud storage..." : "Syncing recent matches to your cloud storage...");
    setTimeout(async () => {
      try {
        const st = await api("/api/byoc/status");
        if (state.capabilities) state.capabilities.byoc = st;
        if (state.byocModal) { state.byocModal.status = st; renderByocModal(); }
        if (typeof renderStatusPopover === "function") renderStatusPopover();
        if (state.activeView === "matches" && typeof renderMatchList === "function") renderMatchList();
      } catch (_) {}
    }, 3000);
  } catch (err) {
    toast("Sync failed: " + err.message);
  } finally {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = "☁ Sync";
    }
  }
}

async function disconnectByocFromModal() {
  const bm = state.byocModal;
  const delEl = document.getElementById("byocDeleteRemote");
  const deleteRemote = Boolean((delEl && delEl.checked) || (bm && bm.deleteRemote));
  const msg = deleteRemote
    ? "Disconnect Mobile Replay Sync and delete all synced replay files from your cloud storage? Your local PC replays and cloud notes will not be deleted."
    : "Disconnect Mobile Replay Sync? Your local PC replays and cloud notes will not be deleted.";
  if (!confirm(msg)) return;
  if (bm) { bm.deleteRemote = deleteRemote; bm.busy = true; bm.error = ""; renderByocModal(); }
  try {
    const path = deleteRemote ? "/api/byoc/config?delete_remote=1" : "/api/byoc/config";
    const res = await api(path, { method: "DELETE" });
    if (state.capabilities) state.capabilities.byoc = res;
    if (state.byocModal) {
      state.byocModal.status = res;
      state.byocModal.deleteRemote = false;
      state.byocModal.busy = false;
      renderByocModal();
    }
    if (typeof renderStatusPopover === "function") renderStatusPopover();
    if (state.activeView === "matches" && typeof renderMatchList === "function") renderMatchList();
    toast(deleteRemote ? "Disconnected cloud storage and removed synced replays." : "Disconnected cloud storage.");
  } catch (err) {
    if (state.byocModal) {
      state.byocModal.busy = false;
      state.byocModal.error = err.message;
      renderByocModal();
    }
    toast("Disconnect failed: " + err.message);
  }
}

// ---------- DIAGNOSTICS RING BUFFER & 1-CLICK BUG REPORT (OPTION B) ----------
const _diagEvents = [];
const _DIAG_EVENTS_MAX = 50;
const _diagSentFingerprints = new Set();
let _diagAutoSentCount = 0;
const _DIAG_AUTO_SESSION_CAP = 5;

function redactWebDiagText(raw) {
  let s = String(raw || "");
  s = s.replace(/([A-Za-z]:[/\\]+Users[/\\]+)[^/\\\s"'`<>|]+/gi, "$1<USER>");
  s = s.replace(/(\/(?:Users|home)\/)[^/\s"'`<>|]+/g, "$1<USER>");
  s = s.replace(/(Bearer\s+)[A-Za-z0-9._~+/=-]{6,}/gi, "$1<REDACTED>");
  s = s.replace(/\b(?:fcl|fc)_[A-Za-z0-9_-]{8,}\b/g, "<REDACTED_TOKEN>");
  s = s.replace(/([?&](?:code|token|X-Amz-Signature|X-Amz-Credential)=)[^&\s]+/gi, "$1<REDACTED>");
  s = s.replace(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, "<REDACTED_EMAIL>");
  return s;
}

function recordDiagEvent(kind, detail) {
  const cleanKind = String(kind || "event").replace(/[^a-z0-9_.-]/gi, "_").slice(0, 32);
  const cleanDetail = redactWebDiagText(detail).slice(0, 180);
  _diagEvents.push({
    t: new Date().toISOString().slice(11, 19) + "Z",
    kind: cleanKind,
    detail: cleanDetail,
  });
  if (_diagEvents.length > _DIAG_EVENTS_MAX) {
    _diagEvents.splice(0, _diagEvents.length - _DIAG_EVENTS_MAX);
  }
}

function getDiagEventsSnapshot() {
  return _diagEvents.slice(-_DIAG_EVENTS_MAX);
}

function isWebDiagnosticsEnabled() {
  if (typeof isLocalWorkbenchActive === "function" && isLocalWorkbenchActive()) {
    if (state.capabilities && typeof state.capabilities.send_diagnostics === "boolean") {
      return state.capabilities.send_diagnostics;
    }
  }
  try {
    return localStorage.getItem("fc_send_diagnostics") !== "0";
  } catch (_) {
    return true;
  }
}

async function setDiagnosticsEnabled(enabled) {
  const flag = Boolean(enabled);
  try {
    localStorage.setItem("fc_send_diagnostics", flag ? "1" : "0");
  } catch (_) {}
  if (state.capabilities) {
    state.capabilities.send_diagnostics = flag;
  }
  if (typeof isLocalWorkbenchActive === "function" && isLocalWorkbenchActive()) {
    try {
      const res = await api("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ send_diagnostics: flag }),
      });
      if (state.capabilities && typeof res.send_diagnostics === "boolean") {
        state.capabilities.send_diagnostics = res.send_diagnostics;
      }
    } catch (err) {
      toast("Could not save diagnostic preference: " + err.message);
      return;
    }
  }
  if (typeof renderStatusPopover === "function") renderStatusPopover();
  toast(flag ? "Automatic error reports enabled." : "Automatic error reports disabled.");
}

function _buildWebDiagnosticEnvelope(eventKind, { userNote = "", detail = null, source = "web" } = {}) {
  const cleanKind = String(eventKind || "js_error").replace(/[^a-z0-9_.-]/gi, "_").slice(0, 64);
  const cleanSource = ["web", "manual", "companion", "fbneo"].includes(source) ? source : "web";
  const fpSeed = `${cleanSource}:${cleanKind}:${redactWebDiagText(detail && (detail.message || detail.path) ? `${detail.path || ""}|${detail.message || ""}` : state.activeView || "app").slice(0, 100)}`;
  const ua = (typeof navigator !== "undefined" && navigator.userAgent) ? redactWebDiagText(navigator.userAgent).slice(0, 150) : "web";
  return {
    source: cleanSource,
    event_kind: cleanKind,
    app_version: "web",
    os_info: ua,
    fingerprint: fpSeed.slice(0, 120),
    user_note: redactWebDiagText(userNote).trim().slice(0, 500),
    payload: {
      mode: isHostedMode() ? (isCompanionBound() ? "hosted_bound" : "hosted_web") : "local_companion",
      view: String(state.activeView || "home"),
      mobile: typeof isMobileDevice === "function" ? Boolean(isMobileDevice()) : false,
      detail: detail ? JSON.parse(redactWebDiagText(JSON.stringify(detail))) : null,
      web_events: getDiagEventsSnapshot(),
    },
  };
}

function sendAutoWebDiagnostic(eventKind, detailObj = {}) {
  if (!isWebDiagnosticsEnabled()) return;
  if (_diagAutoSentCount >= _DIAG_AUTO_SESSION_CAP) return;
  const envelope = _buildWebDiagnosticEnvelope(eventKind, { detail: detailObj, source: "web" });
  if (_diagSentFingerprints.has(envelope.fingerprint)) return;
  _diagSentFingerprints.add(envelope.fingerprint);
  _diagAutoSentCount += 1;

  const targetUrl = isHostedMode()
    ? "/api/diagnostics"
    : `${String((state.capabilities && state.capabilities.cloud_base_url) || "https://fightcadelab.com").replace(/\/+$/, "")}/api/diagnostics`;
  try {
    fetch(targetUrl, {
      method: "POST",
      credentials: isHostedMode() ? "same-origin" : "omit",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(envelope),
    }).catch(() => {});
  } catch (_) {}
}

function openBugReportModal() {
  const modal = document.getElementById("bugReportModal");
  if (!modal) return;
  const noteInp = document.getElementById("bugReportNoteInput");
  const prevWrap = document.getElementById("bugReportPreviewWrap");
  const prevPre = document.getElementById("bugReportPreviewPre");
  const prevBtn = document.getElementById("btnBugPreviewToggle");
  const errEl = document.getElementById("bugReportError");
  if (noteInp) noteInp.value = "";
  if (prevWrap) prevWrap.classList.add("hidden");
  if (prevPre) prevPre.textContent = "";
  if (prevBtn) {
    prevBtn.setAttribute("aria-expanded", "false");
    prevBtn.textContent = "▸ Preview redacted payload";
  }
  if (errEl) {
    errEl.textContent = "";
    errEl.classList.add("hidden");
  }
  modal.classList.remove("hidden");
  if (typeof pushModalHistory === "function") pushModalHistory("bug_report");
  if (noteInp) setTimeout(() => { try { noteInp.focus(); } catch (_) {} }, 30);
}

function closeBugReportModal(opts = {}) {
  const modal = document.getElementById("bugReportModal");
  if (modal) modal.classList.add("hidden");
  const noteInp = document.getElementById("bugReportNoteInput");
  const prevPre = document.getElementById("bugReportPreviewPre");
  if (noteInp) noteInp.value = "";
  if (prevPre) prevPre.textContent = "";
  if (!opts.fromPopstate && typeof popModalHistory === "function") popModalHistory("bug_report");
}

async function toggleBugReportPreview() {
  const prevWrap = document.getElementById("bugReportPreviewWrap");
  const prevPre = document.getElementById("bugReportPreviewPre");
  const prevBtn = document.getElementById("btnBugPreviewToggle");
  if (!prevWrap || !prevPre) return;
  const opening = prevWrap.classList.contains("hidden");
  if (!opening) {
    prevWrap.classList.add("hidden");
    if (prevBtn) {
      prevBtn.setAttribute("aria-expanded", "false");
      prevBtn.textContent = "▸ Preview redacted payload";
    }
    return;
  }
  prevWrap.classList.remove("hidden");
  if (prevBtn) {
    prevBtn.setAttribute("aria-expanded", "true");
    prevBtn.textContent = "▾ Preview redacted payload";
  }
  prevPre.textContent = "Loading redacted preview...";
  const noteText = (document.getElementById("bugReportNoteInput")?.value || "").trim();
  try {
    if (isLocalWorkbenchActive()) {
      try {
        const res = await api("/api/diagnostics/preview");
        const bundle = res && res.bundle ? { ...res.bundle } : {};
        bundle.user_note = redactWebDiagText(noteText).slice(0, 500);
        if (bundle.payload && typeof bundle.payload === "object") {
          bundle.payload = { ...bundle.payload, web_events: getDiagEventsSnapshot() };
        }
        prevPre.textContent = JSON.stringify(bundle, null, 2);
      } catch (localErr) {
        if (localErr && localErr.status === 404) {
          const env = _buildWebDiagnosticEnvelope("manual_bug_report", { userNote: noteText, source: "manual" });
          env.payload.companion_diagnostics_endpoint = "unavailable";
          prevPre.textContent = JSON.stringify(env, null, 2);
        } else {
          throw localErr;
        }
      }
    } else {
      const env = _buildWebDiagnosticEnvelope("manual_bug_report", { userNote: noteText, source: "manual" });
      prevPre.textContent = JSON.stringify(env, null, 2);
    }
  } catch (err) {
    prevPre.textContent = "Could not load preview: " + (err && err.message ? err.message : String(err));
  }
}

async function submitBugReport() {
  const btn = document.getElementById("btnSendBugReport");
  const errEl = document.getElementById("bugReportError");
  const noteText = (document.getElementById("bugReportNoteInput")?.value || "").trim().slice(0, 500);
  if (errEl) {
    errEl.textContent = "";
    errEl.classList.add("hidden");
  }
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Sending...";
  }
  try {
    let res;
    if (isLocalWorkbenchActive()) {
      try {
        res = await api("/api/diagnostics/send", {
          method: "POST",
          body: JSON.stringify({
            user_note: noteText,
            web_events: getDiagEventsSnapshot(),
          }),
        });
      } catch (localErr) {
        if (localErr && localErr.status === 404) {
          const env = _buildWebDiagnosticEnvelope("manual_bug_report", { userNote: noteText, source: "manual" });
          env.payload.companion_diagnostics_endpoint = "unavailable";
          res = await api("/api/diagnostics", {
            cloudOnly: true,
            method: "POST",
            body: JSON.stringify(env),
          });
        } else {
          throw localErr;
        }
      }
    } else {
      const env = _buildWebDiagnosticEnvelope("manual_bug_report", { userNote: noteText, source: "manual" });
      res = await api("/api/diagnostics", {
        cloudOnly: true,
        method: "POST",
        body: JSON.stringify(env),
      });
    }
    const rid = (res && res.report_id) ? String(res.report_id) : "sent";
    closeBugReportModal();
    toast(`Bug report sent (ID: ${rid})`);
  } catch (err) {
    if (errEl) {
      errEl.textContent = "Could not send report: " + (err && err.message ? err.message : String(err));
      errEl.classList.remove("hidden");
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Send Report";
    }
  }
}

// ---------- THEME (LIGHT / DARK) ----------
function isLightTheme() {
  return document.documentElement.getAttribute("data-theme") === "light";
}

function syncThemeUi() {
  const light = isLightTheme();
  const btn = document.getElementById("btnThemeToggle");
  if (btn) {
    btn.textContent = light ? "🌙" : "☀️";
    btn.title = light ? "Switch to dark mode" : "Switch to light mode";
  }
  const meta = document.getElementById("metaThemeColor");
  if (meta) meta.setAttribute("content", light ? "#f1f5f9" : "#0b0f19");
}

function toggleTheme() {
  const next = isLightTheme() ? "dark" : "light";
  if (next === "light") {
    document.documentElement.setAttribute("data-theme", "light");
  } else {
    document.documentElement.removeAttribute("data-theme");
  }
  try { localStorage.setItem("fc_theme", next); } catch (_) {}
  syncThemeUi();
  if (typeof curRound === "function" && curRound()) {
    updateHudAndTimeline();
  }
}
