"""Regression tests for State Machine Stabilization Pass B (Decisions 3 & 5).

Covers:
  1. `cloud_sync.py`: bidirectional metadata delta sync (`POST /api/sync/metadata`),
     LWW on `updated_at`, local/remote delete tombstones, deduplication, private-stays-private,
     and offline/unpaired non-fatal resilience.
  2. Decision 5 backend: auto-PATCH shared cloud moment on `PATCH /api/annotations/<id>`
     when `include_note_on_share=True` (and skipping when `False` or private), plus
     `DELETE /api/annotations/<id>?revoke_share=1` (online `share_revoked=True` and offline
     `share_revoked=False`, always deleting locally).
  3. Cloud Notes Hub & Decision 5 frontend (`notes.js` + `studio.js` via Node VM):
     - `saveHubEdit` & `deleteHubNote` handle cloud `source === "moment"`, `"mobile_note"`,
       and `"set_note"`.
     - `studio.js:removeNote` and `notes.js:deleteHubNote` prompt to revoke active share links
       (zero em dashes) and pass `?revoke_share=1`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from fightcade_analysis.annotations import (
    create_annotation,
    get_annotation,
    get_set_note,
    list_annotations,
    update_annotation,
    upsert_set_note,
)
from fightcade_analysis.cloud_sync import (
    cancel_pending_metadata_sync,
    record_local_tombstone,
    sync_metadata_with_cloud,
    sync_state_path,
)
from fightcade_analysis.companion_bridge import complete_pairing, issue_pairing_code
from fightcade_analysis.playlists import create_playlist, get_playlist, list_playlists
from fightcade_analysis.server import create_server
from fightcade_analysis.share_export import sync_shared_moment_edit

WEB_JS_DIR = Path(__file__).resolve().parents[1] / "src" / "fightcade_analysis" / "web" / "js"


def _pair_cloud(data_dir: Path, cloud_token: str = "fc_cloud_tok_test") -> None:
    issued = issue_pairing_code(data_dir)
    complete_pairing(
        issued["code"],
        origin="https://fightcadelab.com",
        cloud_token=cloud_token,
        cloud_user_id="usr_passb",
        data_dir=data_dir,
    )


class _FakeResp:
    def __init__(self, status_code: int, body: dict[str, Any]) -> None:
        self.status_code = status_code
        self._body = body
        self.ok = 200 <= status_code < 300

    def json(self) -> dict[str, Any]:
        return self._body


class _FakeSession:
    def __init__(self, handler) -> None:
        self.calls: list[dict[str, Any]] = []
        self._handler = handler

    def request(self, method: str, url: str, **kwargs: Any) -> _FakeResp:
        self.calls.append({"method": method, "url": url, **kwargs})
        return self._handler(method, url, kwargs)


def _http_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# 1. Bidirectional Metadata Sync (`cloud_sync.py`)
# ---------------------------------------------------------------------------


def test_cloud_sync_skips_when_unpaired_and_handles_offline(tmp_path: Path) -> None:
    res_unpaired = sync_metadata_with_cloud(tmp_path)
    assert res_unpaired["ok"] is False
    assert res_unpaired["skipped"] is True
    assert res_unpaired["reason"] == "cloud_not_connected"

    _pair_cloud(tmp_path)

    def _boom(_method: str, _url: str, _kwargs: dict[str, Any]) -> _FakeResp:
        raise ConnectionError("offline")

    res_offline = sync_metadata_with_cloud(tmp_path, session=_FakeSession(_boom))
    assert res_offline["ok"] is False
    assert "unreachable" in res_offline["error"].lower()


def test_cloud_sync_bidirectional_merge_lww_tombstones_and_private_preservation(tmp_path: Path) -> None:
    _pair_cloud(tmp_path)

    # Seed local annotation, set_note, and unified Focus playlist
    ann = create_annotation(
        {
            "quark_id": "1795443936010-1001",
            "round_id": 1,
            "perspective": 1,
            "anchor_gf": 1200,
            "start_gf": 1080,
            "end_gf": 1320,
            "kind": "mistake",
            "note": "Local initial note",
            "tags": ["Anti-Air"],
            "owner": "jaguartoot",
        },
        data_dir=tmp_path,
        async_bake=False,
    )
    upsert_set_note("1795443936010-1001", note="Local set takeaway", tags=["Footsies"], data_dir=tmp_path)
    pl = create_playlist(
        {
            "name": "Anti-Air Focus",
            "is_focus": True,
            "focus_status": "active",
            "matchup_char": "Chun-Li",
            "tags": ["Anti-Air"],
            "items": [
                {
                    "item_id": ann["id"],
                    "source": "annotation",
                    "quark_id": "1795443936010-1001",
                    "round_id": 1,
                    "start_gf": 1080,
                    "end_gf": 1320,
                    "anchor_gf": 1200,
                    "label": "Local initial note",
                }
            ],
        },
        data_dir=tmp_path,
    )

    # Also record a local tombstone for a deleted playlist
    record_local_tombstone("playlist", "pl_deleted_local", tmp_path)

    server_time_1 = "2027-01-05T12:00:00.000Z"

    def _handler_sync1(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResp:
        assert method == "POST"
        assert url.endswith("/api/sync/metadata")
        assert kwargs["headers"]["Authorization"] == "Bearer fc_cloud_tok_test"
        body = kwargs["json"]
        assert body["since"] is None
        assert any(m.get("local_id") == ann["id"] for m in body["moments"])
        assert any(s.get("quark_id") == "1795443936010-1001" for s in body["set_notes"])
        assert any(p.get("local_id") == pl["id"] and p.get("is_focus") is True for p in body["playlists"])
        assert any(p.get("local_id") == "pl_deleted_local" and p.get("deleted_at") for p in body["playlists"])

        return _FakeResp(
            200,
            {
                "ok": True,
                "server_time": server_time_1,
                "moments": [
                    {
                        "id": "m_cloud_for_local",
                        "local_id": ann["id"],
                        "quark_id": "1795443936010-1001",
                        "round_id": 1,
                        "perspective": 1,
                        "start_gf": 1080,
                        "end_gf": 1320,
                        "anchor_gf": 1200,
                        "kind": "mistake",
                        "note": "Mobile edited this note!",
                        "tags": ["Anti-Air", "Corner"],
                        "visibility": "private",
                        "created_at": "2027-01-01T00:00:00.000Z",
                        "updated_at": "2027-01-05T11:59:00.000Z",
                        "deleted_at": None,
                    },
                    {
                        "id": "m_mobile_only",
                        "local_id": "m_mobile_only",
                        "quark_id": "1795443936010-2002",
                        "round_id": 2,
                        "perspective": 2,
                        "start_gf": 2000,
                        "end_gf": 2240,
                        "anchor_gf": 2120,
                        "kind": "note",
                        "note": "Created on phone",
                        "tags": ["Parry"],
                        "visibility": "private",
                        "created_at": "2027-01-05T11:00:00.000Z",
                        "updated_at": "2027-01-05T11:00:00.000Z",
                        "deleted_at": None,
                    },
                ],
                "set_notes": [
                    {
                        "quark_id": "1795443936010-2002",
                        "note": "Phone set note",
                        "tags": ["Wakeup / Oki"],
                        "updated_at": "2027-01-05T11:30:00.000Z",
                    }
                ],
                "playlists": [
                    {
                        "id": "pl_mobile_1",
                        "local_id": "pl_mobile_1",
                        "name": "Mobile Study List",
                        "description": "Created on phone",
                        "kind": "focus",
                        "is_focus": True,
                        "focus_status": "active",
                        "matchup_char": "Ken",
                        "tags": ["Parry"],
                        "items": [
                            {
                                "item_id": "pli_1",
                                "moment_id": "m_cloud_for_local",
                                "source": "moment",
                                "quark_id": "1795443936010-1001",
                                "round_id": 1,
                                "start_gf": 1080,
                                "end_gf": 1320,
                                "anchor_gf": 1200,
                                "label": "Mobile edited this note!",
                            }
                        ],
                        "created_at": "2027-01-05T11:00:00.000Z",
                        "updated_at": "2027-01-05T11:00:00.000Z",
                        "deleted_at": None,
                    }
                ],
            },
        )

    sess1 = _FakeSession(_handler_sync1)
    res1 = sync_metadata_with_cloud(tmp_path, session=sess1, cloud_base_url="https://fightcadelab.com")
    assert res1["ok"] is True
    assert res1["server_time"] == server_time_1

    # Verify merged local state:
    # - Local annotation updated by newer mobile edit + linked cloud_moment_id + stays strictly private!
    ann_after = get_annotation(ann["id"], data_dir=tmp_path)
    assert ann_after is not None
    assert ann_after["note"] == "Mobile edited this note!"
    assert ann_after["tags"] == ["Anti-Air", "Corner"]
    assert ann_after["cloud_moment_id"] == "m_cloud_for_local"
    assert ann_after["cloud_visibility"] == "private"
    assert ann_after.get("cloud_share_url") is None

    # - Mobile-created moment imported without turning unlisted
    mob_ann = get_annotation("m_mobile_only", data_dir=tmp_path)
    assert mob_ann is not None
    assert mob_ann["note"] == "Created on phone"
    assert mob_ann["cloud_visibility"] == "private"

    # - Mobile set note imported
    sn2 = get_set_note("1795443936010-2002", data_dir=tmp_path)
    assert sn2["note"] == "Phone set note"

    # - Mobile focus playlist imported and its item remapped back to local ann["id"]
    mob_pl = get_playlist("pl_mobile_1", data_dir=tmp_path, enrich=False)
    assert mob_pl is not None
    assert mob_pl["is_focus"] is True
    assert mob_pl["focus_status"] == "active"
    assert mob_pl["items"][0]["item_id"] == ann["id"]

    # - Acknowledged local tombstone was pruned and last_sync_at advanced
    st = json.loads(sync_state_path(tmp_path).read_text(encoding="utf-8"))
    assert st["last_sync_at"] == server_time_1
    assert st["tombstones"]["playlist"] == {}

    # 2. Second sync: remote soft-delete tombstone deletes m_mobile_only & pl_mobile_1 locally
    def _handler_sync2(_method: str, _url: str, kwargs: dict[str, Any]) -> _FakeResp:
        assert kwargs["json"]["since"] == server_time_1
        return _FakeResp(
            200,
            {
                "ok": True,
                "server_time": "2027-01-06T00:00:00.000Z",
                "moments": [
                    {
                        "id": "m_mobile_only",
                        "local_id": "m_mobile_only",
                        "deleted_at": "2027-01-05T15:00:00.000Z",
                        "updated_at": "2027-01-05T15:00:00.000Z",
                    }
                ],
                "set_notes": [],
                "playlists": [
                    {
                        "id": "pl_mobile_1",
                        "local_id": "pl_mobile_1",
                        "deleted_at": "2027-01-05T15:00:00.000Z",
                        "updated_at": "2027-01-05T15:00:00.000Z",
                    }
                ],
            },
        )

    res2 = sync_metadata_with_cloud(tmp_path, session=_FakeSession(_handler_sync2), cloud_base_url="https://fightcadelab.com")
    assert res2["ok"] is True
    assert res2["pulled"]["deleted_moments"] == 1
    assert res2["pulled"]["deleted_playlists"] == 1
    assert get_annotation("m_mobile_only", data_dir=tmp_path) is None
    assert get_playlist("pl_mobile_1", data_dir=tmp_path, enrich=False) is None
    # Original local annotation and playlist remain intact
    assert get_annotation(ann["id"], data_dir=tmp_path) is not None
    assert any(p["id"] == pl["id"] for p in list_playlists(tmp_path, enrich=False))


# ---------------------------------------------------------------------------
# 2. Decision 5 Backend: Auto-PATCH on Shared Edit & ?revoke_share=1 on Delete
# ---------------------------------------------------------------------------


def test_sync_shared_moment_edit_rules(tmp_path: Path) -> None:
    _pair_cloud(tmp_path)
    calls: list[dict[str, Any]] = []

    def _ok_handler(method: str, url: str, kwargs: dict[str, Any]) -> _FakeResp:
        calls.append({"method": method, "url": url, "json": kwargs.get("json")})
        return _FakeResp(200, {"ok": True, "moment": {"id": "m_sh1"}})

    sess = _FakeSession(_ok_handler)

    # Skips when include_note_on_share is False
    r_skip = sync_shared_moment_edit(
        {
            "cloud_moment_id": "m_sh1",
            "cloud_visibility": "unlisted",
            "include_note_on_share": False,
            "note": "Private draft",
            "tags": ["Corner"],
        },
        data_dir=tmp_path,
        cloud_base_url="https://fightcadelab.com",
        session=sess,
    )
    assert r_skip["skipped"] is True
    assert len(calls) == 0

    # Sends PATCH when unlisted + include_note_on_share is True
    r_ok = sync_shared_moment_edit(
        {
            "cloud_moment_id": "m_sh1",
            "cloud_visibility": "unlisted",
            "include_note_on_share": True,
            "note": "Updated public note",
            "tags": ["Anti-Air"],
        },
        data_dir=tmp_path,
        cloud_base_url="https://fightcadelab.com",
        session=sess,
    )
    assert r_ok["ok"] is True
    assert len(calls) == 1
    assert calls[0]["method"] == "PATCH"
    assert calls[0]["url"] == "https://fightcadelab.com/api/moments/m_sh1"
    assert calls[0]["json"] == {"note": "Updated public note", "tags": ["Anti-Air"]}


def test_server_decision5_patch_auto_sync_and_delete_revoke_share(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _pair_cloud(tmp_path)

    # Disable debounced background timer side-effects during test
    sync_calls: list[Path] = []
    monkeypatch.setattr(
        "fightcade_analysis.server.schedule_metadata_sync",
        lambda data_dir, **kwargs: sync_calls.append(Path(data_dir)) or True,
    )

    patch_syncs: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "fightcade_analysis.server.sync_shared_moment_edit",
        lambda ann, **kwargs: patch_syncs.append(dict(ann)) or {"ok": True},
    )

    revoke_behavior = {"fail": False}
    revoke_calls: list[dict[str, Any]] = []

    def _fake_revoke(moment_id: str, **kwargs: Any) -> dict[str, Any]:
        revoke_calls.append({"moment_id": moment_id, **kwargs})
        if revoke_behavior["fail"]:
            raise RuntimeError("cloud unreachable")
        return {"ok": True}

    monkeypatch.setattr("fightcade_analysis.server.revoke_cloud_share_link", _fake_revoke)

    # Create 2 shared annotations (one with include_note_on_share=True, one with False)
    ann_shared_note = create_annotation(
        {
            "quark_id": "1795443936010-3003",
            "round_id": 1,
            "anchor_gf": 1000,
            "start_gf": 900,
            "end_gf": 1100,
            "note": "Before edit",
            "tags": ["Corner"],
        },
        data_dir=tmp_path,
        async_bake=False,
    )
    update_annotation(
        ann_shared_note["id"],
        {
            "cloud_moment_id": "m_pub_1",
            "cloud_visibility": "unlisted",
            "cloud_share_url": "https://fightcadelab.com/m/s_tok1",
            "include_note_on_share": True,
        },
        data_dir=tmp_path,
        async_bake=False,
    )

    ann_shared_nonote = create_annotation(
        {
            "quark_id": "1795443936010-3003",
            "round_id": 2,
            "anchor_gf": 2000,
            "start_gf": 1900,
            "end_gf": 2100,
            "note": "Private note",
        },
        data_dir=tmp_path,
        async_bake=False,
    )
    update_annotation(
        ann_shared_nonote["id"],
        {
            "cloud_moment_id": "m_pub_2",
            "cloud_visibility": "unlisted",
            "cloud_share_url": "https://fightcadelab.com/m/s_tok2",
            "include_note_on_share": False,
        },
        data_dir=tmp_path,
        async_bake=False,
    )

    srv = create_server(host="127.0.0.1", port=0, data_dir=tmp_path, auto_refresh_index=False, watch_matches=False)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"

        # PATCH shared moment WITH include_note_on_share=True -> triggers sync_shared_moment_edit
        st1, d1 = _http_json(
            f"{base}/api/annotations/{ann_shared_note['id']}",
            method="PATCH",
            body={"note": "After edit", "tags": ["Anti-Air"]},
        )
        assert st1 == 200
        assert d1["share_synced"] is True
        assert len(patch_syncs) == 1
        assert patch_syncs[0]["note"] == "After edit"

        # PATCH shared moment WITH include_note_on_share=False -> does NOT auto-PATCH shared moment
        st2, d2 = _http_json(
            f"{base}/api/annotations/{ann_shared_nonote['id']}",
            method="PATCH",
            body={"note": "Still private"},
        )
        assert st2 == 200
        assert d2["share_synced"] is False
        assert len(patch_syncs) == 1

        # DELETE with ?revoke_share=1 (online) -> revokes cloud share + deletes locally + records tombstone
        st3, d3 = _http_json(
            f"{base}/api/annotations/{ann_shared_note['id']}?revoke_share=1",
            method="DELETE",
        )
        assert st3 == 200
        assert d3["deleted"] == ann_shared_note["id"]
        assert d3["share_revoked"] is True
        assert len(revoke_calls) == 1
        assert revoke_calls[0]["cloud_moment_id"] == "m_pub_1"
        assert get_annotation(ann_shared_note["id"], data_dir=tmp_path) is None

        # DELETE with ?revoke_share=1 (offline/cloud error) -> still deletes locally & reports share_revoked=False
        revoke_behavior["fail"] = True
        st4, d4 = _http_json(
            f"{base}/api/annotations/{ann_shared_nonote['id']}?revoke_share=1",
            method="DELETE",
        )
        assert st4 == 200
        assert d4["deleted"] == ann_shared_nonote["id"]
        assert d4["share_revoked"] is False
        assert get_annotation(ann_shared_nonote["id"], data_dir=tmp_path) is None

        # Verify tombstones were persisted for both deleted moments
        st_doc = json.loads(sync_state_path(tmp_path).read_text(encoding="utf-8"))
        assert ann_shared_note["id"] in st_doc["tombstones"]["moment"]
        assert ann_shared_nonote["id"] in st_doc["tombstones"]["moment"]
        assert len(sync_calls) >= 4
    finally:
        srv.shutdown()
        srv.server_close()
        cancel_pending_metadata_sync(tmp_path)


# ---------------------------------------------------------------------------
# 3. Frontend Node VM Tests: Cloud Notes Hub Edit/Delete & Share-Revoke Confirm
# ---------------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_frontend_notes_hub_and_studio_pass_b_contracts() -> None:
    notes_src = (WEB_JS_DIR / "notes.js").read_text(encoding="utf-8")
    studio_src = (WEB_JS_DIR / "studio.js").read_text(encoding="utf-8")

    # Verify zero em dashes in the Pass B Decision 5 confirm/toast copy
    for literal in [
        "This moment has an active share link. Delete it and revoke the share link?",
        "Moment deleted and share link revoked",
        "Moment deleted locally (could not reach cloud to revoke link)",
    ]:
        assert literal in notes_src
        assert literal in studio_src
        assert "\u2014" not in literal

    script = r"""
const fs = require("fs");
const vm = require("vm");

const apiCalls = [];
const confirmPrompts = [];
const toasts = [];
let nextConfirm = true;
let nextApiRes = { ok: true, share_revoked: true };

const ctx = {
  console,
  window: { matchMedia: null },
  document: {
    addEventListener: () => {},
    getElementById: (id) => {
      if (id === "hubEditNoteText") return { value: "Edited cloud note" };
      if (id === "btnSaveHubEdit") return { disabled: false };
      return null;
    },
    querySelectorAll: () => [],
  },
  state: {
    hubNotes: [
      { id: "m_cloud_1", source: "moment", entry_type: "moment", quark_id: "1795443936010-1", note: "Old", tags: [] },
      { id: "m_mob_1", source: "mobile_note", entry_type: "moment", quark_id: "1795443936010-1", note: "Mob", tags: [], cloud_visibility: "unlisted", cloud_share_url: "https://fightcadelab.com/m/s_1" },
      { id: "set_1795443936010-1", source: "set_note", entry_type: "set_note", quark_id: "1795443936010-1", note: "Set old", tags: [] },
    ],
    annotations: [
      { id: "ann_shared_1", quark_id: "1795443936010-1", cloud_visibility: "unlisted", cloud_share_url: "https://fightcadelab.com/m/s_2" },
    ],
    hubEditId: "m_cloud_1",
    previewNoteId: null,
    studioEditId: null,
  },
  getTagPickerTags: () => ["Anti-Air"],
  resolveSavedKindForItem: () => "note",
  closeAllTagPickers: () => {},
  loadHubNotes: async () => {},
  renderMatchAndRoundTabs: () => {},
  renderNotesList: () => {},
  updateHudAndTimeline: () => {},
  cancelStudioInlineEdit: () => {},
  toast: (msg) => toasts.push(msg),
  confirm: (msg) => { confirmPrompts.push(msg); return nextConfirm; },
  api: async (url, opts) => {
    apiCalls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body ? JSON.parse(opts.body) : null });
    return nextApiRes;
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.env.NOTES_JS, "utf8"), ctx);
ctx.DEFAULT_USER = "";
ctx.loadHubNotes = async () => {};

// Extract removeNote from studio.js into the same context
const studioCode = fs.readFileSync(process.env.STUDIO_JS, "utf8");
const mRemove = studioCode.match(/async function removeNote\(id\) \{[\s\S]*?\n\}/);
if (!mRemove) throw new Error("removeNote not found in studio.js");
vm.runInContext(mRemove[0], ctx);

(async () => {
  // 1. saveHubEdit on cloud source === "moment" -> PATCH /api/annotations/m_cloud_1
  await ctx.saveHubEdit("m_cloud_1");
  if (apiCalls.length !== 1 || apiCalls[0].method !== "PATCH" || apiCalls[0].url !== "/api/annotations/m_cloud_1") {
    throw new Error("Expected PATCH /api/annotations/m_cloud_1, got " + JSON.stringify(apiCalls));
  }

  // 2. saveHubEdit on source === "set_note" -> POST /api/set-notes
  await ctx.saveHubEdit("set_1795443936010-1");
  if (apiCalls[1].method !== "POST" || apiCalls[1].url !== "/api/set-notes" || apiCalls[1].body.quark_id !== "1795443936010-1") {
    throw new Error("Expected POST /api/set-notes, got " + JSON.stringify(apiCalls[1]));
  }

  // 3. deleteHubNote on shared mobile_note -> confirm revoke + DELETE ?revoke_share=1
  await ctx.deleteHubNote("m_mob_1");
  if (confirmPrompts[0] !== "This moment has an active share link. Delete it and revoke the share link?") {
    throw new Error("Unexpected confirm prompt: " + confirmPrompts[0]);
  }
  if (apiCalls[2].method !== "DELETE" || apiCalls[2].url !== "/api/annotations/m_mob_1?revoke_share=1") {
    throw new Error("Expected DELETE ?revoke_share=1, got " + JSON.stringify(apiCalls[2]));
  }
  if (toasts[toasts.length - 1] !== "Moment deleted and share link revoked") {
    throw new Error("Unexpected revoke toast: " + toasts[toasts.length - 1]);
  }

  // 4. studio.js removeNote on shared moment with offline share_revoked: false
  nextApiRes = { ok: true, deleted: "ann_shared_1", share_revoked: false };
  await ctx.removeNote("ann_shared_1");
  if (apiCalls[3].method !== "DELETE" || apiCalls[3].url !== "/api/annotations/ann_shared_1?revoke_share=1") {
    throw new Error("Expected studio DELETE ?revoke_share=1, got " + JSON.stringify(apiCalls[3]));
  }
  if (toasts[toasts.length - 1] !== "Moment deleted locally (could not reach cloud to revoke link)") {
    throw new Error("Unexpected offline revoke toast: " + toasts[toasts.length - 1]);
  }

  console.log("PASS_B_FRONTEND_OK");
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
    env = {
        **os.environ,
        "NOTES_JS": str(WEB_JS_DIR / "notes.js"),
        "STUDIO_JS": str(WEB_JS_DIR / "studio.js"),
    }
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    assert proc.returncode == 0, f"Node VM test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "PASS_B_FRONTEND_OK" in proc.stdout
