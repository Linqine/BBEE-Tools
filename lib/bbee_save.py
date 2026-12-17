"""Clean-room lossless LZ4 + Protobuf wire codec for BlazBlue Entropy Effect saves.

Only depends on Python stdlib + `lz4` (`pip install lz4`).
Every wire field untouched by a caller round-trips byte-for-byte identically.
"""
import hashlib
import os
import shutil
import struct
import subprocess
import time

import lz4.frame

MASK64 = (1 << 64) - 1
GAME_EXE = "BlazblueEntropyEffect"
WIN_SAVE_BASE = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\91Act\BlazblueEntropyEffect")

# Minimal built-in protobuf field schema covering only the Evotype structures
# needed for readable JSON export/import in evotypes.py.
BUILTIN_SCHEMA = {
    "STFesActor": {
        1: ("Uid", "uint"),
        2: ("Id", "uint"),
        6: ("BaseAttrs", "RepeatedField<STAttr>"),
        8: ("Blesses", "RepeatedField<STBless>"),
        10: ("ActiveAttrs", "RepeatedField<STAttr>"),
        14: ("ActiveBlesses", "MapField<uint, STActiveBless>"),
        15: ("Potentials", "RepeatedField<STPotential>"),
        16: ("Score", "double"),
        17: ("Talents", "RepeatedField<STTalent>"),
        18: ("HealthFlaskCount", "uint"),
        19: ("HealthFlaskUseCount", "uint"),
        23: ("BattleChallengeFinishCount", "uint"),
        25: ("InheritBless", "STBless"),
        26: ("Skills", "RepeatedField<STActiveSkill>"),
        27: ("ExploreDungeonFinishCount", "uint"),
        28: ("InheritBlessRandomList", "RepeatedField<STBless>"),
        29: ("InheritBlessOptions", "RepeatedField<uint>"),
        30: ("InheritBlesses", "RepeatedField<STBless>"),
        31: ("MessageId", "uint"),
        32: ("InheritBlessCanRefreshCount", "uint"),
        33: ("BattleBossRushFinishCount", "uint"),
        34: ("BattleBossRushUseTime", "uint"),
        35: ("IsGenerated", "bool"),
        36: ("InheritSkillIndex", "uint"),
        37: ("InheritSkillLevel", "uint"),
        38: ("IsBurstOn", "bool"),
    },
    "STBless": {
        1: ("Id", "uint"),
        2: ("Quality", "uint"),
        3: ("Active", "bool"),
        4: ("Timestamp", "uint"),
        5: ("Source", "EBreedDungeonBlessSource"),
        6: ("History", "RepeatedField<DungeonInfo>"),
    },
    "STActiveBless": {
        1: ("Id", "uint"),
        2: ("UseCount", "uint"),
        3: ("GetRound", "uint"),
    },
    "STPotential": {
        1: ("Id", "uint"),
        3: ("Active", "bool"),
        4: ("Timestamp", "uint"),
        5: ("Order", "uint"),
        6: ("DungeonInfo", "DungeonInfo"),
        7: ("History", "RepeatedField<DungeonInfo>"),
    },
    "STTalent": {
        1: ("Id", "uint"),
        2: ("Quality", "uint"),
        3: ("InheritNum", "uint"),
        4: ("FromActorId", "uint"),
    },
    "STActiveSkill": {
        1: ("Id", "uint"),
        2: ("Level", "uint"),
        3: ("FromActorId", "uint"),
    },
    "STAttr": {
        1: ("Type", "EAttrType"),
        3: ("Value", "double"),
    },
    "DungeonInfo": {
        1: ("PhaseIndex", "uint"),
        2: ("RoomIndex", "uint"),
        3: ("OldQuality", "uint"),
        4: ("NewQuality", "uint"),
    },
}


def read_varint(buf, pos):
    val = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint exceeds 64 bits")


def write_varint(n):
    n = int(n) & MASK64
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def split_fields(buf):
    """Parse raw protobuf bytes into [(field_num, wire_type, value, raw_slice)]."""
    out = []
    i = 0
    n_bytes = len(buf)
    try:
        while i < n_bytes:
            start = i
            tag, i = read_varint(buf, i)
            fn, wt = tag >> 3, tag & 7
            if fn < 1:
                raise ValueError("invalid field number 0")
            if wt == 0:
                val, i = read_varint(buf, i)
            elif wt == 2:
                ln, i = read_varint(buf, i)
                val = buf[i : i + ln]
                i += ln
                if len(val) != ln:
                    raise ValueError("truncated length-delimited field")
            elif wt == 5:
                val = buf[i : i + 4]
                i += 4
            elif wt == 1:
                val = buf[i : i + 8]
                i += 8
            else:
                raise ValueError(f"unsupported wire type {wt}")
            if i > n_bytes:
                raise ValueError("field past buffer end")
            out.append((fn, wt, val, buf[start:i]))
    except IndexError:
        raise ValueError("unexpected end of protobuf buffer") from None
    return out


def unpack_varints(raw_bytes):
    out = []
    i = 0
    while i < len(raw_bytes):
        v, i = read_varint(raw_bytes, i)
        out.append(v)
    return out


def pack_varints(values):
    return b"".join(write_varint(int(v)) for v in values)


def raw_bytes(node):
    """Recover exact length-delimited payload bytes regardless of how decode_tree classified a node."""
    if "bytes" in node:
        return bytes.fromhex(node["bytes"])
    if "string" in node:
        return str(node["string"]).encode("utf-8")
    if "packed" in node:
        return pack_varints(node["packed"])
    if "message" in node:
        return encode_tree(node["message"])
    if "varint" in node:
        return write_varint(node["varint"])
    return b""


def decode_tree(buf, depth=0):
    """Lossless recursive wire representation: {'fields': [...]}."""
    if depth > 60:
        raise ValueError("protobuf nesting too deep")
    fields = []
    for fn, wt, val, raw in split_fields(buf):
        node = {"n": fn}
        if wt == 0:
            node["varint"] = val
        elif wt == 1:
            node["fixed64"] = val.hex()
        elif wt == 5:
            node["fixed32"] = val.hex()
        else:
            parsed = False
            # Try UTF-8 printable text or nested message only if it round-trips cleanly
            try:
                s = val.decode("utf-8")
                if s and all(ch >= " " or ch in "\t\n\r" for ch in s):
                    # Preserve ASCII-clean model names/ids as string; if it contains non-message control bytes, fallback
                    node["string"] = s
                    if encode_field(node) == raw:
                        parsed = True
            except UnicodeDecodeError:
                pass
            if not parsed and val:
                try:
                    sub = decode_tree(val, depth + 1)
                    node.pop("string", None)
                    node["message"] = sub
                    if encode_field(node) == raw:
                        parsed = True
                except ValueError:
                    node.pop("message", None)
            if not parsed:
                node.pop("string", None)
                node.pop("message", None)
                node["bytes"] = val.hex()
        if encode_field(node) != raw:
            node = {"n": fn, "raw": raw.hex()}
        fields.append(node)
    return {"fields": fields}


def encode_field(node):
    fn = int(node["n"])
    if "raw" in node:
        return bytes.fromhex(node["raw"])
    if "varint" in node:
        return write_varint(fn << 3) + write_varint(int(node["varint"]))
    if "double" in node:
        return write_varint((fn << 3) | 1) + struct.pack("<d", float(node["double"]))
    if "fixed64" in node:
        return write_varint((fn << 3) | 1) + bytes.fromhex(node["fixed64"])
    if "float" in node:
        return write_varint((fn << 3) | 5) + struct.pack("<f", float(node["float"]))
    if "fixed32" in node:
        return write_varint((fn << 3) | 5) + bytes.fromhex(node["fixed32"])
    if "string" in node:
        body = str(node["string"]).encode("utf-8")
    elif "message" in node:
        body = encode_tree(node["message"])
    elif "packed" in node:
        body = pack_varints(node["packed"])
    elif "bytes" in node:
        body = bytes.fromhex(node["bytes"])
    else:
        raise ValueError(f"unknown field payload in {node!r}")
    return write_varint((fn << 3) | 2) + write_varint(len(body)) + body


def encode_tree(msg):
    return b"".join(encode_field(f) for f in msg["fields"])


def compress_save(raw_bytes):
    return lz4.frame.compress(
        raw_bytes,
        block_size=lz4.frame.BLOCKSIZE_MAX64KB,
        block_linked=False,
        content_checksum=False,
        store_size=True,
    )


def read_save(path):
    with open(path, "rb") as f:
        raw = lz4.frame.decompress(f.read())
    tree = decode_tree(raw)
    if encode_tree(tree) != raw:
        raise SystemExit(
            f"STOPPED: lossless round-trip check failed while reading {path}."
        )
    return raw, {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "save": tree,
    }


def write_save(slot_path, doc, out=None, dry=False):
    raw = encode_tree(doc["save"])
    blob = compress_save(raw)
    target = os.path.abspath(out) if out else os.path.abspath(slot_path)
    if dry:
        print(f"dry run: {len(raw)} bytes of save would be written to {target}")
        return target
    backup = None
    if out is None and os.path.isfile(target):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = f"{target}.bak-{stamp}"
        shutil.copy2(target, backup)
        print(f"backup: {backup}")
    with open(target, "wb") as f:
        f.write(blob)
    again_raw, _ = read_save(target)
    if again_raw != raw:
        if backup and out is None:
            shutil.copy2(backup, target)
        raise SystemExit(
            f"STOPPED: written save failed verification; backup kept at {backup or target}"
        )
    print(f"wrote {target} ({len(raw)} bytes uncompressed, {len(blob)} bytes on disk)")
    return target


def pick(msg, fn):
    return [f for f in msg["fields"] if f.get("n") == fn]


def get_num(msg, fn, default=0):
    for f in pick(msg, fn):
        if "varint" in f:
            return f["varint"]
        if "double" in f:
            return f["double"]
        if "fixed64" in f:
            return struct.unpack("<d", bytes.fromhex(f["fixed64"]))[0]
        if "float" in f:
            return f["float"]
        if "fixed32" in f:
            return struct.unpack("<f", bytes.fromhex(f["fixed32"]))[0]
    return default


def set_varint(msg, fn, value):
    for f in msg["fields"]:
        if f.get("n") == fn:
            for k in ("bytes", "string", "message", "raw", "fixed64", "fixed32"):
                f.pop(k, None)
            f["varint"] = int(value)
            return
    msg["fields"].append({"n": fn, "varint": int(value)})
    msg["fields"].sort(key=lambda x: x["n"])


def set_double(msg, fn, value):
    hx = struct.pack("<d", float(value)).hex()
    for f in msg["fields"]:
        if f.get("n") == fn:
            for k in ("varint", "double"):
                f.pop(k, None)
            f["fixed64"] = hx
            return
    msg["fields"].append({"n": fn, "fixed64": hx})


def find_model(doc, model_name):
    """Return the inner model Data message for e.g. 'ModelTask' or None."""
    for field in pick(doc["save"], 2):
        wrapper = field.get("message")
        if not wrapper:
            continue
        name = next((f.get("string") for f in pick(wrapper, 1)), "")
        if name != model_name:
            continue
        data = pick(wrapper, 2)
        if data and "message" in data[0]:
            return data[0]["message"]
        # Sometimes inner Data message is decoded as raw/bytes if empty or single-level
        if data and "bytes" in data[0]:
            sub = decode_tree(bytes.fromhex(data[0]["bytes"]))
            data[0].pop("bytes")
            data[0]["message"] = sub
            return sub
        return wrapper
    return None


def _is_slot_dir(folder):
    return os.path.isdir(folder) and any(f.isdigit() for f in os.listdir(folder))


def find_save_dir(given=None):
    if given:
        p = os.path.abspath(given)
        if _is_slot_dir(p):
            return p
        for base, _, _ in os.walk(p):
            if os.path.basename(base).lower() == "save" and _is_slot_dir(base):
                return base
        raise SystemExit(f"STOPPED: no numbered save slots found under {given}")
    if _is_slot_dir(WIN_SAVE_BASE):
        return WIN_SAVE_BASE
    for sub in ("Steam", "steam"):
        root = os.path.join(WIN_SAVE_BASE, sub)
        if not os.path.isdir(root):
            continue
        for acct in sorted(os.listdir(root)):
            cand = os.path.join(root, acct, "Save")
            if _is_slot_dir(cand):
                return cand
    raise SystemExit(f"STOPPED: could not locate Steam Save folder under {WIN_SAVE_BASE}")


def list_slots(save_dir):
    return sorted([n for n in os.listdir(save_dir) if n.isdigit()], key=int)


def is_game_running():
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}.exe"],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
        return GAME_EXE.lower() in out.lower()
    except Exception:
        return False


def require_game_closed():
    if is_game_running():
        raise SystemExit(
            f"STOPPED: {GAME_EXE}.exe is currently running. Close the game before editing saves."
        )
