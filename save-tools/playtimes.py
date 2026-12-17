"""playtimes.py -- inspect and adjust per-character play-time records ("训练时长 / 总时长").

Usage:
  python save-tools/playtimes.py show [--slot 1] [--actor 100301] [--save <dir>]
  python save-tools/playtimes.py add  --actor 100301 --hours 5 [--slot 1] [--also-tryout] [--also-challenge] [--dry-run]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

DUNGEON = "ModelPlayerNewDungeonInfo"
RECORDS = "ModelPlayerNewRecord"
F_ACTOR_RECORD = 8
F_TOTAL_USE = 3
F_TRYOUT = 2
F_CHALLENGE = 3


def dungeon_record(doc):
    dun = S.pick(S.find_model(doc, DUNGEON), 1)[0]["message"]
    return S.pick(dun, 5)[0]["message"]


def play_records(rec):
    out = {}
    for field in S.pick(rec, F_ACTOR_RECORD):
        if "message" not in field:
            continue
        kv = field["message"]["fields"]
        actor = next((f["varint"] for f in kv if f.get("n") == 1 and "varint" in f), None)
        val = next((f["message"] for f in kv if f.get("n") == 2 and "message" in f), None)
        if actor is not None and val is not None:
            out[actor] = val
    return out


def varints(msg):
    return {f["n"]: f.get("varint", 0) for f in msg["fields"] if "varint" in f}


def maps(doc):
    rec = dungeon_record(doc)
    plays = play_records(rec)
    inner = S.pick(S.find_model(doc, RECORDS), 1)[0]["message"]
    tryout, challenge = {}, {}
    for field in S.pick(inner, F_TRYOUT):
        kv = field["message"]["fields"]
        k = next(f["varint"] for f in kv if f.get("n") == 1 and "varint" in f)
        v = next(f["varint"] for f in kv if f.get("n") == 2 and "varint" in f)
        tryout[k] = (field, v)
    for field in S.pick(inner, F_CHALLENGE):
        kv = field["message"]["fields"]
        k = next(f["varint"] for f in kv if f.get("n") == 1 and "varint" in f)
        v = next(f["message"] for f in kv if f.get("n") == 2 and "message" in f)
        challenge[k] = (field, v)
    return rec, plays, tryout, challenge


def fmt(seconds):
    return f"{seconds // 3600}H{(seconds % 3600) // 60:02d}M"


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("show", "add"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    also_tryout = "--also-tryout" in args
    also_challenge = "--also-challenge" in args
    slot, actor, hours, save_arg, out = "1", None, 5.0, None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--actor" and i + 1 < len(args):
            actor = int(args[i + 1]); i += 2
        elif a == "--hours" and i + 1 < len(args):
            hours = float(args[i + 1]); i += 2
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
    _, plays, tryout, challenge = maps(doc)

    if cmd == "show":
        rows = []
        for a in sorted(plays):
            tot = varints(plays[a]).get(F_TOTAL_USE, 0)
            t = tryout[a][1] if a in tryout else 0
            c = varints(challenge[a][1]).get(F_CHALLENGE, 0) if a in challenge else 0
            rows.append((tot, a, t, c))
        best = max(rows)[1] if rows else None
        print(f"slot {slot} -- {len(rows)} characters")
        for tot, a, t, c in sorted(rows, reverse=True):
            if actor is not None and a != actor:
                continue
            mark = "   <- favorite" if a == best else ""
            print(f"  {a:<7} train={fmt(tot):<8} tryout={fmt(t):<7} challenge={fmt(c):<7} total={fmt(tot + t + c)}{mark}")
        return 0

    if actor is None:
        raise SystemExit("STOPPED: add requires --actor")
    if actor not in plays:
        raise SystemExit(f"STOPPED: character {actor} has no record in slot {slot}")
    if not dry and not out:
        S.require_game_closed()
    seconds = int(round(hours * 3600))
    before = varints(plays[actor]).get(F_TOTAL_USE, 0)
    S.set_varint(plays[actor], F_TOTAL_USE, before + seconds)
    print(f"character {actor} train {fmt(before)} -> {fmt(before + seconds)}")
    if also_tryout and actor in tryout:
        _, old = tryout[actor]
        S.set_varint(tryout[actor][0]["message"], 2, old + seconds)
        print(f"character {actor} tryout {fmt(old)} -> {fmt(old + seconds)}")
    if also_challenge and actor in challenge:
        val = challenge[actor][1]
        old = varints(val).get(F_CHALLENGE, 0)
        S.set_varint(val, F_CHALLENGE, old + seconds)
        print(f"character {actor} challenge {fmt(old)} -> {fmt(old + seconds)}")
    S.write_save(path, doc, out=out, dry=dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
