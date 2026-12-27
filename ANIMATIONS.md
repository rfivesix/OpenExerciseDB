# 3D Exercise Animations — Architecture & Specification

Status: **Active (`schema_version: 1`)** · First 4 exercise clips validated + parametric male/female physique morph sliders ready.

This document specifies how OpenExerciseDB pairs stable catalog exercise IDs with interactive, anatomically accurate 3D animations built on [`human-muscle-rig`](https://github.com/robin38n/human-muscle-rig) — designed to run **offline-first on smartphones** (such as Train Libre) and interactively in the static OpenExerciseDB web explorer.

---

## 1. Two-Repository Architecture

`human-muscle-rig` is actively developed upstream and requires Blender, Node, pnpm, and BodyParts3D source meshes. Copying its source tree into OpenExerciseDB would break clean upstream merges and mix licensing boundaries. Instead, the system is split into two loosely coupled repositories connected by a checksum-pinned contract:

```mermaid
flowchart LR
    UP["robin38n/human-muscle-rig<br/>(Upstream)"]
    FORK["rfivesix/human-muscle-rig<br/>(Local/GitHub Fork)<br/>• Untouched male/female base GLBs<br/>• Parametric physique morph packs (*.morphs.bin)<br/>• Embed URL params & live physique sliders"]
    OEDB["OpenExerciseDB (this repo)<br/>• animations/rig-lock.json<br/>• animations/manifest.json<br/>• animations/muscle-map.yaml<br/>• animations/clips/*.json (~2 KB/clip)"]
    SITE["OpenExerciseDB Explorer (_site/)<br/>• Shared body GLB (~2 MB)<br/>• Interactive 3D viewer (/3d/)<br/>• On-demand clip JSONs"]
    APP["Train Libre (Offline Mobile)<br/>• catalog.db (4.6 MB)<br/>• Shared body GLB + props (~2.5 MB)<br/>• motions.pack.deflate (~2 MB / 1,000 clips)"]

    UP -->|"git merge upstream/main"| FORK
    FORK -->|"pinned version + skeletonSha256"| OEDB
    OEDB --> SITE
    OEDB --> APP
```

### Responsibility boundary

| Concern | Repository | Rationale |
|---|---|---|
| Body geometry (`male`, `female`), parametric physique morph packs (`*.morphs.bin`), skeletal rig, generic props, WebGL/USDZ viewer | `rfivesix/human-muscle-rig` | Keeps diffs against upstream minimal and isolates BodyParts3D CC BY 4.0 asset generation without duplicating static body models. |
| Exercise-to-clip mapping, per-exercise keyframe clips, muscle map, review status, offline motion pack, explorer integration | `OpenExerciseDB` | Binds animations to immutable exercise IDs (`SCHEMA.md §3`) without modifying `data/` or the SQLite schema. |

---

## 2. Offline Storage Budget

Body geometry, equipment props, and movement data are strictly separated — **a body mesh is never duplicated per exercise**:

- **Shared body mesh (`*.meshopt.glb`, Full 118 joints / 328 structures):** ~2.0 MB per base sex (~4.0 MB for male + female).
- **Parametric physique morph packs (`*.morphs.bin`):** ~1.2 MB per base sex (~2.4 MB total) for continuous real-time control of muscle mass (including sculpted `rectus_abdominis` separation), clavicle width, waist, and hip width across both full and lite models — replacing separate static athletic body models and eliminating ~16 MB of duplicated baked motions.
- **Shared metadata & equipment setups:** ~0.15 MB compressed metadata + ~15–50 KB per prop setup (~0.5 MB total for common gym props).
- **Per-exercise animations (keyframe motion JSON, not 30 fps baked frames):**
  - Pre-baked 30 fps `.json.deflate` frames average ~60–95 KB per clip (~65–95 MB for 1,000 exercises).
  - Compact **keyframe motion files** (joint angles + `hold` + `reach` + optional `use`/`effort`) compress with raw DEFLATE to **~1.4–2.3 KB per exercise** — roughly **1.5–2.5 MB total for 1,000 exercises** in a single `motions.pack.deflate` archive.
  - The `human-muscle-rig` runtime solver (`Rig.solve`, `Holds`, `playClip`, `Stretch`) solves frames on the fly on the device, keeping the full offline bundle (body + props + all motions) around **~5–7 MB** on top of `catalog.db`.

---

## 3. Repository Layout

```text
animations/
├── README.md                 # Quick contributor guide
├── rig-lock.json             # Pinned fork/upstream commit, release tag, body skeletonSha256 & attribution
├── manifest.json             # Versioned map: exercise_id -> clip, setup, bodies, load_model, roles_overlay, review_status
├── muscle-map.yaml           # Complete, disjoint leaf mapping: vocab/muscles.yaml <-> human-muscle-rig structures
├── clips/                    # One compact keyframe motion JSON per exercise (<id>-<slug>.json)
└── setups/                   # Custom OpenExerciseDB equipment setup JSONs (when not in rig shared_setups)

schema/
├── rig-lock.schema.json
├── animation-manifest.schema.json
├── animation-clip.schema.json
└── animation-muscle-map.schema.json

build/
├── validate_animations.py    # Structural, schema, vocabulary, and optional cross-repo rig checks
└── build_animations.py       # Generates animations-index.json + motions.pack.deflate (+ optional --rig-bundle)
```

Core catalog files (`data/exercises/`, `data/i18n/`, `vocab/`, and `artifacts/catalog.db`) remain untouched and backwards-compatible with existing Train Libre releases.

---

## 4. Anatomical & Biomechanical Contracts

### 4.1 Muscle Mapping (`animations/muscle-map.yaml`)
- Only **leaf nodes** of [`vocab/muscles.yaml`](vocab/muscles.yaml) (heads when a muscle has heads, otherwise the muscle itself) are mapped. Parent muscles and groups resolve automatically from `vocab/muscles.yaml`.
- Every `human-muscle-rig` base structure ID may appear in **at most one** leaf entry (`validate_animations.py` rule `A3`), preventing double-counting of heads and parent muscles.
- Left/right suffixes (`_r`, `_l`) are expanded at runtime from exercise `laterality` or explicit per-side entries in `roles_overlay`.
- Mapping expresses anatomical membership only — never equal contribution, activation percentage, or training volume weights.

### 4.2 Catalog Roles vs. Visualization Overlays
- **Catalog truth (`data/exercises/<id>.yaml`):** `primary` and `secondary` remain curated exercise metadata used for training volume and recovery calculations. Nothing in `animations/` modifies them automatically.
- **Animation overlay (`roles_overlay` in `manifest.json` + optional `effort` curves in clips):** Stores visual `drives`, `assists`, and `holds` with explicit `source` (`catalog_derived`, `hmr_estimate`, `opensim_so`, `emg_reviewed`, `human_curated`) and `confidence` (`low`, `medium`, `high`).
- `human-muscle-rig` computes **stretch** geometrically in runtime/pipeline, while its example `use`/`effort` values are external inverse-dynamics/static-optimization estimates (see upstream ADR 11). Any visualization using estimated intensities must display its provenance and never present estimates as measured EMG or training prescriptions.

### 4.3 Separation of Body Shape, Kinematics, Props, and Load Model
1. **Visual body shape** (`male`, `female`, plus parametric physique morph axes `muscle`, `shoulders`, `waist`, `hips` — and future `skin` / body-fat layers — in the rig fork) is decoupled from strength and segment-mass mechanics.
2. **Kinematics** (`animations/clips/*.json`) encode joint angles, contacts (`hold`), reach, and timing.
3. **Visual equipment** (`setup` / `setup_file`) defines rendered 3D geometry.
4. **External load model** (`load_model` in `manifest.json`: `bodyweight`, `gravity_external`, `cable`, `guided_machine`, `band`, optional `attachment` & `reference_mass_kg`) captures force-line semantics separately from visual props, because the same joint trajectory under a dumbbell, cable, or cam machine produces different joint-torque profiles.

---

## 5. Licensing & Attribution

- Tooling (`build/validate_animations.py`, `build/build_animations.py`, `schema/animation-*.json`, `web/`) is **MIT** (see [`LICENSE.md`](LICENSE.md)).
- `human-muscle-rig` generated models, setups, metadata, and derived clips are **CC BY 4.0** (© Robin Neubauer, adapted from BodyParts3D © Database Center for Life Science, CC BY 4.0).
- Attribution metadata travels inside `animations/rig-lock.json`, `animations-index.json`, and every published viewer bundle (`human-muscle-rig.NOTICE.md`), kept cleanly distinct from OpenExerciseDB's `CC BY-SA 4.0` exercise catalog data.

---

## 6. Local Developer Workflow

### Keep the local rig fork up to date
```bash
git -C ../human-muscle-rig fetch upstream
git -C ../human-muscle-rig merge --ff-only upstream/main
```

### Validate the animation sidecar
```bash
python3 build/validate_animations.py
# Optional cross-check of muscle-map.yaml against the local human-muscle-rig checkout:
python3 build/validate_animations.py --rig-dir ../human-muscle-rig
```

### Build viewer & morph packs in the local rig fork
```bash
cd ../human-muscle-rig
node tools/last-release.mjs --repo robin38n/human-muscle-rig --tag v1.2.0
uv run python -m pipeline morphs        # builds dist*/human-muscle-rig*.morphs.bin + build/SHA256SUMS.morphs
pnpm viewer:build                       # bundles GLBs + *.morphs.bin into viewer/dist/
```
*(See `../human-muscle-rig/docs/PHYSIQUE_MORPHS.md` for full reproduction and GitHub Release publishing details. `.github/workflows/deploy-explorer.yml` builds and bundles `_rig/viewer/dist` into `_site/3d/` automatically using `animations/rig-lock.json`.)*

### Build offline animation artifacts & static explorer
```bash
python3 build/build_animations.py --out artifacts/animations
python3 build/build_explorer_site.py --db artifacts/catalog.db --out _site
# Once a viewer+model bundle is built in ../human-muscle-rig:
python3 build/build_explorer_site.py --db artifacts/catalog.db --out _site --rig-bundle ../human-muscle-rig/viewer/dist
```

### Run all tests
```bash
python3 build/validate.py
python3 build/validate_animations.py
python3 -m unittest discover -s test -p 'test_*.py'
```
