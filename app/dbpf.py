"""Minimal reader for Sims 4 .package files (DBPF 2.1).

We only read the index and peek inside small resources. That is enough to:
  * tell CAS, Build/Buy, tuning (gameplay) and animation packages apart
  * spot references to shared libraries like XML Injector or Lot 51 Core Library
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

# Resource type IDs (well known in the Sims 4 modding community)
T_CASP = 0x034AEECB          # CAS part (hair, clothes, makeup, accessories)
T_OBJDEF = 0xC0DB5AE7        # Object definition (Build/Buy objects)
T_COBJ = 0x319E4F1D          # Object catalog
T_CLIP = 0x6B20C4F3          # Animation clip (poses, animations)
T_SIMDATA = 0x545AC67A
T_STBL = 0x220557DA          # String table

# CAS sliders and presets
T_SMOD = 0xC5F6763E          # Sim modifier (slider)
T_BGEO = 0x067CAA11          # Blend geometry (slider shape)
T_DMAP = 0xDB43E069          # Deformer map (body shape, overlays)
T_CASPRESET = 0xEAA32ADD     # Face and body presets
SLIDER_TYPES = (T_SMOD, T_BGEO, T_DMAP, T_CASPRESET)

# Build mode catalog items that aren't objects
T_WALL = 0xD5F0F921          # Wall patterns and paneling
T_FLOOR = 0xB4F762C9         # Floor patterns
T_ROOF = 0xF1EDBD86          # Roof patterns
T_STAIRS = 0x9A20CD1C
T_RAILING = 0x1C1CF1F7
T_FENCE = 0x0418FE2A
T_FRIEZE = 0xA057811C
T_FOUNDATION = 0x2FAE983E
T_TERRAIN = 0xEBCBB16C
BUILD_TYPES = (T_WALL, T_FLOOR, T_ROOF, T_STAIRS, T_RAILING, T_FENCE, T_FRIEZE,
               T_FOUNDATION, T_TERRAIN)

# Pictures, textures, thumbnails, names: on their own these mean a replacement
ART_TYPES = (0x00B2D882, 0x3453CF95, 0xBA856C78, 0x2F7D0004, 0x3C1AF1F2, 0x5B282D45,
             0xCD9DE247, 0x3C2A8647, 0x01D0E75D, T_STBL, 0x0166038C)

COMP_NONE = 0x0000
COMP_ZLIB = 0x5A42
COMP_DELETED = 0xFFE0

MAX_PEEK_BYTES = 512 * 1024   # skip big resources (textures, meshes) when peeking


@dataclass
class Entry:
    rtype: int
    group: int
    instance: int
    offset: int
    size: int
    memsize: int
    compression: int


@dataclass
class PackageInfo:
    ok: bool = True
    error: str = ""
    resource_count: int = 0
    type_counts: dict = field(default_factory=dict)
    tuning_count: int = 0
    markers: set = field(default_factory=set)
    cas_names: list = field(default_factory=list)   # names stored inside CAS parts


def read_index(data: bytes) -> list[Entry]:
    if len(data) < 96 or data[:4] != b"DBPF":
        raise ValueError("Not a Sims 4 package (missing DBPF header)")
    major, minor = struct.unpack_from("<II", data, 4)
    if major != 2:
        raise ValueError(f"Unsupported package version {major}.{minor}")
    count = struct.unpack_from("<I", data, 36)[0]
    index_pos = struct.unpack_from("<Q", data, 64)[0]
    if index_pos == 0:
        index_pos = struct.unpack_from("<I", data, 40)[0]
    if count == 0:
        return []
    return parse_index(data, index_pos, count)


def parse_index(data: bytes, pos: int, count: int) -> list[Entry]:
    flags = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    const_type = const_group = const_ihi = None
    if flags & 1:
        const_type = struct.unpack_from("<I", data, pos)[0]; pos += 4
    if flags & 2:
        const_group = struct.unpack_from("<I", data, pos)[0]; pos += 4
    if flags & 4:
        const_ihi = struct.unpack_from("<I", data, pos)[0]; pos += 4

    entries = []
    for _ in range(count):
        if const_type is None:
            rtype = struct.unpack_from("<I", data, pos)[0]; pos += 4
        else:
            rtype = const_type
        if const_group is None:
            group = struct.unpack_from("<I", data, pos)[0]; pos += 4
        else:
            group = const_group
        if const_ihi is None:
            ihi = struct.unpack_from("<I", data, pos)[0]; pos += 4
        else:
            ihi = const_ihi
        ilo, offset, raw_size, memsize = struct.unpack_from("<IIII", data, pos)
        pos += 16
        compression = COMP_NONE
        if raw_size & 0x80000000:
            compression = struct.unpack_from("<H", data, pos)[0]
            pos += 4  # compression (2) + committed (2)
        entries.append(Entry(rtype, group, (ihi << 32) | ilo, offset,
                             raw_size & 0x7FFFFFFF, memsize, compression))
    return entries


ITEM_TYPES = (T_CASP, T_OBJDEF, T_COBJ)


def read_keys(source, items_only: bool = False) -> set[str]:
    """Return the resource keys (type:group:instance) of a package, reading only its header
    and index. `source` is a file path or the package's bytes. With items_only, only CAS
    parts and objects are returned: two files sharing those hold the same in-game item."""
    try:
        if isinstance(source, (bytes, bytearray)):
            data = bytes(source)
            header = data[:96]
        else:
            data = None
            with open(source, "rb") as fh:
                header = fh.read(96)
        if len(header) < 96 or header[:4] != b"DBPF":
            return set()
        count = struct.unpack_from("<I", header, 36)[0]
        index_pos = struct.unpack_from("<Q", header, 64)[0] or struct.unpack_from("<I", header, 40)[0]
        index_size = struct.unpack_from("<I", header, 44)[0] or count * 32 + 16
        if not count:
            return set()
        if data is not None:
            index = data[index_pos:index_pos + index_size]
        else:
            with open(source, "rb") as fh:
                fh.seek(index_pos)
                index = fh.read(index_size)
        entries = parse_index(index, 0, count)
    except (OSError, struct.error):
        return set()
    return {f"{e.rtype:08X}:{e.group:08X}:{e.instance:016X}" for e in entries
            if not items_only or e.rtype in ITEM_TYPES}


def read_item_keys(path) -> set[str]:
    return read_keys(path, items_only=True)


def resource_bytes(data: bytes, e: Entry) -> bytes | None:
    if e.compression == COMP_DELETED or e.size > MAX_PEEK_BYTES:
        return None
    raw = data[e.offset:e.offset + e.size]
    if e.compression == COMP_NONE:
        return raw
    if e.compression == COMP_ZLIB:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return None
    return None  # RefPack and others: rare for tuning, skip


def inspect_package(path_or_bytes, marker_words: list[bytes]) -> PackageInfo:
    info = PackageInfo()
    try:
        if isinstance(path_or_bytes, (bytes, bytearray)):
            data = bytes(path_or_bytes)
        else:
            with open(path_or_bytes, "rb") as fh:
                data = fh.read()
        entries = read_index(data)
    except Exception as exc:  # noqa: BLE001
        info.ok = False
        info.error = str(exc)
        return info

    info.resource_count = len(entries)
    for e in entries:
        info.type_counts[e.rtype] = info.type_counts.get(e.rtype, 0) + 1

    # The names stored inside CAS parts often say what the item is and who made it,
    # e.g. "Twistedcat_yfMakeupEyeliner_LineOpen".
    for e in entries:
        if e.rtype == T_CASP and len(info.cas_names) < 6:
            name = casp_name(resource_bytes(data, e) or b"")
            if name:
                info.cas_names.append(name)

    # Peek into small resources looking for XML tuning and library markers.
    for e in entries:
        if e.rtype in (T_CASP, T_CLIP) or e.memsize > MAX_PEEK_BYTES:
            continue
        body = resource_bytes(data, e)
        if not body:
            continue
        if body[:5] == b"<?xml" or body[:2] == b"<I" or body[:2] == b"<M":
            info.tuning_count += 1
        low = body.lower()
        for word in marker_words:
            if word in low:
                info.markers.add(word.decode())
    return info


def casp_name(body: bytes) -> str:
    """The name field of a CAS part: after version, TGI offset and preset count comes a
    7-bit length and a UTF-16 big-endian string. Returns "" when it can't be read."""
    try:
        presets = struct.unpack_from("<I", body, 8)[0]
        if presets:
            return ""
        pos, length, shift = 12, 0, 0
        while True:
            c = body[pos]
            pos += 1
            length |= (c & 0x7F) << shift
            shift += 7
            if not c & 0x80 or shift > 21:
                break
        if not 0 < length <= 1024 or length % 2:
            return ""
        name = body[pos:pos + length].decode("utf-16-be")
        return name if name.isprintable() else ""
    except (struct.error, IndexError, UnicodeDecodeError):
        return ""


def build_package(resources: list[tuple[int, bytes]], compress: bool = True) -> bytes:
    """Create a tiny valid package. Used by the tests."""
    header = bytearray(96)
    header[0:4] = b"DBPF"
    struct.pack_into("<II", header, 4, 2, 1)
    body = bytearray()
    index = bytearray(struct.pack("<I", 0))
    for i, (rtype, payload) in enumerate(resources):
        offset = 96 + len(body)
        stored = zlib.compress(payload) if compress else payload
        body += stored
        comp = COMP_ZLIB if compress else COMP_NONE
        index += struct.pack("<IIIIIIIHH", rtype, 0, 0, i + 1, offset,
                             len(stored) | 0x80000000, len(payload), comp, 1)
    index_pos = 96 + len(body)
    struct.pack_into("<I", header, 36, len(resources))
    struct.pack_into("<I", header, 44, len(index))
    struct.pack_into("<I", header, 60, 3)
    struct.pack_into("<Q", header, 64, index_pos)
    return bytes(header) + bytes(body) + bytes(index)
