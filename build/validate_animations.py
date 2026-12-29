#!/usr/bin/env python3
"""Validates the 3D animation sidecar under `animations/`.

This validator is intentionally decoupled from `build/validate.py` so the core
exercise catalog and SQLite contract remain completely independent until
animations are promoted into releases.

Checks performed:
  A1  JSON Schema validation of rig-lock.json, manifest.json, muscle-map.yaml,
      and every referenced clip file under animations/clips/.
  A2  rig-lock.json internal consistency (default_body exists in bodies).
  A3  muscle-map.yaml completeness and disjointness:
        - every key is a valid leaf node in vocab/muscles.yaml;
        - every leaf node in vocab/muscles.yaml is mapped;
        - no human-muscle-rig structure base ID is claimed by two OEDB leaves;
        - when --rig-dir is given, every rig structure exists in
          <rig-dir>/catalog/structures.yaml (layer: muscles).
  A4  manifest.json referential integrity:
        - every exercise ID exists in data/exercises/ (error on unknown/merged,
          warning on deprecated);
        - every referenced body exists in rig-lock.json;
        - every referenced clip_file exists and defines clip_name;
        - every referenced setup_file exists, or setup is known in rig-lock.json;
        - roles_overlay does not assign the same structure to multiple roles.

Usage:
    python3 build/validate_animations.py
    python3 build/validate_animations.py --rig-dir ../human-muscle-rig
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from oedb import dataset as dataset_mod  # noqa: E402
from oedb import yamlio  # noqa: E402
from oedb.paths import (  # noqa: E402
    ANIMATION_CLIP_SCHEMA,
    ANIMATION_MANIFEST_SCHEMA,
    ANIMATION_MUSCLE_MAP_SCHEMA,
    ANIMATIONS_DIR,
    EXERCISES_DIR,
    I18N_DIR,
    RIG_LOCK_SCHEMA,
    ROOT,
)
from oedb.vocab import Vocabularies  # noqa: E402

ERROR = "error"
WARNING = "warning"
ROLE_KEYS = ("drives", "assists", "holds")


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    location: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "location": self.location,
        }


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    def add(
        self,
        rule: str,
        severity: str,
        message: str,
        location: str | None = None,
    ) -> None:
        self.findings.append(Finding(rule, severity, message, location))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == WARNING]


def _relative(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _load_json(path: Path, report: Report, rule: str = "A1") -> dict[str, Any] | None:
    if not path.is_file():
        report.add(rule, ERROR, f"Missing required file: {path.name}", _relative(path))
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.add(rule, ERROR, f"Invalid JSON: {exc}", _relative(path))
        return None
    if not isinstance(data, dict):
        report.add(rule, ERROR, "Expected top-level JSON object", _relative(path))
        return None
    return data


def _validate_schema(
    data: Any, schema_path: Path, location: str, report: Report, rule: str = "A1"
) -> None:
    try:
        import jsonschema
    except ImportError:
        report.add(rule, WARNING, "jsonschema not installed; skipping schema check", location)
        return
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    for error in validator.iter_errors(data):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        report.add(rule, ERROR, f"{where}: {error.message}", location)


def _oedb_leaf_muscles(vocab: Vocabularies) -> set[str]:
    """Return every leaf node ID in vocab/muscles.yaml (heads, or muscles without heads)."""
    muscles = vocab.muscles
    leaves: set[str] = set()
    for node_id, node in muscles.nodes.items():
        if node.level == "group":
            continue
        has_children = any(other.parent_id == node_id for other in muscles.nodes.values())
        if not has_children:
            leaves.add(node_id)
    return leaves


def _find_rig_body_file(rig_dir: Path, body_id: str, filename: str) -> Path | None:
    dist_name = "dist" if body_id == "male" else f"dist-{body_id}"
    for candidate in (
        rig_dir / dist_name / filename,
        rig_dir / "viewer" / "dist" / "model" / filename,
    ):
        if candidate.is_file():
            return candidate
    return None


def _validate_camera_spec(camera: Any, label: str, location: str, report: Report, rule: str = "A2") -> None:
    if not isinstance(camera, dict):
        report.add(rule, ERROR, f"Camera {label!r} must be an object with 'span' and 'targetY'", location)
        return
    span = camera.get("span")
    target_y = camera.get("targetY")
    if isinstance(span, bool) or not isinstance(span, (int, float)) or not (0.1 <= span <= 12):
        report.add(rule, ERROR, f"Camera {label!r} span must be between 0.1 and 12 (got {span!r})", location)
    if isinstance(target_y, bool) or not isinstance(target_y, (int, float)) or not (-5 <= target_y <= 5):
        report.add(
            rule,
            ERROR,
            f"Camera {label!r} targetY must be between -5 and 5 (got {target_y!r})",
            location,
        )


VALID_PROP_KINDS = {"box", "cylinder", "ring", "band", "cable"}


def _validate_setup_props(
    setup_name: str,
    setup_obj: Any,
    location: str,
    report: Report,
    rule: str = "A4",
) -> None:
    if not isinstance(setup_obj, dict) or not isinstance(setup_obj.get("props"), list) or not setup_obj["props"]:
        report.add(rule, ERROR, f"Setup {setup_name!r} must define a non-empty 'props' array", location)
        return
    props = setup_obj["props"]
    seen_ids: set[str] = set()
    cable_ids: set[str] = set()
    for p in props:
        if not isinstance(p, dict):
            report.add(rule, ERROR, f"Setup {setup_name!r} prop must be an object", location)
            continue
        pid = p.get("id")
        kind = p.get("kind")
        if not isinstance(pid, str) or not pid or pid == "floor":
            report.add(rule, ERROR, f"Setup {setup_name!r} has invalid prop id {pid!r}", location)
        elif pid in seen_ids:
            report.add(rule, ERROR, f"Setup {setup_name!r} has duplicate prop id {pid!r}", location)
        else:
            seen_ids.add(pid)
        if kind not in VALID_PROP_KINDS:
            report.add(rule, ERROR, f"Setup {setup_name!r} prop {pid!r} has invalid kind {kind!r}", location)
        if kind == "cable" and isinstance(pid, str):
            cable_ids.add(pid)
    for p in props:
        if not isinstance(p, dict):
            continue
        pid = p.get("id")
        kind = p.get("kind")
        if kind == "box":
            size = p.get("size")
            edge = p.get("edge", 0)
            if isinstance(size, list) and len(size) == 3 and all(isinstance(x, (int, float)) and x > 0 for x in size):
                if isinstance(edge, (int, float)) and edge > min(size) / 2:
                    report.add(
                        rule,
                        ERROR,
                        f"Setup {setup_name!r} box {pid!r} edge {edge} exceeds half its thinnest dimension",
                        location,
                    )
            slide = p.get("slide")
            if isinstance(slide, dict):
                cable = slide.get("cable")
                if cable not in cable_ids:
                    report.add(
                        rule,
                        ERROR,
                        f"Setup {setup_name!r} box {pid!r} slides with unknown cable {cable!r}",
                        location,
                    )
        elif kind == "cylinder":
            radius = p.get("radius")
            length = p.get("length")
            edge = p.get("edge", 0)
            if (
                isinstance(radius, (int, float))
                and isinstance(length, (int, float))
                and isinstance(edge, (int, float))
                and edge > min(radius, length / 2)
            ):
                report.add(
                    rule,
                    ERROR,
                    f"Setup {setup_name!r} cylinder {pid!r} edge {edge} exceeds radius or half length",
                    location,
                )
        elif kind == "cable" and "pulley" in p:
            pulley = p["pulley"]
            wheel = pulley.get("wheel") if isinstance(pulley, dict) else None
            radius = pulley.get("radius") if isinstance(pulley, dict) else None
            feed = pulley.get("feed") if isinstance(pulley, dict) else None
            if not any(item.get("id") == wheel and item.get("kind") == "cylinder" for item in props if isinstance(item, dict)):
                report.add(rule, ERROR, f"Setup {setup_name!r} cable {pid!r} has no pulley wheel {wheel!r}", location)
            if not isinstance(radius, (int, float)) or isinstance(radius, bool) or radius <= 0:
                report.add(rule, ERROR, f"Setup {setup_name!r} cable {pid!r} has an invalid pulley radius", location)
            if not isinstance(feed, list) or len(feed) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in feed):
                report.add(rule, ERROR, f"Setup {setup_name!r} cable {pid!r} has an invalid pulley feed", location)


def _validate_clip_motion(
    clip_data: dict[str, Any],
    clip_name: str | None,
    location: str,
    report: Report,
    known_joints: set[str] | None = None,
) -> None:
    clip_map = clip_data.get("clips") or {}
    poses = clip_data.get("poses") or {}
    if isinstance(clip_map, dict) and clip_name and clip_name in clip_map:
        clip_obj = clip_map[clip_name] or {}
        keys = clip_obj.get("keys") or []
        if not isinstance(keys, list) or len(keys) < 2 or len(keys) > 4096:
            report.add(
                "A4",
                ERROR,
                f"Clip {clip_name!r} must define between 2 and 4096 keys",
                location,
            )
        else:
            prev_time = -1.0
            for key in keys:
                if not isinstance(key, dict):
                    continue
                t = key.get("time")
                if isinstance(t, bool) or not isinstance(t, (int, float)) or not (0 <= t <= 3600):
                    report.add(
                        "A4",
                        ERROR,
                        f"Clip {clip_name!r} has out-of-range key time {t!r}",
                        location,
                    )
                elif t < prev_time:
                    report.add(
                        "A4",
                        ERROR,
                        f"Clip {clip_name!r} has non-monotonic key time {t} < {prev_time}",
                        location,
                    )
                else:
                    prev_time = float(t)

    if known_joints is not None and isinstance(poses, dict):
        for pose_name, pose_obj in sorted(poses.items()):
            if not isinstance(pose_obj, dict):
                continue
            angles = pose_obj.get("angles") or {}
            if not isinstance(angles, dict):
                continue
            unknown_joints = sorted(set(angles.keys()) - known_joints)
            if unknown_joints:
                report.add(
                    "A4",
                    ERROR,
                    f"Pose {pose_name!r} references unknown rig joint(s): {', '.join(unknown_joints)}",
                    location,
                )


def _load_rig_muscle_structures(rig_dir: Path) -> set[str] | None:
    structures_path = rig_dir / "catalog" / "structures.yaml"
    if not structures_path.is_file():
        return None
    raw = yamlio.read(structures_path) or {}
    return {
        str(entry["id"])
        for entry in raw.get("structures") or []
        if isinstance(entry, dict) and entry.get("layer") == "muscles" and entry.get("id")
    }


def validate_animations(
    animations_dir: Path = ANIMATIONS_DIR,
    exercises_dir: Path = EXERCISES_DIR,
    i18n_dir: Path = I18N_DIR,
    vocab: Vocabularies | None = None,
    rig_dir: Path | None = None,
) -> Report:
    report = Report()
    vocab = vocab or Vocabularies()

    rig_lock_path = animations_dir / "rig-lock.json"
    manifest_path = animations_dir / "manifest.json"
    muscle_map_path = animations_dir / "muscle-map.yaml"

    rig_lock = _load_json(rig_lock_path, report)
    manifest = _load_json(manifest_path, report)

    muscle_map: dict[str, Any] | None = None
    if not muscle_map_path.is_file():
        report.add("A1", ERROR, "Missing required file: muscle-map.yaml", _relative(muscle_map_path))
    else:
        try:
            loaded_map = yamlio.read(muscle_map_path)
            if not isinstance(loaded_map, dict):
                report.add("A1", ERROR, "Expected top-level YAML mapping", _relative(muscle_map_path))
            else:
                muscle_map = loaded_map
        except Exception as exc:  # pragma: no cover - defensive YAML parse error
            report.add("A1", ERROR, f"Invalid YAML: {exc}", _relative(muscle_map_path))

    # A1 — JSON schemas
    if rig_lock is not None:
        _validate_schema(rig_lock, RIG_LOCK_SCHEMA, _relative(rig_lock_path), report)
    if manifest is not None:
        _validate_schema(manifest, ANIMATION_MANIFEST_SCHEMA, _relative(manifest_path), report)
    if muscle_map is not None:
        _validate_schema(muscle_map, ANIMATION_MUSCLE_MAP_SCHEMA, _relative(muscle_map_path), report)

    # A2 — rig-lock internal consistency
    known_bodies: set[str] = set()
    known_setups: set[str] = set()
    rig_joints_by_body: dict[str, set[str]] = {}
    if rig_lock is not None:
        bodies = rig_lock.get("bodies") or {}
        if isinstance(bodies, dict):
            known_bodies = set(bodies.keys())
            default_body = rig_lock.get("default_body")
            if default_body and default_body not in known_bodies:
                report.add(
                    "A2",
                    ERROR,
                    f"default_body {default_body!r} is not listed in bodies",
                    _relative(rig_lock_path),
                )
            if rig_dir is not None:
                for body_id, bspec in bodies.items():
                    if not isinstance(bspec, dict):
                        continue
                    for asset_key in ("morphs", "surface", "metadata", "glb_meshopt"):
                        asset_name = bspec.get(asset_key)
                        want_sha = bspec.get(f"{asset_key}_sha256")
                        if not (asset_name and want_sha):
                            continue
                        asset_path = _find_rig_body_file(rig_dir, body_id, asset_name)
                        if asset_path is not None:
                            got_sha = hashlib.sha256(asset_path.read_bytes()).hexdigest()
                            if got_sha != want_sha:
                                report.add(
                                    "A2",
                                    ERROR,
                                    f"Body {body_id!r} {asset_key} {asset_name} sha256 {got_sha[:12]} != pinned {want_sha[:12]}",
                                    _relative(rig_lock_path),
                                )
                    meta_name = bspec.get("metadata")
                    if meta_name:
                        meta_path = _find_rig_body_file(rig_dir, body_id, meta_name)
                        if meta_path is not None:
                            try:
                                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                            except (OSError, json.JSONDecodeError) as exc:
                                report.add(
                                    "A2",
                                    ERROR,
                                    f"Invalid rig metadata {meta_name}: {exc}",
                                    _relative(rig_lock_path),
                                )
                            else:
                                want_skel = bspec.get("skeleton_sha256")
                                got_skel = (meta.get("compatibility") or {}).get("skeletonSha256")
                                if want_skel and got_skel and got_skel != want_skel:
                                    report.add(
                                        "A2",
                                        ERROR,
                                        f"Body {body_id!r} skeletonSha256 {got_skel[:12]} != pinned {want_skel[:12]}",
                                        _relative(rig_lock_path),
                                    )
                                joints = meta.get("joints") or []
                                if isinstance(joints, list) and joints:
                                    rig_joints_by_body[body_id] = {
                                        str(j["name"]) for j in joints if isinstance(j, dict) and j.get("name")
                                    }
        known_setups = set(rig_lock.get("shared_setups") or [])

    # Validate optional cameras.json defaults
    cameras_path = animations_dir / "cameras.json"
    if cameras_path.is_file():
        cameras_data = _load_json(cameras_path, report, rule="A2")
        if cameras_data is not None:
            if "default" not in cameras_data:
                report.add("A2", ERROR, "cameras.json must define a 'default' camera entry", _relative(cameras_path))
            for cam_key, cam_val in sorted(cameras_data.items()):
                _validate_camera_spec(cam_val, cam_key, _relative(cameras_path), report, rule="A2")

    # A3 — muscle-map completeness, disjointness, and optional rig cross-check
    rig_muscles = _load_rig_muscle_structures(rig_dir) if rig_dir is not None else None
    if rig_dir is not None and rig_muscles is None:
        report.add(
            "A3",
            ERROR,
            f"Could not read catalog/structures.yaml in --rig-dir {rig_dir}",
            str(rig_dir),
        )

    if muscle_map is not None and isinstance(muscle_map.get("leaves"), dict):
        leaves = muscle_map["leaves"]
        expected_leaves = _oedb_leaf_muscles(vocab)
        mapped_leaves = set(leaves.keys())

        for unknown in sorted(mapped_leaves - expected_leaves):
            if unknown in vocab.muscles:
                report.add(
                    "A3",
                    ERROR,
                    f"{unknown!r} is a non-leaf node in vocab/muscles.yaml; map only leaf nodes",
                    _relative(muscle_map_path),
                )
            else:
                report.add(
                    "A3",
                    ERROR,
                    f"{unknown!r} does not exist in vocab/muscles.yaml",
                    _relative(muscle_map_path),
                )

        for missing in sorted(expected_leaves - mapped_leaves):
            report.add(
                "A3",
                ERROR,
                f"Leaf muscle {missing!r} from vocab/muscles.yaml is missing from muscle-map.yaml",
                _relative(muscle_map_path),
            )

        claimed_by: dict[str, str] = {}
        for leaf_id, entry in sorted(leaves.items()):
            if not isinstance(entry, dict):
                continue
            for structure_id in entry.get("rig_structures") or []:
                if structure_id in claimed_by:
                    report.add(
                        "A3",
                        ERROR,
                        f"Rig structure {structure_id!r} is mapped by both "
                        f"{claimed_by[structure_id]!r} and {leaf_id!r}",
                        _relative(muscle_map_path),
                    )
                else:
                    claimed_by[structure_id] = leaf_id
                if rig_muscles is not None and structure_id not in rig_muscles:
                    report.add(
                        "A3",
                        ERROR,
                        f"Rig structure {structure_id!r} (under {leaf_id!r}) not found in "
                        "human-muscle-rig catalog/structures.yaml (layer: muscles)",
                        _relative(muscle_map_path),
                    )

        report.stats["mapped_leaves"] = len(mapped_leaves)
        report.stats["mapped_rig_structures"] = len(claimed_by)

    # A4 — manifest referential integrity
    if manifest is not None and isinstance(manifest.get("exercises"), dict):
        data = dataset_mod.load(exercises_dir, i18n_dir)
        exercises = manifest["exercises"]
        report.stats["manifest_exercises"] = len(exercises)

        for exercise_id, entry in sorted(exercises.items()):
            loc = f"{_relative(manifest_path)}#{exercise_id}"
            if exercise_id not in data.exercises:
                report.add("A4", ERROR, f"Unknown exercise ID {exercise_id!r}", loc)
            else:
                status = data.exercises[exercise_id].status
                if status == "merged":
                    target = data.exercises[exercise_id].get("merged_into")
                    report.add(
                        "A4",
                        ERROR,
                        f"Exercise {exercise_id!r} is merged into {target!r}; map the target instead",
                        loc,
                    )
                elif status == "deprecated":
                    report.add(
                        "A4",
                        WARNING,
                        f"Exercise {exercise_id!r} is deprecated",
                        loc,
                    )

            if not isinstance(entry, dict):
                continue

            # Bodies check
            for body_id in entry.get("bodies") or []:
                if known_bodies and body_id not in known_bodies:
                    report.add(
                        "A4",
                        ERROR,
                        f"Body {body_id!r} is not pinned in rig-lock.json",
                        loc,
                    )

            # Clip file & clip_name check
            clip_rel = entry.get("clip_file")
            clip_name = entry.get("clip_name")
            if isinstance(clip_rel, str):
                clip_path = animations_dir / clip_rel
                clip_data = _load_json(clip_path, report, rule="A4")
                if clip_data is not None:
                    _validate_schema(
                        clip_data, ANIMATION_CLIP_SCHEMA, _relative(clip_path), report, rule="A1"
                    )
                    clip_map = clip_data.get("clips") or {}
                    if clip_name and clip_name not in clip_map:
                        report.add(
                            "A4",
                            ERROR,
                            f"clip_name {clip_name!r} not found in {clip_rel}",
                            loc,
                        )
                    poses = clip_data.get("poses") or {}
                    if isinstance(clip_map, dict) and clip_name in clip_map:
                        for key in (clip_map[clip_name] or {}).get("keys") or []:
                            pose_name = key.get("pose") if isinstance(key, dict) else None
                            if pose_name and pose_name not in poses:
                                report.add(
                                    "A4",
                                    ERROR,
                                    f"Key references undefined pose {pose_name!r} in {clip_rel}",
                                    _relative(clip_path),
                                )
                    _validate_clip_motion(
                        clip_data,
                        clip_name,
                        _relative(clip_path),
                        report,
                        known_joints=rig_joints_by_body.get(clip_data.get("body", "male")),
                    )

            if (rig_lock or {}).get("versions") and isinstance(clip_rel, str):
                for body in entry.get("bodies", []):
                    file = animations_dir / ("female" if body == "female" else "clips") / Path(clip_rel).name
                    variant = _load_json(file, report, rule="A4")
                    if not variant:
                        continue
                    if body == "female":
                        _validate_schema(variant, ANIMATION_CLIP_SCHEMA, _relative(file), report, rule="A1")
                        _validate_clip_motion(
                            variant,
                            clip_name,
                            _relative(file),
                            report,
                            known_joints=rig_joints_by_body.get("female"),
                        )
                    clip = variant.get("clips", {}).get(clip_name)
                    if not clip or variant.get("body", "male") != body:
                        report.add("A4", ERROR, f"Missing {body} clip {clip_name}", loc)
                        continue
                    for frame in clip.get("keys", []):
                        pose = variant.get("poses", {}).get(frame.get("pose"))
                        if pose is None or pose.get("setup", clip.get("setup")) != clip.get("setup"):
                            report.add("A4", ERROR, f"{body} pose or setup mismatch: {frame}", loc)

            if "camera" in entry and entry["camera"] is not None:
                _validate_camera_spec(entry["camera"], exercise_id, loc, report, rule="A4")

            # Setup check
            setup_name = entry.get("setup")
            setup_file = entry.get("setup_file")
            if setup_file:
                setup_path = animations_dir / setup_file
                setup_doc = _load_json(setup_path, report, rule="A4")
                if setup_doc is not None and setup_name:
                    if setup_name not in setup_doc:
                        report.add(
                            "A4",
                            ERROR,
                            f"Setup {setup_name!r} not found in setup_file {setup_file!r}",
                            _relative(setup_path),
                        )
                    else:
                        _validate_setup_props(setup_name, setup_doc[setup_name], _relative(setup_path), report)
            elif setup_name and known_setups and setup_name not in known_setups:
                report.add(
                    "A4",
                    ERROR,
                    f"Setup {setup_name!r} is neither in rig-lock.json shared_setups nor provided via setup_file",
                    loc,
                )

            # Role overlay overlap check (no structure assigned to two roles at once)
            overlay = entry.get("roles_overlay")
            if isinstance(overlay, dict):
                seen_roles: dict[str, str] = {}
                for role in ROLE_KEYS:
                    role_map = overlay.get(role) or {}
                    if not isinstance(role_map, dict):
                        continue
                    for structure_id in role_map:
                        if structure_id in seen_roles:
                            report.add(
                                "A4",
                                ERROR,
                                f"Structure {structure_id!r} appears in both {seen_roles[structure_id]!r} and {role!r}",
                                loc,
                            )
                        else:
                            seen_roles[structure_id] = role
                        if rig_muscles is not None and structure_id not in rig_muscles:
                            report.add(
                                "A4",
                                ERROR,
                                f"roles_overlay structure {structure_id!r} not found in rig catalog/structures.yaml",
                                loc,
                            )

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate OpenExerciseDB 3D animation sidecar")
    parser.add_argument(
        "--animations-dir",
        type=Path,
        default=ANIMATIONS_DIR,
        help="Animation sidecar directory (default: animations/)",
    )
    parser.add_argument(
        "--rig-dir",
        type=Path,
        default=None,
        help="Optional local human-muscle-rig checkout for structure cross-checks",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Write JSON report to path")
    args = parser.parse_args()

    report = validate_animations(animations_dir=args.animations_dir, rig_dir=args.rig_dir)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(
                {
                    "stats": report.stats,
                    "errors": [f.as_dict() for f in report.errors],
                    "warnings": [f.as_dict() for f in report.warnings],
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

    for finding in report.findings:
        prefix = "ERROR" if finding.severity == ERROR else "WARN "
        loc = f" [{finding.location}]" if finding.location else ""
        print(f"{prefix} {finding.rule}{loc}: {finding.message}")

    print(
        f"Animation validation: {len(report.errors)} error(s), {len(report.warnings)} warning(s) "
        f"({report.stats.get('manifest_exercises', 0)} exercises mapped, "
        f"{report.stats.get('mapped_leaves', 0)} leaf muscles -> "
        f"{report.stats.get('mapped_rig_structures', 0)} rig structures)"
    )
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
