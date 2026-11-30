/* Full Match History Catalog (#matches) */

function setFilter(f) {
  state.filter = f;
  document.querySelectorAll("#filterChips .chip").forEach(c => c.classList.toggle("active", c.dataset.filter === f));
  loadMatches();
}

function onCharFilterChange() {
  state.selfCharFilter = document.getElementById("selfCharFilter").value || "";
  state.oppCharFilter = document.getElementById("oppCharFilter").value || "";
  loadMatches();
}

function clearCharFilters() {
  state.selfCharFilter = "";
  state.oppCharFilter = "";
  loadMatches();
}

function toggleCharTagFilter(side, charName) {
  if (side === "self") state.selfCharFilter = (state.selfCharFilter === charName) ? "" : charName;
  else state.oppCharFilter = (state.oppCharFilter === charName) ? "" : charName;
  loadMatches();
}

function isRemoteLookupEnabled() {
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  if (localWorkbench) return false;
  const hasCompanion = Boolean(
    (state.auth && state.auth.has_companion) ||
    (state.auth && state.auth.user && state.auth.user.has_companion)
  );
  return Boolean(state.auth && state.auth.authenticated && state.hostedByocConnected && hasCompanion);
}

function _effectiveDefaultUser() {
  if (isRemoteLookupEnabled()) {
    return String(
      state.remoteDefaultUsername ||
      (state.remoteCatalog && state.remoteCatalog.default_username) ||
      (state.auth && state.auth.user && state.auth.user.fightcade_username) ||
      DEFAULT_USER ||
      ""
    ).trim();
  }
  return String((state.capabilities && state.capabilities.owner) || DEFAULT_USER || "").trim();
}

function syncUserControls() {
  const btnMe = document.getElementById("btnResetUser");
  if (btnMe) {
    const defUser = _effectiveDefaultUser();
    const curUser = isRemoteLookupEnabled()
      ? String(state.remoteLookupUsername || (state.remoteCatalog && state.remoteCatalog.username) || state.username || "").trim()
      : String(state.username || "").trim();
    const isOther = Boolean(curUser && defUser && curUser.toLowerCase() !== defUser.toLowerCase());
    btnMe.classList.toggle("hidden", !isOther);
    btnMe.textContent = isOther ? `← ${defUser}` : "Me";
  }
}

function resetToDefaultUser() {
  const defUser = _effectiveDefaultUser();
  const userEl = document.getElementById("usernameInput");
  if (userEl) userEl.value = defUser;
  if (isRemoteLookupEnabled()) {
    state.remoteLookupUsername = defUser;
  }
  state.selfCharFilter = "";
  state.oppCharFilter = "";
  loadMatches();
}

function selectRemoteLookupUser(uname) {
  const clean = String(uname || "").trim();
  if (!clean) return;
  const userEl = document.getElementById("usernameInput");
  if (userEl) userEl.value = clean;
  state.remoteLookupUsername = clean;
  state.username = clean;
  state.filter = "all";
  state.selfCharFilter = "";
  state.oppCharFilter = "";
  document.querySelectorAll("#filterChips .chip").forEach(c => c.classList.toggle("active", c.dataset.filter === "all"));
  loadMatches();
}

function renderCharFilterControls() {
  const row = document.getElementById("charFilterRow");
  if (!row) return;
  const selfList = (state.availableChars && state.availableChars.self) || [];
  const oppList = (state.availableChars && state.availableChars.opp) || [];
  if (!selfList.length && !oppList.length) {
    row.classList.add("hidden");
    return;
  }
  row.classList.remove("hidden");
  const selfSel = document.getElementById("selfCharFilter");
  const oppSel = document.getElementById("oppCharFilter");
  const defUser = _effectiveDefaultUser();
  const curUser = isRemoteLookupEnabled()
    ? String(state.remoteLookupUsername || (state.remoteCatalog && state.remoteCatalog.username) || state.username || "").trim()
    : String(state.username || "").trim();
  const isOther = Boolean(curUser && defUser && curUser.toLowerCase() !== defUser.toLowerCase());
  const selfPrefix = isOther ? curUser : "You";
  selfSel.innerHTML = `<option value="">${esc(selfPrefix)}: Any</option>` + selfList.map(c =>
    `<option value="${esc(c)}" ${c === state.selfCharFilter ? "selected" : ""}>${esc(selfPrefix)}: ${esc(c)}</option>`
  ).join("");
  oppSel.innerHTML = `<option value="">Opp: Any</option>` + oppList.map(c =>
    `<option value="${esc(c)}" ${c === state.oppCharFilter ? "selected" : ""}>vs ${esc(c)}</option>`
  ).join("");
  document.getElementById("btnClearCharFilter").classList.toggle("hidden", !(state.selfCharFilter || state.oppCharFilter));
}

function renderHostedByocFunnel(isSignedIn) {
  const host = document.getElementById("matchList");
  if (!host) return;
  const releasesHref = esc(safeHref(typeof getCompanionReleasesUrl === "function" ? getCompanionReleasesUrl() : `${GITHUB_REPO_URL}/releases`));
  const mobile = typeof isMobileDevice === "function" ? isMobileDevice() : false;
  const hasCompanion = Boolean(
    (state.auth && state.auth.has_companion) ||
    (state.auth && state.auth.user && state.auth.user.has_companion) ||
    (state.homeData && state.homeData.has_companion)
  );
  const linkState = typeof getCompanionLinkState === "function"
    ? getCompanionLinkState()
    : (!isSignedIn ? (mobile ? "mobile_cloud" : "signed_out") : (mobile ? "mobile_cloud" : (hasCompanion ? "offline_linked" : "offline_new")));
  const displayName = (state.auth && state.auth.user && state.auth.user.discord_username) || "this account";

  if (!isSignedIn) {
    if (mobile) {
      host.innerHTML = `
        <div class="card byoc-funnel-card">
          <div class="hero-eyebrow"><span class="dot"></span><span>MOBILE REPLAY SYNC</span></div>
          <h2 class="byoc-funnel-title">Looking for your replays?</h2>
          <p class="byoc-funnel-copy">
            Sign in with Discord to view your synced matches. To keep Fightcade Lab free, full 60fps replays are rendered on your Windows PC and streamed from your own free cloud storage.
          </p>
          <div class="row" style="gap:8px; margin-top:14px;">
            <a class="btn-link primary sm" href="/api/auth/discord/start?next=%2F%23matches">Sign in with Discord</a>
            <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
          </div>
        </div>
      `;
      return;
    }

    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>DESKTOP COMPANION</span></div>
        <h2 class="byoc-funnel-title">Review full matches locally on your PC</h2>
        <p class="byoc-funnel-copy">
          Full 60fps sets stay on your computer by default, with zero cloud storage required on desktop. Sign in with Discord and install the free Windows Companion to get started.
        </p>
        <div class="row" style="gap:8px; margin-top:14px;">
          <a class="btn-link primary sm" href="/api/auth/discord/start?next=%2F%23matches">Sign in with Discord</a>
          <a class="btn-link sm" href="${releasesHref}" target="_blank" rel="noopener">Download Windows Companion →</a>
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
      </div>
    `;
    return;
  }

  if (linkState === "mobile_cloud" || mobile) {
    if (hasCompanion) {
      host.innerHTML = `
        <div class="card byoc-funnel-card">
          <div class="hero-eyebrow"><span class="dot"></span><span>MOBILE REPLAY SYNC</span></div>
          <h2 class="byoc-funnel-title">Looking for your replays?</h2>
          <p class="byoc-funnel-copy">
            To keep Fightcade Lab free, full 60fps replays stay on your PC by default. Open fightcadelab.com on your Windows PC, click the top-right status pill (Watching), and open Mobile Replay Sync to link your free cloud storage.
          </p>
          <ul class="byoc-steps" style="list-style:none; padding-left:0;">
            <li>✓ Windows Companion linked on your PC</li>
            <li>○ Open fightcadelab.com on your PC -&gt; top-right status pill (Watching) -&gt; Mobile Replay Sync -&gt; Set up</li>
          </ul>
          <div class="row" style="gap:8px; margin-top:14px;">
            <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
          </div>
        </div>
      `;
      return;
    }

    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>MOBILE REPLAY SYNC</span></div>
        <h2 class="byoc-funnel-title">Looking for your replays?</h2>
        <p class="byoc-funnel-copy">
          To keep Fightcade Lab free, Fightcade replays are rendered on your Windows PC and streamed from your own free cloud storage.
        </p>
        <ol class="byoc-steps">
          <li>On your Windows PC, open <strong>fightcadelab.com</strong> to install and connect the Windows Companion.</li>
          <li>Click the top-right status pill (<strong>Watching</strong>), open <strong>Mobile Replay Sync</strong>, and click <strong>Set up</strong>.</li>
        </ol>
        <div class="row" style="gap:8px; margin-top:14px;">
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
      </div>
    `;
    return;
  }

  if (linkState === "outdated") {
    const rangeTxt = typeof formatCompanionUpdateRange === "function" ? formatCompanionUpdateRange() : "";
    const ctaText = rangeTxt ? `Update Windows Companion (${rangeTxt}) →` : "Update Windows Companion →";
    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>COMPANION UPDATE REQUIRED</span></div>
        <h2 class="byoc-funnel-title">Update your Fightcade Lab Companion</h2>
        <p class="byoc-funnel-copy">
          Your installed Windows Companion${state.companionVersion ? ` (v${esc(state.companionVersion)})` : ""} is too old for this version of Fightcade Lab. Install the latest version to reconnect your local matches and Replay Takeover.
        </p>
        <div class="row" style="gap:8px; margin-top:14px;">
          <a class="btn-link primary sm" href="${releasesHref}" target="_blank" rel="noopener">${esc(ctaText)}</a>
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
      </div>
    `;
    return;
  }

  const uriFallback = state.companionUriRegistered === false
    ? ` If the button doesn't open, right-click the Fightcade Lab tray icon and choose Pair Browser.`
    : "";

  if (linkState === "mismatch") {
    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>ACCOUNT MISMATCH</span></div>
        <h2 class="byoc-funnel-title">Reconnect Companion for ${esc(displayName)}</h2>
        <p class="byoc-funnel-copy">
          Your local Fightcade Lab Companion is currently signed into a different account. Reconnect once to switch it to ${esc(displayName)} and view your local matches here.
        </p>
        <div class="row" style="gap:8px; margin-top:14px;">
          <a class="btn-link primary sm" href="fightcadelab://pair">Reconnect Companion for ${esc(displayName)}</a>
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
        <div style="font-size:11.5px; color:var(--muted); margin-top:10px;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.${uriFallback}</div>
      </div>
    `;
    return;
  }

  if (linkState === "stale_token") {
    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>RECONNECT NEEDED</span></div>
        <h2 class="byoc-funnel-title">Reconnect your Fightcade Lab Companion</h2>
        <p class="byoc-funnel-copy">
          Your Companion pairing expired or was rotated. Reconnect once to restore your local matches, Replay Studio, and Takeover here.
        </p>
        <div class="row" style="gap:8px; margin-top:14px;">
          <a class="btn-link primary sm" href="fightcadelab://pair">Reconnect Companion</a>
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
        <div style="font-size:11.5px; color:var(--muted); margin-top:10px;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.${uriFallback}</div>
      </div>
    `;
    return;
  }

  if (linkState === "reachable_unbound") {
    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>DESKTOP COMPANION READY</span></div>
        <h2 class="byoc-funnel-title">Connect your Fightcade Lab Companion</h2>
        <p class="byoc-funnel-copy">
          Fightcade Lab Companion is running on this PC. Connect once to unlock local 60fps matches, Replay Studio, and 1-click Replay Takeover right here.
        </p>
        <div class="row" style="gap:8px; margin-top:14px;">
          <a class="btn-link primary sm" href="fightcadelab://pair">Connect Companion</a>
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
        <div style="font-size:11.5px; color:var(--muted); margin-top:10px;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.${uriFallback}</div>
      </div>
    `;
    return;
  }

  if (linkState === "offline_linked" || hasCompanion) {
    host.innerHTML = `
      <div class="card byoc-funnel-card">
        <div class="hero-eyebrow"><span class="dot"></span><span>DESKTOP COMPANION OFFLINE</span></div>
        <h2 class="byoc-funnel-title">Start your Fightcade Lab Companion</h2>
        <p class="byoc-funnel-copy">
          Your account already has a linked Companion. Open it from your Windows system tray or Start Menu to view your local matches here, with zero cloud storage required on desktop.
        </p>
        <div class="row" style="gap:8px; margin-top:14px;">
          <a class="btn-link primary sm" href="fightcadelab://pair">Connect Companion</a>
          <a class="btn-link sm" href="${releasesHref}" target="_blank" rel="noopener">Need to reinstall?</a>
          <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
        </div>
        <div style="font-size:11.5px; color:var(--muted); margin-top:10px;">Already running in your tray? Make sure your browser allowed local device access for fightcadelab.com (Brave users: allow Shields for this site).${uriFallback}</div>
        <div style="font-size:12px; color:var(--muted); margin-top:12px;">
          Want to watch full replays on your phone too? Once connected, click the top-right status pill (<strong>Watching</strong>), open <strong>Mobile Replay Sync</strong>, and click <strong>Set up</strong>.
        </div>
      </div>
    `;
    return;
  }

  host.innerHTML = `
    <div class="card byoc-funnel-card">
      <div class="hero-eyebrow"><span class="dot"></span><span>DESKTOP COMPANION</span></div>
      <h2 class="byoc-funnel-title">Review full matches locally on your PC</h2>
      <p class="byoc-funnel-copy">
        Full 60fps sets stay on your computer by default, with zero cloud storage required on desktop. Install the free Windows Companion to get started.
      </p>
      <div class="row" style="gap:8px; margin-top:14px;">
        <a class="btn-link primary sm" href="${releasesHref}" target="_blank" rel="noopener">Download Windows Companion →</a>
        <button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>
      </div>
    </div>
  `;
}

const _ACTIVE_REMOTE_STATUSES = new Set(["queued", "claimed", "running"]);
const _prevRemoteJobStatuses = new Map();
const _prevRemoteSyncedRounds = new Map();
let _remotePollInFlight = false;

function _hasActiveRemoteJobs() {
  return Array.isArray(state.remoteJobs) && state.remoteJobs.some(j => j && _ACTIVE_REMOTE_STATUSES.has(String(j.status || "").toLowerCase()));
}

function _upsertRemoteJobInState(job) {
  if (!job || !job.id) return;
  if (!Array.isArray(state.remoteJobs)) state.remoteJobs = [];
  const idx = state.remoteJobs.findIndex(j => j && j.id === job.id);
  if (idx >= 0) state.remoteJobs[idx] = job;
  else state.remoteJobs.unshift(job);
  _prevRemoteJobStatuses.set(job.id, String(job.status || "queued").toLowerCase());
  _prevRemoteSyncedRounds.set(job.id, Number((job.result && job.result.synced_rounds) || 0));
}

function stopRemoteJobPolling() {
  if (state.remotePollTimer) {
    try { clearInterval(state.remotePollTimer); } catch (_) {}
    state.remotePollTimer = null;
  }
}

function startRemoteJobPolling() {
  if (state.remotePollTimer) return;
  if (typeof document !== "undefined" && document.hidden) return;
  if (!_hasActiveRemoteJobs()) return;
  state.remotePollTimer = setInterval(() => {
    pollRemoteJobs();
  }, 5000);
}

function resumeRemoteJobPollingIfNeeded() {
  if (!isRemoteLookupEnabled()) {
    stopRemoteJobPolling();
    return;
  }
  if (_hasActiveRemoteJobs()) {
    pollRemoteJobs();
    startRemoteJobPolling();
  }
}

async function pollRemoteJobs() {
  if (_remotePollInFlight) return;
  if (typeof document !== "undefined" && document.hidden) {
    stopRemoteJobPolling();
    return;
  }
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  if (localWorkbench || !(state.auth && state.auth.authenticated)) {
    stopRemoteJobPolling();
    return;
  }
  if (state.activeView !== "matches" && state.activeView !== "home") {
    if (!_hasActiveRemoteJobs()) stopRemoteJobPolling();
    return;
  }

  _remotePollInFlight = true;
  try {
    const res = await api("/api/remote-jobs", { cloudOnly: true });
    const jobs = Array.isArray(res && res.jobs) ? res.jobs : [];
    state.remoteJobs = jobs;
    if (typeof res.companion_online === "boolean") state.remoteCompanionOnline = res.companion_online;
    if ("companion_last_seen" in res) state.remoteCompanionLastSeen = res.companion_last_seen || null;

    let completedRefresh = null;
    let completedMatch = null;
    let failedJob = null;
    let round1JustReady = null;

    for (const j of jobs) {
      if (!j || !j.id) continue;
      const curSt = String(j.status || "").toLowerCase();
      const prevSt = _prevRemoteJobStatuses.get(j.id);
      const curSynced = Number((j.result && j.result.synced_rounds) || 0);
      const prevSynced = _prevRemoteSyncedRounds.has(j.id) ? _prevRemoteSyncedRounds.get(j.id) : 0;
      if (j.kind === "process_match" && _ACTIVE_REMOTE_STATUSES.has(curSt) && prevSynced === 0 && curSynced >= 1) {
        round1JustReady = j;
      }
      if (prevSt && _ACTIVE_REMOTE_STATUSES.has(prevSt) && curSt === "done") {
        if (j.kind === "refresh_history") completedRefresh = j;
        else completedMatch = j;
      } else if (prevSt && _ACTIVE_REMOTE_STATUSES.has(prevSt) && curSt === "error") {
        failedJob = j;
      }
      _prevRemoteJobStatuses.set(j.id, curSt);
      _prevRemoteSyncedRounds.set(j.id, curSynced);
    }

    if (completedRefresh) {
      const uname = completedRefresh.target_username || state.remoteLookupUsername || "";
      toast(uname ? `Matches updated for ${uname}` : "Matches updated", { variant: "emerald" });
      if (state.activeView === "matches") await loadMatches();
    } else if (completedMatch) {
      toast("Match ready to watch!", { variant: "emerald" });
      if (state.activeView === "matches") await loadMatches();
      else if (state.activeView === "home" && typeof loadHomeWorkbench === "function") await loadHomeWorkbench();
    } else if (failedJob) {
      const errMsg = failedJob.error_message || "Unknown error";
      toast(`PC processing failed: ${errMsg}`);
      if (state.activeView === "matches") renderMatchList();
    } else if (round1JustReady) {
      toast("Round 1 ready to watch! Tap Open in Studio.", { variant: "emerald" });
      if (state.activeView === "matches") renderMatchList();
    } else if (state.activeView === "matches") {
      renderMatchList();
    }

    if (_hasActiveRemoteJobs()) {
      startRemoteJobPolling();
    } else {
      stopRemoteJobPolling();
    }
  } catch (_) {
    // Non-fatal; retry on next tick
  } finally {
    _remotePollInFlight = false;
  }
}

function _syncMatchesFilterChrome(hostedConnected, remoteEnabled = false) {
  const filterCard = document.getElementById("matchesFilterCard")
    || (typeof document !== "undefined" && document.querySelector ? document.querySelector("#viewMatches > .card") : null);
  const userRow = document.getElementById("matchesUsernameRow");
  const refreshRow = document.getElementById("matchesRefreshRow");
  const hideLocalChrome = Boolean(hostedConnected) && !Boolean(remoteEnabled);
  if (filterCard) filterCard.classList.remove("hidden");
  if (userRow) userRow.classList.toggle("hidden", hideLocalChrome);
  if (refreshRow) refreshRow.classList.toggle("hidden", hideLocalChrome);
  if (typeof document !== "undefined" && document.querySelectorAll) {
    document.querySelectorAll("#filterChips .chip").forEach(chip => {
      const f = chip.dataset && chip.dataset.filter;
      if (f === "ready" || f === "unprocessed") {
        chip.classList.toggle("hidden", hideLocalChrome);
      }
    });
  }
}

function _filterAndCountRemoteMatches(rawMatches) {
  const list = Array.isArray(rawMatches) ? rawMatches : [];
  const selfCharsSet = new Set();
  const oppCharsSet = new Set();
  let readyCount = 0;
  let unprocCount = 0;
  let withNotesCount = 0;

  for (const m of list) {
    const isReady = Boolean(m.byoc_synced || m.status === "ready");
    if (isReady) readyCount += 1;
    else unprocCount += 1;
    if (Number(m.notes_count || 0) > 0 || Boolean(m.set_note_preview)) {
      withNotesCount += 1;
    }
    const sc = Array.isArray(m.self_chars) && m.self_chars.length ? m.self_chars : (m.self_char_name ? [m.self_char_name] : []);
    const oc = Array.isArray(m.opp_chars) && m.opp_chars.length ? m.opp_chars : (m.opp_char_name ? [m.opp_char_name] : []);
    for (const ch of sc) if (ch && ch !== "?") selfCharsSet.add(ch);
    for (const ch of oc) if (ch && ch !== "?") oppCharsSet.add(ch);
  }

  const f = state.filter || "all";
  const scFilter = state.selfCharFilter || "";
  const ocFilter = state.oppCharFilter || "";
  const filtered = list.filter(m => {
    const isReady = Boolean(m.byoc_synced || m.status === "ready");
    if (f === "ready" && !isReady) return false;
    if (f === "unprocessed" && isReady) return false;
    if (f === "notes" && Number(m.notes_count || 0) <= 0 && !m.set_note_preview) return false;
    const sc = Array.isArray(m.self_chars) && m.self_chars.length ? m.self_chars : (m.self_char_name ? [m.self_char_name] : []);
    const oc = Array.isArray(m.opp_chars) && m.opp_chars.length ? m.opp_chars : (m.opp_char_name ? [m.opp_char_name] : []);
    if (scFilter && !sc.includes(scFilter)) return false;
    if (ocFilter && !oc.includes(ocFilter)) return false;
    return true;
  });

  return {
    filtered,
    counts: {
      total: list.length,
      ready: readyCount,
      unprocessed: unprocCount,
      with_notes: withNotesCount,
    },
    availableChars: {
      self: [...selfCharsSet].sort((a, b) => a.localeCompare(b)),
      opp: [...oppCharsSet].sort((a, b) => a.localeCompare(b)),
    },
  };
}

async function loadMatches() {
  const filterCard = document.getElementById("matchesFilterCard")
    || (typeof document !== "undefined" && document.querySelector ? document.querySelector("#viewMatches > .card") : null);
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();

  if (!localWorkbench) {
    if (!state.auth.authenticated) {
      if (filterCard) filterCard.classList.add("hidden");
      state.matches = [];
      state.counts = {};
      state.hostedByocConnected = false;
      stopRemoteJobPolling();
      renderHostedByocFunnel(false);
      return;
    }

    try {
      const params = new URLSearchParams({ filter: state.filter === "unprocessed" ? "all" : state.filter });
      if (state.selfCharFilter) params.set("self_char", state.selfCharFilter);
      if (state.oppCharFilter) params.set("opp_char", state.oppCharFilter);
      const data = await api(`/api/matches?${params.toString()}`, { cloudOnly: true });
      state.hostedByocConnected = Boolean(data.byoc_connected);
      state.hostedByocUsedBytes = Number(data.byoc_used_bytes || 0);
      state.hostedByocCapGb = Number(data.byoc_cap_gb || 9.0);
      if (typeof data.has_companion === "boolean" && state.auth) {
        state.auth.has_companion = data.has_companion;
      }
      if (typeof data.companion_online === "boolean") {
        state.remoteCompanionOnline = data.companion_online;
      }
      if ("companion_last_seen" in data) {
        state.remoteCompanionLastSeen = data.companion_last_seen || null;
      }
      if (data.default_remote_username) {
        state.remoteDefaultUsername = String(data.default_remote_username);
      }
      if (data.byoc_bucket_name) state.hostedByocBucket = String(data.byoc_bucket_name);

      if (!state.hostedByocConnected && !(data.matches || []).length) {
        state.matches = [];
        state.counts = {};
        stopRemoteJobPolling();
        if (filterCard) filterCard.classList.add("hidden");
        renderHostedByocFunnel(true);
        return;
      }

      if (isRemoteLookupEnabled()) {
        const lookupParam = state.remoteLookupUsername
          ? `?username=${encodeURIComponent(state.remoteLookupUsername)}`
          : "";
        const [catData, jobsData] = await Promise.all([
          api(`/api/remote-catalog${lookupParam}`, { cloudOnly: true }).catch(() => null),
          api("/api/remote-jobs", { cloudOnly: true }).catch(() => null),
        ]);

        if (jobsData && Array.isArray(jobsData.jobs)) {
          state.remoteJobs = jobsData.jobs;
          for (const j of jobsData.jobs) {
            if (j && j.id) {
              _prevRemoteJobStatuses.set(j.id, String(j.status || "").toLowerCase());
              _prevRemoteSyncedRounds.set(j.id, Number((j.result && j.result.synced_rounds) || 0));
            }
          }
          if (typeof jobsData.companion_online === "boolean") state.remoteCompanionOnline = jobsData.companion_online;
          if ("companion_last_seen" in jobsData) state.remoteCompanionLastSeen = jobsData.companion_last_seen || null;
        }

        if (catData && catData.ok) {
          state.remoteCatalog = catData;
          if (catData.default_username) state.remoteDefaultUsername = String(catData.default_username);
          if (typeof catData.companion_online === "boolean") state.remoteCompanionOnline = catData.companion_online;
          if ("companion_last_seen" in catData) state.remoteCompanionLastSeen = catData.companion_last_seen || null;
          const activeUser = String(state.remoteLookupUsername || catData.username || state.remoteDefaultUsername || "").trim();
          state.username = activeUser;
          const userEl = document.getElementById("usernameInput");
          if (userEl && activeUser) userEl.value = activeUser;

          let combined = Array.isArray(catData.matches) ? [...catData.matches] : [];
          const viewingDefault = !state.remoteLookupUsername ||
            (state.remoteDefaultUsername && state.remoteLookupUsername.toLowerCase() === state.remoteDefaultUsername.toLowerCase());
          if (viewingDefault && Array.isArray(data.matches) && data.matches.length) {
            const seenQids = new Set(combined.map(m => m.quark_id));
            for (const syncedM of data.matches) {
              if (syncedM && syncedM.quark_id && !seenQids.has(syncedM.quark_id)) {
                combined.push({ ...syncedM, status: "ready", local_status: "ready", byoc_synced: true });
                seenQids.add(syncedM.quark_id);
              }
            }
          }

          const { filtered, counts, availableChars } = _filterAndCountRemoteMatches(combined);
          state.matches = filtered;
          state.counts = counts;
          state.availableChars = availableChars;
          state.lastRefreshed = catData.last_refreshed || data.last_refreshed || null;
        } else {
          state.matches = data.matches || [];
          state.counts = data.counts || {};
          state.availableChars = data.available_chars || { self: [], opp: [] };
          state.lastRefreshed = data.last_refreshed || null;
        }

        _syncMatchesFilterChrome(true, true);
        syncUserControls();
        renderCharFilterControls();
        renderMatchList();
        if (_hasActiveRemoteJobs()) startRemoteJobPolling();
        else stopRemoteJobPolling();
        return;
      }

      // Read-only BYOC mode (no linked Companion)
      state.matches = data.matches || [];
      state.counts = data.counts || {};
      state.availableChars = data.available_chars || { self: [], opp: [] };
      state.lastRefreshed = data.last_refreshed || null;
      stopRemoteJobPolling();
      _syncMatchesFilterChrome(true, false);
      renderCharFilterControls();
      renderMatchList();
    } catch (err) {
      state.matches = [];
      state.counts = {};
      stopRemoteJobPolling();
      if (filterCard) filterCard.classList.add("hidden");
      renderHostedByocFunnel(true);
      toast("Failed to load matches: " + err.message);
    }
    return;
  }

  stopRemoteJobPolling();
  _syncMatchesFilterChrome(false, false);

  const userEl = document.getElementById("usernameInput");
  const prevUser = state.username || "";
  const u = ((userEl && userEl.value) || state.username || DEFAULT_USER).trim();
  const userChanged = u.toLowerCase() !== prevUser.toLowerCase();
  if (userChanged) {
    state.filter = "all";
    state.selfCharFilter = "";
    state.oppCharFilter = "";
    state.matches = [];
    state.counts = {};
    state.availableChars = { self: [], opp: [] };
    state.lastRefreshed = null;
    const listEl = document.getElementById("matchList");
    if (listEl) listEl.innerHTML = `<div class="card empty-card">Loading matches for <strong>${esc(u)}</strong>...</div>`;
  }
  state.username = u;
  syncUserControls();
  try {
    const params = new URLSearchParams({ username: u, filter: state.filter });
    if (state.selfCharFilter) params.set("self_char", state.selfCharFilter);
    if (state.oppCharFilter) params.set("opp_char", state.oppCharFilter);
    const data = await api(`/api/matches?${params.toString()}`);
    localStorage.setItem("fc_mobile_user", u);
    state.matches = data.matches || [];
    state.counts = data.counts || {};
    state.availableChars = data.available_chars || { self: [], opp: [] };
    state.lastRefreshed = data.last_refreshed;
    renderCharFilterControls();
    renderMatchList();
  } catch (err) {
    state.matches = [];
    state.counts = {};
    renderMatchList();
    toast("Failed to load matches: " + err.message);
  }
}

async function refreshFromFightcade(loadOlder = false, explicitUsername = "") {
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  const userEl = document.getElementById("usernameInput");
  const explicitClean = String(explicitUsername || "").trim();

  if (!localWorkbench) {
    if (!isRemoteLookupEnabled()) return;
    const u = (
      explicitClean ||
      (userEl && userEl.value) ||
      state.remoteLookupUsername ||
      state.remoteDefaultUsername ||
      ""
    ).trim();
    if (!u) {
      toast("Enter a Fightcade username first.");
      return;
    }
    const prevLookup = state.remoteLookupUsername || "";
    state.remoteLookupUsername = u;
    state.username = u;
    if (userEl) userEl.value = u;
    if (u.toLowerCase() !== prevLookup.toLowerCase()) {
      state.filter = "all";
      state.selfCharFilter = "";
      state.oppCharFilter = "";
      document.querySelectorAll("#filterChips .chip").forEach(c => c.classList.toggle("active", c.dataset.filter === "all"));
    }
    syncUserControls();

    const btn = document.getElementById("btnRefresh");
    if (btn) { btn.disabled = true; btn.textContent = "Queueing..."; }
    try {
      const res = await api("/api/remote-jobs", {
        method: "POST",
        cloudOnly: true,
        body: JSON.stringify({
          kind: "refresh_history",
          target_username: u,
          load_older: Boolean(loadOlder),
        }),
      });
      if (typeof res.companion_online === "boolean") state.remoteCompanionOnline = res.companion_online;
      if ("companion_last_seen" in res) state.remoteCompanionLastSeen = res.companion_last_seen || null;
      if (res.job) _upsertRemoteJobInState(res.job);
      toast(
        res.companion_online
          ? `Queued: your PC is fetching ${u}'s matches...`
          : `Queued: your PC will fetch ${u}'s matches when it comes online.`
      );
      await loadMatches();
      startRemoteJobPolling();
    } catch (err) {
      toast("Remote lookup failed: " + err.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Refresh"; }
    }
    return;
  }

  const prevUser = state.username || "";
  const u = (explicitClean || (userEl && userEl.value) || state.username || DEFAULT_USER).trim();
  if (!u) return;
  if (explicitClean) {
    state.username = u;
    try { localStorage.setItem("fc_mobile_user", u); } catch (_) {}
    if (userEl) userEl.value = u;
  }
  const userChanged = u.toLowerCase() !== prevUser.toLowerCase();
  if (userChanged) {
    state.filter = "all";
    state.selfCharFilter = "";
    state.oppCharFilter = "";
    state.matches = [];
    state.counts = {};
    state.availableChars = { self: [], opp: [] };
    state.lastRefreshed = null;
    state.username = u;
    if (userEl) userEl.value = u;
    syncUserControls();
    const listEl = document.getElementById("matchList");
    if (listEl) listEl.innerHTML = `<div class="card empty-card">Syncing Fightcade history for <strong>${esc(u)}</strong>...</div>`;
  }
  const btn = document.getElementById("btnRefresh");
  if (btn) { btn.disabled = true; btn.textContent = loadOlder ? "Loading..." : "Syncing..."; }
  try {
    const res = await api("/api/matches/refresh", {
      method: "POST",
      body: JSON.stringify({ username: u, load_older: loadOlder }),
    });
    const fetched = Number(res.fetched || 0);
    const total = Number(res.total || 0);
    if (fetched === 0 && total === 0) {
      toast(`No 3rd Strike matches found on Fightcade for ${u}.`);
    } else if (fetched === 0 && total > 0) {
      toast(`Up to date (${total} cached matches for ${u})`);
    } else {
      toast(`Synced ${fetched} matches (+${res.added || 0} new)`);
    }
    await loadMatches();
  } catch (err) {
    if (userChanged) renderMatchList();
    toast("Sync failed: " + err.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Refresh"; }
  }
}

async function requestRemoteMatchJob(qid, perspective, kind = "process_match") {
  if (!isRemoteLookupEnabled()) return;
  const effKind = kind === "sync_byoc" ? "sync_byoc" : "process_match";
  const targetUser = String(state.remoteLookupUsername || state.remoteDefaultUsername || "").trim();
  try {
    const res = await api("/api/remote-jobs", {
      method: "POST",
      cloudOnly: true,
      body: JSON.stringify({
        kind: effKind,
        quark_id: qid,
        perspective: Number(perspective) === 2 ? 2 : 1,
        target_username: targetUser,
      }),
    });
    if (typeof res.companion_online === "boolean") state.remoteCompanionOnline = res.companion_online;
    if ("companion_last_seen" in res) state.remoteCompanionLastSeen = res.companion_last_seen || null;
    if (res.job) _upsertRemoteJobInState(res.job);
    if (effKind === "sync_byoc") {
      toast(
        res.companion_online
          ? "Queued: your PC is uploading this match to cloud storage..."
          : "Queued: your PC will upload this match when it comes online."
      );
    } else {
      toast(
        res.companion_online
          ? "Queued: your PC is processing and uploading this match..."
          : "Queued: your PC will process this match when it comes online."
      );
    }
    renderMatchList();
    startRemoteJobPolling();
  } catch (err) {
    toast("Remote request failed: " + err.message);
  }
}

async function processMatch(qid, perspective) {
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  if (!localWorkbench && isRemoteLookupEnabled()) {
    return requestRemoteMatchJob(qid, perspective, "process_match");
  }
  try {
    await api("/api/matches/process", {
      method: "POST",
      body: JSON.stringify({ quark_id: qid, perspective }),
    });
    toast("Queued for processing");
    if (state.activeView === "matches") await loadMatches();
    if (state.activeView === "home") await loadHomeWorkbench();
    pollJobs();
  } catch (err) {
    toast("Error: " + err.message);
  }
}

function statusBadgeHtml(m) {
  if (!m || m.status === "ready") return "";
  if (m.status === "processing" || m.status === "queued") {
    const msg = m.job ? m.job.message : "Queued";
    return `<span class="pill busy">◌ ${esc(msg)}</span>`;
  }
  if (m.status === "cached_no_video") return `<span class="pill cached">Cached (~15s)</span>`;
  if (m.status === "telemetry_only") return `<span class="pill cached">Telemetry Only</span>`;
  if (m.status === "error" && !(m.job && m.job.state === "error")) {
    return `<span class="pill err">Error</span>`;
  }
  return "";
}

function openMatchFromMatches(qid) {
  state.returnView = "matches";
  openMatch(qid);
}

function _findRemoteJobForQuark(qid) {
  if (!qid || !Array.isArray(state.remoteJobs)) return null;
  let fallbackErr = null;
  for (const j of state.remoteJobs) {
    if (!j || j.quark_id !== qid) continue;
    const st = String(j.status || "").toLowerCase();
    if (_ACTIVE_REMOTE_STATUSES.has(st)) return j;
    if (st === "error" && !fallbackErr) fallbackErr = j;
  }
  return fallbackErr;
}

function _findActiveRemoteRefreshJob() {
  if (!Array.isArray(state.remoteJobs)) return null;
  return state.remoteJobs.find(
    j => j && j.kind === "refresh_history" && _ACTIVE_REMOTE_STATUSES.has(String(j.status || "").toLowerCase())
  ) || null;
}

function renderMatchList() {
  const c = state.counts || {};
  const setText = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setText("cntAll", c.total != null ? `(${c.total})` : "");
  setText("cntReady", c.ready != null ? `(${c.ready})` : "");
  setText("cntUnproc", c.unprocessed != null ? `(${c.unprocessed})` : "");
  setText("cntNotes", c.with_notes != null ? `(${c.with_notes})` : "");

  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  const remoteEnabled = !localWorkbench && isRemoteLookupEnabled();
  const lastRefEl = document.getElementById("lastRefreshedText");
  if (lastRefEl) {
    if (remoteEnabled) {
      const online = Boolean(state.remoteCompanionOnline);
      const badgeCls = online ? "pc-presence-badge online" : "pc-presence-badge offline";
      const badgeLbl = online ? "● PC Online" : "○ PC Offline";
      const lastSeenTip = state.remoteCompanionLastSeen
        ? `Last seen: ${state.remoteCompanionLastSeen}`
        : "Waiting for your Windows Companion heartbeat";
      const syncTxt = state.lastRefreshed
        ? `History synced: ${state.lastRefreshed}`
        : "Tap Refresh to fetch Fightcade matches via your PC";
      lastRefEl.innerHTML = `<span class="${badgeCls}" title="${esc(lastSeenTip)}">${badgeLbl}</span><span>${esc(syncTxt)}</span>`;
    } else {
      lastRefEl.textContent = state.lastRefreshed
        ? `History synced: ${state.lastRefreshed}`
        : "Tap Refresh to pull Fightcade history";
    }
  }

  const host = document.getElementById("matchList");
  if (!host) return;

  let prefixHtml = "";
  if (remoteEnabled) {
    const activeRefresh = _findActiveRemoteRefreshJob();
    if (activeRefresh) {
      const targetU = activeRefresh.target_username || state.remoteLookupUsername || "player";
      const msg = activeRefresh.message || (
        state.remoteCompanionOnline
          ? `Fetching Fightcade matches for ${targetU}...`
          : `Queued: waiting for PC to fetch ${targetU}'s matches...`
      );
      prefixHtml += `<div class="card remote-refresh-banner"><span>◌ ${esc(msg)}</span><span class="pill busy">${esc(activeRefresh.status === "queued" ? "Queued" : "Working")}</span></div>`;
    }
    const recentHandles = (state.remoteCatalog && Array.isArray(state.remoteCatalog.searched_usernames))
      ? state.remoteCatalog.searched_usernames
      : [];
    if (recentHandles.length > 1) {
      const activeHandleLow = String(state.remoteLookupUsername || (state.remoteCatalog && state.remoteCatalog.username) || "").toLowerCase();
      prefixHtml += `<div class="remote-handles-row"><span>Recent:</span>${recentHandles.slice(0, 6).map(h => {
        const isAct = String(h.username || "").toLowerCase() === activeHandleLow;
        return `<button type="button" class="remote-handle-chip${isAct ? " active" : ""}" onclick="selectRemoteLookupUser(${escJsAttr(h.username)})">${esc(h.username)}</button>`;
      }).join("")}</div>`;
    }
  }

  if (!state.matches.length) {
    if (remoteEnabled) {
      const activeUser = String(state.remoteLookupUsername || (state.remoteCatalog && state.remoteCatalog.username) || "").trim();
      const emptyMsg = activeUser
        ? `No cached matches for <strong>${esc(activeUser)}</strong> yet. Tap <strong>Refresh</strong> to fetch from Fightcade via your PC.`
        : `Enter any Fightcade username above and tap <strong>Refresh</strong> to browse and process matches remotely via your PC.`;
      host.innerHTML = prefixHtml + `<div class="card empty-card">${emptyMsg}</div>`;
    } else if (!localWorkbench && state.hostedByocConnected) {
      const bucketLabel = state.hostedByocBucket || "your storage bucket";
      host.innerHTML = `<div class="card empty-card">Connected to <strong>${esc(bucketLabel)}</strong>. Finish a match on your PC or open <strong>Mobile Replay Sync</strong> from the top-right status pill on your PC and click <strong>Sync Recent Sets</strong>.</div>`;
    } else {
      host.innerHTML = `<div class="card empty-card">No matches in this filter. Tap <strong>Refresh</strong> to sync from Fightcade.</div>`;
    }
    return;
  }

  const localByoc = (localWorkbench && state.capabilities && state.capabilities.byoc) ? state.capabilities.byoc : null;
  const syncedSet = new Set((localByoc && Array.isArray(localByoc.synced_quark_ids)) ? localByoc.synced_quark_ids : []);

  host.innerHTML = prefixHtml + state.matches.map(m => {
    const titleHtml = formatMatchLabelHtml(m, {
      defaultSelfName: state.username,
      charFilterFn: "toggleCharTagFilter",
      activeSelfChar: state.selfCharFilter,
      activeOppChar: state.oppCharFilter,
      stackedMobile: true,
    });
    const score = (m.self_score != null && m.opp_score != null && (m.self_score || m.opp_score))
      ? `<span class="pill match-score-pill">${m.self_score}–${m.opp_score}</span>` : "";
    const dur = m.duration_s > 0 ? `${Math.round(m.duration_s / 60)}m` : "";
    const rjob = remoteEnabled ? (_findRemoteJobForQuark(m.quark_id) || m.remote_job || null) : null;
    const rjobStatus = rjob ? String(rjob.status || "").toLowerCase() : "";
    const rjobActive = Boolean(rjob && _ACTIVE_REMOTE_STATUSES.has(rjobStatus));

    let statusBadge = remoteEnabled ? "" : statusBadgeHtml(m);
    if (remoteEnabled) {
      if (rjobActive) {
        const msg = rjob.message || (rjobStatus === "queued" ? "Queued on PC" : "Processing on PC...");
        statusBadge = `<span class="pill busy">◌ ${esc(msg)}</span>`;
      } else if (!m.byoc_synced && (m.status === "pc_ready" || m.local_status === "ready")) {
        statusBadge = `<span class="pill cached">Rendered on PC</span>`;
      }
    }

    const notePill = m.notes_count > 0 ? `<span class="pill note">📝 ${m.notes_count}</span>` : "";
    let byocBadge = "";
    if (localByoc && localByoc.connected && m.status === "ready") {
      byocBadge = syncedSet.has(m.quark_id)
        ? `<span class="pill cached" data-tip="Synced to your cloud storage bucket for mobile review">☁ Synced</span>`
        : `<button type="button" class="pill" style="cursor:pointer;" data-tip="Upload this set to your cloud storage bucket for mobile review" onclick="triggerByocSyncNow(${escJsAttr(m.quark_id)}, this)">☁ Sync</button>`;
    }

    let aiPill = "";
    if (m.has_report && m.report_url) {
      aiPill = `<button class="pill ready" style="cursor:pointer;" onclick="openReport(${escJsAttr(m.report_url)}, 'matches')">✨ AI Report</button>`;
    } else if (m.has_telemetry && isProCorpusEnabled() && state.capabilities.has_gemini) {
      aiPill = `<button class="pill cached" style="cursor:pointer;" onclick="triggerMatchBreakdown(${escJsAttr(m.quark_id)}, ${Number(m.perspective || 1)})">✨ Run Breakdown</button>`;
    }
    const errPill = (!remoteEnabled && m.job && m.job.state === "error")
      ? `<span class="pill err">Error: ${esc(m.job.error)}</span>`
      : (remoteEnabled && rjob && rjobStatus === "error" && !m.byoc_synced)
        ? `<span class="pill err">Error: ${esc(rjob.error_message || "PC processing failed")}</span>`
        : "";
    const badges = [statusBadge, byocBadge, notePill, aiPill, errPill].filter(Boolean);
    const badgesHtml = badges.length ? `<div class="row match-badges">${badges.join("")}</div>` : "";

    let progHtml = "";
    if (!remoteEnabled && m.job && (m.job.state === "running" || m.job.state === "queued" || m.job.state === "paused")) {
      const pct = m.job.progress_total > 0
        ? Math.round((m.job.progress_done / m.job.progress_total) * 100)
        : (m.job.progress_done > 0 ? Math.min(90, 15 + m.job.progress_done * 10) : 15);
      progHtml = `<div class="prog-bar"><div class="prog-fill" style="width:${pct}%"></div></div>`;
    } else if (remoteEnabled && rjobActive) {
      const rDone = Number(rjob.progress_done || 0);
      const rTotal = Number(rjob.progress_total || 0);
      const pct = rTotal > 0
        ? Math.round((rDone / rTotal) * 100)
        : (rjobStatus === "running" ? 25 : 12);
      progHtml = `<div class="prog-bar"><div class="prog-fill" style="width:${pct}%"></div></div>`;
    }

    let primaryBtn = "";
    if (remoteEnabled) {
      const rjobSyncedRounds = Number((rjob && rjob.result && rjob.result.synced_rounds) || 0);
      const mobileSyncedRounds = Math.max(Number(m.mobile_round_count || 0), rjobSyncedRounds);
      const eagerRemoteReady = Boolean(rjobActive && (mobileSyncedRounds > 0 || (m.byoc_synced && m.in_progress)));
      if (eagerRemoteReady) {
        const eagerCount = Math.max(1, mobileSyncedRounds);
        primaryBtn = `<button class="emerald sm" data-tip="Open completed rounds in Replay Studio while the rest stream in background" onclick="openMatchFromMatches(${escJsAttr(m.quark_id)})">Open in Studio (1–${eagerCount}R)</button>`;
      } else if (m.byoc_synced || m.status === "ready") {
        primaryBtn = `<button class="emerald sm" data-tip="Open this set in Replay Studio" onclick="openMatchFromMatches(${escJsAttr(m.quark_id)})">Open in Studio →</button>`;
      } else if (rjobActive) {
        const busyLbl = rjobStatus === "queued" ? "Queued on PC..." : "Processing on PC...";
        primaryBtn = `<button class="sm" disabled>${busyLbl}</button>`;
      } else if (m.status === "pc_ready" || m.local_status === "ready") {
        primaryBtn = `<button class="primary sm" data-tip="Upload this already-rendered match from your PC to cloud storage" onclick="requestRemoteMatchJob(${escJsAttr(m.quark_id)}, ${Number(m.perspective || 1)}, ${escJsAttr("sync_byoc")})">☁ Sync from PC</button>`;
      } else {
        primaryBtn = `<button class="primary sm" data-tip="Render this match on your PC and upload to cloud storage" onclick="requestRemoteMatchJob(${escJsAttr(m.quark_id)}, ${Number(m.perspective || 1)}, ${escJsAttr("process_match")})">☁ Process on PC</button>`;
      }
    } else {
      const playableDuringStream = (m.status === "processing" || m.status === "queued") && Number(m.mobile_round_count || 0) > 0;
      primaryBtn = m.status === "ready"
        ? `<button class="emerald sm" data-tip="Open this set in Replay Studio" onclick="openMatchFromMatches(${escJsAttr(m.quark_id)})">Open in Studio →</button>`
        : playableDuringStream
          ? `<button class="emerald sm" data-tip="Open completed rounds in Replay Studio while the rest stream in background" onclick="openMatchFromMatches(${escJsAttr(m.quark_id)})">Open in Studio (1–${Number(m.mobile_round_count || 0)}R)</button>`
          : (m.status === "processing" || m.status === "queued")
            ? `<button class="sm" disabled>Working...</button>`
            : `<button class="primary sm" data-tip="${state.capabilities.can_render ? "Ingest telemetry and render 60fps review video locally" : "Requires local companion"}" onclick="processMatch(${escJsAttr(m.quark_id)}, ${Number(m.perspective || 1)})" ${!state.capabilities.can_render ? "disabled" : ""}>Process</button>`;
    }

    const roundCnt = Number(m.mobile_round_count || m.round_count || 0);
    const metaParts = [
      esc(formatTimestampWithTz(m.date, m.date_str || m.quark_id)),
      roundCnt > 0 ? `${roundCnt}R` : "",
      dur,
      m.ranked ? "Ranked" : "",
    ].filter(Boolean);

    return `
      <div class="card match-card">
        <div class="match-card-grid">
          <div class="match-title">
            ${titleHtml}
            ${score}
          </div>
          ${badgesHtml}
          <div class="match-meta">
            ${metaParts.map((part, i) => `<span>${i > 0 ? "· " : ""}${part}</span>`).join("")}
          </div>
          <div class="match-card-cta">${primaryBtn}</div>
        </div>
        ${m.set_note_preview ? `<div class="match-set-note">${esc(m.set_note_preview)}</div>` : ""}
        ${progHtml}
      </div>
    `;
  }).join("");
}
