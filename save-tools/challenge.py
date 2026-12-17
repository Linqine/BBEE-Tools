"""challenge.py -- inspect or mark specified actor IDs as cleared in Consciousness Challenge stages.

Usage:
  python save-tools/challenge.py show  --actors 100101,100201 [--slot 1] [--save <dir>]
  python save-tools/challenge.py apply --actors 100101,100201 [--slot 1|all] [--perfect] [--dry-run] [--save <dir>]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

MODEL = "ModelBattleChallenge"
F_INFO = 2
F_RECORDS = 1
F_FINISH_ACTORS = 1
F_PERFECT_ACTORS = 3


def records(doc):
    data = S.find_model(doc, MODEL)
    if data is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    info = S.pick(data, F_INFO)[0]["message"]
    out = []
    for entry in S.pick(info, F_RECORDS):
        msg = entry.get("message")
        if not msg:
            continue
        fields = msg["fields"]
        key = next((f.get("varint") for f in fields if f.get("n") == 1 and "varint" in f), None)
        val = next((f["message"] for f in fields if f.get("n") == 2 and "message" in f), None)
        if key is not None and val is not None:
            out.append((key, val))
    return info, out


def actor_ids(msg, fn):
    hits = S.pick(msg, fn)
    if not hits:
        return []
    node = hits[0]
    if "varint" in node:
        return [node["varint"]]
    return S.unpack_varints(S.raw_bytes(node))


def set_actor_ids(msg, fn, values):
    packed_hex = S.pack_varints(sorted(set(values))).hex()
    hits = S.pick(msg, fn)
    if hits:
        for k in ("varint", "string", "packed", "message", "raw"):
            hits[0].pop(k, None)
        hits[0]["bytes"] = packed_hex
    else:
        msg["fields"].append({"n": fn, "bytes": packed_hex})
        msg["fields"].sort(key=lambda f: f["n"])


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("show", "apply"):
        print(__doc__)
        return 2
    cmd = args[0]
    perfect = "--perfect" in args
    dry = "--dry-run" in args
    slot, actors, save_arg, out = "1", [], None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--actors" and i + 1 < len(args):
            actors = [int(x) for x in args[i + 1].replace(",", " ").split() if x]; i += 2
        elif a == "--save" and i + 1 < len(args):
            save_arg = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        else:
            i += 1

    if not actors:
        raise SystemExit("STOPPED: please pass --actors <id1,id2,...> (e.g. --actors 100101,100201)")

    save_dir = S.find_save_dir(save_arg)
    chosen = S.list_slots(save_dir) if slot == "all" else [slot]

    if cmd == "show":
        for s in chosen:
            p = os.path.join(save_dir, str(s))
            if not os.path.isfile(p):
                print(f"slot {s}: missing")
                continue
            _, doc = S.read_save(p)
            _, rows = records(doc)
            missing = {}
            for stage, val in rows:
                done = set(actor_ids(val, F_FINISH_ACTORS))
                for actor in actors:
                    if actor not in done:
                        missing.setdefault(actor, []).append(stage)
            print(f"slot {s}: {len(rows)} stages")
            for actor in sorted(actors):
                gaps = missing.get(actor, [])
                tail = "" if not gaps else "   missing stages " + ",".join(str(g) for g in gaps[:12]) + ("..." if len(gaps) > 12 else "")
                print(f"  actor {actor:<7} cleared {len(rows) - len(gaps)}/{len(rows)}{tail}")
        return 0

    if not dry and not out:
        S.require_game_closed()
    total = 0
    for s in chosen:
        p = os.path.join(save_dir, str(s))
        if not os.path.isfile(p):
            print(f"slot {s}: missing")
            continue
        _, doc = S.read_save(p)
        _, rows = records(doc)
        added = 0
        for _, val in rows:
            done = actor_ids(val, F_FINISH_ACTORS)
            new = [a for a in actors if a not in done]
            if new:
                set_actor_ids(val, F_FINISH_ACTORS, done + new)
                added += len(new)
            if perfect:
                done_p = actor_ids(val, F_PERFECT_ACTORS)
                new_p = [a for a in actors if a not in done_p]
                if new_p:
                    set_actor_ids(val, F_PERFECT_ACTORS, done_p + new_p)
        print(f"slot {s}: {len(rows)} stage(s), {added} actor mark(s) added{' (incl. perfect)' if perfect else ''}")
        total += added
        if added:
            S.write_save(p, doc, out=out if len(chosen) == 1 else None, dry=dry)
    print(f"total marks added: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
