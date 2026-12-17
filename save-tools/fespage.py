"""fespage.py -- inspect or clone an entire Evotype warehouse page (30 slots) onto another page.

Usage:
  python save-tools/fespage.py show  [--slot 1] [--save <dir>]
  python save-tools/fespage.py clone --from <page> --to <page> [--slot 1] [--score-delta 0] [--dry-run]
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_save as S

PACK = "ModelPlayerNewFesActorPack"
CLIENT = "ModelClientCustomData"
F_ORDER = 15
F_UID = 2
PAGE = 30


class SaveData:
    def __init__(self, path):
        self.path = path
        _, self.doc = S.read_save(path)
        self.pack = S.find_model(self.doc, PACK)
        if self.pack is None:
            raise SystemExit(f"STOPPED: {PACK} not found in save")
        self.holder = S.pick(self.pack, 1)[0]["message"]
        self.client = S.find_model(self.doc, CLIENT)
        if self.client is None:
            raise SystemExit(f"STOPPED: {CLIENT} not found in save")
        node = next((f for f in self.client["fields"] if f.get("n") == F_ORDER), None)
        if node is None:
            raise SystemExit("STOPPED: FesActorOrderList not found in save")
        self.node = node
        self.order = S.unpack_varints(S.raw_bytes(node))
        self.entries = [e["message"] for e in S.pick(self.holder, 1) if "message" in e]
        self.bodies = {}
        for entry in self.entries:
            fields = entry["fields"]
            uid = next((f.get("varint") for f in fields if f.get("n") == 1 and "varint" in f), None)
            val = next((f["message"] for f in fields if f.get("n") == 2 and "message" in f), None)
            if uid and val is not None:
                self.bodies[uid] = val

    def uid_next(self):
        cur = int(S.get_num(self.holder, 2, 0))
        return max(cur, max(self.bodies, default=0) + 1)

    def clone_body(self, src_uid, score_delta):
        new_uid = self.uid_next()
        src_entry = next(
            e for e in self.entries
            if next((f.get("varint") for f in e["fields"] if f.get("n") == 1 and "varint" in f), None) == src_uid
        )
        new_entry = copy.deepcopy(src_entry)
        S.set_varint(new_entry, 1, new_uid)
        body = next(f["message"] for f in new_entry["fields"] if f.get("n") == 2 and "message" in f)
        S.set_varint(body, 1, new_uid)
        if score_delta:
            S.set_double(body, 16, float(S.get_num(body, 16, 0.0)) + float(score_delta))
        idx_last = max((i for i, f in enumerate(self.holder["fields"]) if f.get("n") == 1), default=-1)
        self.holder["fields"].insert(idx_last + 1, {"n": 1, "message": new_entry})
        S.set_varint(self.holder, 2, new_uid + 1)
        self.entries.append(new_entry)
        self.bodies[new_uid] = body
        return new_uid

    def commit_order(self):
        for k in ("varint", "string", "packed", "message", "raw"):
            self.node.pop(k, None)
        self.node["bytes"] = S.pack_varints(self.order).hex()


def show(save):
    pages = (len(save.order) + PAGE - 1) // PAGE
    print(f"{len(save.order)} slots ({pages} page(s)), UidNext={save.uid_next()}")
    for p in range(pages):
        chunk = save.order[p * PAGE : (p + 1) * PAGE]
        used = sum(1 for u in chunk if u)
        sample = [f"{u}({S.get_num(save.bodies[u], 2)}/{S.get_num(save.bodies[u], 16, 0.0):.0f})" for u in chunk if u in save.bodies][:5]
        print(f"  page {p + 1}: {used}/{len(chunk)} filled  {', '.join(sample)}")


def main(argv):
    args = list(argv[1:])
    if not args or args[0] not in ("show", "clone"):
        print(__doc__)
        return 2
    cmd = args[0]
    dry = "--dry-run" in args
    slot, src_page, dst_page, delta, save_arg, out = "1", None, None, 0.0, None, None
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            slot = args[i + 1]; i += 2
        elif a == "--from" and i + 1 < len(args):
            src_page = int(args[i + 1]); i += 2
        elif a == "--to" and i + 1 < len(args):
            dst_page = int(args[i + 1]); i += 2
        elif a == "--score-delta" and i + 1 < len(args):
            delta = float(args[i + 1]); i += 2
        elif a == "--save" and i + 1 < len(args):
            save_arg = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        else:
            i += 1

    path = os.path.join(S.find_save_dir(save_arg), str(slot))
    if not os.path.isfile(path):
        raise SystemExit(f"STOPPED: save file not found: {path}")
    save = SaveData(path)
    if cmd == "show":
        show(save)
        return 0

    if src_page is None or dst_page is None or src_page < 1 or dst_page < 1:
        raise SystemExit("STOPPED: clone requires --from <page> --to <page> (1-based)")
    if not dry and not out:
        S.require_game_closed()

    need_len = max(src_page, dst_page) * PAGE
    while len(save.order) < need_len:
        save.order.append(0)
    src_slice = save.order[(src_page - 1) * PAGE : src_page * PAGE]
    cloned = 0
    for idx, src_uid in enumerate(src_slice):
        if not src_uid or src_uid not in save.bodies:
            continue
        dst_pos = (dst_page - 1) * PAGE + idx
        if save.order[dst_pos]:
            print(f"  slot {dst_pos} already occupied (uid {save.order[dst_pos]}), skipping")
            continue
        new_uid = save.clone_body(src_uid, delta)
        save.order[dst_pos] = new_uid
        cloned += 1
    save.commit_order()
    print(f"slot {slot}: cloned {cloned} Evotype(s) from page {src_page} -> page {dst_page}")
    S.write_save(path, save.doc, out=out, dry=dry)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
