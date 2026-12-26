"""Shared fixtures. Everything here is made up: the repo contains no game data."""
import base64
import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import game_files  # noqa: E402
from language_table import _block  # noqa: E402
from pinyin_text import PinyinConverter  # noqa: E402

LANGUAGES = [("English", "en"), ("Chinese (Simplified)", "zh-CN"), ("French", "fr")]
TEXTS = {
    "Conversation_NPC/Talk/0": ("We leave <color=#FFD201>now</color>, {0}!", "我们<color=#FFD201>现在</color>走，{0}！", "Partons"),
    "UI/Hide": ("Hide", "隐藏", "Cacher"),
    "Lore/One": ("Hello.\n\nBye.", "你好。\n\n再见。", "Salut"),
    "FollowerNames/1": ("Bo", "波", "Bo"),
    "UI/Settings/Game/Languages/Chinese": ("Chinese", "简体中文", "Chinois"),
    "UI/OnlyLatin": ("OK", "OK", "OK"),
}


def make_table(texts=TEXTS):
    out = bytes(28) + _block(game_files.TEXT_OBJECT.encode()) + bytes(12) + struct.pack("<i", len(texts))
    for name, row in texts.items():
        out += _block(name.encode()) + struct.pack("<ii", 0, len(row)) + b"".join(_block(t.encode()) for t in row)
        out += _block(bytes(len(row))) + struct.pack("<i", 0)
    out += bytes(8) + _block(b"") + struct.pack("<i", len(LANGUAGES))
    for name, code in LANGUAGES:
        out += _block(name.encode()) + _block(code.encode()) + bytes(4)
    return out


def make_assets(*contents):
    """A minimal Unity asset file whose objects are all scripts."""
    tables = b"2022.3\0" + bytes(4) + b"\0" + struct.pack("<i", 1) + struct.pack("<i", 114) + bytes(3 + 32)
    tables += struct.pack("<i", len(contents))
    entries, body = b"", b""
    base = 48 + len(tables)
    for number, content in enumerate(contents):
        entries += bytes(-(base + len(entries)) % 4) + struct.pack("<qQII", number + 1, len(body), len(content), 0)
        body += content + bytes(-len(content) % 16)
    start = (base + len(entries) + 15) & ~15
    head = bytearray(48)
    struct.pack_into(">I", head, 8, 22)
    struct.pack_into(">QQ", head, 24, start + len(body), start)
    return (bytes(head) + tables + entries).ljust(start, b"\0") + body


def make_catalog(bundle):
    names = [f"0#/{game_files.FONT_ASSET}.asset", f"0#/{bundle}"]
    # two keys: 0 = the font, 1 = its bundle; the font's entry depends on key 1
    buckets = struct.pack("<i", 2) + b"".join(struct.pack("<iii", 0, 1, n) for n in range(2))
    entries = struct.pack("<i", 2) + struct.pack("<7i", 0, 0, 1, 0, -1, 0, 0) + struct.pack("<7i", 1, 0, -1, 0, -1, 1, 0)
    return json.dumps({"m_InternalIds": names, "m_InternalIdPrefixes": ["{Path}\\StandaloneWindows64"],
                       "m_BucketDataString": base64.b64encode(buckets).decode(),
                       "m_EntryDataString": base64.b64encode(entries).decode()}).encode()


@pytest.fixture(scope="session")
def converter():
    return PinyinConverter()


@pytest.fixture
def make_game(tmp_path):
    def make(name="game", texts=TEXTS):
        game = tmp_path / name
        (game / game_files.BUNDLES).mkdir(parents=True)
        (game / game_files.EXECUTABLE).write_bytes(b"not a program")
        (game / game_files.TEXT_FILE).write_bytes(make_assets(bytes(28) + _block(b"Other"), make_table(texts)))
        (game / game_files.CATALOG).write_bytes(make_catalog("fonts_1.bundle"))
        (game / game_files.BUNDLES / "fonts_1.bundle").write_bytes(b"font one")
        return game
    return make
