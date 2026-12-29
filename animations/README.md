# `animations/` — 3D Exercise Animation Sidecar

This directory stores the versioned mapping, camera framing, and compact male & female keyframe motion sources that connect OpenExerciseDB exercises to [`human-muscle-rig`](https://github.com/rfivesix/human-muscle-rig).

See [`ANIMATIONS.md`](../ANIMATIONS.md) for the complete 3-repo architecture, versioning contract, fresh-clone setup, third-party API guide, licensing rules, and troubleshooting.

## Files

- `rig-lock.json` — Pinned `human-muscle-rig` fork/upstream commit, capability `versions` (`api`, `motion`, `skeleton`, `morph`, `surface`), per-body SHA-256 hashes (`skeleton`, `glb_meshopt`, `metadata`, `morphs`, `surface`), and CC BY 4.0 attribution.
- `cameras.json` — Default camera framing (`span`, `targetY`) keyed by equipment setup (overridable per exercise in `manifest.json`).
- `manifest.json` — Maps stable OpenExerciseDB exercise IDs to clip files, setups, optional camera overrides, supported bodies, load models, muscle role overlays, and review status.
- `muscle-map.yaml` — Disjoint leaf mapping from `vocab/muscles.yaml` to `human-muscle-rig` base structure IDs.
- `clips/` — Male keyframe motion JSON files (`<id>-<slug>.json`).
- `female/` — Female keyframe motion JSON files (`<id>-<slug>.json`, `"body": "female"`).
- `setups/` — Custom OpenExerciseDB prop setup files not shipped in the rig's `shared_setups`.

## Gym equipment configuration

`gym-preview.html` has controls for the number of barbell plates per side, the
number of selected cable-stack plates, and dumbbell head diameter and length.
Those controls affect the preview only. They do not change the stored clips or
the physical load metadata.

To change the default appearance in the source files, run

```bash
python3 build/configure_gym_equipment.py --barbell-plates 3 --stack-plates 6 \
  --dumbbell-radius 0.105 --dumbbell-length 0.095
```

The dimensions are in metres. The command synchronizes the reusable setup files
with the copies embedded in both bodies' clips. Rebuild the viewer bundle and
the consuming app after changing these defaults.

Motion format 2 adds an optional `fixedGrip` flag on a clip and a `pulley`
description on a cable. `fixedGrip` keeps the distance between the palm anchors
at its starting value while leaving the bar path animated. A pulley's `wheel`,
`radius`, and `feed` identify the swivelling wheel and its incoming cable. Older
viewers must not be sent these clips as compatible format-1 updates.

## Validate, Package & Smoke-Test

```bash
# Structural, schema, timing, camera, muscle-map & rig-hash validation
python3 build/validate_animations.py --rig-dir ../human-muscle-rig

# Build offline animations-index.json + motions.pack.deflate + clips
python3 build/build_animations.py --out artifacts/animations

# Package animations.json, animations-manifest.json & animations.zip
python3 build/distribute_animations.py --out artifacts

# Build standalone viewer.zip and run Playwright smoke tests across all male & female clips
python3 build/prepare_viewer.py --rig ../human-muscle-rig --smoke
```
