"""Regression tests for Clean-Laptop & Mobile E2E Stabilization Pass (Parts 1–5)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import threading
from typing import Any

import pytest
import requests

from fightcade_analysis.annotations import create_annotation, get_annotation
from fightcade_analysis.byoc_r2 import (
    delete_response_from_byoc,
    save_byoc_config,
    sync_response_to_byoc,
)
from fightcade_analysis.cloud_sync import (
    MetadataSyncPoller,
    _ONDEMAND_LAST_RUN,
    sync_metadata_with_cloud,
    trigger_ondemand_metadata_sync,
)
from fightcade_analysis.companion_bridge import complete_pairing, issue_pairing_code
from fightcade_analysis.notes_hub import list_collated_notes
from fightcade_analysis.server import create_server

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "src" / "fightcade_analysis" / "web"


class _FakeResp:
    def __init__(self, status_code: int, body: dict[str, Any] | None = None) -> None:
        self.status_code = status_code
        self._body = body or {}
        self.ok = 200 <= status_code < 300

    def json(self) -> dict[str, Any]:
        return self._body


def _pair_cloud(tmp_path: Path) -> None:
    code = issue_pairing_code(tmp_path)["code"]
    complete_pairing(code, origin="https://fightcadelab.com", cloud_token="fcl_test_tok", data_dir=tmp_path)


def test_cloud_sync_preserves_labbed_response_and_pulls_coaching_replies(tmp_path: Path) -> None:
    _pair_cloud(tmp_path)
    parent = create_annotation(
        {
            "quark_id": "1795572328477-6666",
            "round_id": 1,
            "perspective": 1,
            "anchor_gf": 1200,
            "start_gf": 1100,
            "end_gf": 1300,
            "kind": "note",
            "note": "How to beat this cr.MK?",
        },
        data_dir=tmp_path,
        async_bake=False,
    )
    resp = create_annotation(
        {
            "id": "resp_20261128_001",
            "source": "takeover_response",
            "parent_moment_id": parent["id"],
            "quark_id": "1795572328477-6666",
            "round_id": 1,
            "perspective": 1,
            "anchor_gf": 1120,
            "start_gf": 1120,
            "end_gf": 1240,
            "kind": "response",
            "hp_delta_self": 0,
            "hp_delta_opp": -42,
            "frame_count": 121,
            "note": "Low parry into SA2",
            "response_clip_url": "/responses/resp_20261128_001/clip.mp4",
        },
        data_dir=tmp_path,
        async_bake=False,
    )

    seen_payloads: list[dict[str, Any]] = []

    class _FakeSess:
        def request(self, method: str, url: str, json: dict[str, Any] | None = None, **_kw: Any) -> _FakeResp:
            seen_payloads.append(json or {})
            # Return cloud parent WITH a new coaching reply even though parent updated_at is OLDER!
            return _FakeResp(
                200,
                {
                    "ok": True,
                    "server_time": "2026-11-29T00:00:00.000Z",
                    "moments": [
                        {
                            "id": "m_cloud_parent",
                            "local_id": parent["id"],
                            "quark_id": parent["quark_id"],
                            "round_id": 1,
                            "perspective": 1,
                            "start_gf": 1100,
                            "end_gf": 1300,
                            "anchor_gf": 1200,
                            "kind": "note",
                            "note": parent["note"],
                            "tags": [],
                            "visibility": "unlisted",
                            "share_token": "s_abc",
                            "share_url": "https://fightcadelab.com/m/s_abc",
                            "updated_at": "2020-01-01T00:00:00.000Z",
                            "coaching_replies": [
                                {
                                    "id": "rep_1",
                                    "author_name": "Kuroda",
                                    "author_avatar": None,
                                    "game_frame": 1180,
                                    "body": "Walk back slightly and whiff punish with cr.MK",
                                    "created_at": "2026-11-28T23:55:00Z",
                                }
                            ],
                        },
                        {
                            "id": "m_cloud_resp",
                            "local_id": resp["id"],
                            "source": "takeover_response",
                            "parent_moment_id": "m_cloud_parent",
                            "parent_local_id": parent["id"],
                            "quark_id": resp["quark_id"],
                            "round_id": 1,
                            "perspective": 1,
                            "start_gf": 1120,
                            "end_gf": 1240,
                            "anchor_gf": 1120,
                            "kind": "response",
                            "note": resp["note"],
                            "response_meta": {"hp_delta_self": 0, "hp_delta_opp": -42, "frame_count": 121},
                            "updated_at": "2020-01-01T00:00:00.000Z",
                        },
                    ],
                    "set_notes": [],
                    "playlists": [],
                },
            )

    res = sync_metadata_with_cloud(tmp_path, session=_FakeSess(), cloud_base_url="https://fightcadelab.com")
    assert res["ok"] is True
    assert res["changed"] is True
    assert res["updated_replies"] == 1

    # Verify outgoing push preserved kind="response", source="takeover_response", parent_moment_id, response_meta
    pushed_moms = seen_payloads[0]["moments"]
    pushed_resp = next(m for m in pushed_moms if m["local_id"] == resp["id"])
    assert pushed_resp["kind"] == "response"
    assert pushed_resp["source"] == "takeover_response"
    assert pushed_resp["parent_moment_id"] == parent["id"]
    assert pushed_resp["response_meta"]["hp_delta_opp"] == -42
    assert pushed_resp["response_meta"]["frame_count"] == 121

    # Verify coaching_replies persisted onto local parent annotation & forwarded through notes_hub
    saved_parent = get_annotation(parent["id"], data_dir=tmp_path)
    assert saved_parent is not None
    assert len(saved_parent["coaching_replies"]) == 1
    assert saved_parent["coaching_replies"][0]["author_name"] == "Kuroda"
    assert saved_parent["coaching_replies"][0]["game_frame"] == 1180

    hub = list_collated_notes(data_dir=tmp_path)["notes"]
    hub_parent = next(n for n in hub if n["id"] == parent["id"])
    assert hub_parent["reply_count"] == 1
    assert hub_parent["coaching_replies"][0]["body"].startswith("Walk back")


def test_ondemand_cloud_sync_throttling_and_poller_backoff(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pair_cloud(tmp_path)
    _ONDEMAND_LAST_RUN.clear()
    calls = {"n": 0}

    def _fake_sync(_dir: Path, **_kw: Any) -> dict[str, Any]:
        calls["n"] += 1
        return {
            "ok": True,
            "changed": True,
            "pulled_moments": 1,
            "pulled_set_notes": 0,
            "pulled_playlists": 0,
            "deleted_moments": 0,
            "deleted_playlists": 0,
            "updated_replies": 0,
        }

    monkeypatch.setattr("fightcade_analysis.cloud_sync.sync_metadata_with_cloud", _fake_sync)

    r1 = trigger_ondemand_metadata_sync(tmp_path, force=False, min_interval_s=15.0)
    assert r1["ok"] is True and r1["changed"] is True and calls["n"] == 1

    # Second immediate non-forced call is throttled
    r2 = trigger_ondemand_metadata_sync(tmp_path, force=False, min_interval_s=15.0)
    assert r2["ok"] is True and r2["throttled"] is True and calls["n"] == 1

    # Forced call bypasses throttle
    r3 = trigger_ondemand_metadata_sync(tmp_path, force=True, min_interval_s=15.0)
    assert r3["ok"] is True and r3["changed"] is True and calls["n"] == 2

    # MetadataSyncPoller skips during live match, backs off on error, resets on success
    in_match = {"v": True}
    fail_sync = {"v": True}

    def _poller_sync(_dir: Path) -> dict[str, Any]:
        if fail_sync["v"]:
            return {"ok": False, "error": "offline"}
        return {"ok": True, "changed": False}

    poller = MetadataSyncPoller(
        data_dir=tmp_path,
        base_interval_s=45.0,
        max_backoff_s=300.0,
        is_live_match_fn=lambda: in_match["v"],
        sync_fn=_poller_sync,
    )
    skip_res = poller.poll_once()
    assert skip_res["reason"] == "in_live_match"
    assert poller._current_interval_s == 45.0

    in_match["v"] = False
    poller.poll_once()
    assert poller._current_interval_s == 90.0
    poller.poll_once()
    assert poller._current_interval_s == 180.0

    fail_sync["v"] = False
    poller.poll_once()
    assert poller._current_interval_s == 45.0


def test_byoc_response_upload_and_delete_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pair_cloud(tmp_path)
    save_byoc_config(
        {
            "account_id": "a" * 32,
            "bucket_name": "my-bucket",
            "access_key_id": "AKIA12345678",
            "secret_access_key": "secret_key_value_12345",
            "cap_gb": 9.0,
            "auto_sync": True,
            "synced_matches": {},
        },
        data_dir=tmp_path,
    )
    resp_id = "resp_byoc_test_01"
    rdir = tmp_path / "responses" / resp_id
    rdir.mkdir(parents=True)
    (rdir / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"Z" * 1024)
    (rdir / "overlay.json").write_text(json.dumps({"v": 1, "frames": [[0, 0, [], [], []]]}), encoding="utf-8")

    create_annotation(
        {
            "id": resp_id,
            "source": "takeover_response",
            "quark_id": "1795572328477-6666",
            "round_id": 1,
            "perspective": 1,
            "anchor_gf": 1000,
            "start_gf": 1000,
            "end_gf": 1090,
            "kind": "response",
            "response_clip_url": f"/responses/{resp_id}/clip.mp4",
        },
        data_dir=tmp_path,
        async_bake=False,
    )

    puts: list[tuple[str, str | None]] = []
    deletes: list[str] = []

    class _FakeR2Sess:
        def put(self, url: str, headers: dict[str, str], data: bytes, timeout: float = 120.0) -> _FakeResp:
            puts.append((url, headers.get("Content-Encoding")))
            return _FakeResp(200)

        def delete(self, url: str, headers: dict[str, str], timeout: float = 30.0) -> _FakeResp:
            deletes.append(url)
            return _FakeResp(204)

    scheduled = {"n": 0}
    monkeypatch.setattr("fightcade_analysis.cloud_sync.schedule_metadata_sync", lambda *_a, **_kw: scheduled.__setitem__("n", scheduled["n"] + 1) or True)

    res = sync_response_to_byoc(resp_id, data_dir=tmp_path, session=_FakeR2Sess())  # type: ignore[arg-type]
    assert res["ok"] is True
    assert res["byoc_response_clip_key"] == f"responses/{resp_id}/clip.mp4"
    assert res["byoc_response_overlay_key"] == f"responses/{resp_id}/overlay.json.gz"
    assert len(puts) == 2
    assert any(u.endswith(f"/responses/{resp_id}/clip.mp4") and ce is None for u, ce in puts)
    assert any(u.endswith(f"/responses/{resp_id}/overlay.json.gz") and ce == "gzip" for u, ce in puts)
    assert scheduled["n"] == 1

    saved = get_annotation(resp_id, data_dir=tmp_path)
    assert saved is not None
    assert saved["byoc_response_clip_key"] == f"responses/{resp_id}/clip.mp4"
    assert saved["byoc_response_overlay_key"] == f"responses/{resp_id}/overlay.json.gz"

    del_res = delete_response_from_byoc(
        saved["byoc_response_clip_key"],
        saved["byoc_response_overlay_key"],
        data_dir=tmp_path,
        session=_FakeR2Sess(),  # type: ignore[arg-type]
    )
    assert len(del_res["deleted"]) == 2
    assert len(deletes) == 2


def test_server_post_api_cloud_sync_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pair_cloud(tmp_path)
    monkeypatch.setattr(
        "fightcade_analysis.server.trigger_ondemand_metadata_sync",
        lambda _d, force=False: {
            "ok": True,
            "changed": bool(force),
            "pulled_moments": 1 if force else 0,
            "pulled_set_notes": 0,
            "pulled_playlists": 0,
            "deleted_moments": 0,
            "deleted_playlists": 0,
            "updated_replies": 0,
        },
    )
    srv = create_server(host="127.0.0.1", port=0, data_dir=tmp_path, watch_matches=False)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        r = requests.post(
            f"http://127.0.0.1:{port}/api/cloud/sync",
            json={"force": True},
            headers={"Origin": f"http://127.0.0.1:{port}"},
            timeout=5,
        )
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["changed"] is True
        assert body["pulled_moments"] == 1
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=3)


def test_frontend_mp4_filenames_share_reset_shared_scrub_and_replies_via_node() -> None:
    state_js = (WEB_DIR / "js" / "state.js").read_text(encoding="utf-8")
    shared_js = (WEB_DIR / "js" / "shared.js").read_text(encoding="utf-8")
    app_js = (WEB_DIR / "js" / "app.js").read_text(encoding="utf-8")

    # Verify zero em dashes in key user-facing JS modules we touched
    for name in ("state.js", "shared.js", "status_popover.js"):
        src = (WEB_DIR / "js" / name).read_text(encoding="utf-8")
        # Strip JS comments before checking UI strings
        code_lines = [ln for ln in src.splitlines() if not ln.lstrip().startswith("//") and not ln.lstrip().startswith("*")]
        assert "—" not in "\n".join(code_lines), f"Found em dash in {name}"

    harness = r"""
const vm = require("vm");
const fs = require("fs");

const elems = {
  shareBundleModal: { classList: { add() {}, remove() {}, contains: () => false } },
  shareBundleTitle: { textContent: "" },
  shareBundleBody: { innerHTML: "" },
};
const ctx = {
  window: { __FC_BOOTSTRAP__: { mode: "local_companion", defaultUsername: "jaguar" }, location: { origin: "http://127.0.0.1:8765", pathname: "/", search: "", hash: "" } },
  document: {
    getElementById: (id) => elems[id] || null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  },
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  URL,
  console,
  setTimeout,
  clearTimeout,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf-8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf-8"), ctx);

const f1 = ctx._buildLocalMp4Filename(
  { id: "mob_1234_abcd", self_player_name: "jaguar", self_char_name: "Akuma", opp_player_name: "Chux:22", opp_char_name: "Ken", date_str: "2026-11-28", round_id: 2 },
  { hideNames: false, isResp: false, roundId: 2, startGf: 1200 }
);
const f2 = ctx._buildLocalMp4Filename(
  { id: "resp_9999_ef01", self_player_name: "jaguar", self_char_name: "Akuma", opp_player_name: "Rival", opp_char_name: "Ken", date_str: "2026-11-28", round_id: 3 },
  { hideNames: false, isResp: true, roundId: 3, startGf: 500 }
);
const f3 = ctx._buildLocalMp4Filename(
  { id: "mob_1234_abcd", self_player_name: "jaguar", self_char_name: "Akuma", opp_player_name: "Rival", opp_char_name: "Ken", date_str: "2026-11-28", round_id: 2 },
  { hideNames: true, isResp: false, roundId: 2, startGf: 1200 }
);

// Share modal stale-caption reset test: private moment with leftover shared_caption starts BLANK!
vm.runInContext("state.capabilities.has_cloud_token = true;", ctx);
ctx.shareMomentBundle({
  id: "m1",
  quark_id: "1795-1",
  round_id: 1,
  cloud_visibility: "private",
  cloud_share_url: null,
  shared_caption: "STALE OLD CAPTION",
  include_note_on_share: true,
  hide_player_names: true,
});
const freshState = vm.runInContext("({ ...state.shareModal })", ctx);
const modalHtml = elems.shareBundleBody.innerHTML;
ctx.closeShareBundleModal();
const bodyAfterClose = elems.shareBundleBody.innerHTML;

// Coaching replies badge + thread rendering
const replyBadge = ctx.renderCoachingReplyBadgeHtml({ coaching_replies: [{ id: "r1", author_name: "Kuroda", game_frame: 1180, body: "Whiff punish" }] });
const replyThread = ctx.renderCoachingRepliesThreadHtml(
  { id: "m1", round_id: 1, start_gf: 1120, end_gf: 1300, cloud_share_url: "https://fightcadelab.com/m/s_abc", coaching_replies: [{ id: "r1", author_name: "Kuroda", game_frame: 1180, body: "Whiff punish" }] },
  { surface: "studio", roundId: 1, startGf: 1120, endGf: 1300 }
);

// Shared stage HTML: scrub bar + reply ticks, NO -20f/-5f/+5f/+20f buttons!
const sharedStage = ctx._sharedStageHtml(true, false);

console.log(JSON.stringify({ f1, f2, f3, freshState, modalHtml, bodyAfterClose, replyBadge, replyThread, sharedStage }));
"""
    proc = subprocess.run(
        ["node", "-e", harness, str(WEB_DIR / "js" / "state.js"), str(WEB_DIR / "js" / "shared.js")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node harness failed:\n{proc.stderr}"
    out = json.loads(proc.stdout)

    assert out["f1"] == "jaguar (Akuma) vs Chux22 (Ken) - 2026-11-28 - R2 - abcd.mp4"
    assert out["f2"] == "jaguar (Akuma) vs Rival (Ken) - 2026-11-28 - R3 Labbed - ef01.mp4"
    assert out["f3"] == "Akuma vs Ken - 2026-11-28 - R2 - abcd.mp4"

    assert out["freshState"]["caption"] == ""
    assert out["freshState"]["includeNote"] is False
    assert out["freshState"]["hideNames"] is False
    assert 'autocomplete="off"' in out["modalHtml"]
    assert "STALE OLD CAPTION" not in out["modalHtml"]
    assert out["bodyAfterClose"] == ""

    assert "💬 1" in out["replyBadge"]
    assert "Kuroda" in out["replyThread"]
    assert "@ +1.0s" in out["replyThread"]
    assert "Open thread ↗" in out["replyThread"]

    assert "sharedProgFill" in out["sharedStage"]
    assert "sharedReplyTicks" in out["sharedStage"]
    assert "seekSharedClip(event)" in out["sharedStage"]
    assert "-20f" not in out["sharedStage"]
    assert "-5f" not in out["sharedStage"]
    assert "+5f" not in out["sharedStage"]
    assert "+20f" not in out["sharedStage"]

    # pollJobs completion detection & 2.5s watcher fast-poll
    assert "_lastWatcherScanAt" in app_js
    assert "_lastCompletedJobSig" in app_js
    assert "triggerCloudMetadataPull" in app_js
    assert "/api/cloud/sync" in state_js
