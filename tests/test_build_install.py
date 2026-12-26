import os
import sys

import pytest

import build_pinyin_subs as app
import game_files
import installer
from conftest import ROOT, TEXTS, make_catalog
from game_data import find_text
from language_table import LanguageTable

FONT = f"{game_files.BUNDLES}/fonts_1.bundle"


@pytest.fixture
def run(monkeypatch):
    # The made-up game has no real font; tests/test_real_game.py covers drawing the letters.
    monkeypatch.setattr(app, "new_font_file", lambda data, characters: (data + b" with letters", len(characters)))
    monkeypatch.setattr(installer, "game_is_running", lambda: False)

    def go(game, *args):
        monkeypatch.setattr(sys, "argv", ["build", "--game-dir", str(game), *args])
        app.main()
    return go


def snapshot(game):
    return {str(p.relative_to(game)): p.read_bytes() for p in game.rglob("*") if p.is_file()}


def texts(game):
    assets, item = find_text((game / game_files.TEXT_FILE).read_bytes())
    return {t.name: tuple(t.texts) for t in LanguageTable(assets.raw(item)).terms}


def test_only_chinese_changes(make_game, run):
    game = make_game()
    run(game, "--install")
    new = texts(game)
    assert new["Conversation_NPC/Talk/0"][1] == (
        "wǒmen <color=#FFD201>xiànzài</color> zǒu, {0}!\nWe leave <color=#FFD201>now</color>, {0}!")
    assert new["UI/Hide"][1] == "yǐncáng · Hide"
    assert new["Lore/One"][1] == "nǐhǎo.\nHello.\n\nzàijiàn.\nBye."
    for name, row in TEXTS.items():
        assert (new[name][0], new[name][2]) == (row[0], row[2])
    for name in ("FollowerNames/1", "UI/Settings/Game/Languages/Chinese", "UI/OnlyLatin"):
        assert new[name] == TEXTS[name]


def test_dialogue_only(make_game, run):
    game = make_game()
    run(game, "--install", "--dialogue-only")
    assert texts(game)["UI/Hide"] == TEXTS["UI/Hide"]
    assert texts(game)["Lore/One"] != TEXTS["Lore/One"]


@pytest.mark.parametrize("args", [("--dry-run",), ("--mode", "all", "--dry-run", "--stats"), ("--mode", "2"),
                                  ("--install", "--dry-run"), ("--uninstall", "--dry-run")])
def test_nothing_changes_without_install(make_game, run, args):
    game = make_game()
    before = snapshot(game)
    run(game, *args)
    assert snapshot(game) == before


def test_install_switch_uninstall(make_game, run):
    game = make_game()
    before = snapshot(game)
    run(game, "--install")
    first = snapshot(game)
    run(game, "--install", "--mode", "2")
    assert texts(game)["UI/Hide"][1] == "隐藏 · yǐncáng · Hide"
    run(game, "--install")
    assert snapshot(game) == first
    run(game, "--uninstall")
    assert snapshot(game) == before
    run(game, "--uninstall")  # twice is harmless


def test_game_update_after_install(make_game, run, capsys):
    game = make_game()
    run(game, "--install")
    updated = make_game("updated", {**TEXTS, "UI/New": ("Continue", "继续", "Continuer")})
    # the update replaces the text file and moves the font to another file
    (game / game_files.TEXT_FILE).write_bytes((updated / game_files.TEXT_FILE).read_bytes())
    (game / FONT).write_bytes(b"font one")
    (game / game_files.CATALOG).write_bytes(make_catalog("fonts_2.bundle"))
    (game / game_files.BUNDLES / "fonts_2.bundle").write_bytes(b"font two")
    run(game, "--install")
    assert texts(game)["UI/New"][1] == "jìxù · Continue"
    run(game, "--uninstall")
    after = snapshot(game)
    assert after[game_files.TEXT_FILE] == (updated / game_files.TEXT_FILE).read_bytes()
    assert after[FONT] == b"font one" and not [n for n in after if n.endswith(installer.BACKUP_SUFFIX)]


def test_verified_by_steam_then_uninstalled(make_game, run):
    game = make_game()
    before = snapshot(game)
    run(game, "--install")
    for name in (game_files.TEXT_FILE, FONT):
        (game / name).write_bytes(before[name])
    run(game, "--uninstall")
    assert snapshot(game) == before


def test_missing_copy_of_the_original(make_game, run):
    game = make_game()
    run(game, "--install")
    (game / (game_files.TEXT_FILE + installer.BACKUP_SUFFIX)).unlink()
    before = snapshot(game)
    for action in ("--install", "--uninstall"):
        with pytest.raises(SystemExit, match="Verify"):
            run(game, action)
        assert snapshot(game) == before


def test_interrupted_install_can_be_undone(make_game, run, monkeypatch):
    game = make_game()
    before = snapshot(game)
    write, done = installer._write, []

    def fail_at_the_second_file(path, data):
        if not path.name.endswith((installer.BACKUP_SUFFIX, installer.RECORD)):
            done.append(path)
            if len(done) == 2:
                raise OSError("disk full")
        write(path, data)
    monkeypatch.setattr(installer, "_write", fail_at_the_second_file)
    with pytest.raises(SystemExit, match="disk full"):
        run(game, "--install")
    monkeypatch.setattr(installer, "_write", write)
    run(game, "--uninstall")
    assert snapshot(game) == before


def test_already_pinyin_without_a_record(make_game, run):
    game = make_game()
    run(game, "--install")
    (game / installer.RECORD).unlink()
    with pytest.raises(SystemExit, match="already contains Pinyin"):
        run(game, "--install")


def test_game_running(make_game, run, monkeypatch):
    game = make_game()
    before = snapshot(game)
    monkeypatch.setattr(installer, "game_is_running", lambda: True)
    with pytest.raises(SystemExit, match="running"):
        run(game, "--install")
    assert snapshot(game) == before


@pytest.mark.parametrize("record,message", [
    ('{"files": {"../outside": {"original": "0", "installed": "0"}}}', "outside"), ("{", "Damaged")])
def test_bad_record(make_game, run, record, message):
    game = make_game()
    (game / installer.RECORD).write_text(record)
    with pytest.raises(SystemExit, match=message):
        run(game, "--uninstall")


def test_finds_game_in_a_second_library(make_game, tmp_path, monkeypatch):
    game = make_game("drive/steamapps/common/Cult of the Lamb")
    root = tmp_path / "steam"
    (root / "steamapps").mkdir(parents=True)
    library = str(tmp_path / "drive").replace("\\", "\\\\")
    (root / "steamapps" / "libraryfolders.vdf").write_text(f'"libraryfolders" {{ "1" {{ "path" "{library}" }} }}')
    monkeypatch.setattr(installer, "_steam_roots", lambda: [root])
    assert installer.find_game_dir(None) == game
    (game / game_files.EXECUTABLE).unlink()
    with pytest.raises(installer.InstallError):
        installer.find_game_dir(None)


def test_launchers():
    batch = (ROOT / "windows.bat").read_bytes()
    assert batch.count(b"\r\n") == batch.count(b"\n")
    shell = ROOT / "steamos.sh"
    assert b"\r" not in shell.read_bytes()
    if os.name != "nt":
        assert os.access(shell, os.X_OK)
