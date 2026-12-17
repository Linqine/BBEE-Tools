#!/usr/bin/env python3
"""Standalone installer for BBEE-Tools mini-mods (local-legacy, local-heatcap).

Zero third-party mod-manager dependencies. Requires only `UnityPy` and `lz4`.

Usage:
  python mini-mods/installer.py install [all | local-legacy | local-heatcap] [--game "<dir>"]
  python mini-mods/installer.py uninstall [--game "<dir>"]
  python mini-mods/installer.py status [--game "<dir>"]
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys

try:
    import UnityPy
except ImportError as exc:
    print("Missing dependency:", exc)
    print("Install with: pip install UnityPy lz4")
    sys.exit(2)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import bbee_tables as T

GAME_EXE = "BlazblueEntropyEffect.exe"
STEAM_APPID = "2273430"
CONTAINER_NAME = "m_bbee_mini.m"
BAK_SUFFIX = ".mini_orig"
BUILD_SUFFIX = ".mini_orig.build"
AVAILABLE_MODS = ("local-legacy", "local-heatcap")


def fail(msg):
    print("\nERROR:", msg)
    sys.exit(1)


def is_game_running():
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}"], capture_output=True, text=True).stdout
        return GAME_EXE.lower() in out.lower()
    except Exception:
        return False


def read_build_id(game_dir):
    acf = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(game_dir))), f"appmanifest_{STEAM_APPID}.acf")
    if os.path.isfile(acf):
        m = re.search(r'"buildid"\s+"(\d+)"', open(acf, encoding="utf-8", errors="replace").read())
        if m:
            return m.group(1)
    return "unknown"


def xor_cipher(data, key4):
    out = bytearray(data)
    for i in range(len(out)):
        out[i] ^= key4[(i + (i >> 2)) & 3]
    return bytes(out)


def decode_noah_js(raw_bytes):
    if raw_bytes.startswith(b"NOAH"):
        enc = raw_bytes[4:]
        key4 = bytes(enc[i] ^ b'"use'[i] for i in range(4))
        plain = xor_cipher(enc, key4)
        if not plain.startswith(b'"use strict"'):
            fail("Failed to recover NOAH XOR key from JS bundle header.")
        return plain, key4
    return raw_bytes, None


def encode_noah_js(plain_bytes, key4):
    return (b"NOAH" + xor_cipher(plain_bytes, key4)) if key4 is not None else plain_bytes


def patch_js_bundle(raw_bundle, asset_name, ops):
    env = UnityPy.load(raw_bundle)
    hit = False
    for obj in env.objects:
        if obj.type.name != "TextAsset":
            continue
        ta = obj.read()
        if ta.m_Name.lower() != asset_name.lower():
            continue
        plain, key4 = decode_noah_js(ta.m_Script.encode("utf-8", "surrogateescape"))
        text = plain.decode("utf-8")
        for op in ops:
            for old_s, new_s in op.get("replace", []):
                if old_s not in text:
                    fail(f"Anchor not found in {asset_name}: {old_s[:80]!r}")
                text = text.replace(old_s, new_s)
            if "append" in op:
                text = text + "\n" + op["append"] + "\n"
        ta.m_Script = encode_noah_js(text.encode("utf-8"), key4).decode("utf-8", "surrogateescape")
        ta.save()
        hit = True
        break
    if not hit:
        fail(f"TextAsset '{asset_name}' not found inside bundle.")
    return env.file.save(packer="lz4")


class BundleArchive:
    def __init__(self, ab_dir, merge_path):
        self.ab_dir = ab_dir
        self.entries = json.load(open(merge_path, encoding="utf-8"))
        self.by_m = collections.defaultdict(list)
        for e in self.entries:
            self.by_m[e["m"]].append(e)
        for m in self.by_m:
            self.by_m[m].sort(key=lambda x: int(x["s"]))
        self.index = {e["r"]: e for e in self.entries}

    def read_bundle(self, logical):
        e = self.index.get(logical)
        if not e:
            fail(f"Bundle not found in merge.json: {logical}")
        lst = self.by_m[e["m"]]
        i = lst.index(e)
        m_path = os.path.join(self.ab_dir, e["m"])
        start = int(e["s"])
        end = int(lst[i + 1]["s"]) if i + 1 < len(lst) else os.path.getsize(m_path)
        with open(m_path, "rb") as f:
            f.seek(start)
            return f.read(end - start)


def cmd_install(args):
    if is_game_running():
        fail(f"{GAME_EXE} is running. Close the game first.")
    mods_dir = os.path.dirname(os.path.abspath(__file__))
    targets = list(AVAILABLE_MODS) if (not args.mods or "all" in args.mods) else args.mods
    for name in targets:
        if name not in AVAILABLE_MODS:
            fail(f"Unknown mini-mod '{name}'. Choose from: {', '.join(AVAILABLE_MODS)} or all")

    game_dir = T.find_game_dir(args.game)
    ab_dir = os.path.join(game_dir, "BlazblueEntropyEffect_Data", "StreamingAssets", "ab")
    build_id = read_build_id(game_dir)
    merge_live = os.path.join(ab_dir, "merge.json")
    merge_bak = merge_live + BAK_SUFFIX
    stamp_file = merge_live + BUILD_SUFFIX

    if os.path.isfile(merge_bak):
        bak_build = open(stamp_file, encoding="utf-8").read().strip() if os.path.isfile(stamp_file) else ""
        if build_id != "unknown" and bak_build and bak_build != build_id:
            if CONTAINER_NAME in open(merge_live, encoding="utf-8", errors="replace").read():
                fail(f"Game updated ({bak_build} -> {build_id}) while {CONTAINER_NAME} is active; verify Steam files first.")
            os.remove(merge_bak)
            if os.path.isfile(stamp_file):
                os.remove(stamp_file)
    if not os.path.isfile(merge_bak):
        live_txt = open(merge_live, encoding="utf-8", errors="replace").read()
        if '"m_mod.m"' in live_txt or '"m_crosstag.m"' in live_txt or CONTAINER_NAME in live_txt:
            fail(
                "Other mods are already installed in merge.json.\n"
                "To combine multiple mods, copy mini-mods/local-* into your mod loader's mods/ folder instead."
            )
        shutil.copy2(merge_live, merge_bak)
        open(stamp_file, "w", encoding="utf-8").write(build_id)

    archive = BundleArchive(ab_dir, merge_bak)
    js_groups = collections.defaultdict(list)
    for mod_id in targets:
        mod = json.load(open(os.path.join(mods_dir, mod_id, "mod.json"), encoding="utf-8"))
        for spec in mod["content"]["js"]:
            js_groups[spec["file"]].append(spec)

    entries = json.load(open(merge_bak, encoding="utf-8"))
    by_r = {e["r"]: e for e in entries}
    blob = bytearray()
    for logical_no_ext, ops in sorted(js_groups.items()):
        logical = logical_no_ext.lower() + ".ab"
        asset_name = logical_no_ext.split("/")[-1]
        data = patch_js_bundle(archive.read_bundle(logical), asset_name, ops)
        e = by_r[logical]
        e["m"] = CONTAINER_NAME
        e["s"] = str(len(blob)) if isinstance(e["s"], str) else len(blob)
        blob += data

    container = os.path.join(ab_dir, CONTAINER_NAME)
    open(container + ".tmp", "wb").write(blob)
    open(merge_live + ".tmp", "w", encoding="utf-8").write(json.dumps(entries, separators=(",", ":"), ensure_ascii=False))
    os.replace(container + ".tmp", container)
    os.replace(merge_live + ".tmp", merge_live)
    print(f"Installed {', '.join(targets)} into {CONTAINER_NAME} ({len(blob) // 1024} KB, build {build_id}).")


def cmd_uninstall(args):
    if is_game_running():
        fail(f"{GAME_EXE} is running. Close the game first.")
    game_dir = T.find_game_dir(args.game)
    ab_dir = os.path.join(game_dir, "BlazblueEntropyEffect_Data", "StreamingAssets", "ab")
    merge_live = os.path.join(ab_dir, "merge.json")
    merge_bak = merge_live + BAK_SUFFIX
    stamp_file = merge_live + BUILD_SUFFIX
    container = os.path.join(ab_dir, CONTAINER_NAME)

    restored = False
    if os.path.isfile(merge_bak):
        shutil.copy2(merge_bak, merge_live)
        os.remove(merge_bak)
        restored = True
    if os.path.isfile(stamp_file):
        os.remove(stamp_file)
    if os.path.isfile(container):
        os.remove(container)
        print(f"Removed {CONTAINER_NAME}.")
    print("Restored original merge.json." if restored else "Standalone mini-mods were not installed.")


def cmd_status(args):
    game_dir = T.find_game_dir(args.game)
    ab_dir = os.path.join(game_dir, "BlazblueEntropyEffect_Data", "StreamingAssets", "ab")
    merge_live = os.path.join(ab_dir, "merge.json")
    installed = os.path.isfile(os.path.join(ab_dir, CONTAINER_NAME)) and CONTAINER_NAME in open(merge_live, encoding="utf-8", errors="replace").read()
    print(f"Game directory:       {game_dir}")
    print(f"Steam build:          {read_build_id(game_dir)}")
    print(f"Standalone mini-mods: {'INSTALLED' if installed else 'not installed'}")


def main():
    p = argparse.ArgumentParser(description="Standalone installer for BBEE-Tools mini-mods.")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_ins = sub.add_parser("install")
    p_ins.add_argument("mods", nargs="*", default=["all"], help="all, local-legacy, local-heatcap")
    p_ins.add_argument("--game", default=None)
    p_un = sub.add_parser("uninstall")
    p_un.add_argument("--game", default=None)
    p_st = sub.add_parser("status")
    p_st.add_argument("--game", default=None)
    args = p.parse_args()
    if args.cmd == "install":
        cmd_install(args)
    elif args.cmd == "uninstall":
        cmd_uninstall(args)
    else:
        cmd_status(args)


if __name__ == "__main__":
    main()
