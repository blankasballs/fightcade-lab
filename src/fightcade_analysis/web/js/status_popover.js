/* Companion Status Pill & Clean Player-Focused Control Panel Popover */

let _statusPopoverOpen = false;
let _popStorageOpen = false;
let _popDiagnosticsOpen = null; // null = auto (collapsed when healthy, expanded on setup issue)

function isStatusPopoverOpen() {
  return _statusPopoverOpen;
}

function _isLocalPopoverMode(caps) {
  if (typeof isCompanionBound === "function" && isCompanionBound()) return true;
  if (caps && caps.mode === "hosted_web") return false;
  if (typeof isLocalWorkbenchActive === "function") return isLocalWorkbenchActive();
  return Boolean(caps && caps.mode === "local_companion");
}

function _isLocalSetupMissing(caps) {
  if (!_isLocalPopoverMode(caps)) return false;
  const env = caps.environment;
  if (!env || typeof env !== "object") return false;
  if (!("fbneo_found" in env) && !("rom_found" in env) && !("ffmpeg_found" in env)) return false;
  return !env.fbneo_found || !env.rom_found || env.ffmpeg_found === false;
}

function _resolvePopoverLinkState(caps) {
  if (typeof getCompanionLinkState === "function") {
    // Allow standalone unit tests that toggle capabilities.mode directly without BOOT.hosted
    if (caps && caps.mode === "hosted_web" && !(typeof isCompanionBound === "function" && isCompanionBound())) {
      const mobile = typeof isMobileDevice === "function" ? isMobileDevice() : false;
      if (mobile) return "mobile_cloud";
      if (state.companionOutdated) return "outdated";
      if (state.companionAccountMismatch) return "mismatch";
      if (state.companionTokenStale) return "stale_token";
      if (state.companionBridge && state.companionBridge.reachable) return "reachable_unbound";
      if (state.auth && state.auth.authenticated === false) return "signed_out";
      const hasComp = Boolean((state.auth && state.auth.has_companion) || (state.homeData && state.homeData.has_companion));
      return hasComp ? "offline_linked" : "offline_new";
    }
    return getCompanionLinkState();
  }
  const isLocal = _isLocalPopoverMode(caps);
  if (isLocal) {
    const w = state.watcher || {};
    const phase = String(w.phase || "idle");
    const activeJobs = (state.jobs || []).filter(j => ["queued", "running", "paused"].includes(j.state));
    if (phase === "error") return "bound_error";
    if (_isLocalSetupMissing(caps)) return "bound_needs_setup";
    if (typeof isHostedMode === "function" && isHostedMode() && caps && caps.has_cloud_token === false) {
      return "bound_cloud_unlinked";
    }
    if (w.paused || phase === "paused") return "bound_paused";
    if (activeJobs.length > 0 || ["in_match", "waiting_replay", "scanning"].includes(phase)) return "bound_busy";
    return "bound_healthy";
  }
  const mobile = typeof isMobileDevice === "function" ? isMobileDevice() : false;
  if (mobile) return "mobile_cloud";
  if (state.companionOutdated) return "outdated";
  if (state.companionAccountMismatch) return "mismatch";
  if (state.companionTokenStale) return "stale_token";
  if (state.companionBridge && state.companionBridge.reachable) return "reachable_unbound";
  if (state.auth && state.auth.authenticated === false) return "signed_out";
  const hasComp = Boolean((state.auth && state.auth.has_companion) || (state.homeData && state.homeData.has_companion));
  return hasComp ? "offline_linked" : "offline_new";
}

function _formatPopoverJobTitle(job) {
  if (!job || typeof job !== "object") return "Replay processing";
  if (typeof formatJobMatchLabel === "function") {
    return formatJobMatchLabel(job, { fallbackLabel: "Replay processing" });
  }
  const qid = String(job.quark_id || "").trim();
  if (qid) {
    const candidates = [
      ...(Array.isArray(state.matches) ? state.matches : []),
      ...(state.homeData && state.homeData.latest_match ? [state.homeData.latest_match] : []),
      ...((state.homeData && Array.isArray(state.homeData.recent_matches)) ? state.homeData.recent_matches : []),
    ];
    const match = candidates.find(m => m && String(m.quark_id || "") === qid);
    if (match && typeof formatMatchLabelText === "function") {
      return formatMatchLabelText(match, { defaultSelfName: state.username, showRank: false });
    }
  }
  return "Replay processing";
}

function togglePopoverStorageEditor(ev) {
  if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
  _popStorageOpen = !_popStorageOpen;
  renderStatusPopover();
}

function togglePopoverDiagnostics(ev) {
  if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
  const caps = state.capabilities || {};
  const current = _popDiagnosticsOpen !== null ? _popDiagnosticsOpen : _isLocalSetupMissing(caps);
  _popDiagnosticsOpen = !current;
  renderStatusPopover();
}

function positionStatusPopover() {
  const pop = document.getElementById("statusPopover");
  const btn = document.getElementById("btnStatusPill");
  if (!pop || !btn || !_statusPopoverOpen) return;
  const vw = window.innerWidth || document.documentElement.clientWidth || 360;
  const vh = window.innerHeight || document.documentElement.clientHeight || 640;
  const rect = btn.getBoundingClientRect();
  let anchorBottom = rect.bottom;
  if (vw < 900 || rect.height === 0) {
    const bar = document.getElementById("appTopbar");
    anchorBottom = bar ? bar.getBoundingClientRect().bottom : 54;
  }
  const topPx = Math.max(12, Math.min(Math.round(anchorBottom + 8), Math.max(12, vh - 200)));

  pop.style.top = `${topPx}px`;
  pop.style.maxHeight = `${Math.max(180, vh - topPx - 16)}px`;

  if (vw < 900) {
    pop.style.left = "12px";
    pop.style.right = "12px";
    pop.style.width = "auto";
  } else {
    const popW = Math.min(360, vw - 24);
    const rightEdge = Math.min(vw - 12, rect.right);
    const leftPx = Math.max(12, Math.round(rightEdge - popW));
    pop.style.left = `${leftPx}px`;
    pop.style.right = "auto";
    pop.style.width = `${popW}px`;
  }
}

function toggleStatusPopover() {
  _statusPopoverOpen = !_statusPopoverOpen;
  const pop = document.getElementById("statusPopover");
  if (!pop) return;
  if (_statusPopoverOpen) {
    if (typeof closeMobileNavMenu === "function") closeMobileNavMenu();
    if (typeof closeAccountMenu === "function") closeAccountMenu();
    if (typeof setTopbarHidden === "function") setTopbarHidden(false);
  }
  pop.classList.toggle("hidden", !_statusPopoverOpen);
  if (_statusPopoverOpen) {
    renderStatusPopover();
    positionStatusPopover();
    if (typeof pollJobs === "function") pollJobs();
  }
}

function closeStatusPopover() {
  _statusPopoverOpen = false;
  const pop = document.getElementById("statusPopover");
  if (pop) pop.classList.add("hidden");
}

function updateStatusPillUi() {
  const w = state.watcher || {};
  const caps = state.capabilities || {};
  const activeJobs = (state.jobs || []).filter(j => ["queued", "running", "paused"].includes(j.state));
  const pill = document.getElementById("btnStatusPill");
  const pillDot = document.getElementById("statusPillDot");
  const pillTxt = document.getElementById("statusPillText");
  const brandDot = document.getElementById("statusDot");
  if (!pill || !pillDot || !pillTxt) return;

  const linkState = _resolvePopoverLinkState(caps);
  const phase = String(w.phase || "idle");

  const brandEl = typeof document !== "undefined" && document.querySelector ? document.querySelector(".brand") : null;
  if (brandEl && brandEl.classList) {
    const isLocalBound = linkState.startsWith("bound_");
    const isProcessingLogo = isLocalBound && (activeJobs.length > 0 || phase === "scanning" || phase === "waiting_replay");
    brandEl.classList.toggle("is-processing", isProcessingLogo);
  }

  const isErr = linkState === "bound_error";
  const isOffline = ["offline_linked", "offline_new", "mobile_cloud", "signed_out"].includes(linkState);
  const isBusy = !isErr && !isOffline && linkState !== "bound_healthy";

  const applyDotClasses = (el) => {
    if (!el || !el.classList) return;
    el.classList.toggle("busy", isBusy);
    el.classList.toggle("err", isErr);
    el.classList.toggle("offline", isOffline);
  };
  applyDotClasses(pill);
  applyDotClasses(pillDot);
  applyDotClasses(brandDot);

  if (linkState === "mobile_cloud") {
    pillTxt.textContent = "Mobile";
    return;
  }
  if (linkState === "outdated") {
    pillTxt.textContent = "Update Needed";
    return;
  }
  if (linkState === "mismatch") {
    pillTxt.textContent = "Reconnect Companion";
    return;
  }
  if (linkState === "stale_token") {
    pillTxt.textContent = "Reconnect Needed";
    return;
  }
  if (linkState === "reachable_unbound") {
    pillTxt.textContent = "Connect Companion";
    return;
  }
  if (linkState === "offline_linked" || linkState === "offline_new" || linkState === "signed_out") {
    pillTxt.textContent = "Companion Offline";
    return;
  }
  if (linkState === "bound_error") {
    pillTxt.textContent = "Attention";
    return;
  }
  if (linkState === "bound_needs_setup") {
    pillTxt.textContent = "Needs Setup";
    return;
  }
  if (linkState === "bound_cloud_unlinked") {
    pillTxt.textContent = "Reconnect Cloud";
    return;
  }
  if (linkState === "bound_paused") {
    pillTxt.textContent = "Paused";
    return;
  }
  if (linkState === "bound_busy") {
    if (phase === "in_match") {
      pillTxt.textContent = "In Match";
    } else if (phase === "scanning" || phase === "waiting_replay") {
      pillTxt.textContent = "Processing...";
    } else if (activeJobs.length > 0) {
      const j0 = activeJobs[0];
      pillTxt.textContent = j0.progress_total > 0
        ? `Rendering ${j0.progress_done}/${j0.progress_total}`
        : "Working...";
    } else {
      pillTxt.textContent = "Working...";
    }
    return;
  }
  if (w.running || w.enabled) {
    pillTxt.textContent = "Watching";
  } else {
    pillTxt.textContent = "Companion Ready";
  }
}

function _renderPopoverActivitySection(jobsList) {
  const activityJobs = (jobsList || [])
    .filter(j => j && ["queued", "running", "paused", "error"].includes(j.state))
    .slice(0, 6);
  if (!activityJobs.length) return "";

  const stateLabels = {
    running: "Working",
    queued: "Queued",
    paused: "Paused",
    error: "Failed",
  };

  const rowsHtml = activityJobs.map(j => {
    const pct = j.progress_total > 0
      ? Math.min(100, Math.round((j.progress_done / j.progress_total) * 100))
      : (j.progress_done > 0 ? Math.min(90, 15 + j.progress_done * 10) : 18);
    const pillCls = j.state === "error" ? "err" : "busy";
    const title = _formatPopoverJobTitle(j);
    const subMsg = j.state === "error"
      ? (j.error || j.message || "Processing failed.")
      : (j.message || (j.progress_total > 0 ? `Round ${j.progress_done} of ${j.progress_total}` : "Processing replay..."));
    const isActive = ["queued", "running", "paused"].includes(j.state);
    return `
      <div class="pop-job-item">
        <div class="row-between" style="font-size:12px; gap:8px;">
          <strong style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(title)}</strong>
          <span class="pill ${pillCls}">${esc(stateLabels[j.state] || j.state)}</span>
        </div>
        <div style="font-size:11.5px; color:var(--muted); margin-top:2px;">${esc(subMsg)}</div>
        ${isActive ? `<div class="prog-bar"><div class="prog-fill" style="width:${pct}%"></div></div>` : ""}
      </div>
    `;
  }).join("");

  return `
    <div class="pop-section">
      <div class="pop-title">Activity</div>
      ${rowsHtml}
    </div>
  `;
}

function _renderPopoverDiagnosticsControlsHtml() {
  const diagEnabled = typeof isWebDiagnosticsEnabled === "function" ? isWebDiagnosticsEnabled() : true;
  return `
    <div class="pop-diag-controls">
      <label class="pop-diag-toggle-row">
        <input id="popDiagToggle" type="checkbox" ${diagEnabled ? "checked" : ""} onchange="event.stopPropagation(); setDiagnosticsEnabled(this.checked)" />
        <span>Automatic error reports</span>
      </label>
      <div class="pop-diag-hint">Sends redacted crash and error details only. Never tracks matches, handles, or notes.</div>
      <button id="btnPopBugReport" type="button" class="sm" style="margin-top:6px; width:100%;" onclick="event.stopPropagation(); closeStatusPopover(); openBugReportModal()">Send Bug Report</button>
    </div>
  `;
}

function _renderHostedDiagnosticsDisclosureHtml() {
  const hostedDiagOpen = Boolean(_popDiagnosticsOpen);
  return `
    <div class="pop-section">
      <button type="button" class="pop-disclosure-btn" aria-expanded="${hostedDiagOpen ? "true" : "false"}" onclick="togglePopoverDiagnostics(event)">
        <span>${hostedDiagOpen ? "▾" : "▸"} Setup &amp; Diagnostics</span>
      </button>
      ${hostedDiagOpen ? `<div class="pop-diag-body" onclick="event.stopPropagation()">${_renderPopoverDiagnosticsControlsHtml()}</div>` : ""}
    </div>
  `;
}

function buildStatusPopoverHtml() {
  const w = state.watcher || {};
  const caps = state.capabilities || {};
  const linkState = _resolvePopoverLinkState(caps);
  const isLocal = linkState.startsWith("bound_");
  const activityHtml = _renderPopoverActivitySection(state.jobs || []);

  // HOSTED WEB MODE (UNBOUND OR MOBILE)
  if (!isLocal) {
    const displayName = (state.auth && state.auth.user && state.auth.user.discord_username) || "this account";
    const uriFallbackHint = state.companionUriRegistered === false
      ? `<div style="font-size:11px; color:var(--muted); margin-top:6px; line-height:1.35;">If the button doesn't open, right-click the Fightcade Lab tray icon and choose Pair Browser.</div>`
      : "";
    const hostedDiagHtml = _renderHostedDiagnosticsDisclosureHtml();

    if (linkState === "mobile_cloud") {
      const hasByoc = Boolean((state.auth && state.auth.has_byoc) || state.hostedByocConnected);
      const bucketLabel = state.hostedByocBucket || "Connected";
      const mobileSummary = hasByoc
        ? "Viewing synced replays, notes, and playlists on mobile."
        : "Your shared moments and playlists stay accessible here. Set up Mobile Replay Sync on your Windows PC to stream full 60fps sets.";
      const syncRightHtml = hasByoc
        ? `<span class="env-ok" style="font-size:12px;">● ${esc(bucketLabel)}</span>`
        : `<button type="button" class="sm" style="padding:3px 9px; font-size:11.5px;" onclick="event.stopPropagation(); closeStatusPopover(); navigateTo('matches')">Setup Steps →</button>`;
      return `
        <div class="row-between" style="margin-bottom:6px;">
          <strong style="font-size:13.5px;">Mobile Mode</strong>
          <span class="pill ${hasByoc ? "ready" : "unproc"}">${hasByoc ? "● Synced" : "○ Cloud"}</span>
        </div>
        <div class="pop-summary">${esc(mobileSummary)}</div>
        <div class="pop-section">
          <div class="pop-kv-row">
            <span class="pop-kv-label">Mobile Replay Sync</span>
            ${syncRightHtml}
          </div>
        </div>
        ${hostedDiagHtml}
      `;
    }

    if (linkState === "outdated") {
      const rangeTxt = typeof formatCompanionUpdateRange === "function" ? formatCompanionUpdateRange() : "";
      const ctaLabel = rangeTxt ? `Update Windows Companion (${rangeTxt}) →` : "Update Windows Companion →";
      const releasesHref = esc(safeHref(typeof getCompanionReleasesUrl === "function" ? getCompanionReleasesUrl() : `${GITHUB_REPO_URL}/releases`));
      return `
        <div class="row-between" style="margin-bottom:6px;">
          <strong style="font-size:13.5px;">Desktop Companion</strong>
          <span class="pill busy">Update Required</span>
        </div>
        <div class="pop-summary">Your installed Windows Companion${state.companionVersion ? ` (v${esc(state.companionVersion)})` : ""} is too old for this version of Fightcade Lab. Update once to restore local Replay Studio and Takeover.</div>
        <div class="pop-section">
          <a class="btn-link sm primary" style="width:100%; justify-content:center;" href="${releasesHref}" target="_blank" rel="noopener">${esc(ctaLabel)}</a>
        </div>
        ${hostedDiagHtml}
      `;
    }

    if (linkState === "mismatch") {
      return `
        <div class="row-between" style="margin-bottom:6px;">
          <strong style="font-size:13.5px;">Desktop Companion</strong>
          <span class="pill busy">Account Mismatch</span>
        </div>
        <div class="pop-summary">Your local Companion is connected to a different account. Reconnect to switch to ${esc(displayName)}.</div>
        <div class="pop-section">
          <a class="btn-link sm primary" style="width:100%; justify-content:center;" href="fightcadelab://pair">Reconnect Companion for ${esc(displayName)}</a>
          <div style="font-size:11px; color:var(--muted-dim); margin-top:6px; line-height:1.35;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.</div>
          ${uriFallbackHint}
        </div>
        ${hostedDiagHtml}
      `;
    }

    if (linkState === "stale_token") {
      return `
        <div class="row-between" style="margin-bottom:6px;">
          <strong style="font-size:13.5px;">Desktop Companion</strong>
          <span class="pill busy">Reconnect Needed</span>
        </div>
        <div class="pop-summary">Your Companion pairing expired or was rotated. Reconnect once to restore local Replay Studio and Takeover here.</div>
        <div class="pop-section">
          <a class="btn-link sm primary" style="width:100%; justify-content:center;" href="fightcadelab://pair">Reconnect Companion</a>
          <div style="font-size:11px; color:var(--muted-dim); margin-top:6px; line-height:1.35;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.</div>
          ${uriFallbackHint}
        </div>
        ${hostedDiagHtml}
      `;
    }

    if (linkState === "reachable_unbound") {
      return `
        <div class="row-between" style="margin-bottom:6px;">
          <strong style="font-size:13.5px;">Desktop Companion</strong>
          <span class="pill busy">Ready to Connect</span>
        </div>
        <div class="pop-summary">Fightcade Lab Companion is running on this PC. Connect once to unlock local Replay Studio and Takeover here.</div>
        <div class="pop-section">
          <a class="btn-link sm primary" style="width:100%; justify-content:center;" href="fightcadelab://pair">Connect Companion</a>
          <div style="font-size:11px; color:var(--muted-dim); margin-top:6px; line-height:1.35;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.</div>
          ${uriFallbackHint}
        </div>
        ${hostedDiagHtml}
      `;
    }

    const summaryTxt = linkState === "offline_linked"
      ? "Your account has a linked Companion. Start it from your Windows tray or Start Menu to review local matches and launch Replay Takeover."
      : "Install and connect the Windows Companion to review local matches and launch 1-click Replay Takeover.";
    const actionsHtml = `
      <div class="pop-section">
        <div class="row" style="gap:8px; flex-wrap:wrap;">
          <button type="button" class="sm primary" onclick="event.stopPropagation(); closeStatusPopover(); openCompanionModal('Replay Takeover', null, { signInRequired: false })">Open Setup Guide →</button>
          <a class="btn-link sm" href="${esc(safeHref(`${GITHUB_REPO_URL}/releases`))}" target="_blank" rel="noopener">Download Companion</a>
          <button id="btnPopCheckAgain" type="button" class="sm" onclick="event.stopPropagation(); recheckCompanionFromPopover(this)">Check Again</button>
        </div>
        <div style="font-size:11px; color:var(--muted-dim); margin-top:8px; line-height:1.35;">Already running in your tray? Make sure your browser allowed local device access for fightcadelab.com (Brave users: allow Shields for this site).</div>
      </div>
    `;

    return `
      <div class="row-between" style="margin-bottom:6px;">
        <strong style="font-size:13.5px;">Desktop Companion</strong>
        <span class="pill unproc">○ Offline</span>
      </div>
      <div class="pop-summary">${esc(summaryTxt)}</div>
      ${activityHtml}
      ${actionsHtml}
      ${hostedDiagHtml}
    `;
  }

  // LOCAL / BOUND COMPANION MODE
  const env = caps.environment || {};
  const cache = caps.disk_cache || { total_gb: 0, cap_gb: 5.0, match_count: 0, protected_count: 0 };
  const activeJobs = (state.jobs || []).filter(j => ["queued", "running", "paused"].includes(j.state));
  const phase = String(w.phase || "idle");
  const isPaused = Boolean(w.paused || phase === "paused");
  const setupMissing = _isLocalSetupMissing(caps);
  const canRender = Boolean(caps.can_render);

  let statusPillLabel = "Ready";
  let statusPillCls = "ready";
  let summaryText = "Ready for replay review and Takeover.";

  if (linkState === "bound_error") {
    statusPillLabel = "Error";
    statusPillCls = "err";
    summaryText = w.message || "Desktop Companion hit an error. Check Setup & Diagnostics below.";
  } else if (linkState === "bound_needs_setup") {
    statusPillLabel = "Needs Setup";
    statusPillCls = "busy";
    summaryText = "Finish setup below to enable replay processing and Takeover.";
  } else if (linkState === "bound_cloud_unlinked") {
    statusPillLabel = "Reconnect Cloud";
    statusPillCls = "busy";
    summaryText = "Your local Companion is connected, but cloud sync needs re-linking to this account.";
  } else if (linkState === "bound_paused") {
    statusPillLabel = "Paused";
    statusPillCls = "busy";
    summaryText = "Watcher is paused. Resume to auto-capture finished Fightcade matches.";
  } else if (phase === "in_match") {
    statusPillLabel = "In Match";
    statusPillCls = "busy";
    summaryText = "Fightcade match in progress. Ready to capture when the set ends.";
  } else if (activeJobs.length > 0 || phase === "scanning" || phase === "waiting_replay") {
    statusPillLabel = "Working";
    statusPillCls = "busy";
    const j0 = activeJobs[0];
    summaryText = (j0 && (j0.message || j0.phase)) || w.message || "Processing replay in the background.";
  } else if (w.running || w.enabled) {
    statusPillLabel = "Watching";
    statusPillCls = "ready";
    summaryText = "Watching Fightcade for finished matches.";
  }

  let warningHtml = "";
  if (setupMissing) {
    const missingItems = [];
    if (!env.fbneo_found) missingItems.push("Fightcade FBNeo not found");
    if (!env.rom_found) missingItems.push("3rd Strike ROM not detected");
    if (env.ffmpeg_found === false) missingItems.push("FFmpeg not installed");
    warningHtml = `
      <div class="pop-warning" role="alert">
        <strong>Setup needed:</strong> ${esc(missingItems.join(" · "))}.
      </div>
    `;
  }

  // Cloud Sharing key-value row (shown at top level ONLY when disconnected; healthy state uses Diagnostics link)
  const cloudConnected = Boolean(caps.has_cloud_token);
  const isDirectLocal = !isHostedMode();
  const isBoundHosted = typeof isCompanionBound === "function" && isCompanionBound();
  const reconnectAction = isDirectLocal
    ? `<button type="button" class="link-btn" onclick="event.stopPropagation(); pairLocalCompanionWithBrowser()">Reconnect Cloud Account</button>`
    : `<a class="link-btn" href="fightcadelab://pair" onclick="event.stopPropagation();">Reconnect Cloud Account</a>`;
  const connectAction = isDirectLocal
    ? `<button type="button" class="sm primary" style="padding:3px 9px; font-size:11.5px;" onclick="event.stopPropagation(); pairLocalCompanionWithBrowser()">Connect →</button>`
    : `<a class="btn-link sm primary" style="padding:3px 9px; font-size:11.5px;" href="fightcadelab://pair" onclick="event.stopPropagation();">Connect →</a>`;
  const cloudDisconnectedRowHtml = !cloudConnected
    ? `
      <div class="pop-kv-row">
        <span class="pop-kv-label">Cloud Sharing</span>
        <span class="row" style="gap:8px; flex-wrap:nowrap;">
          <span style="font-size:12px; color:var(--muted);">Not connected</span>
          ${connectAction}
        </span>
      </div>
      <div style="font-size:11px; color:var(--muted-dim); margin:2px 0 6px; line-height:1.35;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.</div>
    `
    : "";

  // Watcher pause/resume row (shown when watcher is active or paused)
  const showWatcherRow = Boolean(w.running || w.enabled || isPaused);
  const watcherRowHtml = showWatcherRow
    ? `
      <div class="pop-kv-row">
        <span class="pop-kv-label">Match Watcher</span>
        <span class="row" style="gap:8px; flex-wrap:nowrap;">
          <span style="font-size:12px; color:${isPaused ? "var(--amber-fg)" : "var(--muted)"};">${isPaused ? "Paused" : "Active"}</span>
          <button id="btnPopToggleWatcherPause" type="button" class="sm" style="padding:3px 9px; font-size:11.5px;" onclick="event.stopPropagation(); toggleWatcherPauseFromPopover(this)">${isPaused ? "Resume" : "Pause"}</button>
        </span>
      </div>
    `
    : "";

  // Mobile Replay Sync key-value row
  const byoc = caps.byoc || {};
  const byocUsedGb = (Number(byoc.used_bytes || 0) / 1e9).toFixed(1);
  const byocCapGb = Number(byoc.cap_gb || 9.0).toFixed(1);
  const accountHasByoc = Boolean(isHostedMode() && state.auth && state.auth.has_byoc);
  const byocRightHtml = byoc.connected
    ? `<span class="row" style="gap:8px; flex-wrap:nowrap; min-width:0;">
         <span class="env-ok" style="font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">● ${esc(byoc.bucket_name || "Connected")} (${byocUsedGb} / ${byocCapGb} GB)</span>
         <button type="button" class="link-btn" onclick="event.stopPropagation(); closeStatusPopover(); openByocModal()">Manage</button>
       </span>`
    : accountHasByoc
      ? `<span class="row" style="gap:8px; flex-wrap:nowrap; min-width:0;">
           <span class="env-ok" style="font-size:12px; white-space:nowrap;">● Linked on account</span>
           <button type="button" class="sm" style="padding:3px 9px; font-size:11.5px;" onclick="event.stopPropagation(); closeStatusPopover(); openByocModal()">Enable on this PC →</button>
         </span>`
      : `<span class="row" style="gap:8px; flex-wrap:nowrap;">
           <span style="font-size:12px; color:var(--muted);">Off</span>
           <button type="button" class="sm" style="padding:3px 9px; font-size:11.5px;" onclick="event.stopPropagation(); closeStatusPopover(); openByocModal()">Set up →</button>
         </span>`;

  // Replay Storage key-value row + collapsible cap editor
  const totalGb = Number(cache.total_gb || 0).toFixed(2);
  const capNum = Number(cache.cap_gb || 0);
  const storageSummary = capNum > 0 ? `${totalGb} / ${capNum} GB` : `${totalGb} GB · Unlimited`;
  const storageEditorHtml = _popStorageOpen
    ? `
      <div class="pop-storage-edit" onclick="event.stopPropagation()">
        <div class="row" style="gap:6px;">
          <input id="popDiskCapGb" type="number" step="0.5" min="0" max="500" class="input mono" style="width:88px; padding:5px 8px; font-size:12px;" value="${esc(cache.cap_gb ?? 5)}" title="Rolling full-match MP4 cap in GB (0 = unlimited)" />
          <span style="font-size:12px; color:var(--muted);">GB</span>
          <button id="btnSaveDiskCap" type="button" class="sm" onclick="event.stopPropagation(); saveDiskCacheCapFromPopover()">Save Cap</button>
        </div>
        <div style="font-size:11px; color:var(--muted-dim); margin-top:5px;">
          ${Number(cache.match_count || 0)} sets cached · ${Number(cache.protected_count || 0)} protected by notes/playlists
        </div>
      </div>
    `
    : "";

  // Setup & Diagnostics disclosure (collapsed by default when healthy; auto-expanded on issue)
  const diagOpen = _popDiagnosticsOpen !== null ? _popDiagnosticsOpen : setupMissing;
  const fbneoText = env.fbneo_found ? (env.fast_fbneo_found ? "Fast Engine ✓" : "Stock FBNeo ✓") : "Not found";
  const romText = env.rom_found ? "Detected ✓" : "Check fcadefbneo.ini";
  const showMissingFfmpeg = env.ffmpeg_found === false;
  const popInstallFastBtn = (isLocal && env.fbneo_found && env.fast_fbneo_found === false)
    ? `<button id="btnPopInstallFastFbneo" type="button" class="sm" style="margin-top:8px; width:100%;" onclick="event.stopPropagation(); installExternalToolFromUi('install_fast_fbneo', this)">Download Fast Capture Engine</button>`
    : "";
  const popInstallFfmpegBtn = (isLocal && showMissingFfmpeg)
    ? `<button id="btnPopInstallFfmpeg" type="button" class="sm primary" style="margin-top:8px; width:100%;" onclick="event.stopPropagation(); installExternalToolFromUi('install_ffmpeg', this)">Download FFmpeg</button>`
    : "";
  const popRegisterUriBtn = (isLocal && env.uri_scheme_registered === false)
    ? `<button id="btnPopRegisterUri" type="button" class="sm" style="margin-top:8px; width:100%;" onclick="event.stopPropagation(); registerCompanionUriFromUi()">Register fightcadelab:// Links</button>`
    : "";
  const disconnectCompBtn = isBoundHosted
    ? `<button id="btnPopDisconnectCompanion" type="button" class="sm danger" style="margin-top:8px; width:100%;" onclick="event.stopPropagation(); closeStatusPopover(); disconnectCompanionFromUi()">Disconnect Companion</button>`
    : "";
  const diagBodyHtml = diagOpen
    ? `
      <div class="pop-diag-body" onclick="event.stopPropagation()">
        <div class="env-row"><span>Fightcade FBNeo</span><span class="${env.fbneo_found ? "env-ok" : "env-warn"}">${esc(fbneoText)}</span></div>
        <div class="env-row"><span>3rd Strike ROM</span><span class="${env.rom_found ? "env-ok" : "env-warn"}">${esc(romText)}</span></div>
        ${showMissingFfmpeg ? `<div class="env-row"><span>FFmpeg</span><span class="env-warn">Not installed</span></div>` : ""}
        ${popInstallFastBtn}
        ${popInstallFfmpegBtn}
        ${popRegisterUriBtn}
        ${(isLocal && canRender) ? `<button id="btnPopScan" type="button" class="sm" style="margin-top:8px; width:100%;" onclick="event.stopPropagation(); triggerScanLatestFromPopover()">Process Latest Match</button>` : ""}
        ${_renderPopoverDiagnosticsControlsHtml()}
        ${disconnectCompBtn}
        ${cloudConnected ? `<div style="margin-top:8px; text-align:right;">${reconnectAction}</div>` : ""}
      </div>
    `
    : "";

  let updateBannerHtml = "";
  const upd = state.companionUpdate || { status: "idle", progress_pct: 0, busy: false, error: null };
  const latestVerStr = String((window.__FC_BOOTSTRAP__ && window.__FC_BOOTSTRAP__.latestCompanionVersion) || LATEST_COMPANION_VERSION || "").trim();
  if (state.companionUpdateAvailable || upd.busy || upd.status === "error") {
    const targetVer = upd.target_version || latestVerStr || "";
    const releasesHref = esc(safeHref(typeof getCompanionReleasesUrl === "function" ? getCompanionReleasesUrl() : `${GITHUB_REPO_URL}/releases`));
    let btnLabel = "Update Now";
    if (upd.status === "checking") btnLabel = "Checking...";
    else if (upd.status === "verifying") btnLabel = "Verifying...";
    else if (upd.status === "downloading") btnLabel = upd.progress_pct > 0 ? `Downloading ${upd.progress_pct}%...` : "Downloading...";
    else if (upd.status === "installing" || upd.status === "restarting") btnLabel = "Restarting Companion...";
    const errLine = upd.status === "error" && upd.error
      ? `<div style="font-size:11px; color:var(--red); margin-top:5px;">${esc(upd.error)}</div>`
      : "";
    updateBannerHtml = `
      <div class="pop-update-banner" onclick="event.stopPropagation()">
        <div class="row-between" style="gap:8px; margin-bottom:6px;">
          <strong style="font-size:12.5px;">Update available${targetVer ? ` (v${esc(targetVer)})` : ""}</strong>
          ${state.companionVersion ? `<span style="font-size:11px; color:var(--muted);">v${esc(state.companionVersion)}</span>` : ""}
        </div>
        <div class="row" style="gap:8px; align-items:center; flex-wrap:wrap;">
          <button id="btnPopUpdateNow" type="button" class="sm primary" onclick="event.stopPropagation(); triggerCompanionUpdateNow()" ${upd.busy ? "disabled" : ""}>${esc(btnLabel)}</button>
          <a class="link-btn" style="font-size:11.5px;" href="${releasesHref}" target="_blank" rel="noopener">Download manually →</a>
        </div>
        ${errLine}
      </div>
    `;
  }

  return `
    <div class="row-between" style="margin-bottom:4px;">
      <strong style="font-size:13.5px;">Desktop Companion</strong>
      <span class="pill ${statusPillCls}">${esc(statusPillLabel)}</span>
    </div>
    <div class="pop-summary">${esc(summaryText)}</div>
    ${updateBannerHtml}
    ${warningHtml}
    ${activityHtml}
    <div class="pop-section">
      ${cloudDisconnectedRowHtml}
      ${watcherRowHtml}
      <div class="pop-kv-row">
        <span class="pop-kv-label">Mobile Replay Sync</span>
        ${byocRightHtml}
      </div>
      <div class="pop-kv-row">
        <span class="pop-kv-label">Local Replay Cache</span>
        <span class="row" style="gap:6px; flex-wrap:nowrap;">
          <span class="mono" style="font-size:12px; color:var(--text-soft);">${esc(storageSummary)}</span>
          <button type="button" class="sm ghost pop-inline-toggle" aria-expanded="${_popStorageOpen ? "true" : "false"}" onclick="togglePopoverStorageEditor(event)">${_popStorageOpen ? "Done ▴" : "Adjust ▾"}</button>
        </span>
      </div>
      ${storageEditorHtml}
    </div>
    <div class="pop-section">
      <button type="button" class="pop-disclosure-btn" aria-expanded="${diagOpen ? "true" : "false"}" onclick="togglePopoverDiagnostics(event)">
        <span>${diagOpen ? "▾" : "▸"} Setup &amp; Diagnostics</span>
      </button>
      ${diagBodyHtml}
    </div>
  `;
}

function renderStatusPopover() {
  const pop = document.getElementById("statusPopover");
  if (!pop || !_statusPopoverOpen) return;
  pop.innerHTML = buildStatusPopoverHtml();
  positionStatusPopover();
}

async function saveDiskCacheCapFromPopover() {
  const inp = document.getElementById("popDiskCapGb");
  const btn = document.getElementById("btnSaveDiskCap");
  if (!inp) return;
  const val = Number(inp.value);
  if (Number.isNaN(val) || val < 0) return toast("Enter 0 (unlimited) or a positive GB cap");
  if (btn) { btn.disabled = true; btn.textContent = "Saving..."; }
  try {
    const res = await api("/api/settings", {
      method: "PATCH",
      body: JSON.stringify({ disk_cache_cap_gb: val, prune_now: true }),
    });
    if (res.disk_cache && state.capabilities) {
      state.capabilities.disk_cache = res.disk_cache;
    }
    const pCnt = (res.pruned || []).length;
    toast(`Cache cap saved (${val === 0 ? "Unlimited" : val + " GB"})${pCnt ? ` · pruned ${pCnt} old set(s)` : ""}`);
    renderStatusPopover();
  } catch (err) {
    toast("Failed to save cap: " + err.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Save Cap"; }
  }
}

async function triggerScanLatestFromPopover() {
  const btn = document.getElementById("btnPopScan");
  const uname = String(state.username || DEFAULT_USER || "").trim();
  if (!uname) return toast("Set your Fightcade handle in Matches first");
  if (btn) { btn.disabled = true; btn.textContent = "Processing..."; }
  try {
    await api("/api/queue/scan", {
      method: "POST",
      body: JSON.stringify({ username: uname }),
    });
    toast("Processing latest match...");
    if (typeof pollJobs === "function") pollJobs();
  } catch (err) {
    toast("Processing failed: " + err.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Process Latest Match"; }
  }
}

async function toggleWatcherPauseFromPopover(btnEl = null) {
  const w = state.watcher || {};
  const nextPaused = !(w.paused || String(w.phase || "") === "paused");
  if (btnEl) btnEl.disabled = true;
  try {
    const res = await api("/api/watcher/pause", {
      method: "POST",
      body: JSON.stringify({ paused: nextPaused }),
    });
    if (res && res.watcher && typeof res.watcher === "object") {
      state.watcher = res.watcher;
    } else if (state.watcher) {
      state.watcher.paused = nextPaused;
      state.watcher.phase = nextPaused ? "paused" : "idle";
    }
    updateStatusPillUi();
    renderStatusPopover();
    toast(nextPaused ? "Match watcher paused" : "Match watcher resumed");
  } catch (err) {
    toast("Could not update watcher: " + err.message);
  } finally {
    if (btnEl) btnEl.disabled = false;
  }
}

async function recheckCompanionFromPopover(btnEl = null) {
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "Checking...";
  }
  try {
    if (typeof probeLocalCompanion === "function") {
      await probeLocalCompanion({ forceHydrate: true });
    }
    updateStatusPillUi();
    renderStatusPopover();
  } catch (_) {
  } finally {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = "Check Again";
    }
  }
}

if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  document.addEventListener("click", e => {
    if (!_statusPopoverOpen) return;
    const wrap = document.querySelector(".status-wrap");
    const pop = document.getElementById("statusPopover");
    const inWrap = wrap && wrap.contains(e.target);
    const inPop = pop && pop.contains(e.target);
    if (!inWrap && !inPop) {
      closeStatusPopover();
    }
  });
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("resize", () => {
    if (_statusPopoverOpen) positionStatusPopover();
  });
}
