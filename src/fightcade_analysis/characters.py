"""Lightweight zero-dependency Street Fighter III: 3rd Strike character name lookups."""

from __future__ import annotations

import re
from typing import Any

CHAR_NAMES: dict[int, str] = {
    0: "gill",
    1: "alex",
    2: "ryu",
    3: "yun",
    4: "dudley",
    5: "necro",
    6: "hugo",
    7: "ibuki",
    8: "elena",
    9: "oro",
    10: "yang",
    11: "ken",
    12: "sean",
    13: "urien",
    14: "gouki",
    15: "gill2",
    16: "chunli",
    17: "makoto",
    18: "q",
    19: "twelve",
    20: "remy",
}

PRETTY_CHAR_NAMES: dict[int, str] = {
    0: "Gill",
    1: "Alex",
    2: "Ryu",
    3: "Yun",
    4: "Dudley",
    5: "Necro",
    6: "Hugo",
    7: "Ibuki",
    8: "Elena",
    9: "Oro",
    10: "Yang",
    11: "Ken",
    12: "Sean",
    13: "Urien",
    14: "Akuma",
    15: "Gill",
    16: "Chun-Li",
    17: "Makoto",
    18: "Q",
    19: "Twelve",
    20: "Remy",
}


def pretty_char(char_id: int) -> str:
    cid = int(char_id)
    return PRETTY_CHAR_NAMES.get(cid, CHAR_NAMES.get(cid, f"Char#{cid}"))


# Playable 19-character tournament 3rd Strike roster (sorted alphabetically by display name)
# with verified Super Art names (SA1, SA2, SA3). Gill (0/15) is intentionally excluded.
PLAYABLE_ROSTER: list[dict[str, Any]] = [
    {
        "id": 14,
        "key": "akuma",
        "name": "Akuma",
        "sa_names": ["SA1: Messatsu-Gou Hadou", "SA2: Messatsu-Gou Shoryu", "SA3: Messatsu-Gou Rasen"],
    },
    {
        "id": 1,
        "key": "alex",
        "name": "Alex",
        "sa_names": ["SA1: Hyper Bomb", "SA2: Boomerang Raid", "SA3: Stun Gun Headbutt"],
    },
    {
        "id": 16,
        "key": "chunli",
        "name": "Chun-Li",
        "sa_names": ["SA1: Kikosho", "SA2: Houyoku-Sen", "SA3: Tensei Ranka"],
    },
    {
        "id": 4,
        "key": "dudley",
        "name": "Dudley",
        "sa_names": ["SA1: Rocket Upper", "SA2: Rolling Thunder", "SA3: Corkscrew Blow"],
    },
    {
        "id": 8,
        "key": "elena",
        "name": "Elena",
        "sa_names": ["SA1: Spinning Beat", "SA2: Brave Dance", "SA3: Healing"],
    },
    {
        "id": 6,
        "key": "hugo",
        "name": "Hugo",
        "sa_names": ["SA1: Gigas Breaker", "SA2: Megaton Press", "SA3: Hammer Frenzy"],
    },
    {
        "id": 7,
        "key": "ibuki",
        "name": "Ibuki",
        "sa_names": ["SA1: Kasumi Suzaku", "SA2: Yoroi Doushi", "SA3: Yami Shigure"],
    },
    {
        "id": 11,
        "key": "ken",
        "name": "Ken",
        "sa_names": ["SA1: Shoryureppa", "SA2: Shinryuken", "SA3: Shippu Jinraikyaku"],
    },
    {
        "id": 17,
        "key": "makoto",
        "name": "Makoto",
        "sa_names": ["SA1: Seichusen Godanzuki", "SA2: Abare Tosanami", "SA3: Tanden Renki"],
    },
    {
        "id": 5,
        "key": "necro",
        "name": "Necro",
        "sa_names": ["SA1: Magnetic Storm", "SA2: Slam Dance", "SA3: Electric Snake"],
    },
    {
        "id": 9,
        "key": "oro",
        "name": "Oro",
        "sa_names": ["SA1: Kishin Riki", "SA2: Yagyou Dama", "SA3: Tengu Stone"],
    },
    {
        "id": 18,
        "key": "q",
        "name": "Q",
        "sa_names": ["SA1: Critical Combo Attack", "SA2: Deadly Double Combination", "SA3: Total Destruction"],
    },
    {
        "id": 20,
        "key": "remy",
        "name": "Remy",
        "sa_names": ["SA1: Supersonic", "SA2: Vierge a la Chaise", "SA3: Blue Nocturne"],
    },
    {
        "id": 2,
        "key": "ryu",
        "name": "Ryu",
        "sa_names": ["SA1: Shinku Hadoken", "SA2: Shin Shoryuken", "SA3: Denjin Hadoken"],
    },
    {
        "id": 12,
        "key": "sean",
        "name": "Sean",
        "sa_names": ["SA1: Hadou Burst", "SA2: Shoryu Cannon", "SA3: Hyper Tornado"],
    },
    {
        "id": 19,
        "key": "twelve",
        "name": "Twelve",
        "sa_names": ["SA1: X.N.D.L.", "SA2: X.F.L.A.T.", "SA3: X.C.O.P.Y."],
    },
    {
        "id": 13,
        "key": "urien",
        "name": "Urien",
        "sa_names": ["SA1: Tyrant Slaughter", "SA2: Temporal Thunder", "SA3: Aegis Reflector"],
    },
    {
        "id": 10,
        "key": "yang",
        "name": "Yang",
        "sa_names": ["SA1: Raishin Mahhaken", "SA2: Tenshin Senkyutai", "SA3: Sei'ei Enbu"],
    },
    {
        "id": 3,
        "key": "yun",
        "name": "Yun",
        "sa_names": ["SA1: You Hou", "SA2: Sourai Rengeki", "SA3: Genei Jin"],
    },
]

_PLAYABLE_BY_KEY: dict[str, dict[str, Any]] = {c["key"]: c for c in PLAYABLE_ROSTER}
_PLAYABLE_BY_ID: dict[int, dict[str, Any]] = {int(c["id"]): c for c in PLAYABLE_ROSTER}
_PLAYABLE_ALIASES: dict[str, str] = {
    "gouki": "akuma",
    "shinakuma": "akuma",
    "chun": "chunli",
}


def normalize_playable_char_key(raw: Any) -> str:
    """Normalize a 3rd Strike playable character name, alias, or ID to its canonical key.

    Raises `ValueError` for unknown names or unplayable characters (such as Gill).
    """
    if isinstance(raw, int) and not isinstance(raw, bool):
        entry = _PLAYABLE_BY_ID.get(raw)
        if entry is not None:
            return str(entry["key"])
        raise ValueError(f"Unsupported playable character id: {raw}")

    s = str(raw or "").strip()
    if s.isdigit():
        entry = _PLAYABLE_BY_ID.get(int(s))
        if entry is not None:
            return str(entry["key"])
        raise ValueError(f"Unsupported playable character id: {s}")

    slug = re.sub(r"[^a-z0-9]", "", s.lower())
    if slug in _PLAYABLE_BY_KEY:
        return slug
    alias = _PLAYABLE_ALIASES.get(slug)
    if alias and alias in _PLAYABLE_BY_KEY:
        return alias
    raise ValueError(f"Unsupported playable character: '{raw}'")
