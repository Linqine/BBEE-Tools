"""heatcap.py -- inspect or clamp recorded max chaos value ("最高混沌值") per actor to 100.

Usage:
  python save-tools/heatcap.py show  [--slot 1|all] [--save <dir>]
  python save-tools/heatcap.py apply [--slot 1|all] [--cap 100] [--dry-run] [--save <dir>]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

MODEL = "ModelPlayerNewHeatRecord"
F_HEAT_RECORD = 1
F_ACTOR_MAX_HEAT = 5
F_MULTI_MAX_HEAT = 7


def heat_record(doc):
    data = S.find_model(doc, MODEL)
    if data is None:
        return None
    rec = S.pick(data, F_HEAT_RECORD)
    return rec[0]["message"] if rec else None


def entries(record, field_no):
    for entry in S.pick(record, field_no):
        msg = entry.get("message")
        if not msg:
            continue
        fields = msg["fields"]
        key = next((f.get("varint") for f in fields if f.get("n") == 1 and "varint" in f), None)
        val = next((f for f in fields if f.get("n") == 2 and "varint" in f), None)
        if key is not None and val is not None:
            yield key, val


def inspect_slot(path):
    _, doc = S.read_save(path)
    rec = heat_record(doc)
    if rec is None:
        return []
    rows = []
    for label, fn in (("actor", F_ACTOR_MAX_HEAT), ("multi", F_MULTI_MAX_HEAT)):
        for key, val in entries(rec, fn):
            if val["varint"] > 0:
                rows.append((label, key, val["varint"]))
    return sorted(rows, key=lambda r: -r[2])


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("show", "apply"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    slot, cap, save_arg, out = "1", 100, None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--cap" and i + 1 < len(args):
            cap = int(args[i + 1]); i += 2
        elif a == "--save" and i + 1 < len(args):
            save_arg = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        else:
            i += 1

    save_dir = S.find_save_dir(save_arg)
    chosen = S.list_slots(save_dir) if slot == "all" else [slot]
    if cmd == "show":
        for s in chosen:
            p = os.path.join(save_dir, str(s))
            if not os.path.isfile(p):
                print(f"slot {s}: missing")
                continue
            rows = inspect_slot(p)
            over = sum(1 for r in rows if r[2] > cap)
            print(f"slot {s}: {len(rows)} recorded actors, {over} above {cap}")
            for label, actor, heat in rows:
                mark = f"  <-- over {cap}" if heat > cap else ""
                print(f"  {label:<5} actor {actor:<7} heat {heat}{mark}")
        return 0

    if not dry and not out:
        S.require_game_closed()
    for s in chosen:
        p = os.path.join(save_dir, str(s))
        if not os.path.isfile(p):
            print(f"slot {s}: missing")
            continue
        _, doc = S.read_save(p)
        rec = heat_record(doc)
        if rec is None:
            print(f"slot {s}: no heat record")
            continue
        changed = []
        for label, fn in (("actor", F_ACTOR_MAX_HEAT), ("multi", F_MULTI_MAX_HEAT)):
            for key, val in entries(rec, fn):
                if val["varint"] > cap:
                    changed.append((label, key, val["varint"]))
                    val["varint"] = cap
        if not changed:
            print(f"slot {s}: nothing above {cap}")
            continue
        print(f"slot {s}: clamped {len(changed)} value(s) to {cap}")
        for label, actor, old in changed:
            print(f"  {label:<5} actor {actor:<7} {old} -> {cap}")
        S.write_save(p, doc, out=out if len(chosen) == 1 else None, dry=dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
