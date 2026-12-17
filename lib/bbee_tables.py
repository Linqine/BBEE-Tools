"""Clean-room runtime table reader for BlazBlue Entropy Effect.

Reads protobuf Xlsx tables (data/xlsx/*.ab) directly from the user's own local
Steam installation of BlazBlue Entropy Effect via UnityPy + lz4.
No copyrighted game data or pre-extracted JSON files are shipped in this repo.
"""
import json
import os
import re
import struct

from .bbee_save import split_fields, unpack_varints

GAME_EXE = "BlazblueEntropyEffect.exe"
VANILLA_FOLDER = "BlazblueEntropyEffect"


def find_steam_libraries():
    libs = []
    if os.name == "nt":
        try:
            import winreg

            for hive, sub in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
            ):
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        for name in ("SteamPath", "InstallPath"):
                            try:
                                val, _ = winreg.QueryValueEx(k, name)
                                libs.append(os.path.normpath(val))
                            except OSError:
                                pass
                except OSError:
                    pass
        except ImportError:
            pass
        libs.append(r"C:\Program Files (x86)\Steam")
        libs.append(r"C:\Program Files\Steam")

    extra = []
    for base in libs:
        vdf = os.path.join(base, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            txt = open(vdf, encoding="utf-8", errors="replace").read()
            for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                extra.append(os.path.normpath(m.group(1).replace("\\\\", "\\")))
    seen = set()
    out = []
    for p in libs + extra:
        key = p.lower()
        if key not in seen and os.path.isdir(p):
            seen.add(key)
            out.append(p)
    return out


def find_game_dir(explicit=None):
    if explicit:
        g = os.path.abspath(explicit)
        if os.path.isfile(os.path.join(g, GAME_EXE)):
            return g
        raise SystemExit(f"STOPPED: {GAME_EXE} not found in {g}")
    for lib in find_steam_libraries():
        cand = os.path.join(lib, "steamapps", "common", VANILLA_FOLDER)
        if os.path.isfile(os.path.join(cand, GAME_EXE)):
            return cand
    raise SystemExit(
        "STOPPED: could not locate BlazBlue Entropy Effect automatically.\n"
        "Pass --game \"<path-to-BlazblueEntropyEffect>\"."
    )


def _ab_dir(game_dir):
    p = os.path.join(game_dir, "BlazblueEntropyEffect_Data", "StreamingAssets", "ab")
    if not os.path.isdir(p):
        raise SystemExit(f"STOPPED: StreamingAssets/ab missing under {game_dir}")
    return p


def _load_bundle_rows(game_dir, table_name):
    """Return raw protobuf bytes of each row inside data/xlsx/<table_name>.ab."""
    try:
        import UnityPy  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            f"Missing dependency ({exc}). Install with: pip install UnityPy lz4"
        ) from exc

    ab = _ab_dir(game_dir)
    merge_orig = os.path.join(ab, "merge.json.orig")
    merge_path = merge_orig if os.path.isfile(merge_orig) else os.path.join(ab, "merge.json")
    entries = json.load(open(merge_path, encoding="utf-8"))
    by_m = {}
    target = None
    logical = f"data/xlsx/{table_name.lower()}.ab"
    for e in entries:
        by_m.setdefault(e["m"], []).append(e)
        if e["r"] == logical:
            target = e
    if not target:
        raise SystemExit(f"STOPPED: table bundle {logical} not found in {merge_path}")

    lst = sorted(by_m[target["m"]], key=lambda x: int(x["s"]))
    idx = lst.index(target)
    m_path = os.path.join(ab, target["m"])
    start = int(target["s"])
    end = int(lst[idx + 1]["s"]) if idx + 1 < len(lst) else os.path.getsize(m_path)
    with open(m_path, "rb") as f:
        f.seek(start)
        raw_ab = f.read(end - start)

    env = UnityPy.load(raw_ab)
    payload = None
    for obj in env.objects:
        if obj.type.name != "TextAsset":
            continue
        ta = obj.read()
        if ta.m_Name.lower() == table_name.lower():
            payload = ta.m_Script.encode("utf-8", "surrogateescape")
            break
    if payload is None:
        raise SystemExit(f"STOPPED: TextAsset '{table_name}' not found inside {logical}")

    rows = []
    i = 0
    while i + 4 <= len(payload):
        ln = struct.unpack_from("<I", payload, i)[0]
        rows.append(payload[i + 4 : i + 4 + ln])
        i += 4 + ln
    return rows


def read_task_conf(game_dir, platform=1):
    """Return {id: {Id, Platform, Type, MaxProgress, IsFinishedShow}} from data/xlsx/taskconf.ab."""
    out = {}
    for row in _load_bundle_rows(game_dir, "TaskConf"):
        rec = {"Id": 0, "Platform": 0, "Type": 0, "MaxProgress": 1, "IsFinishedShow": False}
        for fn, wt, val, _ in split_fields(row):
            if fn == 1 and wt == 0:
                rec["Id"] = val
            elif fn == 2 and wt == 0:
                rec["Platform"] = val
            elif fn == 3 and wt == 0:
                rec["Type"] = val
            elif fn == 5 and wt == 0:
                rec["MaxProgress"] = val
            elif fn == 13 and wt == 0:
                rec["IsFinishedShow"] = bool(val)
        if rec["Id"] and rec["Platform"] == int(platform):
            out[int(rec["Id"])] = rec
    return out


def read_potential_combo_conf(game_dir):
    """Return list of {Id, ActorId, Potentials, RelationId} from PotentialComboConf."""
    out = []
    for row in _load_bundle_rows(game_dir, "PotentialComboConf"):
        rec = {"Id": 0, "ActorId": 0, "Potentials": [], "RelationId": []}
        for fn, wt, val, _ in split_fields(row):
            if fn == 1 and wt == 0:
                rec["Id"] = val
            elif fn == 2 and wt == 0:
                rec["ActorId"] = val
            elif fn == 3:
                rec["Potentials"].extend(unpack_varints(val) if wt == 2 else [val])
            elif fn == 6:
                rec["RelationId"].extend(unpack_varints(val) if wt == 2 else [val])
        if rec["Id"]:
            out.append(rec)
    return out


def read_actor_action_conf(game_dir):
    """Return {id: {Id, ActorId, Close}} from ActorActionConf."""
    out = {}
    for row in _load_bundle_rows(game_dir, "ActorActionConf"):
        rec = {"Id": 0, "ActorId": 0, "Close": False}
        for fn, wt, val, _ in split_fields(row):
            if fn == 1 and wt == 0:
                rec["Id"] = val
            elif fn == 2 and wt == 0:
                rec["ActorId"] = val
            elif fn == 18 and wt == 0:
                rec["Close"] = bool(val)
        if rec["Id"]:
            out[int(rec["Id"])] = rec
    return out


def read_base_actor_conf(game_dir):
    """Return {actor_id: {ActorId, PotentialPoolId}} from BaseActorConf."""
    out = {}
    for row in _load_bundle_rows(game_dir, "BaseActorConf"):
        rec = {"ActorId": 0, "PotentialPoolId": 0}
        for fn, wt, val, _ in split_fields(row):
            if fn == 1 and wt == 0:
                rec["ActorId"] = val
            elif fn == 8 and wt == 0:
                rec["PotentialPoolId"] = val
        if rec["ActorId"]:
            aid = int(rec["ActorId"])
            out[aid] = {
                "ActorId": aid,
                "PotentialPoolId": int(rec["PotentialPoolId"] or aid),
            }
    return out


def read_base_actor_attr_conf(game_dir):
    """Return {actor_id: {attr_type: float_value}} from BaseActorAttrConf."""
    out = {}
    for row in _load_bundle_rows(game_dir, "BaseActorAttrConf"):
        aid = 0
        attrs = {}
        for fn, wt, val, _ in split_fields(row):
            if fn == 1 and wt == 0:
                aid = int(val)
            elif fn == 2 and wt == 2:
                atype = 0
                aval = 0.0
                for sfn, swt, sval, _ in split_fields(val):
                    if sfn == 1 and swt == 0:
                        atype = int(sval)
                    elif sfn == 3 and swt == 1:
                        aval = struct.unpack("<d", sval)[0]
                if atype:
                    attrs[atype] = aval
        if aid:
            out[aid] = attrs
    return out
