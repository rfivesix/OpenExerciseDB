#!/usr/bin/env python3
"""Tests for the 3D animation sidecar validator and offline pack builder."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from oedb import yamlio
from oedb.paths import ANIMATIONS_DIR

validate_animations_mod = support.load_script("build/validate_animations.py")
build_animations_mod = support.load_script("build/build_animations.py")

MINIMAL_EXERCISE = {
    "id": "475",
    "slug": "pull-ups",
    "status": "active",
    "muscles": [{"id": "latissimus_dorsi", "role": "primary"}],
    "upstream": {"source": "wger", "license": "CC-BY-SA-4.0"},
}

MINIMAL_CLIP = {
    "poses": {
        "hang": {"angles": {"upper_arm": {"flexion": 165}}},
        "top": {"angles": {"upper_arm": {"flexion": 25}, "forearm": {"flexion": 130}}},
    },
    "clips": {
        "pull_up": {
            "setup": "pullup_bar",
            "loop": True,
            "keys": [
                {"time": 0.0, "pose": "hang"},
                {"time": 1.5, "pose": "top"},
                {"time": 3.0, "pose": "hang"},
            ],
        }
    },
}


class AnimationsSidecarTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.anim_dir = self.root / "animations"
        self.ex_dir = self.root / "exercises"
        self.i18n_dir = self.root / "i18n"
        shutil.copytree(ANIMATIONS_DIR, self.anim_dir)
        # Start each fixture test from an empty manifest so tests stay independent of catalog clip count.
        manifest_path = self.anim_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["exercises"] = {}
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        self.ex_dir.mkdir(parents=True)
        self.i18n_dir.mkdir(parents=True)
        yamlio.write(self.ex_dir / "475.yaml", MINIMAL_EXERCISE)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_manifest_entry(self, exercise_id: str = "475", **overrides) -> None:
        manifest_path = self.anim_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entry = {
            "clip_file": "clips/475-pull-up.json",
            "clip_name": "pull_up",
            "setup": "pullup_bar",
            "bodies": ["male"],
            "source": "human-muscle-rig",
            "license": "CC-BY-4.0",
            "review_status": "draft",
            **overrides,
        }
        manifest["exercises"][exercise_id] = entry
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    def _write_clip(self, rel: str = "clips/475-pull-up.json", payload: dict | None = None) -> None:
        clip_path = self.anim_dir / rel
        clip_path.parent.mkdir(parents=True, exist_ok=True)
        clip_path.write_text(json.dumps(payload or MINIMAL_CLIP, indent=2), encoding="utf-8")

    def test_repository_animations_scaffold_is_valid(self) -> None:
        report = validate_animations_mod.validate_animations()
        self.assertEqual([], report.errors, f"Unexpected errors: {report.errors}")
        self.assertGreater(report.stats["mapped_leaves"], 40)

    def test_valid_clip_and_pack_roundtrip(self) -> None:
        self._write_clip()
        self._write_manifest_entry()

        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertEqual([], report.errors, f"Unexpected errors: {report.errors}")

        out_dir = self.root / "out"
        index = build_animations_mod.build_animations(
            animations_dir=self.anim_dir,
            output_dir=out_dir,
        )
        self.assertEqual(1, index["pack"]["clip_count"])
        self.assertIn("475", index["exercises"])
        self.assertTrue((out_dir / "clips" / "475-pull-up.json").is_file())

        pack_bytes = (out_dir / "motions.pack.deflate").read_bytes()
        self.assertEqual(index["pack"]["sha256"], build_animations_mod.sha256_bytes(pack_bytes))
        decoded = json.loads(build_animations_mod.inflate_raw(pack_bytes).decode("utf-8"))
        self.assertIn("475", decoded["clips"])
        self.assertEqual(MINIMAL_CLIP, decoded["clips"]["475"])

    def test_empty_pack_builds_cleanly(self) -> None:
        out_dir = self.root / "out-empty"
        index = build_animations_mod.build_animations(
            animations_dir=self.anim_dir,
            output_dir=out_dir,
        )
        self.assertEqual(0, index["pack"]["clip_count"])
        self.assertFalse(index["viewer"]["bundled"])
        self.assertTrue((out_dir / "animations-index.json").is_file())
        self.assertTrue((out_dir / "motions.pack.deflate").is_file())

    def test_rejects_unknown_exercise_id(self) -> None:
        self._write_clip()
        self._write_manifest_entry(exercise_id="999999")
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any(f.rule == "A4" and "999999" in f.message for f in report.errors))

    def test_rejects_unpinned_body(self) -> None:
        self._write_clip()
        self._write_manifest_entry(bodies=["athletic"])
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any(f.rule == "A4" and "athletic" in f.message for f in report.errors))

    def test_rejects_missing_clip_file(self) -> None:
        self._write_manifest_entry(clip_file="clips/missing.json")
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any(f.rule == "A4" and "missing.json" in f.message for f in report.errors))

    def test_rejects_role_overlap_in_overlay(self) -> None:
        self._write_clip()
        self._write_manifest_entry(
            roles_overlay={
                "source": "hmr_estimate",
                "confidence": "medium",
                "drives": {"latissimus_dorsi": 1.0},
                "assists": {"latissimus_dorsi": 0.5},
            }
        )
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any(f.rule == "A4" and "latissimus_dorsi" in f.message for f in report.errors))

    def test_rejects_duplicate_rig_structure_in_muscle_map(self) -> None:
        map_path = self.anim_dir / "muscle-map.yaml"
        data = yamlio.read(map_path)
        data["leaves"]["teres_major"]["rig_structures"].append("latissimus_dorsi")
        yamlio.write(map_path, data)
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any(f.rule == "A3" and "latissimus_dorsi" in f.message for f in report.errors))

    def test_detects_mismatched_morph_pack_checksum_when_rig_dir_given(self) -> None:
        rig_dir = Path(self.tmp.name) / "fake_rig"
        (rig_dir / "catalog").mkdir(parents=True)
        # Minimal valid structures.yaml matching muscle-map.yaml leaves
        map_data = yamlio.read(self.anim_dir / "muscle-map.yaml")
        all_structs = sorted(
            {sid for leaf in map_data["leaves"].values() for sid in leaf["rig_structures"]}
        )
        yamlio.write(
            rig_dir / "catalog" / "structures.yaml",
            {"structures": [{"id": sid, "layer": "muscles"} for sid in all_structs]},
        )
        (rig_dir / "dist").mkdir(parents=True)
        (rig_dir / "dist" / "human-muscle-rig.morphs.bin").write_bytes(b"corrupted-morph-bytes")

        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
            rig_dir=rig_dir,
        )
        self.assertTrue(any(f.rule == "A2" and "morphs.bin" in f.message for f in report.errors))

    def test_build_animations_bundles_morph_packs_from_rig_bundle(self) -> None:
        rig_bundle = Path(self.tmp.name) / "viewer_dist"
        (rig_bundle / "model").mkdir(parents=True)
        (rig_bundle / "index.html").write_text("<html></html>", encoding="utf-8")
        (rig_bundle / "model" / "human-muscle-rig.morphs.bin").write_bytes(b"HMRM-test")
        (rig_bundle / "model" / "human-muscle-rig.female.morphs.bin").write_bytes(b"HMRM-female")

        out_anim = Path(self.tmp.name) / "site" / "animations"
        out_viewer = Path(self.tmp.name) / "site" / "3d"
        build_animations_mod.build_animations(
            animations_dir=self.anim_dir,
            output_dir=out_anim,
            rig_bundle=rig_bundle,
            viewer_out=out_viewer,
        )
        self.assertTrue((out_viewer / "model" / "human-muscle-rig.morphs.bin").is_file())
        self.assertTrue((out_viewer / "model" / "human-muscle-rig.female.morphs.bin").is_file())


if __name__ == "__main__":
    unittest.main()
