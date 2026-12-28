#!/usr/bin/env python3
"""Build compact offline animation artifacts from `animations/`.

Produces two complementary outputs from the same text source-of-truth:
  1. `animations-index.json` — lightweight lookup table consumed by the static
     OpenExerciseDB web explorer and mobile apps (rig lock metadata, muscle map,
     per-exercise metadata, SHA-256 digests, and pack reference).
  2. `motions.pack.deflate` — single raw-DEFLATE archive of all keyframe clip
     JSON files (~1.5-2.5 KB per exercise, ~2 MB for 1,000 exercises) for
     offline-first mobile clients such as Train Libre.
  3. `clips/*.json` — individual clip files for on-demand loading in the web
     explorer.

Optionally copies a prebuilt human-muscle-rig viewer/model bundle (`--rig-bundle`)
into `<out>/viewer/` (or `--viewer-out`) so the explorer can render interactive
3D exercises without external network requests.

Usage:
    python3 build/build_animations.py --out artifacts/animations
    python3 build/build_animations.py --out _site/animations --rig-bundle ../human-muscle-rig/viewer/dist
"""
from __future__ import annotations

import argparse
import re
import hashlib
import json
import shutil
import sys
import zlib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from oedb import yamlio  # noqa: E402
from oedb.paths import ANIMATIONS_DIR, ARTIFACTS_DIR  # noqa: E402

DEFAULT_OUTPUT = ARTIFACTS_DIR / "animations"


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def deflate_raw(payload: bytes) -> bytes:
    """Compress payload with raw DEFLATE (RFC 1951, wbits=-15) for web/iOS/Android."""
    compressor = zlib.compressobj(level=9, method=zlib.DEFLATED, wbits=-15)
    return compressor.compress(payload) + compressor.flush()


def inflate_raw(payload: bytes) -> bytes:
    return zlib.decompress(payload, -15)


def build_animations(
    animations_dir: Path = ANIMATIONS_DIR,
    output_dir: Path = DEFAULT_OUTPUT,
    rig_bundle: Path | None = None,
    viewer_out: Path | None = None,
) -> dict[str, Any]:
    rig_lock = json.loads((animations_dir / "rig-lock.json").read_text(encoding="utf-8"))
    manifest = json.loads((animations_dir / "manifest.json").read_text(encoding="utf-8"))
    muscle_map = yamlio.read(animations_dir / "muscle-map.yaml")

    output_dir.mkdir(parents=True, exist_ok=True)
    clips_out = output_dir / "clips"
    if clips_out.exists():
        shutil.rmtree(clips_out)
    clips_out.mkdir(parents=True, exist_ok=True)

    cameras_path = animations_dir / "cameras.json"
    cameras = json.loads(cameras_path.read_text()) if cameras_path.exists() else {}
    female_clips = {}
    packed_clips: dict[str, Any] = {}
    index_exercises: dict[str, Any] = {}
    total_raw_bytes = 0

    for exercise_id, entry in sorted((manifest.get("exercises") or {}).items()):
        clip_rel = entry["clip_file"]
        if not re.fullmatch(r"clips/[a-zA-Z0-9_-]+[.]json", clip_rel):
            raise ValueError(f"Invalid clip path {clip_rel}")
        clip_src = animations_dir / clip_rel
        clip_obj = json.loads(clip_src.read_text(encoding="utf-8"))
        minified = json.dumps(clip_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        total_raw_bytes += len(minified)

        clip_dest = output_dir / clip_rel
        clip_dest.parent.mkdir(parents=True, exist_ok=True)
        clip_dest.write_bytes(minified)

        entry = dict(entry)
        variant = animations_dir / "female" / clip_src.name
        if "female" in entry.get("bodies", []):
            if variant.is_file():
                female = json.loads(variant.read_text(encoding="utf-8"))
                if female.get("body") != "female" or entry["clip_name"] not in female["clips"]:
                    raise ValueError(f"Incompatible female motion {variant}")
                female_clips[exercise_id] = female
                name = "clips/female-" + clip_src.name
                raw = json.dumps(female, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                (output_dir / name).write_bytes(raw)
                entry["female_file"] = name
                entry["female_sha256"] = sha256_bytes(raw)
            elif (animations_dir / "female").is_dir():
                raise ValueError(f"Missing female motion {variant}")
        packed_clips[exercise_id] = clip_obj
        index_exercises[exercise_id] = {
            "camera": cameras.get(entry.get("setup"), cameras.get("default")),
            **entry,
            "clip_bytes": len(minified),
            "clip_sha256": sha256_bytes(minified),
        }

    pack_payload = json.dumps(
        {
            "schema_version": 1,
            "rig_release": rig_lock["release_tag"],
            "upstream_commit": rig_lock["upstream_commit"],
            "clips": packed_clips,
            "female": female_clips,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    pack_compressed = deflate_raw(pack_payload)
    pack_path = output_dir / "motions.pack.deflate"
    pack_path.write_bytes(pack_compressed)

    viewer_present = False
    if rig_bundle is not None:
        bundle_src = rig_bundle.resolve()
        if not bundle_src.is_dir():
            raise SystemExit(f"Rig bundle directory not found: {bundle_src}")
        target = (viewer_out or (output_dir / "viewer")).resolve()
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(bundle_src, target)
        viewer_present = (target / "index.html").is_file()

    index = {
        "schema_version": 1,
        "rig": {
            "versions": rig_lock.get("versions", {}),
            "fork_commit": rig_lock.get("fork_commit"),
            "name": rig_lock["rig_name"],
            "upstream_repo": rig_lock["upstream_repo"],
            "fork_repo": rig_lock["fork_repo"],
            "release_tag": rig_lock["release_tag"],
            "upstream_commit": rig_lock["upstream_commit"],
            "assets_license": rig_lock["assets_license"],
            "attribution": rig_lock["attribution"],
            "default_body": rig_lock["default_body"],
            "bodies": rig_lock["bodies"],
            "shared_setups": rig_lock["shared_setups"],
        },
        "viewer": {
            "bundled": viewer_present,
            "entry": "3d/index.html" if viewer_present else None,
        },
        "pack": {
            "file": "motions.pack.deflate",
            "encoding": "deflate-raw",
            "clip_count": len(packed_clips),
            "raw_bytes": total_raw_bytes,
            "pack_bytes": len(pack_compressed),
            "sha256": sha256_bytes(pack_compressed),
        },
        "muscle_map": {
            "version": muscle_map["version"],
            "leaves": {
                leaf_id: entry["rig_structures"]
                for leaf_id, entry in sorted((muscle_map.get("leaves") or {}).items())
            },
        },
        "exercises": index_exercises,
    }

    (output_dir / "animations-index.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return index


def main() -> int:
    parser = argparse.ArgumentParser(description="Build compact offline animation bundle")
    parser.add_argument(
        "--animations-dir",
        type=Path,
        default=ANIMATIONS_DIR,
        help="Animation source directory (default: animations/)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output directory (default: artifacts/animations)",
    )
    parser.add_argument(
        "--rig-bundle",
        type=Path,
        default=None,
        help="Optional prebuilt human-muscle-rig viewer+model bundle to copy into output",
    )
    parser.add_argument(
        "--viewer-out",
        type=Path,
        default=None,
        help="Optional target directory for --rig-bundle (default: <out>/viewer)",
    )
    args = parser.parse_args()

    index = build_animations(
        animations_dir=args.animations_dir,
        output_dir=args.out,
        rig_bundle=args.rig_bundle,
        viewer_out=args.viewer_out,
    )
    pack = index["pack"]
    print(
        f"Wrote {args.out} ({pack['clip_count']} clip(s), "
        f"pack={pack['pack_bytes']} B deflate-raw, viewer_bundled={index['viewer']['bundled']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
