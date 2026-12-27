# `animations/` — 3D Exercise Animation Sidecar

This directory stores the versioned mapping and compact keyframe motion sources that connect OpenExerciseDB exercises to [`human-muscle-rig`](https://github.com/rfivesix/human-muscle-rig).

See [`ANIMATIONS.md`](../ANIMATIONS.md) for the complete architecture, storage budget, biomechanical contracts, and licensing rules.

## Files

- `rig-lock.json` — Pinned `human-muscle-rig` fork/upstream commit, release tag, body `skeleton_sha256` hashes, and CC BY 4.0 attribution.
- `manifest.json` — Maps stable OpenExerciseDB exercise IDs to clip files, setups, supported bodies, optional load models, muscle role overlays, and review status.
- `muscle-map.yaml` — Disjoint leaf mapping from `vocab/muscles.yaml` to `human-muscle-rig` base structure IDs.
- `clips/` — Per-exercise keyframe motion JSON files (`<id>-<slug>.json`), packed into `motions.pack.deflate` for offline mobile apps.
- `setups/` — Custom OpenExerciseDB prop setup files not shipped in the rig's `shared_setups`.

## Validate & Build

```bash
python3 build/validate_animations.py --rig-dir ../human-muscle-rig
python3 build/build_animations.py --out artifacts/animations
```
