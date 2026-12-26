#!/usr/bin/env python3
"""
Cult of the Lamb Mandarin Pinyin Builder

Reads the Simplified Chinese and English text from your own copy of the game, rewrites the Chinese
text with Pinyin, adds the Pinyin letters to the game's Chinese font, and optionally installs both.
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import game_files
import installer
from fonts import PINYIN_TONE_VOWELS, FontError, GameFont
from game_data import find_text, font_path
from installer import RUN_CMD, InstallError
from language_table import LanguageTable, TableError
from pinyin_text import (BREAK, CJK_RE, TAG_RE, PinyinConverter, expected_tags, long_text, menu_separator, stack, tags)
from unity_file import UnityError

SCRIPT_DIR = Path(__file__).resolve().parent
MODES = {"1": "Mode 1: Pinyin + English", "2": "Mode 2: Hanzi + Pinyin + English", "3": "Mode 3: Hanzi + Pinyin"}
MAX_DRAWING_ERROR = 8  # out of 255; the game's own letters come out at about 3


class BuildError(Exception):
    pass


@dataclass
class Result:
    texts: dict[int, str] = field(default_factory=dict)  # position in the game's list -> new text
    samples: list[tuple[str, str, str, str]] = field(default_factory=list)  # name, Hanzi, English, result
    dialogue: int = 0
    menus: int = 0
    untouched: int = 0
    tags: int = 0
    no_english: list[str] = field(default_factory=list)


def is_kept(name: str) -> bool:
    return name.split("/")[0] in game_files.NEVER or name.startswith(game_files.NEVER_PREFIX)


def build(table: LanguageTable, mode: str, converter: PinyinConverter, dialogue_only: bool = False) -> Result:
    chinese, english_column = (table.column(c) for c in (game_files.SOURCE_LANGUAGE, game_files.ENGLISH))
    result = Result()
    for index, term in enumerate(table.terms):
        hanzi, group = term.texts[chinese], term.name.split("/")[0]
        spoken = group in game_files.DIALOGUE
        if (is_kept(term.name) or not CJK_RE.search(TAG_RE.sub("", hanzi))
                or (dialogue_only and not spoken and group not in game_files.LORE)):
            result.untouched += 1
            continue
        english = term.texts[english_column].replace("\u2028", "")
        if not english.strip():
            result.no_english.append(term.name)
        if group in game_files.LORE:
            text, expected = long_text(mode, hanzi, english, converter.convert)
        else:
            separator = BREAK if spoken else menu_separator(hanzi, english)
            text = stack(mode, hanzi, converter.convert(hanzi), english, separator)
            expected = expected_tags(mode, hanzi, english, separator)
        if tags(text) != expected:
            raise BuildError(f"Tags damaged in {term.name}")
        result.texts[index] = text
        result.tags += len(expected)
        result.samples.append((term.name, hanzi, english, text))
        if spoken:
            result.dialogue += 1
        else:
            result.menus += 1
    if not result.dialogue:
        raise BuildError("No dialogue found to convert. A game update may have changed the text.")
    return result


def new_text_file(data: bytes, texts: dict[int, str]) -> bytes:
    """The game's text file with new Chinese texts, read back and compared with the original."""
    assets, item = find_text(data)
    before, after = LanguageTable(assets.raw(item)), LanguageTable(assets.raw(item))
    column = before.column(game_files.SOURCE_LANGUAGE)
    for index, text in texts.items():
        after.terms[index].texts[column] = text
    built = assets.replaced(item, after.to_bytes())

    new_assets, new_item = find_text(built)
    check = LanguageTable(new_assets.raw(new_item))
    for index, text in texts.items():
        if check.terms[index].texts[column] != text:
            raise BuildError("Self-check failed: a text was not stored correctly.")
        check.terms[index].texts[column] = before.terms[index].texts[column]
    others = zip(assets.objects, new_assets.objects)
    if check.to_bytes() != assets.raw(item) or any(assets.raw(a) != new_assets.raw(b) for a, b in others if a != item):
        raise BuildError("Self-check failed: something else in the text file changed.")
    return built


def new_font_file(data: bytes, characters: set[str]) -> tuple[bytes, int]:
    font = GameFont(data, game_files.FONT_ASSET, game_files.FONT_FILE)
    error = font.drawing_error()
    if error > MAX_DRAWING_ERROR:
        raise FontError(f"New letters would not match the game's own (difference {error:.1f}). "
                        "A game update may have changed the font.")
    before, old = bytes(font.atlas), dict(font.characters)
    added = font.add(characters)
    if not added:
        return data, 0
    built = font.to_bytes()
    check = GameFont(built, game_files.FONT_ASSET, game_files.FONT_FILE)
    kept = all(check.characters.get(c) == i for c, i in old.items()) and \
        all(not a or a == b for a, b in zip(before, check.atlas))
    if check.missing(characters) or not kept:
        raise FontError("Self-check failed after adding letters to the font.")
    return built, added


def print_stats(results: dict[str, Result]) -> None:
    first = next(iter(results.values()))
    print(f"       left as they are: {first.untouched:,}   Chinese texts without English: {len(first.no_english):,}")
    for mode, result in results.items():
        print(f"       {MODES[mode]}: {result.tags:,} tags and variables kept")
    usable = [i for i, (_, zh, en, _) in enumerate(first.samples) if en.strip() and 3 <= len(zh) <= 40]
    print("\nSamples:")
    for i in usable[::max(1, len(usable) // 14)][:14]:
        name, hanzi, english, _ = first.samples[i]
        print(f"\n  {name}: {hanzi!r}  |  {english!r}")
        for mode, result in results.items():
            print(f"    [{mode}] " + result.samples[i][3].replace("\n", "\n        "))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Pinyin text for Cult of the Lamb.")
    parser.add_argument("--game-dir", help="game folder (found automatically in Steam libraries)")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="1",
                        help="1 = Pinyin + English (default), 2 = Hanzi + Pinyin + English, "
                             "3 = Hanzi + Pinyin, all = check all three")
    parser.add_argument("--dialogue-only", action="store_true",
                        help="convert conversations, letters and tablets, but leave menus, items and hints in Chinese")
    parser.add_argument("--dry-run", action="store_true", help="convert and check everything, change nothing")
    parser.add_argument("--stats", action="store_true", help="print details and sample lines")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install", action="store_true", help="install the built mode into the game folder")
    action.add_argument("--uninstall", action="store_true", help="put the original game files back")
    args = parser.parse_args()
    if args.install and args.mode == "all":
        parser.error("--install needs one mode: 1, 2 or 3")
    return args


def run(args: argparse.Namespace) -> None:
    game_dir = installer.find_game_dir(args.game_dir)
    print(f"[INFO] Game: {game_dir}", flush=True)
    if args.uninstall:
        if args.dry_run:
            print("[DRY RUN] Would put the original files back; nothing was changed.")
        else:
            installer.uninstall(game_dir)
        return

    started = time.time()
    font_name = font_path(game_dir)
    text_data, font_data = (installer.original(game_dir, name) for name in (game_files.TEXT_FILE, font_name))
    assets, item = find_text(text_data)
    table = LanguageTable(assets.raw(item))
    if table.to_bytes() != assets.raw(item):
        raise BuildError("The game's text does not survive reading and writing. A game update may have changed it.")
    column = table.column(game_files.SOURCE_LANGUAGE)
    if any(set("ǎǐǒǔǚ") & set(term.texts[column]) for term in table.terms if not is_kept(term.name)):
        raise BuildError("The game's Chinese text already contains Pinyin that this tool has no record of.\n"
                         "In Steam: Properties > Installed Files > Verify. Then run this again.")
    converter = PinyinConverter()
    results: dict[str, Result] = {}
    for mode in MODES if args.mode == "all" else (args.mode,):
        result = results[mode] = build(table, mode, converter, args.dialogue_only)
        print(f"[OK] {MODES[mode]}: {result.dialogue:,} dialogue lines + {result.menus:,} other texts, 0 broken tags",
              flush=True)
    files = {}
    for mode, result in results.items():
        wanted = {c for text in result.texts.values() for c in TAG_RE.sub("", text) if c.isprintable() and c != " "}
        new_font, added = new_font_file(font_data, wanted | set(PINYIN_TONE_VOWELS + PINYIN_TONE_VOWELS.upper()))
        files[mode] = {game_files.TEXT_FILE: (text_data, new_text_file(text_data, result.texts)),
                       font_name: (font_data, new_font)}
        print(f"[OK] Font for mode {mode}: {added} characters added, "
              f"{len(PINYIN_TONE_VOWELS)}/{len(PINYIN_TONE_VOWELS)} tone vowels, every character covered", flush=True)
    if args.stats:
        print_stats(results)
    if args.dry_run:
        print(f"[DRY RUN] All checks passed in {time.time() - started:.1f} s; nothing was changed.")
        return
    if not args.install:
        print(f"Everything checks out. Nothing was installed. To install: {RUN_CMD} --mode {next(iter(results))}")
        return
    installer.install(game_dir, files[args.mode])
    print(f"\n{MODES[args.mode]} is installed.\n"
          "In the game: Settings > Game > Language > Chinese (Simplified) / 简体中文.\n"
          f"Switch:    {RUN_CMD} --mode 1, 2 or 3\nUninstall: {RUN_CMD} --uninstall\n"
          "After a game update, run this again.")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        run(parse_args())
    except PermissionError as error:
        installer.fail(f"No access to {error.filename}. Close the game and try again.")
    except (InstallError, BuildError, FontError, TableError, UnityError, OSError) as error:
        installer.fail(error)


if __name__ == "__main__":
    main()
