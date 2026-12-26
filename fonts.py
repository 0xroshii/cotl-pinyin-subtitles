"""Adds Pinyin letters to the game's Chinese picture font.

The font is a picture (the "atlas") holding a distance field for each character, and a list of where
each one sits. The game ships the complete outline font right next to it, so the missing letters are
drawn from that, the same way as the letters that are already there.
"""
from __future__ import annotations

import io
import math
import struct

from unity_file import FONT, MONO_BEHAVIOUR, TEXTURE, AssetFile, Bundle, UnityError

PINYIN_TONE_VOWELS = "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü"
CHECK_LETTERS = "aeiogAEO"
GAP = 1  # empty pixels kept around each new letter, on top of the font's own margin


class FontError(Exception):
    pass


def _outline(glyph_set, name: str, scale: float) -> list[tuple[float, float, float, float]]:
    """The glyph as short straight lines, in atlas pixels."""
    from fontTools.pens.basePen import BasePen

    lines = []

    class Pen(BasePen):
        def _moveTo(self, point):
            self.first = self.at = point

        def _lineTo(self, point):
            if point != self.at:
                lines.append((*(v * scale for v in self.at), *(v * scale for v in point)))
            self.at = point

        def _curveToOne(self, b, c, d):
            a = self.at
            for step in range(1, 9):
                t = step / 8
                u = 1 - t
                self._lineTo(tuple(u * u * u * a[i] + 3 * u * u * t * b[i] + 3 * u * t * t * c[i] + t * t * t * d[i]
                                   for i in (0, 1)))

        def _closePath(self):
            self._lineTo(self.first)

    glyph_set[name].draw(Pen(glyph_set))
    return lines


def _distance_field(lines, left: int, bottom: int, width: int, height: int, spread: int) -> list[bytes]:
    """Rows from bottom to top: 127.5 on the outline, rising inwards to 255 over ``spread`` pixels."""
    rows = []
    for row in range(height):
        y = bottom + row + 0.5
        out = bytearray(width)
        near = [s for s in lines if min(s[1], s[3]) - spread <= y <= max(s[1], s[3]) + spread]
        crossings = [(x0 + (y - y0) * (x1 - x0) / (y1 - y0), 1 if y1 > y0 else -1)
                     for x0, y0, x1, y1 in lines if (y0 <= y) != (y1 <= y)]
        for column in range(width):
            x = left + column + 0.5
            best = float(spread * spread)
            for x0, y0, x1, y1 in near:
                dx, dy = x1 - x0, y1 - y0
                t = ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)
                t = 0.0 if t < 0 else 1.0 if t > 1 else t
                ex, ey = x0 + t * dx - x, y0 + t * dy - y
                best = min(best, ex * ex + ey * ey)
            distance = math.sqrt(best)
            if not sum(turn for at, turn in crossings if at > x):
                distance = -distance
            out[column] = max(0, min(255, int(127.5 * (1 + distance / spread))))
        rows.append(bytes(out))
    return rows


class GameFont:
    def __init__(self, bundle: bytes, asset_name: str, font_name: str):
        from fontTools.ttLib import TTFont, TTLibError

        self.bundle, self.asset_name = Bundle(bundle), asset_name
        self.main = next((n for n, d in self.bundle.files.items() if not n.endswith((".resS", ".resource"))), "")
        try:
            self.assets = AssetFile(self.bundle.files[self.main])
            self.item = self.assets.find(MONO_BEHAVIOUR, asset_name)
            self.fields, self.spans = self.assets.read(self.item)
            self.width, self.height = self.fields["m_AtlasWidth"], self.fields["m_AtlasHeight"]
            self.padding = self.fields["m_AtlasPadding"]
            texture = self.assets.find(TEXTURE, asset_name + " Atlas")
            picture = self.assets.read(texture)[0]
            if picture["m_TextureFormat"] != 1 or picture["m_MipCount"] != 1:
                raise FontError("The font picture has a new format. A game update may have changed it.")
            stream = picture["m_StreamData"]
            self.picture_file, self.picture_start = stream["path"].rsplit("/", 1)[-1], stream["offset"]
            size = self.width * self.height
            self.atlas = bytearray(self.bundle.files[self.picture_file][self.picture_start:self.picture_start + size])
            if len(self.atlas) != size:
                raise FontError("The font picture is incomplete.")
            raw = self.assets.raw(self.assets.find(FONT, font_name))
            start = next((i for i in (raw.find(b"OTTO"), raw.find(b"\0\1\0\0\0")) if i >= 4), -1)
            if start < 0:
                raise FontError("The complete Chinese font is missing from the game files.")
            length = struct.unpack_from("<i", raw, start - 4)[0]
            self.outlines = TTFont(io.BytesIO(raw[start:start + length]))
            self.names = self.outlines.getBestCmap()
            self.glyph_set = self.outlines.getGlyphSet()
        except (KeyError, IndexError, UnityError, TTLibError) as error:
            raise FontError(f"Could not read the game's Chinese font ({error}). "
                            "A game update may have changed it.") from error
        self.scale = self.fields["m_FaceInfo"]["m_PointSize"] / self.outlines["head"].unitsPerEm
        self.glyphs = {g["m_Index"]: g for g in self.fields["m_GlyphTable"]}
        self.characters = {c["m_Unicode"]: c["m_GlyphIndex"] for c in self.fields["m_CharacterTable"]}

    def missing(self, chars) -> list[str]:
        return sorted(c for c in set(chars) if ord(c) not in self.characters)

    def draw(self, char: str) -> tuple[tuple, int, int, list[bytes]]:
        """(measurements, width, height, picture with the font's margin around it)"""
        name = self.names[ord(char)]
        lines = _outline(self.glyph_set, name, self.scale)
        advance = self.glyph_set[name].width * self.scale
        if not lines:
            return (0.0, 0.0, 0.0, 0.0, advance), 0, 0, []
        x0, x1 = min(min(s[0], s[2]) for s in lines), max(max(s[0], s[2]) for s in lines)
        y0, y1 = min(min(s[1], s[3]) for s in lines), max(max(s[1], s[3]) for s in lines)
        left, bottom = math.floor(x0), math.floor(y0)
        width, height = math.ceil(x1) - left, math.ceil(y1) - bottom
        pad = self.padding
        rows = _distance_field(lines, left - pad, bottom - pad, width + 2 * pad, height + 2 * pad, pad + 1)
        return (x1 - x0, y1 - y0, x0, y1, advance), width, height, rows

    def picture_of(self, char: str) -> list[bytes]:
        """A letter as it is in the atlas now, with its margin."""
        rect, pad = self.glyphs[self.characters[ord(char)]]["m_GlyphRect"], self.padding
        x, y, w, h = rect["m_X"], rect["m_Y"], rect["m_Width"], rect["m_Height"]
        return [bytes(self.atlas[r * self.width + x - pad:r * self.width + x + w + pad])
                for r in range(y - pad, y + h + pad)]

    def drawing_error(self) -> float:
        """How far our drawing of the game's own letters is from the game's (0 to 255, average)."""
        total = count = 0
        for char in CHECK_LETTERS:
            _, _, _, ours = self.draw(char)
            theirs = self.picture_of(char)
            if [len(r) for r in ours] != [len(r) for r in theirs]:
                raise FontError(f"The game draws {char!r} at another size than expected.")
            for a, b in zip(ours, theirs):
                total += sum(abs(p - q) for p, q in zip(a, b))
                count += len(a)
        return total / count

    def _used(self) -> bytearray:
        used, margin = bytearray(self.width * self.height), self.padding + GAP
        for glyph in self.fields["m_GlyphTable"]:
            rect = glyph["m_GlyphRect"]
            left, right = max(0, rect["m_X"] - margin), min(self.width, rect["m_X"] + rect["m_Width"] + margin)
            for y in range(max(0, rect["m_Y"] - margin), min(self.height, rect["m_Y"] + rect["m_Height"] + margin)):
                used[y * self.width + left:y * self.width + right] = b"\1" * (right - left)
        return used

    def add(self, chars) -> int:
        """Draw every missing character into empty parts of the atlas. Returns how many were added."""
        wanted = self.missing(chars)
        unknown = [c for c in wanted if ord(c) not in self.names]
        if unknown:
            raise FontError(f"The game's Chinese font cannot draw {' '.join(unknown)}")
        if not wanted:
            return 0
        drawn = sorted(((c, *self.draw(c)) for c in wanted), key=lambda d: -d[3])
        used, free = self._used(), [[r["m_X"], r["m_Y"], r["m_Width"], r["m_Height"]]
                                    for r in self.fields["m_FreeGlyphRects"]]
        free.sort(key=lambda r: -min(r[2], r[3]))
        glyphs, characters = [], []
        margin = self.padding + GAP
        for char, metrics, width, height, rows in drawn:
            x = y = 0
            if rows:
                x, y = self._place(used, free, width + 2 * margin, height + 2 * margin)
                x, y = x + margin, y + margin
                for number, row in enumerate(rows):
                    at = (y - self.padding + number) * self.width + x - self.padding
                    self.atlas[at:at + len(row)] = row
            index = self.outlines.getGlyphID(self.names[ord(char)])
            if index not in self.glyphs:
                glyphs.append(struct.pack("<I5f4ifii", index, *metrics, x, y, width, height, 1.0, 0, 0))
                self.glyphs[index] = {"m_Index": index, "m_GlyphRect": dict(zip(
                    ("m_X", "m_Y", "m_Width", "m_Height"), (x, y, width, height)))}
            characters.append(struct.pack("<IIIf", 1, ord(char), index, 1.0))
            self.characters[ord(char)] = index
        self._append({"m_GlyphTable": glyphs, "m_CharacterTable": characters})
        return len(wanted)

    def _place(self, used: bytearray, free: list, width: int, height: int) -> tuple[int, int]:
        for left, bottom, w, h in free:
            for y in range(bottom, bottom + h - height + 1):
                x = left
                while x + width <= left + w:
                    taken = max(used.rfind(1, r * self.width + x, r * self.width + x + width) - r * self.width
                                for r in (y, y + height - 1, y + height // 2))
                    if taken < x:
                        taken = max(used.rfind(1, r * self.width + x, r * self.width + x + width) - r * self.width
                                    for r in range(y, y + height))
                    if taken < x:
                        for r in range(y, y + height):
                            used[r * self.width + x:r * self.width + x + width] = b"\1" * width
                        return x, y
                    x = taken + 1
        raise FontError("The game's font picture has no room left for the Pinyin letters.")

    def _append(self, additions: dict[str, list[bytes]]) -> None:
        raw = bytearray(self.assets.raw(self.item))
        for name in sorted(additions, key=lambda n: -self.spans[n][0]):  # last list first: positions stay valid
            begin, end = self.spans[name]
            struct.pack_into("<i", raw, begin, struct.unpack_from("<i", raw, begin)[0] + len(additions[name]))
            raw[end:end] = b"".join(additions[name])
        self.new_object = bytes(raw)

    def to_bytes(self) -> bytes:
        self.bundle.files[self.main] = self.assets.replaced(self.item, self.new_object)
        picture = bytearray(self.bundle.files[self.picture_file])
        picture[self.picture_start:self.picture_start + len(self.atlas)] = self.atlas
        self.bundle.files[self.picture_file] = bytes(picture)
        return self.bundle.to_bytes()
