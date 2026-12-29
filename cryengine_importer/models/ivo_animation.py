"""IVO (Star Citizen) animation data structs.

Port of CgfConverter/Models/Structs/IvoAnimationStructs.cs (v2.0.0).

Pure-Python data classes + helper functions used by the IVO #caf and
#dba chunk readers (``core/chunks/ivo_caf.py``,
``core/chunks/ivo_dba_data.py``). No ``bpy`` dependency.

Format summary (per the 010 template referenced in the C# source):

- A ``#caf`` or ``#dba`` block starts with a 12-byte
  :class:`IvoAnimBlockHeader`, followed by a u32 CRC32 bone-hash array
  and a flat array of 24-byte :class:`IvoAnimControllerEntry` records.
- Each controller entry has independent rotation / position tracks. The
  offsets it carries are **relative to the controller's own start
  position** in the file (not the start of the array).
- Rotation tracks store uncompressed quaternions (16 bytes per key).
  Position tracks come in three flavours indicated by the high byte of
  ``pos_format_flags`` (see :class:`IvoPositionFormat`).
- Time formats are determined by the low nibble of the format flags:
  ``0x0`` = ubyte time array; ``0x2`` = 8-byte time header + linearly
  interpolated keys.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..io.binary_reader import BinaryReader


_VEC3 = tuple[float, float, float]
_QUAT = tuple[float, float, float, float]


# --- enums + constants --------------------------------------------------


class IvoPositionFormat(IntEnum):
    """Position-data format codes (high byte of ``pos_format_flags``)."""

    NONE = 0x00
    FloatVector3 = 0xC0
    SNormFull = 0xC1
    SNormPacked = 0xC2


# FLT_MAX sentinel: SNormPacked / SNormFull use >= 1e30 (typically
# FLT_MAX) in the scale vector to indicate that a channel is *inactive*
# (static — holds its offset value with no per-key payload).
import struct as _struct

FLT_MAX_SENTINEL: float = _struct.unpack(
    "<f", _struct.pack("<f", 3.4028235e38)
)[0]

# Locator track that moves the whole object (CRC32 of root locator);
# never applied to the rig. Matches VerseForge caf.py#ROOT_HASH.
IVO_ROOT_HASH: int = 0x16F4F95B


# --- helper functions ---------------------------------------------------


def get_position_format(pos_format_flags: int) -> IvoPositionFormat:
    """Return the position-data flavour from the format-flags word."""
    if pos_format_flags == 0:
        return IvoPositionFormat.NONE
    high = (pos_format_flags >> 8) & 0xFF
    if high == 0xC0:
        return IvoPositionFormat.FloatVector3
    if high == 0xC1:
        return IvoPositionFormat.SNormFull
    if high == 0xC2:
        return IvoPositionFormat.SNormPacked
    return IvoPositionFormat.NONE


def get_time_format(format_flags: int) -> int:
    """Return the time-format nibble (0 = ubyte, 2 = u16-header)."""
    return format_flags & 0x0F


def decompress_snorm(snorm: int, scale: float) -> float:
    """Decompress a signed-normalized i16 to float using ``scale``."""
    return (snorm / 32767.0) * scale


def is_channel_active(scale_value: float) -> bool:
    """True when a position scale entry is *not* the FLT_MAX inactive sentinel."""
    return scale_value < 1e30 and scale_value < FLT_MAX_SENTINEL


def read_time_keys(
    br: "BinaryReader", count: int, format_flags: int
) -> list[float]:
    """Read ``count`` frame indices per ``format_flags & 0xFF``.

    Matches VerseForge's verified Star Citizen ``#caf`` / ``#dba`` layout:

    - ``0x40`` (or low nibble ``0x0``): ``count`` unsigned bytes.
    - ``0x41`` (or low nibble ``0x1``): ``count`` unsigned shorts (``u16``).
    - ``0x42`` (key bitmask): ``u16 start, u16 end``, followed by
      ``ceil((end - start + 1) / 8)`` bitmask bytes where each set bit
      ``i`` emits frame ``start + i``.
    """
    fmt = format_flags & 0xFF
    low = format_flags & 0x0F
    if fmt == 0x40 or low == 0x00:
        return [float(br.read_u8()) for _ in range(count)]
    if fmt == 0x41 or low == 0x01:
        return [float(br.read_u16()) for _ in range(count)]
    if fmt == 0x42 or low == 0x02:
        start = br.read_u16()
        end = br.read_u16()
        if end < start:
            raise ValueError(f"Invalid IVO key bitmask range {start}..{end}")
        nbits = end - start + 1
        nbytes = (nbits + 7) // 8
        bits = br.read_bytes(nbytes)
        times = [
            float(start + i)
            for i in range(nbits)
            if (bits[i >> 3] >> (i & 7)) & 1
        ]
        if len(times) != count:
            raise ValueError(
                f"IVO key bitmask has {len(times)} keys, expected {count}"
            )
        return times
    raise ValueError(f"Unknown IVO key time format 0x{fmt:02x}")


def read_rotation_keys(
    br: "BinaryReader", count: int, format_flags: int = 0x8040
) -> list[_QUAT]:
    """Read ``count`` rotation keys per the high byte of ``format_flags``.

    Matches VerseForge's verified Star Citizen ``#caf`` / ``#dba`` layout:

    - ``0x80``: uncompressed ``xyzw`` float32 quaternions (16 bytes/key).
    - ``0x82``: SmallTree 48-bit packed quaternions (6 bytes/key).
    - Unknown formats (e.g. ``0x83`` seen in character clips): return
      ``[]`` so callers skip the track gracefully.
    """
    fmt = (format_flags >> 8) & 0xFF
    if fmt == 0x80:
        return [br.read_quat() for _ in range(count)]
    if fmt == 0x82:
        return [br.read_small_tree_48bit_quat() for _ in range(count)]
    return []


def read_position_keys(
    br: "BinaryReader", count: int, format_flags: int
) -> list[_VEC3]:
    """Read ``count`` position keys per :func:`get_position_format`.

    Matches VerseForge's verified Star Citizen ``#caf`` / ``#dba`` layout:

    - ``0xC0`` (``FloatVector3``): ``count`` float32 triples (12 bytes/key).
    - ``0xC1`` / ``0xC2``: 24-byte header ``(scale_x, scale_y, scale_z,
      off_x, off_y, off_z)``, followed by unsigned ``u16`` samples for
      each active axis (``scale[k] < 1e30``). Value is
      ``off[k] + raw * scale[k]``. ``0xC1`` stores active axes
      interleaved (key by key: ``x0 z0 x1 z1 ...``); ``0xC2`` stores
      them planar (axis by axis: ``x0 x1 ... z0 z1 ...``).
    - Unknown formats: return ``[]``.
    """
    fmt = get_position_format(format_flags)

    if fmt == IvoPositionFormat.FloatVector3:
        return [br.read_vec3() for _ in range(count)]

    if fmt in (IvoPositionFormat.SNormFull, IvoPositionFormat.SNormPacked):
        scale = br.read_vec3()
        offset = br.read_vec3()
        active = [k for k in range(3) if is_channel_active(scale[k])]
        n_active = len(active)
        if n_active == 0:
            return [offset for _ in range(count)]
        raw = [br.read_u16() for _ in range(count * n_active)]
        positions: list[_VEC3] = []
        if fmt == IvoPositionFormat.SNormFull:
            # 0xC1: key-by-key (interleaved across active axes).
            for i in range(count):
                vals = [offset[0], offset[1], offset[2]]
                base = i * n_active
                for j, axis in enumerate(active):
                    vals[axis] = offset[axis] + raw[base + j] * scale[axis]
                positions.append((vals[0], vals[1], vals[2]))
        else:
            # 0xC2: axis-by-axis (planar / SoA across keys).
            for i in range(count):
                vals = [offset[0], offset[1], offset[2]]
                for j, axis in enumerate(active):
                    vals[axis] = offset[axis] + raw[j * count + i] * scale[axis]
                positions.append((vals[0], vals[1], vals[2]))
        return positions

    return []


# --- data classes -------------------------------------------------------


@dataclass
class IvoAnimBlockHeader:
    """12-byte header at the start of every #caf / #dba block."""

    signature: str = ""        # "#caf" or "#dba"
    bone_count: int = 0        # u16, controllers in this block
    magic: int = 0             # u16, 0xAA55 for DBA, 0xFFFF for CAF
    data_size: int = 0         # u32, total block size after header


@dataclass
class IvoAnimControllerEntry:
    """24-byte per-bone controller entry (rotation + position track).

    All ``*_offset`` values are relative to the entry's own start
    position in the file.
    """

    # Rotation track (12 bytes).
    num_rot_keys: int = 0
    rot_format_flags: int = 0
    rot_time_offset: int = 0
    rot_data_offset: int = 0

    # Position track (12 bytes).
    num_pos_keys: int = 0
    pos_format_flags: int = 0
    pos_time_offset: int = 0
    pos_data_offset: int = 0

    @property
    def has_rotation(self) -> bool:
        return self.rot_format_flags != 0

    @property
    def has_position(self) -> bool:
        return self.pos_format_flags != 0


@dataclass
class IvoDBAMetaEntry:
    """48-byte per-animation metadata record from a DBA library.

    Matches VerseForge's verified layout (same 48-byte header as
    ``ChunkIvoAnimInfo_901``): flags(4), fps(2), num_controllers(2),
    unknown1(4), start_frame(4), end_frame(4), start_rotation(16),
    start_position(12).
    """

    flags: int = 0
    frames_per_second: int = 0
    num_controllers: int = 0
    unknown1: int = 0
    start_frame: int = 0
    end_frame: int = 0
    start_rotation: _QUAT = (0.0, 0.0, 0.0, 1.0)
    start_position: _VEC3 = (0.0, 0.0, 0.0)

    @property
    def is_additive(self) -> bool:
        return bool(self.flags & 1)

    @property
    def is_pose(self) -> bool:
        return self.end_frame - self.start_frame <= 1


@dataclass
class IvoAnimationBlock:
    """One parsed #caf or #dba block (header + per-bone tracks).

    Used by :class:`ChunkIvoDBAData` to hold each of N animations in a
    DBA library; for #caf the chunk class itself stores the equivalent
    fields directly (one block per chunk).
    """

    header: IvoAnimBlockHeader = field(default_factory=IvoAnimBlockHeader)
    bone_hashes: list[int] = field(default_factory=list)
    controllers: list[IvoAnimControllerEntry] = field(default_factory=list)
    controller_offsets: list[int] = field(default_factory=list)

    rotations: dict[int, list[_QUAT]] = field(default_factory=dict)
    positions: dict[int, list[_VEC3]] = field(default_factory=dict)
    rotation_times: dict[int, list[float]] = field(default_factory=dict)
    position_times: dict[int, list[float]] = field(default_factory=dict)


__all__ = [
    "IvoPositionFormat",
    "FLT_MAX_SENTINEL",
    "IVO_ROOT_HASH",
    "get_position_format",
    "get_time_format",
    "decompress_snorm",
    "is_channel_active",
    "read_time_keys",
    "read_rotation_keys",
    "read_position_keys",
    "IvoAnimBlockHeader",
    "IvoAnimControllerEntry",
    "IvoDBAMetaEntry",
    "IvoAnimationBlock",
]
