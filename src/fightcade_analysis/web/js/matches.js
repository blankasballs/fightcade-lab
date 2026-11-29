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

function syncUserControls() {
  const btnMe = document.getElementById("btnResetUser");
  if (btnMe) {
    const isOther = state.username && DEFAULT_USER && state.username.toLowerCase() !== DEFAULT_USER.toLowerCase();
    btnMe.classList.toggle("hidden", !isOther);
    btnMe.textContent = isOther ? `← ${DEFAULT_USER}` : "Me";
  }
}

function resetToDefaultUser() {
  const userEl = document.getElementById("usernameInput");
  if (userEl) userEl.value = DEFAULT_USER;
  state.selfCharFilter = "";
  state.oppCharFilter = "";
  loadMatches();
}

function renderCharFilterControls() {
  const row = document.getElementById("charFilterRow");
  const selfList = (state.availableChars && state.availableChars.self) || [];
  const oppList = (state.availableChars && state.availableChars.opp) || [];
  if (!selfList.length && !oppList.length) {
    row.classList.add("hidden");
    return;
  }
  row.classList.remove("hidden");
  const selfSel = document.getElementById("selfCharFilter");
  const oppSel = document.getElementById("oppCharFilter");
  const isOther = state.username && DEFAULT_USER && state.username.toLowerCase() !== DEFAULT_USER.toLowerCase();
  const selfPrefix = isOther ? state.username : "You";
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

function _syncMatchesFilterChrome(hostedConnected) {
  const filterCard = document.getElementById("matchesFilterCard")
    || (typeof document !== "undefined" && document.querySelector ? document.querySelector("#viewMatches > .card") : null);
  const userRow = document.getElementById("matchesUsernameRow");
  const refreshRow = document.getElementById("matchesRefreshRow");
  if (filterCard) filterCard.classList.remove("hidden");
  if (userRow) userRow.classList.toggle("hidden", Boolean(hostedConnected));
  if (refreshRow) refreshRow.classList.toggle("hidden", Boolean(hostedConnected));
  if (typeof document !== "undefined" && document.querySelectorAll) {
    document.querySelectorAll("#filterChips .chip").forEach(chip => {
      const f = chip.dataset && chip.dataset.filter;
      if (f === "ready" || f === "unprocessed") {
        chip.classList.toggle("hidden", Boolean(hostedConnected));
      }
    });
  }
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
      renderHostedByocFunnel(false);
      return;
    }

    try {
      const params = new URLSearchParams({ filter: state.filter === "unprocessed" ? "all" : state.filter });
      if (state.selfCharFilter) params.set("self_char", state.selfCharFilter);
      if (state.oppCharFilter) params.set("opp_char", state.oppCharFilter);
      const data = await api(`/api/matches?${params.toString()}`);
      state.matches = data.matches || [];
      state.counts = data.counts || {};
      state.availableChars = data.available_chars || { self: [], opp: [] };
      state.lastRefreshed = data.last_refreshed || null;
      state.hostedByocConnected = Boolean(data.byoc_connected);
      state.hostedByocUsedBytes = Number(data.byoc_used_bytes || 0);
      state.hostedByocCapGb = Number(data.byoc_cap_gb || 9.0);
      if (typeof data.has_companion === "boolean" && state.auth) {
        state.auth.has_companion = data.has_companion;
      }
      if (data.byoc_bucket_name) state.hostedByocBucket = String(data.byoc_bucket_name);

      if (!state.hostedByocConnected && !state.matches.length) {
        if (filterCard) filterCard.classList.add("hidden");
        renderHostedByocFunnel(true);
        return;
      }

      _syncMatchesFilterChrome(true);
      renderCharFilterControls();
      renderMatchList();
    } catch (err) {
      state.matches = [];
      state.counts = {};
      if (filterCard) filterCard.classList.add("hidden");
      renderHostedByocFunnel(true);
      toast("Failed to load matches: " + err.message);
    }
    return;
  }

  _syncMatchesFilterChrome(false);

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
  if (!localWorkbench) return;
  const userEl = document.getElementById("usernameInput");
  const explicitClean = String(explicitUsername || "").trim();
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

async function processMatch(qid, perspective) {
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

function renderMatchList() {
  const c = state.counts;
  document.getElementById("cntAll").textContent = c.total != null ? `(${c.total})` : "";
  document.getElementById("cntReady").textContent = c.ready != null ? `(${c.ready})` : "";
  document.getElementById("cntUnproc").textContent = c.unprocessed != null ? `(${c.unprocessed})` : "";
  document.getElementById("cntNotes").textContent = c.with_notes != null ? `(${c.with_notes})` : "";
  document.getElementById("lastRefreshedText").textContent = state.lastRefreshed
    ? `History synced: ${state.lastRefreshed}`
    : "Tap Refresh to pull Fightcade history";

  const host = document.getElementById("matchList");
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  if (!state.matches.length) {
    if (!localWorkbench && state.hostedByocConnected) {
      const bucketLabel = state.hostedByocBucket || "your storage bucket";
      host.innerHTML = `<div class="card empty-card">Connected to <strong>${esc(bucketLabel)}</strong>. Finish a match on your PC or open <strong>Mobile Replay Sync</strong> from the top-right status pill on your PC and click <strong>Sync Recent Sets</strong>.</div>`;
    } else {
      host.innerHTML = `<div class="card empty-card">No matches in this filter. Tap <strong>Refresh</strong> to sync from Fightcade.</div>`;
    }
    return;
  }

  const localByoc = (localWorkbench && state.capabilities && state.capabilities.byoc) ? state.capabilities.byoc : null;
  const syncedSet = new Set((localByoc && Array.isArray(localByoc.synced_quark_ids)) ? localByoc.synced_quark_ids : []);

  host.innerHTML = state.matches.map(m => {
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
    const statusBadge = statusBadgeHtml(m);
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
    const errPill = (m.job && m.job.state === "error") ? `<span class="pill err">Error: ${esc(m.job.error)}</span>` : "";
    const badges = [statusBadge, byocBadge, notePill, aiPill, errPill].filter(Boolean);
    const badgesHtml = badges.length ? `<div class="row match-badges">${badges.join("")}</div>` : "";

    let progHtml = "";
    if (m.job && (m.job.state === "running" || m.job.state === "queued" || m.job.state === "paused")) {
      const pct = m.job.progress_total > 0
        ? Math.round((m.job.progress_done / m.job.progress_total) * 100)
        : (m.job.progress_done > 0 ? Math.min(90, 15 + m.job.progress_done * 10) : 15);
      progHtml = `<div class="prog-bar"><div class="prog-fill" style="width:${pct}%"></div></div>`;
    }

    const playableDuringStream = (m.status === "processing" || m.status === "queued") && Number(m.mobile_round_count || 0) > 0;
    const primaryBtn = m.status === "ready"
      ? `<button class="emerald sm" data-tip="Open this set in Replay Studio" onclick="openMatchFromMatches(${escJsAttr(m.quark_id)})">Open in Studio →</button>`
      : playableDuringStream
        ? `<button class="emerald sm" data-tip="Open completed rounds in Replay Studio while the rest stream in background" onclick="openMatchFromMatches(${escJsAttr(m.quark_id)})">Open in Studio (1–${Number(m.mobile_round_count || 0)}R)</button>`
        : (m.status === "processing" || m.status === "queued")
          ? `<button class="sm" disabled>Working...</button>`
          : `<button class="primary sm" data-tip="${state.capabilities.can_render ? "Ingest telemetry and render 60fps review video locally" : "Requires local companion"}" onclick="processMatch(${escJsAttr(m.quark_id)}, ${Number(m.perspective || 1)})" ${!state.capabilities.can_render ? "disabled" : ""}>Process</button>`;

    const metaParts = [
      esc(formatTimestampWithTz(m.date, m.date_str || m.quark_id)),
      Number(m.mobile_round_count || 0) > 0 ? `${Number(m.mobile_round_count)}R` : "",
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
