# BBEE Mini-Mods

Two lightweight, zero-dependency QoL mods for *BlazBlue Entropy Effect* (Steam build `26424974`):

1. **`local-legacy`** — Removes the two Legacy Evotype restrictions during Mind Training preparation:
   - Allows picking two Evotypes of the **same Prototype**;
   - Allows handing down the **currently active Prototype's own Evotype**.
2. **`local-heatcap`** — Caps recorded per-character max chaos value (Heat) at `100` in `ModelPlayer.SetActorMaxHeat`, keeping character archive stats clean when using higher-chaos modifiers.

## Installation

### Option A: Standalone (No Mod Loader Required)
Close the game, ensure `pip install UnityPy lz4`, and run from the `BBEE-Tools/` root:
```text
python mini-mods/installer.py install all
```
Or install only one:
```text
python mini-mods/installer.py install local-legacy
python mini-mods/installer.py install local-heatcap
```
Uninstall anytime with `python mini-mods/installer.py uninstall`.

### Option B: With a Compatible Mod Loader (e.g. Zenith Terminal)
Copy `mini-mods/local-legacy` and/or `mini-mods/local-heatcap` into your loader's `mods/` folder and enable them (`"dependencies": []`).
