"""Checks against files of a real copy. Skipped unless COTL_GAME_DIR points to a game folder.

Nothing in it is changed.
"""
import os
from pathlib import Path

import pytest

import build_pinyin_subs as app
import game_files
import installer
from fonts import PINYIN_TONE_VOWELS, GameFont
from game_data import find_text, font_path
from language_table import LanguageTable
from pinyin_text import CJK_RE, TAG_RE

GAME = os.environ.get("COTL_GAME_DIR")
pytestmark = pytest.mark.skipif(not GAME, reason="COTL_GAME_DIR is not set")


@pytest.fixture(scope="module")
def text_file():
    return installer.original(Path(GAME), game_files.TEXT_FILE)


@pytest.fixture(scope="module")
def table(text_file):
    assets, item = find_text(text_file)
    table = LanguageTable(assets.raw(item))
    assert table.to_bytes() == assets.raw(item)
    return table


@pytest.mark.parametrize("mode", "123")
def test_full_build(table, text_file, converter, mode):
    result = app.build(table, mode, converter)  # checks every tag
    assert result.dialogue > 2_500 and result.menus > 7_000
    assert not set("ńňǹḿê") & set("".join(result.texts.values()))
    if mode == "1":
        assert not [n for n, _, en, t in result.samples if CJK_RE.search(TAG_RE.sub("", t.replace(en, "") if en else t))]
    app.new_text_file(text_file, result.texts)  # reads the result back and compares it


def test_font():
    data = installer.original(Path(GAME), font_path(Path(GAME)))
    font = GameFont(data, game_files.FONT_ASSET, game_files.FONT_FILE)
    assert font.drawing_error() < app.MAX_DRAWING_ERROR
    vowels = set(PINYIN_TONE_VOWELS + PINYIN_TONE_VOWELS.upper())
    built, added = app.new_font_file(data, vowels)
    assert added and not GameFont(built, game_files.FONT_ASSET, game_files.FONT_FILE).missing(vowels)
