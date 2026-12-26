# Cult of the Lamb Pinyin text

Turns the game's Simplified Chinese text into learning subtitles: conversations, menus, items,
hints and stone tablets. It works from your own copy of the game. Windows and SteamOS / Linux.

| Mode | Rows |
|------|------|
| 1 (default) | Pinyin, English |
| 2 | Hanzi, Pinyin, English |
| 3 | Hanzi, Pinyin |

```
存放食物的箱子。
cúnfàng shíwù de xiāngzi.
A box for storing food.
```

Short labels stay on one line: `yǐncáng · Hide`.

The build is checked against the real game files. It has not been confirmed on screen yet, see
"Untested" below.

## SteamOS (Steam Deck, Legion Go S) and Linux

In Desktop Mode, open this folder in Konsole. Close the game.

```
./steamos.sh                 # build and install mode 1
./steamos.sh --mode 2        # switch mode
./steamos.sh --uninstall
```

Needs Python 3.9+ (SteamOS has it). Python packages go into `.venv` here. No sudo.

## Windows

Install Python 3 from python.org. Close the game. Double-click `windows.bat`, or:

```
windows.bat --mode 2
windows.bat --uninstall
```

The game is found in your Steam libraries, including SD cards. Otherwise pass
`--game-dir "<path to>/Cult of the Lamb"`.

## In the game

Settings > Game > Language > **Chinese (Simplified) / 简体中文**. Nothing has to be downloaded:
the game always contains every language. The other languages are not changed.

After a game update, run the installer again. An update can put the original text back.

## Options

| Option | What it does |
|--------|--------------|
| `--mode 1/2/3/all` | `all` checks all three and cannot be combined with installing |
| `--dialogue-only` | leave menus, items and hints in Chinese |
| `--dry-run` | convert and check everything, change nothing |
| `--stats` | counts and sample lines |

With the scripts, add `--dry-run` to install nothing.

## What gets installed

Two of the game's files are replaced by changed versions. The originals stay next to them, with
`.pinyin-backup` at the end of the name:

- `Cult Of The Lamb_Data/resources.assets`: the text. Only the Simplified Chinese column changes.
- the font bundle in `Cult Of The Lamb_Data/StreamingAssets/aa/StandaloneWindows64`: gets the
  letters with tone marks, drawn from the complete font that the game ships with it.

`pinyin_subtitles.json` in the game folder lists both. Uninstall puts the originals back. If Steam
replaced a file in the meantime, that newer file is kept.

## Left in Chinese

Names given to followers (the game stores them in your save), the language list in the settings,
and the credits.

## Untested

- On screen: all modes. Long labels may be cut off or shrink, since the boxes were made for one
  language.
- `windows.bat` has not been run on a Windows PC. Co-op and achievements have not been checked.
- Pinyin is automatic. Many readings that depend on context were corrected for this game, but some
  will still be wrong.

## Development

```
python3 -m venv .cache/venv
.cache/venv/bin/pip install -r requirements.txt pytest
.cache/venv/bin/python -m pytest
COTL_GAME_DIR="<game folder>" .cache/venv/bin/python -m pytest
```

Tests use made-up data. Game files are never committed.

## License

MIT for this code. The game and its text belong to Massive Monster and Devolver Digital.
