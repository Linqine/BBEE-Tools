"""evobody.py -- list, re-score, or duplicate individual Evotypes ("数据体") in a save slot.

Usage:
  python save-tools/evobody.py list [--slot 1] [--actor 100101] [--save <dir>]
  python save-tools/evobody.py set  --uid <uid> --score <score> [--slot 1] [--dry-run]
  python save-tools/evobody.py copy --uid <uid> [--score <score>] [--slot 1] [--dry-run]
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

PACK = "ModelPlayerNewFesActorPack"
F_UID, F_ACTOR, F_SCORE = 1, 2, 16
F_TABLE, F_UIDNEXT = 1, 2


def table_and_holder(doc):
    model = S.find_model(doc, PACK)
    if model is None:
        raise SystemExit(f"STOPPED: {PACK} not found in save")
    holder = S.pick(model, F_TABLE)[0]["message"]
    return holder, S.pick(holder, F_TABLE)


def body_of(entry):
    return next((f["message"] for f in entry["message"]["fields"] if f.get("n") == 2 and "message" in f), None)


def uid_of(entry):
    return next((f["varint"] for f in entry["message"]["fields"] if f.get("n") == 1 and "varint" in f), None)


def actor_of(body):
    return next((f["varint"] for f in body["fields"] if f.get("n") == F_ACTOR and "varint" in f), None)


def score_of(body):
    return S.get_num(body, F_SCORE, 0.0)


def uid_next(holder):
    return next((f.get("varint", 0) for f in holder["fields"] if f.get("n") == F_UIDNEXT and "varint" in f), 0)


def find_entries(entries, uid=None, actor=None):
    out = []
    for entry in entries:
        body = body_of(entry)
        if body is None:
            continue
        if uid is not None and uid_of(entry) != uid:
            continue
        if actor is not None and actor_of(body) != actor:
            continue
        out.append((uid_of(entry), actor_of(body), score_of(body), entry, body))
    return out


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("list", "set", "copy"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    slot, uid, actor, score, save_arg, out = "1", None, None, None, None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--uid" and i + 1 < len(args):
            uid = int(args[i + 1]); i += 2
        elif a == "--actor" and i + 1 < len(args):
            actor = int(args[i + 1]); i += 2
        elif a == "--score" and i + 1 < len(args):
            score = float(args[i + 1]); i += 2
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
    holder, entries = table_and_holder(doc)

    if cmd == "list":
        rows = sorted(find_entries(entries, uid=uid, actor=actor))
        print(f"slot {slot}: {len(rows)} matching Evotype(s) (UidNext={uid_next(holder)})")
        for euid, aid, sc, _, _ in rows:
            print(f"  uid {euid:<5} actor {aid:<7} score {sc:.1f}")
        return 0

    if not dry and not out:
        S.require_game_closed()
    if uid is None:
        raise SystemExit(f"STOPPED: {cmd} requires --uid")
    hits = find_entries(entries, uid=uid)
    if not hits:
        raise SystemExit(f"STOPPED: uid {uid} not found in slot {slot}")
    _, aid, old_sc, entry, body = hits[0]

    if cmd == "set":
        if score is None:
            raise SystemExit("STOPPED: set requires --score")
        S.set_double(body, F_SCORE, score)
        print(f"slot {slot}: uid {uid} (actor {aid}) score {old_sc:.1f} -> {score:.1f}")
    else:
        nxt = max(uid_next(holder), max((uid_of(e) or 0) for e in entries) + 1)
        cloned = copy.deepcopy(entry)
        S.set_varint(cloned["message"], 1, nxt)
        cloned_body = body_of(cloned)
        S.set_varint(cloned_body, F_UID, nxt)
        if score is not None:
            S.set_double(cloned_body, F_SCORE, score)
        # Keep holder fields grouped cleanly before F_UIDNEXT
        idx_last = max((idx for idx, f in enumerate(holder["fields"]) if f.get("n") == F_TABLE), default=-1)
        holder["fields"].insert(idx_last + 1, cloned)
        S.set_varint(holder, F_UIDNEXT, nxt + 1)
        print(
            f"slot {slot}: cloned uid {uid} (actor {aid}) -> new uid {nxt} "
            f"(score {score_of(cloned_body):.1f}, UidNext={nxt + 1})"
        )

    S.write_save(path, doc, out=out, dry=dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
