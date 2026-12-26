"""Finds the game on Windows and Linux, and installs / uninstalls the mod.

The mod changes two of the game's files. The originals are kept next to them, and every build starts
from the originals. If a game update (or Steam's "verify") replaces a file, the new file counts as
the original from then on: an old copy is never put back over it.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import game_files
from game_files import GAME_FOLDER

IS_WINDOWS = os.name == "nt"
RUN_CMD = "windows.bat" if IS_WINDOWS else "./steamos.sh"
RECORD = "pinyin_subtitles.json"
BACKUP_SUFFIX = ".pinyin-backup"

LINUX_STEAM_ROOTS = ("~/.local/share/Steam", "~/.steam/steam",
                     "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")


class InstallError(Exception):
    pass


def is_game_dir(path: Path) -> bool:
    return (path / game_files.EXECUTABLE).is_file() and (path / game_files.DATA).is_dir()


def steam_libraries(root: Path) -> list[Path]:
    """A Steam folder plus every extra library (other drives, SD cards) it knows about."""
    libraries = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        text = vdf.read_text(encoding="utf-8", errors="replace")
        libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libraries


def _steam_roots() -> list[Path]:
    if not IS_WINDOWS:
        return [Path(root).expanduser() for root in LINUX_STEAM_ROOTS]
    roots = [Path(r"C:\Program Files (x86)\Steam")]
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        pass
    return roots


def find_game_dir(given: str | None) -> Path:
    if given:
        path = Path(given).expanduser().resolve()
        if is_game_dir(path):
            return path
        raise InstallError(f"Not a Cult of the Lamb folder (no {game_files.EXECUTABLE}): {path}")
    for root in _steam_roots():
        for library in steam_libraries(root):
            path = library / "steamapps" / "common" / GAME_FOLDER
            if is_game_dir(path):
                return path
    raise InstallError("Could not find Cult of the Lamb.\n"
                       f'Pass its folder: {RUN_CMD} --game-dir "<path to>/{GAME_FOLDER}"')


def game_is_running() -> bool:
    names = {game_files.EXECUTABLE.lower()}
    if IS_WINDOWS:
        try:
            listing = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                                     errors="replace", timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return False
        return any(row and row[0].lower() in names for row in csv.reader(io.StringIO(listing)))
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            program = cmdline.read_bytes().split(b"\0")[0]
        except OSError:
            continue
        if re.split(rb"[\\/]", program)[-1].lower().decode("utf-8", "replace") in names:
            return True
    return False


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".new")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _path(game_dir: Path, name: str) -> Path:
    path = game_dir / name
    if game_dir.resolve() not in path.resolve().parents:
        raise InstallError(f"Refusing a path outside the game folder: {name}")
    return path


def _backup(path: Path) -> Path:
    return path.with_name(path.name + BACKUP_SUFFIX)


def _check_closed() -> None:
    if game_is_running():
        raise InstallError("Cult of the Lamb is running. Close it and run this again.")


def read_record(game_dir: Path) -> dict[str, dict[str, str]]:
    """{file: {"original": sha256, "installed": sha256}}"""
    try:
        files = json.loads((game_dir / RECORD).read_text(encoding="utf-8"))["files"]
        return {str(name): {key: str(entry[key]) for key in ("original", "installed")} for name, entry in files.items()}
    except FileNotFoundError:
        return {}
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise InstallError(f"Damaged install record: {game_dir / RECORD}") from error


def original(game_dir: Path, name: str) -> bytes:
    """A game file as it was before the mod."""
    path = _path(game_dir, name)
    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise InstallError(f"Game file not found: {path}\nIn Steam: Properties > Installed Files > Verify.") from error
    entry = read_record(game_dir).get(name)
    if not entry or _sha256(data) != entry["installed"]:
        return data
    backup = _backup(path)
    saved = backup.read_bytes() if backup.is_file() else b""
    if _sha256(saved) != entry["original"]:
        raise InstallError(f"The copy of the original file is missing or damaged: {backup}\n"
                           "In Steam: Properties > Installed Files > Verify. Then run this again.")
    return saved


def install(game_dir: Path, files: dict[str, tuple[bytes, bytes]]) -> None:
    """``files`` maps a path inside the game folder to (original, changed) contents."""
    _check_closed()
    record = read_record(game_dir)
    for name in files:  # nothing is changed until every original is safe on disk
        path = _path(game_dir, name)
        before, backup = files[name][0], _backup(path)
        if original(game_dir, name) != before:
            raise InstallError(f"{path} changed while the mod was being built. Run this again.")
        if not backup.is_file() or backup.read_bytes() != before:
            _write(backup, before)
    for name in [n for n in record if n not in files]:  # a game update moved the file
        _restore(game_dir, name, record.pop(name))
    record.update({name: {"original": _sha256(old), "installed": _sha256(new)} for name, (old, new) in files.items()})
    # The record goes first: an interrupted install can then still be repeated or undone.
    _write(game_dir / RECORD, json.dumps({"files": record}, indent=2).encode())
    for name, (_, new) in files.items():
        _write(game_dir / name, new)
        print(f"[ACTIVE] Installed {game_dir / name}")


def _restore(game_dir: Path, name: str, entry: dict[str, str]) -> None:
    path = _path(game_dir, name)
    backup = _backup(path)
    current = _sha256(path.read_bytes()) if path.is_file() else ""
    if current == entry["installed"]:
        original(game_dir, name)  # stops here if the saved copy is not intact
        os.replace(backup, path)
        print(f"[OK] Restored {path}")
        return
    if path.is_file():
        print(f"[OK] Kept {path}: it is no longer the file this tool installed")
    backup.unlink(missing_ok=True)


def uninstall(game_dir: Path) -> None:
    _check_closed()
    record = read_record(game_dir)
    if not record:
        print(f"[OK] Nothing to remove: the mod is not installed in {game_dir}")
        return
    for name, entry in record.items():
        _restore(game_dir, name, entry)
    (game_dir / RECORD).unlink()
    print("[DONE] Uninstalled.")


def fail(message: object) -> None:
    sys.exit(f"[ERROR] {message}")
