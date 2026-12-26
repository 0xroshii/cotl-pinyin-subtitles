"""Reads Unity 2022 asset files and bundles, and rewrites single objects inside them."""
from __future__ import annotations

import struct
from dataclasses import dataclass

MONO_BEHAVIOUR, TEXTURE, FONT = 114, 28, 128


class UnityError(Exception):
    pass


def _align(position: int, size: int = 4) -> int:
    return (position + size - 1) & ~(size - 1)


# Names that Unity stores by number. "~" stands for a name that is not needed here.
_COMMON = (
    "AABB|AnimationClip|AnimationCurve|AnimationState|Array|Base|BitField|bitset|bool|char|ColorRGBA|Component|data|"
    "deque|double|dynamic_array|FastPropertyName|first|float|Font|GameObject|Generic Mono|GradientNEW|GUID|GUIStyle|"
    "int|list|long long|map|Matrix4x4f|MdFour|MonoBehaviour|MonoScript|m_ByteSize|m_Curve|m_EditorClassIdentifier|"
    "m_EditorHideFlags|m_Enabled|m_ExtensionPtr|m_GameObject|m_Index|m_IsArray|m_IsStatic|m_MetaFlag|m_Name|"
    "m_ObjectHideFlags|m_PrefabInternal|m_PrefabParentObject|m_Script|m_StaticEditorFlags|m_Type|m_Version|Mesh|pair|"
    "PPtr<Component>|~|PPtr<GameObject>|PPtr<Material>|PPtr<MonoBehaviour>|PPtr<MonoScript>|PPtr<Object>|PPtr<Prefab>|"
    "PPtr<Sprite>|PPtr<TextAsset>|PPtr<Texture>|PPtr<Texture2D>|PPtr<Transform>|Prefab|Quaternionf|Rectf|RectInt|"
    "RectOffset|second|set|short|size|SInt16|SInt32|SInt64|SInt8|staticvector|string|TextAsset|TextMesh|Texture|"
    "Texture2D|Transform|TypelessData|UInt16|UInt32|UInt64|UInt8|unsigned int|unsigned long long|unsigned short|"
    "vector|Vector2f|Vector3f|Vector4f|m_ScriptingClassIdentifier|Gradient|Type*|"
).replace("|", "\0").encode()
_NUMBERS = {"bool": "?", "char": "b", "SInt8": "b", "UInt8": "B", "short": "h", "SInt16": "h", "unsigned short": "H",
            "UInt16": "H", "int": "i", "SInt32": "i", "unsigned int": "I", "UInt32": "I", "Type*": "I",
            "long long": "q", "SInt64": "q", "unsigned long long": "Q", "UInt64": "Q", "FileSize": "Q",
            "float": "f", "double": "d"}
_ALIGNED = 0x4000


@dataclass
class Object:
    path_id: int
    class_id: int
    start: int
    size: int
    entry: int  # where its offset and size are stored
    layout: tuple | None


class AssetFile:
    """One Unity "serialized file"."""

    def __init__(self, data: bytes):
        self.data = data
        if len(data) < 48 or struct.unpack_from(">I", data, 8)[0] != 22 or data[16]:
            raise UnityError("Unknown asset file format. A game update may have changed it.")
        self.file_size, self.data_offset = struct.unpack_from(">QQ", data, 24)
        if self.file_size != len(data):
            raise UnityError("Damaged asset file: its size does not match its header.")
        try:
            self._read_tables()
        except (struct.error, ValueError, IndexError) as error:
            raise UnityError(f"Damaged asset file: {error}") from error

    def _read_tables(self) -> None:
        data = self.data
        position = data.index(b"\0", 48) + 1
        has_layouts, count = data[position + 4], struct.unpack_from("<i", data, position + 5)[0]
        position += 9
        types = []
        for _ in range(count):
            class_id = struct.unpack_from("<i", data, position)[0]
            position += 7 + (16 if class_id == MONO_BEHAVIOUR else 0) + 16
            layout = None
            if has_layouts:
                nodes, names = struct.unpack_from("<ii", data, position)
                layout = (position + 8, nodes, names)
                position += 8 + 32 * nodes + names
                position += 4 + 4 * struct.unpack_from("<i", data, position)[0]
            types.append((class_id, layout))
        count = struct.unpack_from("<i", data, position)[0]
        position += 4
        self.objects = []
        for _ in range(count):
            position = _align(position)
            path_id, start, size, kind = struct.unpack_from("<qQII", data, position)
            self.objects.append(Object(path_id, types[kind][0], self.data_offset + start, size, position + 8,
                                       types[kind][1]))
            position += 24

    def raw(self, item: Object) -> bytes:
        return self.data[item.start:item.start + item.size]

    def name(self, item: Object) -> str:
        at = item.start + (28 if item.class_id == MONO_BEHAVIOUR else 0)
        if item.size < at - item.start + 4:
            return ""
        length = struct.unpack_from("<I", self.data, at)[0]
        if length > min(200, item.size):
            return ""
        return self.data[at + 4:at + 4 + length].decode("utf-8", "replace")

    def find(self, class_id: int, name: str) -> Object:
        found = [o for o in self.objects if o.class_id == class_id and self.name(o) == name]
        if len(found) != 1:
            raise UnityError(f"Expected one {name!r} in the game file, found {len(found)}. "
                             "A game update may have moved it.")
        return found[0]

    def replaced(self, item: Object, content: bytes) -> bytes:
        """The whole file with one object's content exchanged. The new content goes to the end, so nothing moves."""
        start = _align(len(self.data), 16)
        out = bytearray(self.data)
        out += bytes(start - len(out)) + content
        struct.pack_into("<QI", out, item.entry, start - self.data_offset, len(content))
        struct.pack_into(">Q", out, 24, len(out))
        return bytes(out)

    def _layout(self, item: Object) -> list[tuple[int, str, str, int]]:
        if not item.layout:
            raise UnityError("This asset file does not describe its objects.")
        start, count, names_size = item.layout
        names = self.data[start + 32 * count:start + 32 * count + names_size]

        def text(offset: int) -> str:
            table = _COMMON[offset & 0x7FFFFFFF:] if offset >> 31 else names[offset:]
            return table.split(b"\0", 1)[0].decode()

        out = []
        for i in range(count):
            at = start + 32 * i
            type_name, field_name = struct.unpack_from("<II", self.data, at + 4)
            out.append((self.data[at + 2], text(type_name), text(field_name),
                        struct.unpack_from("<I", self.data, at + 20)[0]))
        return out

    def read(self, item: Object) -> tuple[dict, dict[str, tuple[int, int]]]:
        """An object's fields, and where each top-level list sits in it: (its count, its end)."""
        nodes, data = self._layout(item), self.raw(item)
        children: list[list[int]] = [[] for _ in nodes]
        parents: list[int] = []
        for i, node in enumerate(nodes):
            del parents[node[0]:]
            if parents:
                children[parents[-1]].append(i)
            parents.append(i)
        spans: dict[str, tuple[int, int]] = {}
        position = 0

        def value(i: int):
            nonlocal position
            level, kind, name, flags = nodes[i]
            aligned = flags & _ALIGNED
            if kind in _NUMBERS:
                code = "<" + _NUMBERS[kind]
                result = struct.unpack_from(code, data, position)[0]
                position += struct.calcsize(code)
            elif kind in ("string", "TypelessData"):
                size = struct.unpack_from("<i", data, position)[0]
                result = data[position + 4:position + 4 + size]
                result = result.decode("utf-8") if kind == "string" else result
                position = _align(position + 4 + size)
            elif children[i] and nodes[children[i][0]][1] == "Array":
                array = children[i][0]
                begin, count = position, struct.unpack_from("<i", data, position)[0]
                position += 4
                result = [value(children[array][1]) for _ in range(count)]
                if level == 1:
                    spans[name] = (begin, position)
                aligned |= nodes[array][3] & _ALIGNED
            else:
                result = {nodes[child][2]: value(child) for child in children[i]}
            if aligned:
                position = _align(position)
            return result

        try:
            fields = value(0)
        except struct.error as error:
            raise UnityError(f"Could not read {self.name(item)!r}: {error}") from error
        if position != item.size:
            raise UnityError(f"Could not read {self.name(item)!r} completely.")
        return fields, spans


class Bundle:
    """A "UnityFS" bundle: a few files packed together."""

    def __init__(self, data: bytes):
        from lz4 import block

        if not data.startswith(b"UnityFS\0"):
            raise UnityError("Not a Unity bundle.")

        def unpack(chunk: bytes, size: int, flags: int) -> bytes:
            method = flags & 0x3F
            if method == 0:
                return chunk
            if method not in (2, 3):
                raise UnityError(f"Unknown bundle compression {method}.")
            return block.decompress(chunk, uncompressed_size=size)

        try:
            position = data.index(b"\0", 12) + 1
            position = data.index(b"\0", position) + 1
            self.start = data[:position]
            total, packed, size, self.flags = struct.unpack_from(">QIII", data, position)
            if total != len(data) or self.flags & 0x80:
                raise UnityError("Unknown bundle layout.")
            position = _align(position + 20, 16)
            info = unpack(data[position:position + packed], size, self.flags)
            position += packed
            if self.flags & 0x200:
                position = _align(position, 16)
            self.hash, at = info[:16], 20
            parts = []
            for _ in range(struct.unpack_from(">I", info, 16)[0]):
                size, packed, flags = struct.unpack_from(">IIH", info, at)
                at += 10
                parts.append(unpack(data[position:position + packed], size, flags))
                position += packed
            content = b"".join(parts)
            self.files: dict[str, bytes] = {}
            self.kinds: dict[str, int] = {}
            count = struct.unpack_from(">I", info, at)[0]
            at += 4
            for _ in range(count):
                offset, size, kind = struct.unpack_from(">QQI", info, at)
                end = info.index(b"\0", at + 20)
                name = info[at + 20:end].decode()
                self.files[name], self.kinds[name] = content[offset:offset + size], kind
                at = end + 1
        except (struct.error, ValueError, block.LZ4BlockError) as error:
            raise UnityError(f"Damaged bundle: {error}") from error

    def to_bytes(self) -> bytes:
        """Packed again, in uncompressed blocks."""
        content = b"".join(self.files.values())
        chunks = [content[i:i + 0x20000] for i in range(0, len(content), 0x20000)]
        info = self.hash + struct.pack(">I", len(chunks))
        info += b"".join(struct.pack(">IIH", len(c), len(c), 0) for c in chunks)
        info += struct.pack(">I", len(self.files))
        offset = 0
        for name, data in self.files.items():
            info += struct.pack(">QQI", offset, len(data), self.kinds[name]) + name.encode() + b"\0"
            offset += len(data)
        flags = self.flags & ~0x3F
        head = _align(len(self.start) + 20, 16)
        body = _align(head + len(info), 16) if flags & 0x200 else head + len(info)
        out = self.start + struct.pack(">QIII", body + len(content), len(info), len(info), flags)
        out += bytes(head - len(out)) + info
        return out + bytes(body - len(out)) + content
