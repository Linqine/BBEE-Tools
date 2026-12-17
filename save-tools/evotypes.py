r"""evotypes.py -- inspect, export, edit, and batch-tune saved Evotypes ("数据体") in a save slot.

Uses the built-in clean-room STFesActor schema (no external schema files needed).
`tune` reads BaseActorAttrConf straight from your local Steam game folder.

Usage:
  python save-tools/evotypes.py list       [--slot 1] [--save <dir>]
  python save-tools/evotypes.py export     <uid> [--slot 1] [--out <file>] [--json-dir <dir>]
  python save-tools/evotypes.py export-all [--slot 1] [--out <dir>] [--json-dir <dir>]
  python save-tools/evotypes.py import     <uid> <json_file> [--slot 1] [--dry-run]
  python save-tools/evotypes.py tune       [--slot 1] [--uids 653,654] [--mp 10000] [--hp-mul 100] [--flask 99] [--dry-run] [--game <dir>]
"""
import json
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S
from lib import bbee_tables as T

MODEL = "ModelPlayerNewFesActorPack"
ACTOR_TYPE = "STFesActor"
FORMAT_TAG = "bbee-evotype-json"
FORMAT_VER = 1
DEFAULT_JSON_DIR = os.path.join(ROOT, "evotype_json")

A_MAXHP, A_MAXMP, A_MAXMPADD2, A_FLASK = 1, 18, 19, 92
SIGNED_TYPES = ("int", "long", "sint")


def _kind(ty):
    ty = (ty or "").strip()
    m = re.match(r"MapField<([^,]+),\s*(.+)>$", ty)
    if m:
        return "map", m.group(1).strip(), m.group(2).strip()
    m = re.match(r"RepeatedField<(.+)>$", ty)
    if m:
        return "rep", m.group(1).strip(), None
    if ty in S.BUILTIN_SCHEMA:
        return "msg", ty, None
    if ty in ("double", "float", "string"):
        return ty, None, None
    if ty in ("ByteString", "bytes"):
        return "bytes", None, None
    return "varint", None, None


def _as_int(v, ty):
    v = int(v)
    return v - (1 << 64) if ty in SIGNED_TYPES and v >> 63 else v


def read_schema_message(data, type_name, depth=0):
    if depth > 60:
        raise SystemExit("STOPPED: message nested too deeply")
    table = S.BUILTIN_SCHEMA.get(type_name, {})
    out = {}
    for fn, wt, val, raw in S.split_fields(data):
        name, ty = table.get(fn, (None, None))
        if name is None:
            out[f"f{fn}"] = "raw:" + raw.hex()
            continue
        kind, sub, extra = _kind(ty)
        try:
            if kind == "map":
                parts = S.split_fields(val)
                k = next((pv for pn, _, pv, _ in parts if pn == 1), 0)
                vbytes = next((pv for pn, _, pv, _ in parts if pn == 2), b"")
                kobj = _as_int(k, sub) if _kind(sub)[0] == "varint" else k
                vkind = _kind(extra)[0]
                if vkind == "msg":
                    vobj = read_schema_message(vbytes, extra, depth + 1)
                else:
                    vobj = "raw:" + vbytes.hex()
                out.setdefault(name, {})[str(kobj)] = vobj
            elif kind == "rep" and wt == 2 and _kind(sub)[0] in ("varint", "double", "float"):
                sk = _kind(sub)[0]
                if sk == "varint":
                    out.setdefault(name, []).extend(_as_int(x, sub) for x in S.unpack_varints(val))
                else:
                    sz, fmt = (8, "<d") if sk == "double" else (4, "<f")
                    out.setdefault(name, []).extend(
                        struct.unpack(fmt, val[i : i + sz])[0] for i in range(0, len(val) - sz + 1, sz)
                    )
            elif wt == 0:
                val_out = _as_int(val, ty if kind == "varint" else sub)
                if ty == "bool":
                    val_out = bool(val_out)
                if kind == "rep":
                    out.setdefault(name, []).append(val_out)
                else:
                    out[name] = val_out
            elif wt == 1:
                num = struct.unpack("<d", val)[0] if (kind == "double" or (kind == "rep" and _kind(sub)[0] == "double")) else "raw:" + val.hex()
                if kind == "rep":
                    out.setdefault(name, []).append(num)
                else:
                    out[name] = num
            elif wt == 5:
                num = struct.unpack("<f", val)[0] if (kind == "float" or (kind == "rep" and _kind(sub)[0] == "float")) else "raw:" + val.hex()
                if kind == "rep":
                    out.setdefault(name, []).append(num)
                else:
                    out[name] = num
            elif kind == "string":
                out[name] = val.decode("utf-8")
            elif kind == "bytes":
                out[name] = "hex:" + val.hex()
            elif kind == "msg":
                out[name] = read_schema_message(val, sub, depth + 1)
            elif kind == "rep":
                out.setdefault(name, []).append(read_schema_message(val, sub, depth + 1))
            else:
                out[name] = "raw:" + val.hex()
        except (ValueError, UnicodeDecodeError, IndexError):
            out[name] = "raw:" + raw.hex()
    return out


def _enc_scalar(ty, val):
    kind, _, _ = _kind(ty)
    if kind == "varint":
        return S.write_varint(int(val))
    if kind == "double":
        return struct.pack("<d", float(val))
    if kind == "float":
        return struct.pack("<f", float(val))
    if kind == "string":
        return str(val).encode("utf-8")
    if kind == "bytes":
        t = str(val)
        return bytes.fromhex(t[4:] if t.startswith("hex:") else t)
    if kind == "msg":
        return write_schema_message(val, ty)
    raise SystemExit(f"STOPPED: unsupported scalar type {ty}")


def _len_delim(fn, body):
    return S.write_varint((fn << 3) | 2) + S.write_varint(len(body)) + body


def write_schema_message(obj, type_name):
    table = S.BUILTIN_SCHEMA.get(type_name, {})
    rev = {name: (fn, ty) for fn, (name, ty) in table.items()}
    out = bytearray()
    for name, val in obj.items():
        if name.startswith("_"):
            continue
        if name.startswith("f") and name[1:].isdigit():
            t = str(val)
            out += bytes.fromhex(t[4:] if t.startswith("raw:") else t)
            continue
        if name not in rev:
            raise SystemExit(f"STOPPED: {type_name} has no field {name!r}. Valid: {', '.join(sorted(rev))}")
        fn, ty = rev[name]
        if val is None:
            continue
        kind, sub, extra = _kind(ty)
        if kind in ("rep", "map") and not val:
            continue
        if isinstance(val, str) and val.startswith("raw:") and kind not in ("string", "bytes"):
            out += bytes.fromhex(val[4:])
            continue
        if kind == "map":
            for k, v in val.items():
                entry = S.write_varint(1 << 3) + _enc_scalar(sub, k) + _len_delim(2, _enc_scalar(extra, v))
                out += _len_delim(fn, entry)
        elif kind == "rep":
            sk = _kind(sub)[0]
            if sk == "msg":
                for item in val:
                    out += _len_delim(fn, write_schema_message(item, sub))
            elif sk in ("varint", "double", "float"):
                packed = b"".join(_enc_scalar(sub, x) for x in val)
                out += _len_delim(fn, packed)
            else:
                for item in val:
                    out += _len_delim(fn, _enc_scalar(sub, item))
        elif kind == "varint":
            out += S.write_varint(fn << 3) + _enc_scalar(ty, val)
        elif kind == "double":
            out += S.write_varint((fn << 3) | 1) + _enc_scalar(ty, val)
        elif kind == "float":
            out += S.write_varint((fn << 3) | 5) + _enc_scalar(ty, val)
        else:
            out += _len_delim(fn, _enc_scalar(ty, val))
    return bytes(out)


def find_pack(doc):
    model = S.find_model(doc, MODEL)
    if model is None:
        return None
    hits = S.pick(model, 1)
    return hits[0]["message"] if hits and "message" in hits[0] else None


def pack_items(pack):
    out = []
    for field in S.pick(pack, 1):
        entry = field.get("message")
        if not entry:
            continue
        uid = int(S.get_num(entry, 1, 0))
        out.append((uid, entry))
    out.sort(key=lambda x: x[0])
    return out


def actor_node(entry):
    hits = S.pick(entry, 2)
    return hits[0]["message"] if hits and "message" in hits[0] else None


def actor_json(entry):
    return read_schema_message(S.encode_tree(actor_node(entry)), ACTOR_TYPE)


def summarise(obj):
    tactics = obj.get("Blesses") or []
    active = sum(1 for b in tactics if b.get("Active"))
    return (
        f"score {float(obj.get('Score') or 0):<9.1f} "
        f"tactics {len(tactics)}({active}*) "
        f"potentials {len(obj.get('Potentials') or [])} "
        f"talents {len(obj.get('Talents') or [])} "
        f"skills {len(obj.get('Skills') or [])}"
    )


def json_dir(given=None):
    p = os.path.abspath(given) if given else DEFAULT_JSON_DIR
    os.makedirs(p, exist_ok=True)
    return p


def cmd_list(slot_path):
    _, doc = S.read_save(slot_path)
    pack = find_pack(doc)
    if pack is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    rows = pack_items(pack)
    print(
        f"{os.path.basename(slot_path)}: {len(rows)} saved Evotype(s) "
        f"(UidNext={S.get_num(pack, 2, 0)}, locked={len(S.pick(pack, 3))}, max_score={float(S.get_num(pack, 4, 0)):.1f})"
    )
    print(f"  {'Uid':<6} {'char':<8} score / tactics (active) / potentials / talents / skills")
    for uid, entry in rows:
        obj = actor_json(entry)
        print(f"  {uid:<6} {str(obj.get('Id')):<8} {summarise(obj)}")


def cmd_export(slot_path, slot, uid, folder, out):
    _, doc = S.read_save(slot_path)
    pack = find_pack(doc)
    if pack is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    rows = dict(pack_items(pack))
    if uid not in rows:
        raise SystemExit(f"STOPPED: Uid {uid} not found (have: {', '.join(str(u) for u in sorted(rows))})")
    obj = actor_json(rows[uid])
    doc_out = {
        "format": FORMAT_TAG,
        "version": FORMAT_VER,
        "slot": slot,
        "uid": uid,
        "_how": f"After editing, import back with: python save-tools/evotypes.py import {uid} <this_file> --slot {slot}",
        "actor": obj,
    }
    path = os.path.abspath(out) if out else os.path.join(json_dir(folder), f"{slot}-{uid}.json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc_out, f, indent=1, ensure_ascii=False)
    print(f"wrote {path}")
    print(f"  {summarise(obj)}")


def cmd_export_all(slot_path, slot, folder, out):
    _, doc = S.read_save(slot_path)
    pack = find_pack(doc)
    if pack is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    dest = os.path.abspath(out) if out else json_dir(folder)
    os.makedirs(dest, exist_ok=True)
    n = 0
    for uid, entry in pack_items(pack):
        obj = actor_json(entry)
        p = os.path.join(dest, f"{slot}-{uid}.json")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"format": FORMAT_TAG, "version": FORMAT_VER, "slot": slot, "uid": uid, "actor": obj}, f, indent=1, ensure_ascii=False)
        n += 1
    print(f"wrote {n} JSON file(s) to {dest}")


def cmd_import(slot_path, slot, uid, source, out, dry):
    if not os.path.isfile(source):
        raise SystemExit(f"STOPPED: file not found: {source}")
    with open(source, encoding="utf-8-sig") as f:
        doc_in = json.load(f)
    if doc_in.get("format") not in (FORMAT_TAG, "zenith-evotype-json", None) or "actor" not in doc_in:
        raise SystemExit(f"STOPPED: {source} does not look like an exported Evotype JSON")
    obj = doc_in["actor"]
    new_uid = int(obj.get("Uid", uid))
    _, doc = S.read_save(slot_path)
    pack = find_pack(doc)
    if pack is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    rows = dict(pack_items(pack))
    if uid not in rows:
        raise SystemExit(f"STOPPED: Uid {uid} not found in save")
    if new_uid != uid and new_uid in rows:
        raise SystemExit(f"STOPPED: Uid {new_uid} is already used by another Evotype")
    old = actor_json(rows[uid])
    body = write_schema_message(obj, ACTOR_TYPE)
    S.split_fields(body)
    entry = rows[uid]
    print(f"{os.path.basename(slot_path)}: Uid {uid} -> {new_uid}")
    print(f"  before: {summarise(old)}")
    print(f"  after : {summarise(read_schema_message(body, ACTOR_TYPE))}")
    changed = sorted(k for k in set(old) | set(obj) if old.get(k) != obj.get(k))
    print(f"  fields changed: {', '.join(changed) if changed else 'none'}")
    if not changed and new_uid == uid:
        print("nothing to write: JSON matches save")
        return
    if not dry and not out:
        S.require_game_closed()
    entry["fields"] = [f for f in entry["fields"] if f["n"] != 2]
    entry["fields"].append({"n": 2, "message": S.decode_tree(body)})
    entry["fields"].sort(key=lambda f: f["n"])
    if new_uid != uid:
        S.set_varint(entry, 1, new_uid)
        if int(S.get_num(pack, 2, 0)) <= new_uid:
            S.set_varint(pack, 2, new_uid + 1)
    S.write_save(slot_path, doc, out=out, dry=dry)


def hp_points(hp_val, base_hp):
    return max(round((hp_val / base_hp - 1.0) * 100.0), 0) if base_hp else max(round(hp_val * 100.0), 0)


def mp_points(add2_val, max_mp):
    return max(round(add2_val / (max_mp or 100.0) * 100.0), 0)


def set_attr(obj, attr_type, value):
    for name in ("BaseAttrs", "ActiveAttrs"):
        rows = obj.get(name) or []
        hit = False
        for r in rows:
            if int(r["Type"]) == attr_type:
                r["Value"] = value
                hit = True
        if name == "BaseAttrs" and not hit:
            obj.setdefault("BaseAttrs", []).append({"Type": attr_type, "Value": value})


def cmd_tune(slot_path, out, dry, game_dir, mp_total=10000.0, hp_mul=100.0, flask=99, uids=None):
    _, doc = S.read_save(slot_path)
    pack = find_pack(doc)
    if pack is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    rows = pack_items(pack)
    wanted = {int(u) for u in uids} if uids else None
    if wanted:
        have = {uid for uid, _ in rows}
        lost = sorted(wanted - have)
        if lost:
            raise SystemExit(f"STOPPED: Uid(s) not found: {lost}")
        rows = [(uid, e) for uid, e in rows if uid in wanted]
    base_map = T.read_base_actor_attr_conf(T.find_game_dir(game_dir))
    print(f"{os.path.basename(slot_path)}: tuning {len(rows)} Evotype(s) (flask={flask}, MP={int(mp_total)}, MaxHp x{int(hp_mul)})")
    for uid, entry in rows:
        obj = actor_json(entry)
        aid = int(obj.get("Id") or 0)
        start = base_map.get(aid, {})
        base_hp = start.get(A_MAXHP)
        if not base_hp:
            print(f"  uid {uid:<5} actor {aid:<7} skipped (not in BaseActorAttrConf)")
            continue
        attrs = {int(a["Type"]): float(a["Value"]) for a in (obj.get("BaseAttrs") or [])}
        old_hp = attrs.get(A_MAXHP, 0.0)
        old_18 = attrs.get(A_MAXMP, 0.0) or start.get(A_MAXMP) or 100.0
        old_19 = attrs.get(A_MAXMPADD2, 0.0)
        new_hp = base_hp * hp_mul
        new_18 = start.get(A_MAXMP) or 100.0
        new_19 = mp_total - new_18
        old_score = float(obj.get("Score") or 0.0)
        gain = (hp_points(new_hp, base_hp) - hp_points(old_hp, base_hp)) + (mp_points(new_19, new_18) - mp_points(old_19, old_18))
        new_score = round(old_score + gain, 1)
        set_attr(obj, A_MAXHP, new_hp)
        set_attr(obj, A_MAXMP, new_18)
        set_attr(obj, A_MAXMPADD2, new_19)
        set_attr(obj, A_FLASK, float(flask))
        obj["Score"] = new_score
        body = write_schema_message(obj, ACTOR_TYPE)
        entry["fields"] = [f for f in entry["fields"] if f["n"] != 2]
        entry["fields"].append({"n": 2, "message": S.decode_tree(body)})
        entry["fields"].sort(key=lambda f: f["n"])
        print(f"  uid {uid:<5} actor {aid:<7} hp {old_hp:.0f}->{new_hp:.0f} mp {old_18+old_19:.0f}->{new_18+new_19:.0f} score {old_score:.0f}->{new_score:.0f}")
    if not dry and not out:
        S.require_game_closed()
    S.write_save(slot_path, doc, out=out, dry=dry)


def main(argv):
    argv = list(argv)
    opt = {}
    for flag in ("--slot", "--save", "--out", "--json-dir", "--mp", "--hp-mul", "--flask", "--uids", "--game"):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 >= len(argv):
                raise SystemExit(f"STOPPED: {flag} requires a value")
            opt[flag] = argv[i + 1]
            del argv[i : i + 2]
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    if not argv or argv[0] not in ("list", "export", "export-all", "import", "tune"):
        print(__doc__)
        return 2
    slot = str(opt.get("--slot", "1"))
    slot_path = os.path.join(S.find_save_dir(opt.get("--save")), slot)
    if not os.path.isfile(slot_path):
        raise SystemExit(f"STOPPED: save file not found: {slot_path}")
    cmd = argv.pop(0)
    if cmd == "list":
        cmd_list(slot_path)
    elif cmd == "tune":
        uids = [x for x in re.split(r"[,\s]+", opt.get("--uids", "")) if x]
        cmd_tune(
            slot_path, opt.get("--out"), dry, opt.get("--game"),
            mp_total=float(opt.get("--mp", 10000)),
            hp_mul=float(opt.get("--hp-mul", 100)),
            flask=int(opt.get("--flask", 99)),
            uids=uids,
        )
    elif cmd == "export-all":
        cmd_export_all(slot_path, slot, opt.get("--json-dir"), opt.get("--out"))
    elif cmd == "export":
        if not argv:
            raise SystemExit("STOPPED: export needs <uid>")
        cmd_export(slot_path, slot, int(argv[0]), opt.get("--json-dir"), opt.get("--out"))
    else:
        if len(argv) < 2:
            raise SystemExit("STOPPED: import needs <uid> <json_file>")
        cmd_import(slot_path, slot, int(argv[0]), argv[1], opt.get("--out"), dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
