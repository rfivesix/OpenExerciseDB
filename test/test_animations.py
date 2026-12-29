#!/usr/bin/env python3
"""Tests for the 3D animation sidecar validator and offline pack builder."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import support
from oedb import yamlio
from oedb.paths import ANIMATIONS_DIR, ROOT

validate_animations_mod = support.load_script("build/validate_animations.py")
build_animations_mod = support.load_script("build/build_animations.py")
distribute_animations_mod = support.load_script("build/distribute_animations.py")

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

    def test_rejects_pose_without_clip_setup(self):
        motion = json.loads(json.dumps(MINIMAL_CLIP))
        for pose in motion["poses"].values():
            pose["setup"] = "wall"
        self._write_clip(payload=motion)
        self._write_manifest_entry()
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir, exercises_dir=self.ex_dir, i18n_dir=self.i18n_dir)
        self.assertTrue(any("setup mismatch" in e.message for e in report.errors))

    def test_female_motion_is_packed_with_matching_body(self):
        dest = self.root / "all"
        index = build_animations_mod.build_animations(output_dir=dest)
        for eid, entry in index["exercises"].items():
            if "female" in entry["bodies"]:
                content = (dest / entry["female_file"]).read_bytes()
                self.assertEqual(entry["female_sha256"], build_animations_mod.sha256_bytes(content))
                self.assertEqual("female", json.loads(content)["body"])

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

    def test_schemas_have_no_duplicate_json_keys(self) -> None:
        def no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
            result: dict[str, object] = {}
            for key, value in pairs:
                self.assertNotIn(key, result, f"Duplicate JSON key {key!r}")
                result[key] = value
            return result

        for schema_file in sorted((ROOT / "schema").glob("*.json")):
            with self.subTest(schema=schema_file.name):
                json.loads(schema_file.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)

    def test_rejects_non_monotonic_keyframe_times(self) -> None:
        bad = json.loads(json.dumps(MINIMAL_CLIP))
        bad["clips"]["pull_up"]["keys"] = [
            {"time": 0.0, "pose": "hang"},
            {"time": 2.0, "pose": "top"},
            {"time": 1.0, "pose": "hang"},
        ]
        self._write_clip(payload=bad)
        self._write_manifest_entry()
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any("non-monotonic" in e.message for e in report.errors))

    def test_rejects_invalid_cameras_json(self) -> None:
        cameras_path = self.anim_dir / "cameras.json"
        cameras_path.write_text(json.dumps({"default": {"span": 99.0, "targetY": 0.9}}), encoding="utf-8")
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any(f.rule == "A2" and "span" in f.message for f in report.errors))

    def test_per_exercise_camera_overrides_default_camera(self) -> None:
        self._write_clip()
        self._write_manifest_entry(camera={"span": 4.2, "targetY": 1.4})
        out_dir = self.root / "out-cam"
        index = build_animations_mod.build_animations(animations_dir=self.anim_dir, output_dir=out_dir)
        self.assertEqual({"span": 4.2, "targetY": 1.4}, index["exercises"]["475"]["camera"])

    def test_rejects_unknown_joint_and_surface_mismatch_with_rig_dir(self) -> None:
        rig_dir = self.root / "fake_rig_full"
        (rig_dir / "catalog").mkdir(parents=True)
        map_data = yamlio.read(self.anim_dir / "muscle-map.yaml")
        all_structs = sorted({sid for leaf in map_data["leaves"].values() for sid in leaf["rig_structures"]})
        yamlio.write(
            rig_dir / "catalog" / "structures.yaml",
            {"structures": [{"id": sid, "layer": "muscles"} for sid in all_structs]},
        )
        rig_lock = json.loads((self.anim_dir / "rig-lock.json").read_text(encoding="utf-8"))
        male_spec = rig_lock["bodies"]["male"]
        (rig_dir / "dist").mkdir(parents=True)
        (rig_dir / "dist" / male_spec["surface"]).write_bytes(b"wrong-surface")
        meta = {
            "compatibility": {"skeletonSha256": "0" * 64},
            "joints": [{"name": "upper_arm"}],
        }
        (rig_dir / "dist" / male_spec["metadata"]).write_text(json.dumps(meta), encoding="utf-8")
        self._write_clip()
        self._write_manifest_entry()
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
            rig_dir=rig_dir,
        )
        messages = [e.message for e in report.errors]
        self.assertTrue(any("surface" in m for m in messages), messages)
        self.assertTrue(any("skeletonSha256" in m for m in messages), messages)
        self.assertTrue(any("unknown rig joint" in m and "forearm" in m for m in messages), messages)

    def test_distribute_animations_packages_data_and_verifies_viewer(self) -> None:
        out_dir = self.root / "dist-out"
        distribute_animations_mod.package(out_dir)
        manifest = json.loads((out_dir / "animations-manifest.json").read_text(encoding="utf-8"))
        payload = (out_dir / "animations.json").read_bytes()
        self.assertEqual(1, manifest["schema_version"])
        self.assertEqual(len(payload), manifest["bytes"])
        self.assertEqual(hashlib.sha256(payload).hexdigest(), manifest["sha256"])
        decoded = json.loads(payload.decode("utf-8"))
        self.assertEqual(manifest["count"], len(decoded["clips"]))
        self.assertEqual(manifest["count"], len(decoded["female"]))
        with ZipFile(out_dir / "animations.zip") as zf:
            names = set(zf.namelist())
            self.assertIn("animations-index.json", names)
            self.assertIn("motions.pack.deflate", names)
            self.assertIn("clips/475-pull-up.json", names)
            self.assertIn("clips/female-475-pull-up.json", names)

        # Verify standalone viewer.zip packaging and tamper rejection against a fixture viewer
        self._write_clip()
        self._write_manifest_entry()
        rig_lock_path = self.anim_dir / "rig-lock.json"
        rig_lock = json.loads(rig_lock_path.read_text(encoding="utf-8"))
        rig_lock["bodies"] = {"male": dict(rig_lock["bodies"]["male"])}
        viewer_dir = self.root / "fixture_viewer"
        model_dir = viewer_dir / "model"
        model_dir.mkdir(parents=True)
        (viewer_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        male = rig_lock["bodies"]["male"]
        meta_bytes = json.dumps(
            {
                "compatibility": {"skeletonSha256": male["skeleton_sha256"]},
                "joints": [{"name": "upper_arm"}, {"name": "forearm"}],
            }
        ).encode("utf-8")
        for key, raw in (
            ("morphs", b"morphs-fixture"),
            ("surface", b"surface-fixture"),
            ("glb_meshopt", b"glb-fixture"),
            ("metadata", meta_bytes),
        ):
            (model_dir / male[key]).write_bytes(raw)
            male[f"{key}_sha256"] = hashlib.sha256(raw).hexdigest()
        rig_lock_path.write_text(json.dumps(rig_lock, indent=2), encoding="utf-8")

        pkg_out = self.root / "pkg-viewer"
        distribute_animations_mod.package(pkg_out, viewer=viewer_dir, animations_dir=self.anim_dir)
        self.assertTrue((pkg_out / "viewer.zip").is_file())
        with ZipFile(pkg_out / "viewer.zip") as zf:
            names = set(zf.namelist())
            self.assertIn("index.html", names)
            self.assertIn("3d/index.html", names)
            self.assertIn("animations/animations-index.json", names)

        # Corrupting surface pack must fail verification
        (model_dir / male["surface"]).write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            distribute_animations_mod.package(pkg_out, viewer=viewer_dir, animations_dir=self.anim_dir)

    def test_gym_equipment_setups_and_showcase_clips_are_valid(self) -> None:
        expected_setups = {
            "flat_bench",
            "dumbbells_pair",
            "upright_bench_db",
            "incline_bench_db",
            "incline_bench_bb",
            "barbell_deadlift",
            "cable_tower_high_bar",
            "dual_cable_crossover",
        }
        cameras = json.loads((ANIMATIONS_DIR / "cameras.json").read_text(encoding="utf-8"))
        for name in expected_setups:
            setup_path = ANIMATIONS_DIR / "setups" / f"{name}.json"
            self.assertTrue(setup_path.is_file(), f"Missing reusable setup {name}")
            doc = json.loads(setup_path.read_text(encoding="utf-8"))
            self.assertIn(name, doc)
            self.assertGreater(len(doc[name]["props"]), 0)
            self.assertIn(name, cameras)

        manifest = json.loads((ANIMATIONS_DIR / "manifest.json").read_text(encoding="utf-8"))
        showcase_ids = ("567", "1567", "660", "537", "538", "237", "184")
        for eid in showcase_ids:
            self.assertIn(eid, manifest["exercises"])
            entry = manifest["exercises"][eid]
            self.assertEqual(["male", "female"], entry["bodies"])
            self.assertTrue((ANIMATIONS_DIR / entry["setup_file"]).is_file())
            male = json.loads((ANIMATIONS_DIR / entry["clip_file"]).read_text(encoding="utf-8"))
            female = json.loads((ANIMATIONS_DIR / "female" / Path(entry["clip_file"]).name).read_text(encoding="utf-8"))
            self.assertIn(entry["setup"], male.get("setups", {}))
            self.assertIn(entry["setup"], female.get("setups", {}))
            self.assertEqual("female", female.get("body"))

    def test_rejects_setup_file_with_unknown_slide_cable(self) -> None:
        bad_setup = {
            "bad_cable": {
                "props": [
                    {
                        "id": "stack",
                        "kind": "box",
                        "at": [0, 0.5, 1.0],
                        "size": [0.3, 0.2, 0.1],
                        "slide": {"cable": "missing_cable", "rest": 0.5},
                    }
                ]
            }
        }
        setup_path = self.anim_dir / "setups" / "bad_cable.json"
        setup_path.parent.mkdir(parents=True, exist_ok=True)
        setup_path.write_text(json.dumps(bad_setup), encoding="utf-8")
        clip = json.loads(json.dumps(MINIMAL_CLIP))
        clip["clips"]["pull_up"]["setup"] = "bad_cable"
        self._write_clip(payload=clip)
        self._write_manifest_entry(setup="bad_cable", setup_file="setups/bad_cable.json")
        report = validate_animations_mod.validate_animations(
            animations_dir=self.anim_dir,
            exercises_dir=self.ex_dir,
            i18n_dir=self.i18n_dir,
        )
        self.assertTrue(any("missing_cable" in e.message for e in report.errors), report.errors)


if __name__ == "__main__":
    unittest.main()
