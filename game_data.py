"""Reads what the mod needs from the game folder."""
from __future__ import annotations

import base64
import json
import struct
from pathlib import Path

import game_files
from unity_file import MONO_BEHAVIOUR, AssetFile, Object, UnityError


def find_text(data: bytes) -> tuple[AssetFile, Object]:
    assets = AssetFile(data)
    return assets, assets.find(MONO_BEHAVIOUR, game_files.TEXT_OBJECT)


def bundle_of(catalog: bytes, asset: str) -> str:
    """File name of the bundle that holds an asset, from the game's own list ("Addressables" catalog)."""
    try:
        listing = json.loads(catalog)
        prefixes = listing.get("m_InternalIdPrefixes") or []

        def full(name: str) -> str:
            number, mark, rest = name.partition("#")
            return prefixes[int(number)] + rest if mark and number.isdigit() and prefixes else name

        names = [full(name) for name in listing["m_InternalIds"]]
        buckets = base64.b64decode(listing["m_BucketDataString"])
        entries = base64.b64decode(listing["m_EntryDataString"])
        groups, position = [], 4
        for _ in range(struct.unpack_from("<i", buckets)[0]):
            count = struct.unpack_from("<i", buckets, position + 4)[0]
            groups.append(struct.unpack_from(f"<{count}i", buckets, position + 8))
            position += 8 + 4 * count
        rows = [struct.unpack_from("<7i", entries, 4 + 28 * i) for i in range(struct.unpack_from("<i", entries)[0])]
        found = {names[rows[groups[row[2]][0]][0]] for row in rows
                 if row[2] >= 0 and names[row[0]].endswith(f"/{asset}.asset")}
    except (ValueError, KeyError, IndexError, struct.error) as error:
        raise UnityError(f"Could not read the game's file list ({error}). A game update may have changed it.") from error
    if len(found) != 1:
        raise UnityError(f"The game's file list names {len(found)} places for the font {asset!r}, expected one.")
    return found.pop().replace("\\", "/").rsplit("/", 1)[-1]


def font_path(game_dir: Path) -> str:
    """The font bundle, as a path inside the game folder."""
    name = bundle_of((game_dir / game_files.CATALOG).read_bytes(), game_files.FONT_ASSET)
    return f"{game_files.BUNDLES}/{name}"
