# 3D Exercise Animations — Architecture & Developer Guide

Status: **Active (`schema_version: 1`, Viewer API `v2`)** · 23 exercises validated across both `male` and `female` body models, with parametric physique morphs, mannequin surface/body-fat layers, data-only OTA mobile updates, and standalone offline viewer packaging.

This document specifies how OpenExerciseDB pairs stable catalog exercise IDs with interactive, anatomically accurate 3D animations built on [`human-muscle-rig`](https://github.com/rfivesix/human-muscle-rig) — designed to run **offline-first on smartphones** (such as Train Libre), interactively in the static OpenExerciseDB web explorer, and as a standalone offline bundle for third-party apps.

---

## 1. Three-Repository Architecture

`human-muscle-rig` is actively developed upstream and requires Blender, Node, pnpm, and BodyParts3D source meshes. Copying its source tree into OpenExerciseDB or Train Libre would break clean upstream merges and mix licensing boundaries. Instead, the system is split into three loosely coupled repositories connected by checksum-pinned contracts:

```mermaid
flowchart TD
    UP["robin38n/human-muscle-rig (Upstream)"] --> FORK["rfivesix/human-muscle-rig (Fork)<br/>• Versioned WebGL viewer (window.hmr API v2)<br/>• Male & female GLBs + morphs + surface packs"]
    FORK -->|"pinned commit, versions & SHA-256"| OEDB["OpenExerciseDB (this repo)<br/>• animations/rig-lock.json + cameras.json<br/>• animations/manifest.json + muscle-map.yaml<br/>• animations/clips/*.json + animations/female/*.json"]
    OEDB -->|"catalog.db + animations.json"| TL["Train Libre (Offline Mobile)<br/>• Bundled viewer + models + animations<br/>• Data-only OTA animation updates"]
    OEDB -->|"catalog.db + 3d/ + animations/"| SITE["OpenExerciseDB Explorer (GitHub Pages)<br/>• Interactive web viewer & downloads"]
    OEDB -->|"animations.zip + viewer.zip"| EXT["Third-Party Apps & Developers"]
    FORK -->|"sync_3d.sh --all"| TL
    FORK -->|"prepare_viewer.py"| SITE
```

### Responsibility boundary

| Concern | Repository | Update channel |
|---|---|---|
| Body geometry (`male`, `female`), physique morphs (`*.morphs.bin`), mannequin skin & body fat (`*.surface.bin`), WebGL viewer (`window.hmr` v2) | `rfivesix/human-muscle-rig` | App release (`sync_3d.sh --all`) / Pages rebuild |
| Exercise-to-clip mapping, male & female keyframe clips, custom setups, camera framing, muscle map, review status, OTA update packs | `OpenExerciseDB` | Catalog release (`catalog_manifest.json["animations"]` -> `animations.json`) |
| Embedded `Body3dController` abstraction, warm WebView cache, fail-closed OTA ingestion, 2D fallback | `Train Libre` | App release |

---

## 2. Versioning & Compatibility Contract

`animations/rig-lock.json` pins both the exact model checksums and the semantic capability versions shared across all three repositories:

| Key | Location | Responsibility |
|---|---|---|
| `versions.api` (`2`) | `rig-lock.json`, `window.hmr.getCapabilities()`, `AnimationPack.versions` | Public embedded viewer JS API contract |
| `versions.motion` (`2`) | `rig-lock.json`, `window.hmr.getCapabilities()`, `AnimationPack.versions` | Keyframe motion JSON schema, including swivelling pulleys |
| `versions.skeleton` (`1`) | `rig-lock.json`, `window.hmr.getCapabilities()`, `AnimationPack.versions` | Joint hierarchy contract (paired with per-body `skeleton_sha256`) |
| `versions.morph` (`1`) | `rig-lock.json`, `window.hmr.getCapabilities()`, `AnimationPack.versions` | Parametric physique morph pack (`HMRM`) |
| `versions.surface` (`1`) | `rig-lock.json`, `window.hmr.getCapabilities()`, `AnimationPack.versions` | Mannequin skin & body-fat pack (`HMS2`/`HMS1`) |
| `schema_version` (`1`) | `animations-index.json`, `animations-manifest.json` | Animation pack & manifest structure version |

Every body entry in `animations/rig-lock.json` pins SHA-256 digests for `skeleton_sha256`, `glb_meshopt_sha256`, `metadata_sha256`, `morphs_sha256`, and `surface_sha256`. Clients fail closed if any version or `skeleton_sha256` disagrees.

---

## 3. Distribution Packages & Offline Storage Budget

Body meshes, equipment props, and movement data are strictly separated — a body mesh is never duplicated per exercise:

- **Shared body models (`*.meshopt.glb`):** ~2.0 MB per sex.
- **Parametric physique morphs (`*.morphs.bin`):** ~1.2 MB per sex (`muscle`, `shoulders`, `waist`, `hips`).
- **Mannequin surface & body fat (`*.surface.bin`):** ~1.4 MB per sex.
- **Keyframe clips (`clips/*.json` & `female/*.json`):** Compact JSON (~1.4–2.3 KB compressed per exercise), solved on-device by the viewer runtime.

OpenExerciseDB builds four complementary release/Pages artifacts:

| Artifact | Produced by | Purpose |
|---|---|---|
| `catalog.db` + `catalog_manifest.json` | `build/build_db.py`, `build/build_catalog_manifest.py` | Core SQLite catalog; `catalog_manifest.json["animations"]` embeds `animations-manifest.json` |
| `animations.json` + `animations-manifest.json` | `build/distribute_animations.py` | Bounded, SHA-256-verified, data-only JSON pack (`<= 32 MiB`) for mobile OTA updates without client-side ZIP extraction |
| `animations.zip` | `build/distribute_animations.py` | Standalone archive of `animations-index.json`, `motions.pack.deflate`, `clips/` (male + female), and `setups/` |
| `viewer.zip` | `build/prepare_viewer.py` / `build/distribute_animations.py --viewer` | Self-contained offline 3D viewer (`3d/` + `animations/` + `index.html` launcher for every mapped exercise & sex) |

---

## 4. Repository Layout

```text
animations/
├── README.md                 # Quick contributor guide
├── rig-lock.json             # Pinned rig fork commit, versions, body SHA-256s & attribution
├── cameras.json              # Default camera framing (span, targetY) per setup
├── manifest.json             # Exercise ID -> clip, setup, camera override, bodies, load_model, roles_overlay
├── muscle-map.yaml           # Complete, disjoint leaf mapping: vocab/muscles.yaml <-> rig structures
├── clips/                    # Male keyframe motion JSON files (<id>-<slug>.json)
├── female/                   # Female keyframe motion JSON files (<id>-<slug>.json, body: "female")
└── setups/                   # Custom OpenExerciseDB equipment setup JSONs

schema/
├── rig-lock.schema.json
├── animation-manifest.schema.json
├── animation-clip.schema.json
└── animation-muscle-map.schema.json

build/
├── validate_animations.py    # Schema, muscle-map, joint, timing, camera & rig hash validator
├── build_animations.py       # Generates animations-index.json, clips/ (male+female) & motions.pack.deflate
├── distribute_animations.py  # Builds animations.json, animations-manifest.json, animations.zip & viewer.zip
└── prepare_viewer.py         # Reproduces viewer.zip from locked fork or local --rig (+ --smoke / --pin)
```

Core catalog files (`data/exercises/`, `data/i18n/`, `vocab/`, and `catalog.db`) remain untouched and backwards-compatible.

---

## 5. Fresh-Clone Setup & Local Preview

### Reproduce the full offline viewer & Explorer from a fresh clone

```bash
pip install -r requirements.txt

# 1. Build & validate catalog database
python3 build/validate.py --profile phase1
python3 build/build_db.py --db-out artifacts/catalog.db

# 2. Reproduce the pinned viewer + models + animations (clones fork_commit from rig-lock.json)
python3 build/prepare_viewer.py --smoke

# Or use an existing sibling human-muscle-rig checkout:
python3 build/prepare_viewer.py --rig ../human-muscle-rig --smoke

# 3. Build the static Explorer site with embedded 3D viewer
python3 build/build_explorer_site.py \
  --db artifacts/catalog.db \
  --out _site \
  --rig-bundle ../human-muscle-rig/viewer/dist
python3 -m http.server 8842 --bind 127.0.0.1 --directory _site
```

*(Note: `prepare_viewer.py` without `--rig` requires `gh`, `node`/`pnpm`, and a published fork release carrying `*.morphs.bin` and `*.surface.bin`. When `--smoke` is passed, Playwright headless Chromium verifies all male and female clips.)*

---

## 6. Adding a New Exercise Animation

New exercises using existing equipment require **zero Flutter code changes**:

1. **Author the male clip** in `animations/clips/<id>-<slug>.json` (conforming to `schema/animation-clip.schema.json`). Make sure every pose's `setup` matches the clip's `setup`, and keyframe `time` values are non-decreasing (`0 <= time <= 3600`).
2. **Author the matching female clip** in `animations/female/<id>-<slug>.json` with `"body": "female"` (motion baked/adapted for the female skeleton).
3. **Register the exercise** in `animations/manifest.json` under its immutable OpenExerciseDB exercise ID (`clip_file`, `clip_name`, `setup` or `setup_file`, `bodies: ["male", "female"]`, optional `camera: {"span": ..., "targetY": ...}`, `load_model`, `roles_overlay`, `source`, `license`, `review_status`).
4. **Validate everything locally:**
   ```bash
   python3 build/validate_animations.py --rig-dir ../human-muscle-rig
   python3 -m unittest discover -s test -p 'test_*.py'
   ```
5. **Run headless rendering smoke tests** across both `male` and `female` models:
   ```bash
   python3 build/prepare_viewer.py --rig ../human-muscle-rig --smoke
   ```
6. **Sync into Train Libre (optional local preview):**
   ```bash
   cd ../train-libre
   ./script/sync_3d.sh --animations
   ./script/sync_3d.sh --preview   # opens http://127.0.0.1:8866 without modifying assets/3d
   ```

---

## 7. Adding a New Equipment Setup

- **Custom setup inside OpenExerciseDB:** Place the prop definition JSON under `animations/setups/<name>.json`, reference it via `"setup": "<name>"` and `"setup_file": "setups/<name>.json"` in `animations/manifest.json`, and add a default camera entry under `<name>` in `animations/cameras.json` (`span` in `0.1..12`, `targetY` in `-5..5`).
- **Shared setup promoted into `human-muscle-rig`:** Add the setup in `human-muscle-rig`, rebuild/release the rig models, add the setup name to `shared_setups` in `animations/rig-lock.json`, and add default framing in `animations/cameras.json`.

---

## 8. Updating & Pinning `human-muscle-rig`

1. In `../human-muscle-rig`:
   ```bash
   git fetch upstream && git merge --ff-only upstream/main
   uv run python -m pipeline morphs
   uv run python -m pipeline.surface
   node tools/model-pack.mjs artifacts/model   # stages *.morphs.bin, *.surface.bin & SHA256SUMS.*
   pnpm check && pnpm test && pnpm viewer:build
   ```
2. Update body SHA-256 hashes (and `versions.*` if any contract changed) in `animations/rig-lock.json`, commit cleanly in `human-muscle-rig`, and verify & pin from `OpenExerciseDB`:
   ```bash
   python3 build/prepare_viewer.py --rig ../human-muscle-rig --smoke --pin
   ```
3. In `../train-libre`, update the bundled viewer + animations and verify:
   ```bash
   ./script/sync_3d.sh --all
   ./script/sync_3d.sh --verify
   ```

---

## 9. Publishing New Animation Releases

Pushing changes under `animations/**` to `main` triggers:

1. **`.github/workflows/build-and-release.yml`:** Runs unit tests, `validate.py`, `validate_animations.py`, and `distribute_animations.py`, merges `animations-manifest.json` into `catalog_manifest.json["animations"]`, and publishes `animations-manifest.json`, `animations.json`, and `animations.zip` alongside `openexercisedb.db`.
2. **`.github/workflows/deploy-explorer.yml`:** Downloads the pinned rig release (`--surface`), runs `prepare_viewer.py --rig _rig --smoke`, builds the Explorer site with `_site/3d/` and `_site/animations/`, and publishes `viewer.zip` and `animations.zip` at the root of GitHub Pages.

Compatible Train Libre installations automatically discover `catalog_manifest.json["animations"]`, verify SHA-256, version contract, skeleton hashes, and motion structure fail-closed, and persist the updated JSON pack atomically for offline use.

---

## 10. Third-Party App Usage

External apps can consume OpenExerciseDB 3D animations in two ways:

- **Drop-in WebView / iframe (`viewer.zip`):** Unpack `viewer.zip` and serve it over localhost or static hosting. Drive the viewer through the documented **`window.hmr` v2 API** (`../human-muscle-rig/docs/VIEWER_API.md`):
  - `await window.hmr.ready`
  - `window.hmr.getCapabilities()` -> `{ api: 2, motion: 2, skeleton: 1, morph: 1, surface: 1 }`
  - `await window.hmr.loadExercise("./animations/clips/475-pull-up.json", "pull_up", true)`
  - `window.hmr.setBodyComposition("athletic")`, `window.hmr.setBodyFat(14, false)`, `await window.hmr.setSurface(true)`
  - `window.hmr.setMuscleHighlights({ drives: [...], assists: [...] })`, `window.hmr.setRecoveryColors({ ... })`
  - `window.hmr.suspend(true/false)`, `window.hmr.dispose()`, `window.hmr.performanceStats()`
- **Custom renderer (`animations.zip` / `animations.json`):** Read `animations-index.json` for `rig.versions`, per-body `skeleton_sha256`, `muscle_map.leaves`, `camera`, and per-exercise male (`clip_file`) & female (`female_file`) keyframe JSONs.

---

## 11. Anatomical Contracts, Licensing & Attribution

### Muscle mapping & overlays
- `animations/muscle-map.yaml` maps every leaf node in `vocab/muscles.yaml` disjointly (`validate_animations.py` rule `A3`) to `human-muscle-rig` base structure IDs.
- Catalog `primary`/`secondary` roles (`data/exercises/<id>.yaml`) remain the source of truth for training volume and recovery; `roles_overlay` in `manifest.json` is an annotated visualization overlay with explicit `source` and `confidence`.

### Licensing
- **Build tooling, schemas & web explorer (`build/`, `schema/`, `web/`):** MIT ([`LICENSE.md`](LICENSE.md)).
- **Exercise catalog data (`data/`, `vocab/`):** CC BY-SA 4.0 ([`ATTRIBUTION.md`](ATTRIBUTION.md)).
- **`human-muscle-rig` models, setups, metadata & derived motion clips:** CC BY 4.0 (© Robin Neubauer, adapted from BodyParts3D © Database Center for Life Science, CC BY 4.0). Attribution travels inside `rig-lock.json`, `animations-index.json`, `human-muscle-rig.NOTICE.md`, and `rig-license.txt` in every published viewer bundle.

---

## 12. Troubleshooting

| Symptom | Cause & Fix |
|---|---|
| `pose or setup mismatch` in `validate_animations.py` | A pose referenced by a clip declares a different `setup` than the clip itself (or omits `setup` on the clip). Align `setup` on the clip and its keyframe poses. |
| `Missing female clip` / `Incompatible female motion` | Exercise lists `"female"` in `bodies`, but `animations/female/<clip>.json` is missing or lacks `"body": "female"`. Add the female-skeleton clip or remove `"female"` from `bodies`. |
| `sha256 ... != pinned` in `validate_animations.py --rig-dir` or `distribute_animations.py` | Local `human-muscle-rig` assets were rebuilt without updating `animations/rig-lock.json`. Refresh hashes in `rig-lock.json` and re-run `prepare_viewer.py --rig ../human-muscle-rig --smoke`. |
| `Stale viewer or animation files` in `train-libre/script/sync_3d.sh --verify` | `train-libre/assets/3d/` is behind `OpenExerciseDB` or `human-muscle-rig`. Run `./script/sync_3d.sh --animations` or `--all`. |
| `Bundle checksum mismatch` in `train-libre/script/sync_3d.sh --bundle-only` | A file inside `assets/3d/` was edited manually without regenerating `assets/3d/checksums.json`. Re-run `./script/sync_3d.sh --animations` or `--all`. |
| `exercise-smoke.mjs` fails to launch Chromium locally | Install Playwright Chromium (`pnpm exec playwright install --only-shell chromium`) or set `CHROMIUM=/path/to/chrome-headless-shell`. |
| `Animation update skipped: FormatException` in Train Libre | Remote `animations.json` failed SHA-256, size (`<= 32 MiB`), `versions`, `skeleton_sha256`, or keyframe validation; the app safely stays on its last valid/bundled pack. |
