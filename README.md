# BBEE-Tools

Standalone save utilities and zero-dependency QoL mini-mods for *BlazBlue Entropy Effect* (tested on Steam build `26424974`).

> [简体中文说明](#简体中文说明) | [English Documentation](#english-documentation)

---

## English Documentation

### Requirements

- Python `3.10+`
- `UnityPy` and `lz4`:
  ```bash
  pip install UnityPy lz4
  ```
- A local Steam installation of *BlazBlue Entropy Effect* (tools auto-discover your Steam folder and `%LOCALAPPDATA%Low\91Act\BlazblueEntropyEffect\Steam\<SteamID>\Save` directory, or accept `--save <dir>` and `--game <dir>`).

### Important Safety Notes

- **Close the game completely** before modifying saves or AssetBundles (Steam Cloud / running game memory may overwrite edits).
- Every modifying command automatically creates a timestamped backup next to the target save slot unless `--out` or `--dry-run` is passed.
- Most mutating commands support `--dry-run` (prints planned changes without writing) and `--out <path>` (writes the modified save to a separate test path).

---

### 1. Save Tools (`save-tools/`)

All save tools are self-contained clean-room scripts using `lib/bbee_save.py` (lossless LZ4-framed protobuf editor) and `lib/bbee_tables.py` (reads Xlsx config tables directly from your local game `.ab` AssetBundles at runtime — no extracted game assets shipped).

| Script | Purpose | Common Usage |
| :--- | :--- | :--- |
| `achievements.py` | Inspect, unlock, lock, or set progress on Steam-platform achievements (`ModelTask` + `TaskConf`) | `python save-tools/achievements.py list --slot 1`<br>`python save-tools/achievements.py unlock all --slot 1` |
| `evotypes.py` | List, export/import editable JSON, or batch-tune Evotype bodies (`STFesActor`: HP mul, MP, Flasks) | `python save-tools/evotypes.py list --slot 1`<br>`python save-tools/evotypes.py export 653 --slot 1`<br>`python save-tools/evotypes.py import 653 evotype_json/653.json --slot 1`<br>`python save-tools/evotypes.py tune --slot 1 --uids 653 --hp-mul 500 --mp 500 --flask 9` |
| `evobody.py` | List, edit score, or duplicate individual Evotypes (`数据体`) in your warehouse | `python save-tools/evobody.py list --slot 1`<br>`python save-tools/evobody.py set --uid 653 --score 99999 --slot 1`<br>`python save-tools/evobody.py copy --uid 653 --slot 1` |
| `fespage.py` | Inspect Evotype warehouse pages (30 slots/page) or clone a whole page to another page | `python save-tools/fespage.py show --slot 1`<br>`python save-tools/fespage.py clone --from 1 --to 2 --slot 1` |
| `hiddeneffects.py` | List and unlock all hidden Potential combos (`隐藏效果`, `PotentialComboConf`) | `python save-tools/hiddeneffects.py list --slot 1`<br>`python save-tools/hiddeneffects.py unlock --slot 1` |
| `archivemaxscore.py` | Sync character archive `MaxScore` (`档案最高评分`) from owned Evotypes | `python save-tools/archivemaxscore.py list --slot 1`<br>`python save-tools/archivemaxscore.py apply --slot 1` |
| `playtimes.py` | View or add per-character play/training duration (`训练时长 / 总时长`) | `python save-tools/playtimes.py show --slot 1`<br>`python save-tools/playtimes.py add --actor 100301 --hours 5 --slot 1` |
| `savecard.py` | Sync title-screen save card header (strongest actor / max score / total score) from Evotypes | `python save-tools/savecard.py show --slot 1`<br>`python save-tools/savecard.py sync --slot 1` |
| `challenge.py` | View or mark Consciousness Challenge (`意识挑战`) stages cleared / perfect-cleared for specific actors | `python save-tools/challenge.py show --actors 100101 --slot 1`<br>`python save-tools/challenge.py apply --actors 100101 --perfect --slot 1` |
| `heatcap.py` | Inspect or clamp recorded max chaos value (`最高混沌值`) per actor in existing saves | `python save-tools/heatcap.py show --slot all`<br>`python save-tools/heatcap.py apply --slot all --cap 100` |

Pass `--help` to any script for full flag documentation.

---

### 2. Mini-Mods (`mini-mods/`)

Two lightweight, zero-dependency AssetBundle mods (also compatible with Zenith Terminal and similar loaders):

- **`local-legacy`** — Removes the two Legacy Evotype restrictions during Mind Training preparation:
  - Allows selecting two Evotypes of the **same Prototype**;
  - Allows handing down the **currently active Prototype's own Evotype**.
- **`local-heatcap`** — Caps recorded per-character max chaos value at `100` in `ModelPlayer.SetActorMaxHeat` so high-chaos modifiers do not inflate archive stats.

#### Standalone Installation (No Mod Loader Required)
Close the game, then run from the repository root:
```bash
python mini-mods/installer.py install all
# Or install one:
python mini-mods/installer.py install local-legacy
python mini-mods/installer.py install local-heatcap
# Check status / restore originals:
python mini-mods/installer.py status
python mini-mods/installer.py uninstall
```
See [`mini-mods/README.md`](mini-mods/README.md) for loader-based installation details.

> Looking for the 4-character solo tag-team overhaul mod? Check out [Cross-Tag-BBEE](https://github.com/Linqine/Cross-Tag-BBEE).

---

## 简体中文说明

*BlazBlue Entropy Effect（苍翼：混沌效应）* 独立存档工具集与零依赖轻量 QoL 小 Mod（基于 Steam 版本 `26424974` 测试）。

### 运行环境要求

- Python `3.10+`
- 安装依赖：
  ```bash
  pip install UnityPy lz4
  ```
- 本地需已安装 Steam 版《苍翼：混沌效应》（脚本会自动探测 Steam 游戏目录与本地存档目录，也支持通过 `--game`、`--save` 手动指定）。

### 安全提示

- 修改存档或安装 Mod 前请**彻底关闭游戏**，避免内存回写或 Steam 云存档覆盖修改。
- 所有写入类操作都会先在同目录自动生成 `.bak` 备份；测试时也可先使用 `--dry-run` 预览，或用 `--out <文件路径>` 输出到临时文件验证。

---

### 1. 存档工具（`save-tools/`）

全部工具均基于净室实现的 `lib/bbee_save.py`（无损 LZ4 + Protobuf 编解码）与 `lib/bbee_tables.py`（运行时直接从本地 `.ab` 资源包读取配置表，仓库内不包含任何游戏原始资源或第三方代码）：

| 脚本 | 功能说明 | 常用示例 |
| :--- | :--- | :--- |
| `achievements.py` | 查看、全部解锁、上锁或设置 Steam 平台游戏内成就进度 | `python save-tools/achievements.py list --slot 1`<br>`python save-tools/achievements.py unlock all --slot 1` |
| `evotypes.py` | 列出仓库数据体、导出/导入可编辑 JSON，或批量调整数据体 HP 倍率 / MP / 生命合剂数量 | `python save-tools/evotypes.py list --slot 1`<br>`python save-tools/evotypes.py export 653 --slot 1`<br>`python save-tools/evotypes.py import 653 evotype_json/653.json --slot 1`<br>`python save-tools/evotypes.py tune --slot 1 --uids 653 --hp-mul 500 --mp 500 --flask 9` |
| `evobody.py` | 列出、修改单个数据体评分，或复制指定 UID 数据体 | `python save-tools/evobody.py list --slot 1`<br>`python save-tools/evobody.py set --uid 653 --score 99999 --slot 1`<br>`python save-tools/evobody.py copy --uid 653 --slot 1` |
| `fespage.py` | 查看仓库分页情况（每页 30 格）或整页克隆数据体到指定空页 | `python save-tools/fespage.py show --slot 1`<br>`python save-tools/fespage.py clone --from 1 --to 2 --slot 1` |
| `hiddeneffects.py` | 查看并解锁全部隐藏潜能组合（隐藏效果图鉴） | `python save-tools/hiddeneffects.py list --slot 1`<br>`python save-tools/hiddeneffects.py unlock --slot 1` |
| `archivemaxscore.py` | 根据仓库已有数据体同步角色“档案最高评分” | `python save-tools/archivemaxscore.py list --slot 1`<br>`python save-tools/archivemaxscore.py apply --slot 1` |
| `playtimes.py` | 查看或增加指定角色的训练时长 / 总时长 | `python save-tools/playtimes.py show --slot 1`<br>`python save-tools/playtimes.py add --actor 100301 --hours 5 --slot 1` |
| `savecard.py` | 从数据体列表同步主界面存档卡片（最强角色 / 最高分 / 总评分） | `python save-tools/savecard.py show --slot 1`<br>`python save-tools/savecard.py sync --slot 1` |
| `challenge.py` | 查看或标记指定角色在“意识挑战”各关卡的通关 / 完美通关记录 | `python save-tools/challenge.py show --actors 100101 --slot 1`<br>`python save-tools/challenge.py apply --actors 100101 --perfect --slot 1` |
| `heatcap.py` | 检查或将存档内各角色已记录的“最高混沌值”封顶至 `100` | `python save-tools/heatcap.py show --slot all`<br>`python save-tools/heatcap.py apply --slot all --cap 100` |

运行任意脚本加 `--help` 即可查看完整参数说明。

---

### 2. 轻量小 Mod（`mini-mods/`）

包含两个零依赖单功能小 Mod（同时提供独立安装器，也可直接放入兼容的 Mod 加载器）：

- **`local-legacy`**：解除意识训练准备阶段的传承限制——允许选择两个同原型体的数据体，且当前出战角色也可以传承自身的数据体。
- **`local-heatcap`**：将角色档案写入的最高混沌值限制在 `100` 以内，避免使用更高混沌度词条时把档案记录顶成异常数值。

关闭游戏后在仓库根目录运行：
```bash
python mini-mods/installer.py install all
python mini-mods/installer.py status
python mini-mods/installer.py uninstall
```

> 四人本地换人连携大 Mod 请前往：[Cross-Tag-BBEE](https://github.com/Linqine/Cross-Tag-BBEE)
