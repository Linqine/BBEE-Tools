"""savecard.py -- sync title-screen save card header (strongest actor / max score) from Evotypes.

Usage:
  python save-tools/savecard.py show [--slot 1] [--save <dir>]
  python save-tools/savecard.py sync [--slot 1] [--dry-run] [--save <dir>]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

PACK = "ModelPlayerNewFesActorPack"
F_HEADER = 5
F_ACTOR, F_ACTOR_SCORE = 7, 8
F_TOTAL = 3
F_BEST = 4
F_BODY_SCORE = 16


def header_msg(doc):
    hits = S.pick(doc["save"], F_HEADER)
    if not hits:
        raise SystemExit("STOPPED: save has no header (field 5)")
    return hits[0]["message"]


def best_table(doc):
    pack = S.find_model(doc, PACK)
    if pack is None:
        raise SystemExit(f"STOPPED: {PACK} not found in save")
    holder = S.pick(pack, 1)[0]["message"]
    return holder, [g for g in holder["fields"] if g.get("n") == F_BEST]


def body_bests(doc):
    holder, _ = best_table(doc)
    out = {}
    for entry in S.pick(holder, 1):
        msg = entry.get("message")
        if not msg:
            continue
        body = next((f["message"] for f in msg["fields"] if f.get("n") == 2 and "message" in f), None)
        if body is None:
            continue
        actor = S.get_num(body, 2, None)
        score = float(S.get_num(body, F_BODY_SCORE, 0.0))
        if actor is not None and score > out.get(actor, -1):
            out[actor] = score
    return out


def sync_table(doc, mutate=False):
    _, entries = best_table(doc)
    bests = body_bests(doc)
    values = []
    for entry in entries:
        fields = entry["message"]["fields"]
        actor = next((f.get("varint") for f in fields if f.get("n") == 1 and "varint" in f), None)
        if mutate and actor in bests:
            S.set_double(entry["message"], 2, float(bests[actor]))
            score = float(bests[actor])
        else:
            score = float(bests.get(actor, S.get_num(entry["message"], 2, 0.0)))
        values.append((actor, score))
    if not values:
        raise SystemExit("STOPPED: save has no per-actor best table")
    values.sort(key=lambda kv: -kv[1])
    return values[0][0], values[0][1], sum(v for _, v in values)


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("show", "sync"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    slot, save_arg, out = "1", None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--save" and i + 1 < len(args):
            save_arg = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        else:
            i += 1

    path = os.path.join(S.find_save_dir(save_arg), str(slot))
    if not os.path.isfile(path):
        raise SystemExit(f"STOPPED: save file not found: {path}")
    _, doc = S.read_save(path)
    head = header_msg(doc)

    if cmd == "show":
        actor, score, total = sync_table(doc, mutate=False)
        h_a, h_s, h_t = S.get_num(head, F_ACTOR, None), S.get_num(head, F_ACTOR_SCORE, None), S.get_num(head, F_TOTAL, None)
        print(f"slot {slot} header: strongest={h_a} score={h_s} total={h_t}")
        print(f"slot {slot} bodies: strongest={actor} score={int(score)} total={int(total)}")
        ok = (actor == h_a and int(score) == h_s and int(total) == h_t)
        print("in sync" if ok else f"OUT OF SYNC - run: python save-tools/savecard.py sync --slot {slot}")
        return 0

    if not dry and not out:
        S.require_game_closed()
    actor, score, total = sync_table(doc, mutate=True)
    print(f"strongest: {S.get_num(head, F_ACTOR, None)} -> {actor} (score {S.get_num(head, F_ACTOR_SCORE, None)} -> {int(score)} | total {S.get_num(head, F_TOTAL, None)} -> {int(total)})")
    S.set_varint(head, F_ACTOR, actor)
    S.set_varint(head, F_ACTOR_SCORE, int(score))
    S.set_varint(head, F_TOTAL, int(total))
    S.write_save(path, doc, out=out, dry=dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
