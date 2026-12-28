"""Package data-only updates and an optional standalone viewer."""
import argparse
from html import escape
from urllib.parse import urlencode
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from build_animations import build_animations, ANIMATIONS_DIR


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def archive(folder, target):
    with ZipFile(target, "w") as out:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                out.writestr(ZipInfo(path.relative_to(folder).as_posix()), path.read_bytes(), ZIP_DEFLATED)


def verify(viewer, index, clips, female):
    for body, spec in index["rig"]["bodies"].items():
        model = viewer / "model"
        for key in ("morphs", "surface", "metadata", "glb_meshopt"):
            if digest((model / spec[key]).read_bytes()) != spec[key + "_sha256"]:
                raise ValueError(f"{body} checksum mismatch for {key}")
        meta = json.loads((model / spec["metadata"]).read_text())
        if meta["compatibility"]["skeletonSha256"] != spec["skeleton_sha256"]:
            raise ValueError(f"{body} skeleton mismatch")
        joints = {joint["name"] for joint in meta["joints"]}
        for eid, motion in clips.items():
            entry = index["exercises"][eid]
            if body not in entry["bodies"]:
                continue
            if body == "female":
                motion = female[eid]
            for pose in motion["poses"].values():
                unknown = set(pose.get("angles", {})) - joints
                if unknown:
                    raise ValueError(f"{eid} unknown joints {unknown}")


def package(out, viewer=None, animations_dir=ANIMATIONS_DIR):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = root / "animations"
        index = build_animations(animations_dir=animations_dir, output_dir=data)
        clips = {eid: json.loads((data / entry["clip_file"]).read_text(encoding="utf-8"))
                 for eid, entry in index["exercises"].items()}
        for entry in index["exercises"].values():
            camera = entry["camera"]
            if not (0.1 <= camera["span"] <= 12 and -5 <= camera["targetY"] <= 5):
                raise ValueError("Invalid camera")
        setups_dir = animations_dir / "setups"
        if setups_dir.is_dir():
            shutil.copytree(setups_dir, data / "setups")
        # No client-side ZIP extraction. The app reads a bounded JSON document.
        female = {eid: json.loads((data / entry["female_file"]).read_text(encoding="utf-8"))
                  for eid, entry in index["exercises"].items() if "female" in entry["bodies"] and "female_file" in entry}
        payload = encode(dict(index=index, clips=clips, female=female))
        if len(payload) > 32 * 1024**2:
            raise ValueError("Mobile pack exceeds size limit")
        manifest = dict(schema_version=1, sha256=digest(payload), bytes=len(payload),
                        count=len(clips), versions=index["rig"]["versions"])
        (out / "animations.json").write_bytes(payload)
        (out / "animations-manifest.json").write_bytes(encode(manifest))
        archive(data, out / "animations.zip")
        if viewer:
            verify(viewer, index, clips, female)
            shutil.copytree(viewer, root / "3d")
            def link(eid, entry, body):
                file = entry["female_file" if body == "female" else "clip_file"]
                query = urlencode(dict(motion="../animations/" + file, clip=entry["clip_name"], sex=body, use=1))
                title = escape(f"{eid} {entry['clip_name']} ({body})")
                return f'<p><a href="3d/index.html?{escape(query)}">{title}</a></p>'

            (root / "index.html").write_text('<meta charset="utf-8"><title>OpenExerciseDB</title>' +
                ''.join(link(eid, e, body) for eid, e in index["exercises"].items() for body in e["bodies"]))
            archive(root, out / "viewer.zip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--animations-dir", type=Path, default=ANIMATIONS_DIR)
    parser.add_argument("--out", type=Path, default=Path("artifacts"))
    parser.add_argument("--viewer", type=Path)
    args = parser.parse_args()
    package(args.out, args.viewer, animations_dir=args.animations_dir)
