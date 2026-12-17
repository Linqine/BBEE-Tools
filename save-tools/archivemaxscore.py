"""archivemaxscore.py -- sync character archive MaxScore ("档案最高评分") from Evotype bodies.

Usage:
  python save-tools/archivemaxscore.py list  [--slot 1] [--uids 12,15] [--save <dir>]
  python save-tools/archivemaxscore.py apply [--slot 1] [--uids 12,15] [--dry-run] [--save <dir>]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

PACK = "ModelPlayerNewFesActorPack"
DUNGEON = "ModelPlayerNewDungeonInfo"
F_ACTOR_RECORD = 8
F_MAX_SCORE = 7


def evotype_scores(doc):
    pack_data = S.find_model(doc, PACK)
    if pack_data is None:
        raise SystemExit(f"STOPPED: {PACK} not found in save")
    out = {}
    for pack in S.pick(pack_data, 1):
        for entry in S.pick(pack.get("message", {"fields": []}), 1):
            kv = entry.get("message", {"fields": []})["fields"]
            uid = next((f["varint"] for f in kv if f.get("n") == 1 and "varint" in f), 0)
            actor = next((f["message"] for f in kv if f.get("n") == 2 and "message" in f), None)
            if actor:
                out[int(uid)] = (int(S.get_num(actor, 2)), float(S.get_num(actor, 16, 0.0)))
    return out


def dungeon_record(doc):
    dun = S.pick(S.find_model(doc, DUNGEON), 1)[0]["message"]
    return S.pick(dun, 5)[0]["message"]


def targets(evos, uids=None):
    out = {}
    use_uids = uids if uids else sorted(evos)
    for uid in use_uids:
        if uid not in evos:
            print(f"warn: uid {uid} not in save")
            continue
        actor, score = evos[uid]
        if actor not in out or out[actor] < score:
            out[actor] = round(score)
    return out


def records(rec):
    return {f["message"]["fields"][0]["varint"]: f for f in S.pick(rec, F_ACTOR_RECORD) if "message" in f}


def set_score(rec, actor, score):
    table = records(rec)
    if actor in table:
        play = S.pick(table[actor]["message"], 2)[0]["message"]
        S.set_varint(play, F_MAX_SCORE, score)
        return "updated"
    play = {"fields": [{"n": F_MAX_SCORE, "varint": int(score)}]}
    rec["fields"].append(
        {
            "n": F_ACTOR_RECORD,
            "message": {
                "fields": [
                    {"n": 1, "varint": int(actor)},
                    {"n": 2, "message": play},
                ]
            },
        }
    )
    return "created"


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("list", "apply"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    slot, uids, save_arg, out = "1", None, None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--uids" and i + 1 < len(args):
            uids = [int(x) for x in args[i + 1].replace(",", " ").split() if x]; i += 2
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
    want = targets(evotype_scores(doc), uids)
    if cmd == "list":
        have = {a: int(S.get_num(S.pick(f["message"], 2)[0]["message"], F_MAX_SCORE, 0)) for a, f in records(dungeon_record(doc)).items()}
        print(f"slot {slot} -- Evotype max score vs archive MaxScore")
        for actor in sorted(want):
            cur = have.get(actor, 0)
            diff = "" if cur == want[actor] else "   <- differs"
            print(f"  character {actor:<7} body {want[actor]:>6}   archive {cur:>6}{diff}")
        return 0

    if not want:
        raise SystemExit("STOPPED: no matching Evotypes found")
    if not dry and not out:
        S.require_game_closed()
    rec = dungeon_record(doc)
    created = sum(1 for actor, score in sorted(want.items()) if set_score(rec, actor, score) == "created")
    print(f"slot {slot}: {len(want)} archive max score(s) updated ({created} new records)")
    S.write_save(path, doc, out=out, dry=dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
