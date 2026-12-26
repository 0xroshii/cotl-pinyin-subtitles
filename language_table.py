"""The game's text: one object ("I2Languages") listing every text in every language."""
from __future__ import annotations

import struct
from dataclasses import dataclass


class TableError(Exception):
    pass


@dataclass
class Term:
    name: str
    kind: int
    texts: list[str]
    flags: bytes
    extra: list[str]


class _Reader:
    def __init__(self, data: bytes, position: int = 0):
        self.data, self.position = data, position

    def number(self) -> int:
        value = struct.unpack_from("<i", self.data, self.position)[0]
        self.position += 4
        return value

    def count(self) -> int:
        value = self.number()
        if not 0 <= value <= len(self.data):
            raise ValueError("bad count")
        return value

    def block(self) -> bytes:
        size = self.count()
        value = self.data[self.position:self.position + size]
        if len(value) != size:
            raise ValueError("text runs past the end")
        self.position = (self.position + size + 3) & ~3
        return value

    def text(self) -> str:
        return self.block().decode("utf-8")


def _block(value: bytes) -> bytes:
    return struct.pack("<i", len(value)) + value + bytes(-len(value) % 4)


class LanguageTable:
    HEAD = 28  # Unity's own fields before the name

    def __init__(self, data: bytes):
        reader = _Reader(data, self.HEAD)
        try:
            reader.text()
            reader.position += 12  # three settings
            self.head = data[:reader.position]
            self.terms = [Term(reader.text(), reader.number(), [reader.text() for _ in range(reader.count())],
                               reader.block(), [reader.text() for _ in range(reader.count())])
                          for _ in range(reader.count())]
            self.tail = data[reader.position:]
            reader.position += 8  # two settings
            reader.text()
            self.languages = []
            for _ in range(reader.count()):
                self.languages.append((reader.text(), reader.text()))
                reader.position += 4
        except (struct.error, ValueError) as error:
            raise TableError(f"Could not read the game's text ({error}). A game update may have changed it.") from error

    def column(self, code: str) -> int:
        found = [i for i, (_, c) in enumerate(self.languages) if c == code]
        if len(found) != 1 or any(len(t.texts) != len(self.languages) for t in self.terms):
            raise TableError(f"The game's text has no clear column for language {code}.")
        return found[0]

    def to_bytes(self) -> bytes:
        out = [self.head, struct.pack("<i", len(self.terms))]
        for term in self.terms:
            out += [_block(term.name.encode()), struct.pack("<ii", term.kind, len(term.texts))]
            out += [_block(t.encode()) for t in term.texts]
            out += [_block(term.flags), struct.pack("<i", len(term.extra))]
            out += [_block(t.encode()) for t in term.extra]
        return b"".join(out) + self.tail
