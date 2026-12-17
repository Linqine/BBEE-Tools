r"""achievements.py -- read and edit the in-game achievements of one BlazBlue Entropy Effect save.

Reads TaskConf directly from your local Steam copy (no extracted JSON tables needed).
Edits ModelTask inside the Steam Save slot while backing up the original save first.

Usage:
  python save-tools/achievements.py list [--slot 1] [--all] [--open] [--game "<SteamGameDir>"]
  python save-tools/achievements.py unlock all [--slot 1] [--dry-run]
  python save-tools/achievements.py unlock 2002 2003-2010 [--slot 1]
  python save-tools/achievements.py lock all [--slot 1] [--dry-run]
  python save-tools/achievements.py set <id> <progress> [--slot 1]
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S
from lib import bbee_tables as T

MODEL = "ModelTask"
MODEL_FIELD = 2
KEY_FIELD = 1
INFO_FIELD = 2
F_PROGRESS, F_STATE, F_NEW = 2, 3, 6
UNFINISHED, FINISHED, REWARD = 1, 2, 3
DONE_STATES = (FINISHED, REWARD)


def tasks(model):
    out = {}
    for field in S.pick(model, MODEL_FIELD):
        entry = field.get("message")
        if not entry:
            continue
        key = int(S.get_num(entry, KEY_FIELD, 0))
        info = S.pick(entry, INFO_FIELD)
        if key and info and "message" in info[0]:
            out[key] = info[0]["message"]
    return out


def row_of(info):
    return (int(S.get_num(info, F_PROGRESS, 0)), int(S.get_num(info, F_STATE, 0)))


def new_entry(task_id, progress, state):
    return {
        "fields": [
            {"n": KEY_FIELD, "varint": int(task_id)},
            {
                "n": INFO_FIELD,
                "message": {
                    "fields": [
                        {"n": 1, "varint": int(task_id)},
                        {"n": F_PROGRESS, "varint": int(progress)},
                        {"n": F_STATE, "varint": int(state)},
                    ]
                },
            },
        ]
    }


def write_task(model, task_id, progress, state):
    current = tasks(model).get(task_id)
    if current is None:
        entry = new_entry(task_id, progress, state)
        model["fields"].append({"n": MODEL_FIELD, "message": entry})
        model["fields"].sort(
            key=lambda f: int(S.get_num(f["message"], KEY_FIELD, 0))
            if f.get("n") == MODEL_FIELD and "message" in f
            else 0
        )
        current = tasks(model)[task_id]
    S.set_varint(current, F_PROGRESS, progress)
    S.set_varint(current, F_STATE, state)
    for field in S.pick(current, F_NEW):
        if "varint" in field:
            field["varint"] = 0


def state_name(state):
    return {UNFINISHED: "open", FINISHED: "done", REWARD: "done"}.get(state, "-")


def cmd_list(slot_path, show_all, only_open, platform, game_dir):
    _, doc = S.read_save(slot_path)
    model = S.find_model(doc, MODEL)
    if model is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in {slot_path}")
    conf = T.read_task_conf(T.find_game_dir(game_dir), platform=platform)
    entries = tasks(model)
    mine = {i: v for i, v in entries.items() if i in conf}
    done = sum(1 for v in mine.values() if row_of(v)[1] in DONE_STATES)
    hidden = sum(1 for i in conf if conf[i].get("IsFinishedShow"))
    print(
        f"{os.path.basename(slot_path)}: {done} of {len(conf)} in-game achievements finished "
        f"({len(mine)} in save, {hidden} hidden, platform={platform})"
    )
    print(f"  {'id':<6} {'state':<6} {'type':<5} {'progress':<9} {'max':<5} hidden")
    ids = sorted(set(mine) | (set(conf) if show_all else set()))
    for tid in ids:
        row = conf.get(tid, {})
        progress, state = row_of(mine[tid]) if tid in mine else (0, 0)
        if only_open and state in DONE_STATES:
            continue
        mx = row.get("MaxProgress", "?")
        print(
            f"  {tid:<6} {state_name(state):<6} {str(row.get('Type', '?')):<5} "
            f"{f'{progress}/{mx}':<9} {str(mx):<5} {'yes' if row.get('IsFinishedShow') else ''}"
        )


def parse_targets(args, known):
    ids = set()
    for raw in args:
        if raw.lower() in ("all", "*"):
            return sorted(known)
        if "-" in raw.lstrip("-"):
            a, b = raw.split("-", 1)
            ids.update(range(int(a), int(b) + 1))
        else:
            ids.add(int(raw))
    unknown = sorted(i for i in ids if i not in known)
    if unknown:
        print(f"not an in-game achievement, skipping: {unknown}")
    return sorted(i for i in ids if i in known)


def cmd_change(slot_path, args, mode, out, dry, platform, game_dir):
    _, doc = S.read_save(slot_path)
    model = S.find_model(doc, MODEL)
    if model is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in {slot_path}")
    conf = T.read_task_conf(T.find_game_dir(game_dir), platform=platform)
    if not dry and not out:
        S.require_game_closed()
    ids = parse_targets(args, conf)
    if not ids:
        raise SystemExit("STOPPED: no matching achievement id given")
    entries = tasks(model)
    changed = []
    for tid in ids:
        top = int(conf[tid].get("MaxProgress") or 1)
        progress, state = (top, FINISHED) if mode == "unlock" else (0, UNFINISHED)
        old = row_of(entries[tid]) if tid in entries else (0, 0)
        if old[0] == progress and old[1] == state:
            continue
        if mode == "unlock" and old[1] in DONE_STATES:
            continue
        write_task(model, tid, progress, state)
        changed.append((tid, old, (progress, state)))
    print(f"{'dry run' if dry else 'changing'}: {len(changed)} achievement(s) would change")
    for tid, old, new in changed[:20]:
        print(f"  {tid:<6} {old} -> {new}")
    if len(changed) > 20:
        print(f"  ... and {len(changed) - 20} more")
    if changed:
        S.write_save(slot_path, doc, out=out, dry=dry)


def cmd_set(slot_path, tid, progress, out, dry, platform, game_dir):
    _, doc = S.read_save(slot_path)
    model = S.find_model(doc, MODEL)
    if model is None:
        raise SystemExit(f"STOPPED: {MODEL} not found in {slot_path}")
    conf = T.read_task_conf(T.find_game_dir(game_dir), platform=platform)
    if tid not in conf:
        raise SystemExit(f"STOPPED: {tid} is not a known achievement id")
    if not dry and not out:
        S.require_game_closed()
    top = int(conf[tid].get("MaxProgress") or 1)
    prog = max(0, min(int(progress), top))
    state = FINISHED if prog >= top else UNFINISHED
    print(f"setting {tid} to progress {prog}/{top} (state {state})")
    write_task(model, tid, prog, state)
    S.write_save(slot_path, doc, out=out, dry=dry)


def main(argv):
    argv = list(argv)
    opt = {}
    for flag in ("--slot", "--save", "--out", "--platform", "--game"):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 >= len(argv):
                raise SystemExit(f"STOPPED: {flag} requires a value")
            opt[flag] = argv[i + 1]
            del argv[i : i + 2]
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    if not argv or argv[0] not in ("list", "unlock", "lock", "set"):
        print(__doc__)
        return 2
    platform = int(opt.get("--platform", 1))
    area = S.find_save_dir(opt.get("--save"))
    slot = str(opt.get("--slot", "1"))
    slot_path = os.path.join(area, slot)
    if not os.path.isfile(slot_path):
        raise SystemExit(f"STOPPED: save file not found: {slot_path}")
    cmd = argv.pop(0)
    if cmd == "list":
        cmd_list(slot_path, "--all" in argv, "--open" in argv, platform, opt.get("--game"))
    elif cmd == "set":
        if len(argv) < 2:
            raise SystemExit("STOPPED: set needs <id> <progress>")
        cmd_set(slot_path, int(argv[0]), int(argv[1]), opt.get("--out"), dry, platform, opt.get("--game"))
    else:
        if not argv:
            raise SystemExit(f"STOPPED: {cmd} needs 'all' or id(s)")
        cmd_change(slot_path, argv, cmd, opt.get("--out"), dry, platform, opt.get("--game"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
