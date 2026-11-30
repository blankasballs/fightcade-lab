/* Home Workbench (#home): Latest Match Hero, Active Focuses (max 3), Reference Playlists & Pulse Strip */

async function loadHomeWorkbench() {
  const host = document.getElementById("homeContent");
  try {
    const u = state.username || DEFAULT_USER;
    const data = await api(`/api/home?username=${encodeURIComponent(u)}`);
    state.homeData = data;
    if (typeof data.has_companion === "boolean" && state.auth) {
      state.auth.has_companion = data.has_companion;
    }
    if (typeof data.has_byoc === "boolean" && state.auth) {
      state.auth.has_byoc = data.has_byoc;
    }
    if (data.capabilities) {
      if (typeof mergeCapabilities === "function") mergeCapabilities(data.capabilities);
      else state.capabilities = { ...state.capabilities, ...data.capabilities };
    }
    const activeGoals = (data.focus_goals && data.focus_goals.active) || [];
    state.focusGoals = activeGoals;
    if (!state.playlists.length && (activeGoals.length || (data.playlists || []).length)) {
      state.playlists = [
        ...activeGoals.map(g => ({ ...g, name: g.name || g.title, is_focus: true, focus_status: "active" })),
        ...(data.playlists || []),
      ];
    }
    renderHomeWorkbench();
  } catch (err) {
    if (host) {
      host.innerHTML = `<div class="card empty-card">Failed to load Home Workbench: ${esc(err.message)}</div>`;
    }
  }
}

function renderHomeWorkbench() {
  const host = document.getElementById("homeContent");
  if (!host) return;
  const d = state.homeData;
  if (!d) return;

  const latest = d.latest_match;
  const recent = d.recent_matches || [];
  const fg = d.focus_goals || { active: [], graduated_count: 0, max_active: 3 };
  const activeGoals = fg.active || [];
  const pls = (d.playlists || []).filter(p => !p.is_focus);
  const pulse = d.pulse || {};

  // ---- SECTION 1: LATEST MATCH HERO & FIRST-RUN WIZARD ----
  let heroHtml = "";
  const localWorkbench = typeof isLocalWorkbenchActive === "function" ? isLocalWorkbenchActive() : !isHostedMode();
  const canShowTraining = Boolean(localWorkbench && !(typeof isMobileDevice === "function" && isMobileDevice()));
  const linkState = typeof getCompanionLinkState === "function" ? getCompanionLinkState() : (localWorkbench ? "bound_healthy" : "offline_new");
  const releasesHref = esc(safeHref(typeof getCompanionReleasesUrl === "function" ? getCompanionReleasesUrl() : `${GITHUB_REPO_URL}/releases`));

  // Compact desktop Companion linkage banner when BYOC latest_match is shown while Companion needs action
  let homeLinkBannerHtml = "";
  if (isHostedMode() && state.auth.authenticated && !localWorkbench && latest) {
    const displayName = (state.auth.user && state.auth.user.discord_username) || d.username || "this account";
    if (linkState === "outdated") {
      const rangeTxt = typeof formatCompanionUpdateRange === "function" ? formatCompanionUpdateRange() : "";
      const ctaText = rangeTxt ? `Update Companion (${rangeTxt}) →` : "Update Companion →";
      homeLinkBannerHtml = `
        <div class="home-link-banner">
          <span>Your local Windows Companion${state.companionVersion ? ` (v${esc(state.companionVersion)})` : ""} needs an update for Replay Takeover.</span>
          <a class="btn-link primary sm" href="${releasesHref}" target="_blank" rel="noopener">${esc(ctaText)}</a>
        </div>
      `;
    } else if (linkState === "mismatch") {
      homeLinkBannerHtml = `
        <div class="home-link-banner">
          <span>Your local Companion is signed into a different account. Reconnect to switch to ${esc(displayName)}.</span>
          <a class="btn-link primary sm" href="fightcadelab://pair">Reconnect Companion</a>
        </div>
      `;
    } else if (linkState === "stale_token") {
      homeLinkBannerHtml = `
        <div class="home-link-banner">
          <span>Your Companion pairing expired or was rotated. Reconnect once to restore local Replay Studio and Takeover.</span>
          <a class="btn-link primary sm" href="fightcadelab://pair">Reconnect Companion</a>
        </div>
      `;
    } else if (linkState === "reachable_unbound") {
      homeLinkBannerHtml = `
        <div class="home-link-banner">
          <span>Fightcade Lab Companion is running on this PC. Connect once to unlock local matches and 1-click Replay Takeover.</span>
          <a class="btn-link primary sm" href="fightcadelab://pair">Connect Companion</a>
        </div>
      `;
    }
  }

  if (isHostedMode() && (!state.auth.authenticated || (!localWorkbench && !latest))) {
    const mobile = typeof isMobileDevice === "function" ? isMobileDevice() : false;
    if (!state.auth.authenticated) {
      const signedOutSecondaryCta = mobile
        ? `<button type="button" class="sm" onclick="openAboutExplainer()">How it stays free →</button>`
        : `<a class="btn-link" href="${releasesHref}" target="_blank" rel="noopener">Download Windows Companion →</a>`;
      heroHtml = `
        <div class="hero-card">
          <div class="hero-welcome-grid">
            <div>
              <div class="hero-eyebrow"><span class="dot"></span><span>FIGHTCADE LAB</span></div>
              <div class="hero-headline" style="font-size:22px;">3rd Strike replay review, matchup notes, and Replay Takeover.</div>
              <div class="hero-meta">Full-match Replay Studio and Replay Takeover run locally in the free Windows Companion. Sign in here to access your shared clips, playlists, and coaching replies from any device.</div>
              <div class="hero-actions">
                <a class="btn-link primary" href="/api/auth/discord/start?next=%2F">Sign in with Discord</a>
                ${signedOutSecondaryCta}
              </div>
            </div>
            <div class="hero-welcome-art">
              <img src="/assets/img/icon-512.png" alt="Fightcade Lab Astro City candy cabinet and lab flask" loading="eager" />
            </div>
          </div>
        </div>
      `;
      host.innerHTML = heroHtml;
      return;
    }

    const displayName = (state.auth.user && state.auth.user.discord_username) || d.username || "Player";
    const hasByoc = Boolean((state.auth && state.auth.has_byoc) || d.has_byoc || state.hostedByocConnected);
    const clipsCta = Number(pulse.notes_total || 0) > 0
      ? `<button class="sm" onclick="navigateTo('notes')">Open My Shared Clips →</button>`
      : "";

    let hostedActions = "";
    let heroMetaText = "";
    if (linkState === "mobile_cloud" || mobile) {
      const mobileSyncCta = !hasByoc
        ? `<button class="primary sm" onclick="navigateTo('matches')">Looking for your replays? Set up Mobile Sync →</button>`
        : "";
      hostedActions = `<div class="hero-actions">${mobileSyncCta}${clipsCta}</div>`;
      heroMetaText = "Your shared moments, playlists, and coaching replies stay accessible here. Link your own free cloud storage in the Windows Companion on your PC to stream full 60fps replays on mobile.";
    } else {
      const byocSetupCta = !hasByoc
        ? `<button class="sm" onclick="navigateTo('matches')">Set up mobile replay sync →</button>`
        : "";
      let companionCta = "";
      let companionHint = "";
      const uriFallback = state.companionUriRegistered === false
        ? ` If the button doesn't open, right-click the Fightcade Lab tray icon and choose Pair Browser.`
        : "";
      if (linkState === "outdated") {
        const rangeTxt = typeof formatCompanionUpdateRange === "function" ? formatCompanionUpdateRange() : "";
        const ctaText = rangeTxt ? `Update Windows Companion (${rangeTxt}) →` : "Update Windows Companion →";
        companionCta = `<a class="btn-link primary sm" href="${releasesHref}" target="_blank" rel="noopener">${esc(ctaText)}</a>`;
        companionHint = `<div style="font-size:11.5px; color:var(--muted); margin-top:8px;">Your installed Windows Companion is outdated. Install the latest version to reconnect Replay Studio and Takeover.</div>`;
      } else if (linkState === "mismatch") {
        companionCta = `<a class="btn-link primary sm" href="fightcadelab://pair">Reconnect Companion for ${esc(displayName)}</a>`;
        companionHint = `<div style="font-size:11.5px; color:var(--muted); margin-top:8px;">Your local Companion is connected to a different account. Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.${uriFallback}</div>`;
      } else if (linkState === "stale_token") {
        companionCta = `<a class="btn-link primary sm" href="fightcadelab://pair">Reconnect Companion</a>`;
        companionHint = `<div style="font-size:11.5px; color:var(--muted); margin-top:8px;">Reconnect needed: your Companion pairing expired or was rotated. Click Reconnect Companion to pair again.${uriFallback}</div>`;
      } else if (linkState === "reachable_unbound") {
        companionCta = `<a class="btn-link primary sm" href="fightcadelab://pair">Connect Companion</a>`;
        companionHint = `<div style="font-size:11.5px; color:var(--muted); margin-top:8px;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.${uriFallback}</div>`;
      } else if (linkState === "offline_linked") {
        companionCta = `<a class="btn-link primary sm" href="fightcadelab://pair">Connect Companion</a>`;
        companionHint = `<div style="font-size:11.5px; color:var(--muted); margin-top:8px;">Already running in your tray? Make sure your browser allowed local device access for fightcadelab.com (Brave users: allow Shields for this site).${uriFallback}</div>`;
      } else {
        companionCta = `<a class="btn-link primary sm" href="${releasesHref}" target="_blank" rel="noopener">Download Windows Companion →</a>`;
        companionHint = `<div style="font-size:11.5px; color:var(--muted); margin-top:8px;">Already running in your tray? Make sure your browser allowed local device access for fightcadelab.com (Brave users: allow Shields for this site).</div>`;
      }
      hostedActions = `<div class="hero-actions">${companionCta}${byocSetupCta}${clipsCta}</div>${companionHint}`;
      heroMetaText = "Connect the Windows Companion to review full local matches and launch Replay Takeover right here. Your shared moments, playlists, and coaching replies stay accessible on any device.";
    }

    heroHtml = `
      ${homeLinkBannerHtml}
      <div class="hero-card">
        <div class="hero-welcome-grid">
          <div>
            <div class="hero-eyebrow"><span class="dot"></span><span>FIGHTCADE LAB · CLOUD</span></div>
            <div class="hero-headline" style="font-size:22px;">Welcome back, ${esc(displayName)}</div>
            <div class="hero-meta">${heroMetaText}</div>
            ${hostedActions}
          </div>
          <div class="hero-welcome-art">
            <img src="/assets/img/icon-512.png" alt="Fightcade Lab Astro City candy cabinet and lab flask" loading="eager" />
          </div>
        </div>
      </div>
    `;
  } else if (!latest) {
    const env = (state.capabilities && state.capabilities.environment) || {};
    const checkBadge = (ok, label) =>
      `<span class="pill ${ok ? "ready" : "unproc"}">${ok ? "✓" : "○"} ${esc(label)}</span>`;
    const isDirectLocal = !isHostedMode();
    const missingFast = env.fbneo_found && env.fast_fbneo_found === false;
    const missingFfmpeg = env.ffmpeg_found === false;
    const installFastBtn = (localWorkbench && missingFast)
      ? `<button id="btnHomeInstallFastFbneo" type="button" class="sm primary" onclick="installExternalToolFromUi('install_fast_fbneo', this)">Download Fast Capture Engine</button>`
      : "";
    const installFfmpegBtn = (localWorkbench && missingFfmpeg)
      ? `<button id="btnHomeInstallFfmpeg" type="button" class="sm primary" onclick="installExternalToolFromUi('install_ffmpeg', this)">Download FFmpeg</button>`
      : "";
    const registerUriBtn = (localWorkbench && env.uri_scheme_registered === false)
      ? `<button class="sm" onclick="registerCompanionUriFromUi()">⚡ Register fightcadelab:// Links</button>`
      : "";
    const pairBtn = isDirectLocal
      ? `<button class="sm" onclick="pairLocalCompanionWithBrowser()">🔗 Pair with Browser</button>`
      : "";
    const extraBtnsHtml = [installFastBtn, installFfmpegBtn, registerUriBtn, pairBtn].filter(Boolean).join("");
    const wizardChecks = `
        <div class="row" style="gap:6px; margin:8px 0 12px;">
          ${checkBadge(env.fbneo_found, "Fightcade FBNeo")}
          ${checkBadge(env.rom_found, "3S ROM")}
          ${missingFast ? checkBadge(false, "Fast Capture Engine") : ""}
          ${missingFfmpeg ? checkBadge(false, "FFmpeg") : ""}
        </div>
        ${extraBtnsHtml ? `<div class="row" style="gap:8px; margin-bottom:6px;">${extraBtnsHtml}</div>` : ""}
        ${isDirectLocal ? `<div style="font-size:11.5px; color:var(--muted); margin-bottom:12px;">Your browser may ask permission to connect to the local Fightcade Lab Companion. Click Allow.</div>` : ""}
      `;
    heroHtml = `
      ${homeLinkBannerHtml}
      <div class="hero-card">
        <div class="hero-welcome-grid">
          <div>
            <div class="hero-eyebrow"><span class="dot"></span><span>WELCOME TO FIGHTCADE LAB</span></div>
            <div class="hero-headline" style="font-size:22px;">Sync your Fightcade match history to get started</div>
            <div class="hero-meta">Pull your recent 3rd Strike sets, review 60fps replays with toggleable overlays, and jump straight into Replay Takeover.</div>
            ${wizardChecks}
            <div class="row" style="max-width:560px; flex-wrap:wrap; gap:8px;">
              <input id="homeFirstUser" class="input" style="flex:1; min-width:170px;" value="${esc(state.username || DEFAULT_USER)}" placeholder="Fightcade username" />
              <button class="primary" onclick="homeFirstRunProcessLatest()">▶ Process My Latest Match</button>
              <button class="sm" onclick="homeFirstRunRefresh()">Refresh Only</button>
              ${canShowTraining ? `<button id="btnHomeTrainingMode" type="button" class="sm" onclick="openFreeformTrainingModal()">Training Mode</button>` : ""}
            </div>
          </div>
          <div class="hero-welcome-art">
            <img src="/assets/img/icon-512.png" alt="Fightcade Lab Astro City candy cabinet and lab flask" loading="eager" />
          </div>
        </div>
      </div>
    `;
  } else {
    const relTime = formatRelativeTime(latest.date, latest.date_str);
    const rankedLbl = latest.ranked ? "RANKED" : "CASUAL";
    const statusPill = (latest.status === "processing" || latest.status === "queued")
      ? `<span class="pill busy">◌ ${esc((latest.job && latest.job.message) || "Rendering...")}</span>`
      : "";

    const heroHeadlineHtml = formatMatchLabelHtml(latest, { defaultSelfName: state.username });

    const metaParts = [];
    if (latest.self_score != null && latest.opp_score != null && (latest.self_score || latest.opp_score)) {
      metaParts.push(`Score ${latest.self_score}–${latest.opp_score}`);
    }
    if (latest.mobile_round_count || latest.round_count) {
      metaParts.push(`${latest.mobile_round_count || latest.round_count} rounds`);
    }
    if (latest.duration_s > 0) metaParts.push(formatDuration(latest.duration_s));
    if (latest.status === "ready" && latest.has_overlay_data === false) {
      metaParts.push("Generate overlays in Studio");
    }

    const playableWhileStreaming = (latest.status === "processing" || latest.status === "queued") && Number(latest.mobile_round_count || 0) > 0;
    const primaryCta = latest.status === "ready"
      ? `<button class="primary cta-primary" onclick="openMatchFromHome(${escJsAttr(latest.quark_id)})">▶ Open in Studio</button>`
      : playableWhileStreaming
        ? `<button class="emerald cta-primary" onclick="openMatchFromHome(${escJsAttr(latest.quark_id)})">▶ Open in Studio (1–${Number(latest.mobile_round_count || 0)}R)</button>`
        : (latest.status === "processing" || latest.status === "queued")
          ? `<button class="cta-primary" disabled>Rendering...</button>`
          : `<button class="primary cta-primary" onclick="processMatch(${escJsAttr(latest.quark_id)}, ${Number(latest.perspective || 1)})">Process Match</button>`;

    let aiCta = "";
    if (latest.has_report && latest.report_url) {
      aiCta = `<button type="button" class="cta-sec" onclick="openReport(${escJsAttr(latest.report_url)}, 'home')">✨ AI Breakdown</button>`;
    } else if (latest.has_telemetry && isProCorpusEnabled()) {
      aiCta = `<button class="cta-sec" onclick="triggerMatchBreakdown(${escJsAttr(latest.quark_id)}, ${Number(latest.perspective || 1)})">✨ AI Breakdown</button>`;
    }

    const needsBlobHero = Boolean(
      latest.preview_video_url &&
      typeof isCompanionBound === "function" &&
      isCompanionBound() &&
      typeof _isCompanionLocalMediaUrl === "function" &&
      _isCompanionLocalMediaUrl(latest.preview_video_url)
    );
    const previewInner = latest.preview_video_url
      ? (needsBlobHero
        ? `<video id="homeHeroPreviewVideo" muted preload="metadata" playsinline></video>`
        : `<video id="homeHeroPreviewVideo" muted preload="metadata" playsinline src="${esc(safeHref(latest.preview_video_url))}#t=2.5"></video>`)
      : `<div style="width:100%;height:100%;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:12px;">${latest.status === "ready" ? "4:3 Ready" : "Process to render 60fps"}</div>`;

    const recentPills = recent.map(m => {
      const sc = (m.self_score != null && m.opp_score != null && (m.self_score || m.opp_score))
        ? ` · ${m.self_score}–${m.opp_score}` : "";
      const onclick = m.status === "ready"
        ? `openMatchFromHome(${escJsAttr(m.quark_id)})`
        : `navigateTo('matches')`;
      const lbl = formatMatchLabelText(m, { defaultSelfName: state.username, showRank: false });
      return `<button class="recent-pill" onclick="${onclick}">${esc(lbl)}${esc(sc)}</button>`;
    }).join("");

    heroHtml = `
      ${homeLinkBannerHtml}
      <div class="hero-card">
        <div class="hero-top">
          <div>
            <div class="hero-eyebrow">
              <span class="dot"></span>
              <span>LATEST MATCH${relTime ? ` · ${esc(relTime.toUpperCase())}` : ""} · ${rankedLbl}</span>
              ${statusPill}
            </div>
            <div class="hero-headline">${heroHeadlineHtml}</div>
            <div class="hero-meta">${esc(metaParts.join("  ·  "))}</div>
            <div class="hero-actions">
              ${primaryCta}
              ${canShowTraining ? `<button id="btnHomeTrainingMode" type="button" class="cta-sec" onclick="openFreeformTrainingModal()">Training Mode</button>` : ""}
              ${aiCta}
            </div>
          </div>
          <div class="hero-preview" onclick="${(latest.status === "ready" || playableWhileStreaming) ? `openMatchFromHome(${escJsAttr(latest.quark_id)})` : `navigateTo('matches')`}">
            ${previewInner}
            <div class="hero-preview-play">
              <div class="hero-play-circle">▶</div>
            </div>
            <span class="hero-preview-tag mono">60fps · 4:3</span>
          </div>
        </div>
        <div class="hero-recent-strip">
          <div class="row" style="gap:6px;">
            <span style="font-size:12px; font-weight:700; color:var(--muted-dim);">Recent sets:</span>
            ${recentPills || `<span style="font-size:12px; color:var(--muted);">No earlier matches cached yet</span>`}
          </div>
          <a href="#matches" style="font-size:12.5px; font-weight:700;" onclick="event.preventDefault(); navigateTo('matches');">All Matches →</a>
        </div>
      </div>
    `;
  }

  // ---- SECTION 2: ACTIVE FOCUSES + REFERENCE PLAYLISTS ----
  const atGoalCap = activeGoals.length >= (fg.max_active || 3);

  const goalsBody = activeGoals.length
    ? activeGoals.map(g => {
        const cnt = Number(g.item_count ?? (g.items || []).length);
        const badge = g.trend_hint
          ? `<span class="pill ready">${esc(g.trend_hint)}</span>`
          : (g.matchup_char
            ? `<span class="pill note">vs ${esc(g.matchup_char)}</span>`
            : (g.source_insight_id ? `<span class="pill cached">From AI Checkup</span>` : ""));

        const clipSummary = cnt > 0
          ? `${cnt} clip${cnt === 1 ? "" : "s"}`
          : "Mental cue · 0 clips";
        const extraDesc = g.description
          ? ` · ${g.description.slice(0, 110)}${g.description.length > 110 ? "…" : ""}`
          : ((g.tags && g.tags.length) ? ` · ${g.tags.join(", ")}` : "");

        const playControls = cnt > 0
          ? `<button class="sm" data-tip="Watch clips in looping study reel" onclick="openWatchMode(${escJsAttr(g.id)})">Watch</button>`
          : `<span class="goal-empty-hint">Add clips during review</span>`;

        return `
          <div class="goal-row">
            <div class="row-between" style="margin-bottom:2px;">
              <div class="goal-row-title">
                <span class="dot"></span>
                <span>${esc(g.title || g.name)}</span>
              </div>
              ${badge}
            </div>
            <div class="goal-row-meta">${esc(clipSummary + extraDesc)}</div>
            <div class="goal-row-actions">
              <div class="row" style="gap:6px;">
                ${playControls}
                <button class="sm ghost" onclick="openGoalModal(${escJsAttr(g.id)})" data-tip="Edit focus">Edit</button>
              </div>
              <button class="sm ghost" onclick="graduateFocusGoal(${escJsAttr(g.id)})" data-tip="Mark this focus as mastered (clips stay archived)">Graduate ✓</button>
            </div>
          </div>
        `;
      }).join("")
    : `<div class="empty-inline">Pinned playlists (max 3): your current training priorities.<br/><button class="sm primary" style="margin-top:10px;" onclick="openGoalModal()">+ Add First Focus</button></div>`;

  const plBody = pls.length
    ? pls.map(p => {
        const cnt = Number(p.item_count ?? (p.items || []).length);
        const shareTxt = p.shareable ? " · Shareable" : "";
        const subLine = `${cnt} clip${cnt === 1 ? "" : "s"}${shareTxt}`;
        return `
          <div class="pl-row">
            <div class="pl-icon ${esc(p.kind || "drill")}">▶</div>
            <div class="pl-info">
              <div class="pl-name">${esc(p.name)}</div>
              <div class="pl-meta">${esc(subLine)}</div>
            </div>
            <div class="row" style="gap:5px; flex-wrap:nowrap;">
              <button class="sm" data-tip="Open looping study reel with toggleable overlays" onclick="openWatchMode(${escJsAttr(p.id)})" ${cnt === 0 ? "disabled" : ""}>Watch</button>
              <button class="sm ghost pl-focus-btn" data-tip="${atGoalCap ? "Max 3 active focuses: graduate or unpin one first" : "Pin as an Active Focus"}" onclick="promotePlaylistToFocus(${escJsAttr(p.id)})">📌 Focus</button>
            </div>
          </div>
        `;
      }).join("")
    : `<div class="empty-inline">All playlists: watch, practice in Takeover, or pin any as an Active Focus.<br/><button class="sm primary" style="margin-top:10px;" onclick="openPlaylistModal()">+ New Playlist</button></div>`;

  // ---- SECTION 3: COMPACT BOTTOM PULSE STRIP ----
  const notesSummary = `${pulse.notes_total || 0} saved moments across ${pulse.matchups_count || 0} matchups`;
  const li = pulse.latest_insight;
  const insightSummary = li
    ? `${li.title}${li.top_habit ? ` · ${li.top_habit}` : ""}`
    : "Run a Hybrid VLM + RAM checkup to discover recurring leaks";

  host.innerHTML = `
    ${heroHtml}

    <div class="workbench-grid">
      <div class="wb-card">
        <div class="wb-card-head">
          <div>
            <div class="wb-card-title">
              <span>Active Focuses</span>
              <span class="pill ready mono">${activeGoals.length}/${fg.max_active || 3}</span>
            </div>
            <div class="wb-card-sub">Pinned playlists (max 3): your current training priorities.</div>
          </div>
          <button class="sm" style="border-color:rgba(56,189,248,0.5); color:var(--accent-fg);" onclick="openGoalModal()" data-tip="${atGoalCap ? "Max 3 active focuses: graduate or unpin one first" : "Add a new Active Focus (max 3 active)"}">+ Add Focus</button>
        </div>
        <div>${goalsBody}</div>
        <div class="wb-card-footer">
          <span>${fg.graduated_count || 0} graduated focus${fg.graduated_count === 1 ? "" : "es"} mastered</span>
          <a href="#" style="font-weight:700;" onclick="event.preventDefault(); openGraduatedModal();">Graduated history →</a>
        </div>
      </div>

      <div class="wb-card">
        <div class="wb-card-head">
          <div>
            <div class="wb-card-title">Playlists</div>
            <div class="wb-card-sub">All playlists: watch, practice in Takeover, or pin any as an Active Focus.</div>
          </div>
          <button class="sm" data-tip="Create a new playlist" onclick="openPlaylistModal()">+ New Playlist</button>
        </div>
        <div>${plBody}</div>
        <div class="wb-card-footer">
          <span>${d.playlists_total ?? pls.length} playlist${(d.playlists_total ?? pls.length) === 1 ? "" : "s"}</span>
          <a href="#playlists" style="font-weight:700;" onclick="event.preventDefault(); navigateTo('playlists');">All Playlists →</a>
        </div>
      </div>
    </div>

    <div class="pulse-grid ${isProCorpusEnabled() ? "" : "single-col"}">
      <div class="pulse-card" onclick="navigateTo('notes')">
        <div class="pulse-icon notes">✎</div>
        <div style="min-width:0;">
          <div style="font-weight:800; font-size:14.5px;">Matchup Notebook</div>
          <div style="font-size:12.5px; color:var(--muted);">${esc(notesSummary)}</div>
        </div>
        <span class="pulse-cta">Open Notes →</span>
      </div>
      ${isProCorpusEnabled() ? `
      <div class="pulse-card" onclick="navigateTo('insights')">
        <div class="pulse-icon insights">✦</div>
        <div style="min-width:0;">
          <div style="font-weight:800; font-size:14.5px;">Latest AI &amp; Top-Rank Checkup</div>
          <div style="font-size:12.5px; color:var(--muted);">${esc(insightSummary)}</div>
        </div>
        <span class="pulse-cta">Open Insights →</span>
      </div>` : ""}
    </div>
  `;

  if (
    latest &&
    latest.preview_video_url &&
    typeof isCompanionBound === "function" &&
    isCompanionBound() &&
    typeof _isCompanionLocalMediaUrl === "function" &&
    _isCompanionLocalMediaUrl(latest.preview_video_url) &&
    typeof resolveMediaSrc === "function"
  ) {
    const targetRaw = latest.preview_video_url;
    resolveMediaSrc(`${targetRaw}#t=2.5`, "home_hero").then(blobSrc => {
      const hv = document.getElementById("homeHeroPreviewVideo");
      if (hv && blobSrc) {
        hv.src = blobSrc;
        hv.load();
      }
    }).catch(() => {});
  }
}

async function homeFirstRunRefresh() {
  const inp = document.getElementById("homeFirstUser");
  const u = (inp ? inp.value : state.username || DEFAULT_USER).trim();
  if (!u) return;
  if (u.toLowerCase() !== (state.username || "").toLowerCase()) {
    state.filter = "all";
    state.selfCharFilter = "";
    state.oppCharFilter = "";
  }
  state.username = u;
  localStorage.setItem("fc_mobile_user", u);
  const matchInp = document.getElementById("usernameInput");
  if (matchInp) matchInp.value = u;
  try { await api("/api/onboarding", { method: "POST", body: JSON.stringify({ username: u }) }); } catch (_) {}
  await refreshFromFightcade(false, u);
  await loadHomeWorkbench();
}

async function homeFirstRunProcessLatest() {
  const inp = document.getElementById("homeFirstUser");
  const u = (inp ? inp.value : state.username || DEFAULT_USER).trim();
  if (!u) return toast("Enter your Fightcade username first.");
  if (u.toLowerCase() !== (state.username || "").toLowerCase()) {
    state.filter = "all";
    state.selfCharFilter = "";
    state.oppCharFilter = "";
  }
  state.username = u;
  localStorage.setItem("fc_mobile_user", u);
  const matchInp = document.getElementById("usernameInput");
  if (matchInp) matchInp.value = u;
  try { await api("/api/onboarding", { method: "POST", body: JSON.stringify({ username: u, completed: true }) }); } catch (_) {}
  await refreshFromFightcade(false, u);
  await loadHomeWorkbench();
  const latest = state.homeData && state.homeData.latest_match;
  if (latest && latest.quark_id) {
    if (latest.status === "ready") {
      openMatchFromHome(latest.quark_id);
    } else {
      await processMatch(latest.quark_id, latest.perspective || 1);
    }
  }
}

async function registerCompanionUriFromUi() {
  try {
    const res = await api("/api/onboarding", { method: "POST", body: JSON.stringify({ action: "register_uri" }) });
    toast(res.ok ? "Registered fightcadelab:// Takeover links!" : "URI registration failed.");
  } catch (err) {
    toast("URI registration failed: " + err.message);
  }
}

function openMatchFromHome(qid) {
  state.returnView = "home";
  openMatch(qid);
}

// ---------- UNIFIED FOCUS LIFECYCLE & MODALS ----------
async function loadFocusGoals() {
  try {
    const u = state.username || DEFAULT_USER;
    const res = await api(`/api/focus-goals?status=all&owner=${encodeURIComponent(u)}&username=${encodeURIComponent(u)}`);
    const all = res.goals || [];
    state.focusGoals = all.filter(g => g.status === "active");
    state.graduatedGoals = all.filter(g => g.status === "graduated");
    if (typeof renderComposerCollectionPicker === "function") renderComposerCollectionPicker();
    if (typeof renderNotesList === "function" && state.activeView === "studio") renderNotesList();
    if (typeof renderHubNotesControls === "function" && state.activeView === "notes") renderHubNotesControls();
  } catch (_) {}
}

async function _syncCollectionsAfterChange() {
  await Promise.all([loadPlaylists(state.activeView === "notes" && state.notesSubView === "playlists"), loadFocusGoals()]);
  if (state.activeView === "home") await loadHomeWorkbench();
  if (state.activeView === "studio") {
    if (typeof renderComposerCollectionPicker === "function") renderComposerCollectionPicker();
    if (typeof renderNotesList === "function") renderNotesList();
  }
}

async function promotePlaylistToFocus(plId) {
  try {
    const res = await api(`/api/playlists/${encodeURIComponent(plId)}`, {
      method: "PATCH",
      body: JSON.stringify({ is_focus: true, focus_status: "active" }),
    });
    toast(`Pinned "${res.playlist.name}" as Active Focus!`);
    await _syncCollectionsAfterChange();
  } catch (err) {
    toast(err.message);
  }
}

async function unpinFocusToPlaylist(plId) {
  try {
    const res = await api(`/api/playlists/${encodeURIComponent(plId)}`, {
      method: "PATCH",
      body: JSON.stringify({ is_focus: false, focus_status: null }),
    });
    toast(`Moved "${res.playlist.name}" to Playlists`);
    await _syncCollectionsAfterChange();
  } catch (err) {
    toast(err.message);
  }
}

function openGoalModal(goalId = null, prefill = null) {
  return openPlaylistModal(goalId, null, { defaultPinFocus: true, prefill });
}

function closeGoalModal() {
  return closePlaylistModal();
}

async function graduateFocusGoal(goalId) {
  if (!confirm("Graduate this Active Focus to your mastered history? (Its clips will stay archived and viewable.)")) return;
  try {
    await api(`/api/playlists/${encodeURIComponent(goalId)}`, {
      method: "PATCH",
      body: JSON.stringify({ focus_status: "graduated" }),
    });
    toast("Focus graduated! 🎉");
    await _syncCollectionsAfterChange();
  } catch (err) {
    toast(err.message);
  }
}

async function openGraduatedModal() {
  await Promise.all([loadFocusGoals(), loadPlaylists(false)]);
  const host = document.getElementById("graduatedList");
  const list = getGraduatedFocuses();
  if (!list.length) {
    host.innerHTML = `<div class="empty-inline">No graduated focuses yet. Master an Active Focus and click <strong>Graduate ✓</strong> to archive your progress!</div>`;
  } else {
    host.innerHTML = list.map(g => {
      const cnt = Number(g.item_count ?? (g.items || []).length);
      return `
        <div class="goal-row">
          <div class="row-between">
            <strong>✓ ${esc(g.title || g.name)}</strong>
            <div class="row" style="gap:6px;">
              <span class="pill">${cnt} clip${cnt === 1 ? "" : "s"}</span>
              <span class="pill ready">${esc((g.graduated_at || g.updated_at || "").slice(0, 10))}</span>
            </div>
          </div>
          ${g.description ? `<div style="font-size:12.5px; color:var(--muted); margin-top:4px;">${esc(g.description)}</div>` : ""}
          <div class="row" style="margin-top:8px;">
            ${cnt > 0 ? `<button class="sm" onclick="closeGraduatedModal(); openWatchMode(${escJsAttr(g.id)})">Watch</button>` : ""}
            <button class="sm primary" onclick="reactivateFocusGoal(${escJsAttr(g.id)}, true)">Reactivate</button>
            <button class="sm" onclick="unpinFocusToPlaylist(${escJsAttr(g.id)}).then(() => openGraduatedModal())">Move to Playlists</button>
            <button class="sm danger" onclick="deleteFocusGoalById(${escJsAttr(g.id)}, true)">Delete</button>
          </div>
        </div>
      `;
    }).join("");
  }
  document.getElementById("graduatedModal").classList.remove("hidden");
  if (typeof pushModalHistory === "function") pushModalHistory("graduated");
}

function closeGraduatedModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("graduatedModal");
  const wasOpen = Boolean(modal && !modal.classList.contains("hidden"));
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("graduated");
  }
}

async function reactivateFocusGoal(goalId, reopenModal = false) {
  try {
    await api(`/api/playlists/${encodeURIComponent(goalId)}`, {
      method: "PATCH",
      body: JSON.stringify({ focus_status: "active" }),
    });
    toast("Focus reactivated!");
    await _syncCollectionsAfterChange();
    if (reopenModal) openGraduatedModal();
  } catch (err) {
    toast(err.message);
  }
}

async function deleteFocusGoalById(goalId, reopenModal = false) {
  if (!confirm("Permanently delete this Focus? (Your underlying notes and replays will not be deleted.)")) return;
  try {
    await api(`/api/playlists/${encodeURIComponent(goalId)}`, { method: "DELETE" });
    toast("Deleted");
    await _syncCollectionsAfterChange();
    if (reopenModal) openGraduatedModal();
  } catch (err) {
    toast(err.message);
  }
}

// ---------- FREEFORM TRAINING MODE LAUNCHER ----------
const FREEFORM_TRAINING_PREFS_KEY = "fc_freeform_training_prefs";

const PLAYABLE_3S_ROSTER = [
  { id: 14, key: "akuma", name: "Akuma", sa_names: ["SA1: Messatsu-Gou Hadou", "SA2: Messatsu-Gou Shoryu", "SA3: Messatsu-Gou Rasen"] },
  { id: 1, key: "alex", name: "Alex", sa_names: ["SA1: Hyper Bomb", "SA2: Boomerang Raid", "SA3: Stun Gun Headbutt"] },
  { id: 16, key: "chunli", name: "Chun-Li", sa_names: ["SA1: Kikosho", "SA2: Houyoku-Sen", "SA3: Tensei Ranka"] },
  { id: 4, key: "dudley", name: "Dudley", sa_names: ["SA1: Rocket Upper", "SA2: Rolling Thunder", "SA3: Corkscrew Blow"] },
  { id: 8, key: "elena", name: "Elena", sa_names: ["SA1: Spinning Beat", "SA2: Brave Dance", "SA3: Healing"] },
  { id: 6, key: "hugo", name: "Hugo", sa_names: ["SA1: Gigas Breaker", "SA2: Megaton Press", "SA3: Hammer Frenzy"] },
  { id: 7, key: "ibuki", name: "Ibuki", sa_names: ["SA1: Kasumi Suzaku", "SA2: Yoroi Doushi", "SA3: Yami Shigure"] },
  { id: 11, key: "ken", name: "Ken", sa_names: ["SA1: Shoryureppa", "SA2: Shinryuken", "SA3: Shippu Jinraikyaku"] },
  { id: 17, key: "makoto", name: "Makoto", sa_names: ["SA1: Seichusen Godanzuki", "SA2: Abare Tosanami", "SA3: Tanden Renki"] },
  { id: 5, key: "necro", name: "Necro", sa_names: ["SA1: Magnetic Storm", "SA2: Slam Dance", "SA3: Electric Snake"] },
  { id: 9, key: "oro", name: "Oro", sa_names: ["SA1: Kishin Riki", "SA2: Yagyou Dama", "SA3: Tengu Stone"] },
  { id: 18, key: "q", name: "Q", sa_names: ["SA1: Critical Combo Attack", "SA2: Deadly Double Combination", "SA3: Total Destruction"] },
  { id: 20, key: "remy", name: "Remy", sa_names: ["SA1: Supersonic", "SA2: Vierge a la Chaise", "SA3: Blue Nocturne"] },
  { id: 2, key: "ryu", name: "Ryu", sa_names: ["SA1: Shinku Hadoken", "SA2: Shin Shoryuken", "SA3: Denjin Hadoken"] },
  { id: 12, key: "sean", name: "Sean", sa_names: ["SA1: Hadou Burst", "SA2: Shoryu Cannon", "SA3: Hyper Tornado"] },
  { id: 19, key: "twelve", name: "Twelve", sa_names: ["SA1: X.N.D.L.", "SA2: X.F.L.A.T.", "SA3: X.C.O.P.Y."] },
  { id: 13, key: "urien", name: "Urien", sa_names: ["SA1: Tyrant Slaughter", "SA2: Temporal Thunder", "SA3: Aegis Reflector"] },
  { id: 10, key: "yang", name: "Yang", sa_names: ["SA1: Raishin Mahhaken", "SA2: Tenshin Senkyutai", "SA3: Sei'ei Enbu"] },
  { id: 3, key: "yun", name: "Yun", sa_names: ["SA1: You Hou", "SA2: Sourai Rengeki", "SA3: Genei Jin"] },
];

const _PLAYABLE_3S_BY_KEY = Object.fromEntries(PLAYABLE_3S_ROSTER.map(c => [c.key, c]));

function _normalizeTrainingCharKey(raw) {
  const slug = String(raw || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  if (!slug) return "";
  if (_PLAYABLE_3S_BY_KEY[slug]) return slug;
  if (slug === "gouki" || slug === "shinakuma") return "akuma";
  if (slug === "chun") return "chunli";
  return "";
}

function _clampTrainingSa(raw, fallback = 1) {
  const n = Number(raw);
  if (n === 1 || n === 2 || n === 3) return n;
  return fallback;
}

function _getDefaultFreeformTrainingPrefs() {
  const counts = {};
  const d = state.homeData || {};
  const candidates = [];
  if (d.latest_match) candidates.push(d.latest_match);
  if (Array.isArray(d.recent_matches)) candidates.push(...d.recent_matches);
  for (const m of candidates) {
    const k = _normalizeTrainingCharKey(m && m.self_char);
    if (k) counts[k] = (counts[k] || 0) + 1;
  }
  let topChar = "";
  let topCount = 0;
  for (const [k, cnt] of Object.entries(counts)) {
    if (cnt > topCount) {
      topChar = k;
      topCount = cnt;
    }
  }
  const p1Char = topChar || "akuma";
  const p2Char = p1Char === "chunli" ? "ken" : "chunli";
  const p2Sa = p2Char === "chunli" ? 2 : 3;
  return { p1_char: p1Char, p1_sa: 1, p2_char: p2Char, p2_sa: p2Sa };
}

function _loadFreeformTrainingPrefs() {
  const defaults = _getDefaultFreeformTrainingPrefs();
  try {
    const raw = localStorage.getItem(FREEFORM_TRAINING_PREFS_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return defaults;
    return {
      p1_char: _normalizeTrainingCharKey(parsed.p1_char) || defaults.p1_char,
      p1_sa: _clampTrainingSa(parsed.p1_sa, defaults.p1_sa),
      p2_char: _normalizeTrainingCharKey(parsed.p2_char) || defaults.p2_char,
      p2_sa: _clampTrainingSa(parsed.p2_sa, defaults.p2_sa),
    };
  } catch (_) {
    return defaults;
  }
}

function _saveFreeformTrainingPrefs(prefs) {
  try {
    localStorage.setItem(FREEFORM_TRAINING_PREFS_KEY, JSON.stringify({
      p1_char: _normalizeTrainingCharKey(prefs.p1_char) || "akuma",
      p1_sa: _clampTrainingSa(prefs.p1_sa, 1),
      p2_char: _normalizeTrainingCharKey(prefs.p2_char) || "chunli",
      p2_sa: _clampTrainingSa(prefs.p2_sa, 2),
    }));
  } catch (_) {}
}

function _populateTrainingCharSelect(selEl, selectedKey) {
  if (!selEl) return;
  selEl.innerHTML = PLAYABLE_3S_ROSTER.map(c =>
    `<option value="${esc(c.key)}"${c.key === selectedKey ? " selected" : ""}>${esc(c.name)}</option>`
  ).join("");
  selEl.value = selectedKey;
}

function _populateTrainingSaSelect(selEl, charKey, selectedSa) {
  if (!selEl) return;
  const entry = _PLAYABLE_3S_BY_KEY[charKey] || PLAYABLE_3S_ROSTER[0];
  const saNum = _clampTrainingSa(selectedSa, 1);
  selEl.innerHTML = entry.sa_names.map((label, idx) => {
    const n = idx + 1;
    return `<option value="${n}"${n === saNum ? " selected" : ""}>${esc(label)}</option>`;
  }).join("");
  selEl.value = String(saNum);
}

function openFreeformTrainingModal() {
  const modal = document.getElementById("trainingModal");
  if (!modal) return;
  const prefs = _loadFreeformTrainingPrefs();
  const p1CharEl = document.getElementById("trainingP1Char");
  const p1SaEl = document.getElementById("trainingP1Sa");
  const p2CharEl = document.getElementById("trainingP2Char");
  const p2SaEl = document.getElementById("trainingP2Sa");
  const errEl = document.getElementById("trainingModalError");
  const launchBtn = document.getElementById("btnLaunchFreeformTraining");

  _populateTrainingCharSelect(p1CharEl, prefs.p1_char);
  _populateTrainingSaSelect(p1SaEl, prefs.p1_char, prefs.p1_sa);
  _populateTrainingCharSelect(p2CharEl, prefs.p2_char);
  _populateTrainingSaSelect(p2SaEl, prefs.p2_char, prefs.p2_sa);
  if (errEl) {
    errEl.textContent = "";
    errEl.classList.add("hidden");
  }
  if (launchBtn) {
    launchBtn.disabled = false;
    launchBtn.textContent = "▶ Launch Training";
  }

  modal.classList.remove("hidden");
  if (typeof pushModalHistory === "function") pushModalHistory("training");
}

function closeFreeformTrainingModal({ fromPopstate = false, consumeSentinel = false } = {}) {
  const modal = document.getElementById("trainingModal");
  const wasOpen = Boolean(modal && !modal.classList.contains("hidden"));
  if (modal) modal.classList.add("hidden");
  if (!fromPopstate && wasOpen && !consumeSentinel && typeof popModalHistory === "function") {
    popModalHistory("training");
  }
}

function onFreeformCharChange(side) {
  const isP1 = side === "p1";
  const charEl = document.getElementById(isP1 ? "trainingP1Char" : "trainingP2Char");
  const saEl = document.getElementById(isP1 ? "trainingP1Sa" : "trainingP2Sa");
  if (!charEl || !saEl) return;
  const charKey = _normalizeTrainingCharKey(charEl.value) || "akuma";
  const curSa = _clampTrainingSa(saEl.value, 1);
  _populateTrainingSaSelect(saEl, charKey, curSa);
}

function swapFreeformTrainingSides() {
  const p1CharEl = document.getElementById("trainingP1Char");
  const p1SaEl = document.getElementById("trainingP1Sa");
  const p2CharEl = document.getElementById("trainingP2Char");
  const p2SaEl = document.getElementById("trainingP2Sa");
  if (!p1CharEl || !p1SaEl || !p2CharEl || !p2SaEl) return;

  const oldP1Char = _normalizeTrainingCharKey(p1CharEl.value) || "akuma";
  const oldP1Sa = _clampTrainingSa(p1SaEl.value, 1);
  const oldP2Char = _normalizeTrainingCharKey(p2CharEl.value) || "chunli";
  const oldP2Sa = _clampTrainingSa(p2SaEl.value, 1);

  p1CharEl.value = oldP2Char;
  _populateTrainingSaSelect(p1SaEl, oldP2Char, oldP2Sa);
  p2CharEl.value = oldP1Char;
  _populateTrainingSaSelect(p2SaEl, oldP1Char, oldP1Sa);
}

async function launchFreeformTraining() {
  const p1CharEl = document.getElementById("trainingP1Char");
  const p1SaEl = document.getElementById("trainingP1Sa");
  const p2CharEl = document.getElementById("trainingP2Char");
  const p2SaEl = document.getElementById("trainingP2Sa");
  const errEl = document.getElementById("trainingModalError");
  const launchBtn = document.getElementById("btnLaunchFreeformTraining");

  const p1_char = _normalizeTrainingCharKey(p1CharEl && p1CharEl.value) || "akuma";
  const p1_sa = _clampTrainingSa(p1SaEl && p1SaEl.value, 1);
  const p2_char = _normalizeTrainingCharKey(p2CharEl && p2CharEl.value) || "chunli";
  const p2_sa = _clampTrainingSa(p2SaEl && p2SaEl.value, 1);

  _saveFreeformTrainingPrefs({ p1_char, p1_sa, p2_char, p2_sa });
  if (errEl) {
    errEl.textContent = "";
    errEl.classList.add("hidden");
  }
  if (launchBtn) {
    launchBtn.disabled = true;
    launchBtn.textContent = "Launching...";
  }
  try {
    const res = await api("/api/training/launch", {
      method: "POST",
      body: JSON.stringify({ game_id: "sfiii3nr1", p1_char, p1_sa, p2_char, p2_sa }),
    });
    const p1Name = (_PLAYABLE_3S_BY_KEY[p1_char] && _PLAYABLE_3S_BY_KEY[p1_char].name) || p1_char;
    const p2Name = (_PLAYABLE_3S_BY_KEY[p2_char] && _PLAYABLE_3S_BY_KEY[p2_char].name) || p2_char;
    toast(`Launched Training: ${p1Name} (SA${p1_sa}) vs ${p2Name} (SA${p2_sa})`);
    if (res && res.interactive_desktop === false && res.warning) {
      toast(res.warning, 7500);
    }
    closeFreeformTrainingModal();
  } catch (err) {
    const msg = (err && err.message) || "Failed to launch training mode";
    if (errEl) {
      errEl.textContent = msg;
      errEl.classList.remove("hidden");
    }
    toast(msg);
  } finally {
    if (launchBtn) {
      launchBtn.disabled = false;
      launchBtn.textContent = "▶ Launch Training";
    }
  }
}
