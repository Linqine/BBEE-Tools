r"""hiddeneffects.py -- list and unlock hidden Potential combos ("隐藏效果") in a save.

Reads PotentialComboConf / ActorActionConf / BaseActorConf straight from your Steam game directory.

Usage:
  python save-tools/hiddeneffects.py list   [--slot 1] [--save <dir>] [--game <dir>]
  python save-tools/hiddeneffects.py unlock [--slot 1|all] [--dry-run] [--save <dir>] [--game <dir>]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S
from lib import bbee_tables as T

MODEL = "ModelPlayerNewDungeonInfo"


def load_tables(game_dir):
    gdir = T.find_game_dir(game_dir)
    combos = T.read_potential_combo_conf(gdir)
    acts = T.read_actor_action_conf(gdir)
    base = T.read_base_actor_conf(gdir)
    pools = {aid: row["PotentialPoolId"] for aid, row in base.items()}
    combos_by_pool = {}
    for c in combos:
        combos_by_pool.setdefault(c["ActorId"], []).append(c)
    return acts, pools, combos_by_pool


def dungeon_msg(doc):
    m = S.find_model(doc, MODEL)
    if m is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in save")
    return S.pick(m, 1)[0]["message"]


def record_msg(dun, create=False):
    hits = S.pick(dun, 5)
    if hits and "message" in hits[0]:
        return hits[0]["message"]
    if not create:
        return {"fields": []}
    node = {"n": 5, "message": {"fields": []}}
    dun["fields"].append(node)
    return node["message"]


def get_packed_ints(msg, fn):
    hits = S.pick(msg, fn)
    if not hits:
        return []
    return list(S.unpack_varints(S.raw_bytes(hits[0])))


def set_packed_ints(msg, fn, values):
    packed_hex = S.pack_varints(values).hex()
    hits = S.pick(msg, fn)
    if hits:
        for k in ("varint", "string", "packed", "message", "raw"):
            hits[0].pop(k, None)
        hits[0]["bytes"] = packed_hex
    else:
        msg["fields"].append({"n": fn, "bytes": packed_hex})
        msg["fields"].sort(key=lambda f: f["n"])


def counts(recorded, combos_by_pool, acts, pool):
    recorded_set = set(int(x) for x in recorded)
    total, got = set(), set()
    for c in combos_by_pool.get(pool, []):
        ok = int(c["Id"]) in recorded_set
        for a in c["RelationId"]:
            row = acts.get(a)
            if row and not row["Close"] and row["ActorId"] > 0:
                total.add(a)
                if ok:
                    got.add(a)
    return len(got), len(total)


def cmd_list(path, slot, acts, pools, combos_by_pool):
    _, doc = S.read_save(path)
    got_combos = set(get_packed_ints(record_msg(dungeon_msg(doc)), 7))
    print(f"slot {slot} -- hidden effects per character")
    tg = tt = 0
    for actor in sorted(pools):
        got, tot = counts(got_combos, combos_by_pool, acts, pools[actor])
        tg += got
        tt += tot
        gap = "" if got >= tot else f"   <-- {tot - got} missing"
        print(f"  {actor:>6}  {got:>3} / {tot:>3}{gap}")
    print(f"  total {tg} / {tt}")


def cmd_unlock(path, slot, dry, out, pools, combos_by_pool):
    if not dry and not out:
        S.require_game_closed()
    _, doc = S.read_save(path)
    dun = dungeon_msg(doc)
    rec = record_msg(dun, create=True)
    have = get_packed_ints(rec, 7)
    want = []
    for pool in set(pools.values()):
        want.extend(int(c["Id"]) for c in combos_by_pool.get(pool, []))
    add = [x for x in sorted(set(want)) if x not in have]
    if add:
        set_packed_ints(rec, 7, have + add)
    known = set(get_packed_ints(dun, 8))
    new_actors = [a for a in pools if a not in known]
    if new_actors:
        set_packed_ints(dun, 8, sorted(known | set(pools)))
    print(
        f"slot {slot}: recorded {len(add)} combo(s), marked {len(new_actors)} actor(s) complete "
        f"({len(pools) - len(new_actors)} already marked)"
    )
    S.write_save(path, doc, out=out, dry=dry)


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("list", "unlock"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    slot, save_arg, game_dir, out = "1", None, None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--save" and i + 1 < len(args):
            save_arg = args[i + 1]; i += 2
        elif a == "--game" and i + 1 < len(args):
            game_dir = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        else:
            i += 1

    acts, pools, combos_by_pool = load_tables(game_dir)
    save_dir = S.find_save_dir(save_arg)
    chosen = S.list_slots(save_dir) if slot == "all" else [slot]
    for s in chosen:
        p = os.path.join(save_dir, str(s))
        if not os.path.isfile(p):
            print(f"slot {s}: missing")
            continue
        if cmd == "list":
            cmd_list(p, s, acts, pools, combos_by_pool)
        else:
            cmd_unlock(p, s, dry, out if len(chosen) == 1 else None, pools, combos_by_pool)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
