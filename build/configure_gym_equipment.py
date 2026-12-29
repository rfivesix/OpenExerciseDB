#!/usr/bin/env python3
"""Configure the gym showcase equipment and synchronize embedded setups.

Run without arguments for the showcase defaults, or use --help to choose plate
counts and dumbbell head dimensions. Dimensions are in metres.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "animations"
SETUPS = {
    "barbell_deadlift", "incline_bench_bb", "dumbbells_pair", "incline_bench_db",
    "upright_bench_db", "cable_tower_high_bar", "dual_cable_crossover",
}


def configure(name: str, props: list[dict], plates: int, selected: int, radius: float, length: float) -> list[dict]:
    props = copy.deepcopy(props)
    if name in {"barbell_deadlift", "incline_bench_bb"}:
        props = [p for p in props if not p["id"].startswith(("plate_", "bar_lock_"))]
        for side, sign in (("r", -1), ("l", 1)):
            for i in range(plates):
                props.append({"id": f"plate_{i + 1}_{side}", "kind": "cylinder",
                              "attach": ["palm_r", "palm_l"], "at": [sign * (0.706 + i * 0.052), 0, 0],
                              "axis": "x", "radius": 0.225, "length": 0.05,
                              "finish": "rubber", "edge": 0.006})
    if name in {"dumbbells_pair", "incline_bench_db", "upright_bench_db"}:
        props = [p for p in props if not p["id"].startswith(("db_head_", "db_outer_", "db_cap_"))]
        for side in ("r", "l"):
            for end, sign in (("a", -1), ("b", 1)):
                props.append({"id": f"db_head_{side}_{end}", "kind": "cylinder", "attach": f"palm_{side}",
                              "at": [sign * (0.073 + length / 2), 0, 0], "axis": "x", "radius": radius,
                              "length": length, "finish": "rubber", "edge": 0.008})
    if name in {"cable_tower_high_bar", "dual_cable_crossover"}:
        props = [p for p in props if not p["id"].startswith(("stack_base", "stack_active", "stack_plate", "stack_cable")) and p["id"] != "bridge_bar"]
        if name == "dual_cable_crossover":
            props = [p for p in props if not p["id"].startswith(("slider_rail_", "pulley_carriage_"))]
            for prop in props:
                if prop["id"].startswith(("guide_f_", "guide_b_")):
                    prop["at"][1], prop["length"] = 1.1, 2.2
        sides = ("r", "l") if name == "dual_cable_crossover" else ("",)
        for side in sides:
            suffix = f"_{side}" if side else ""
            if side:
                post = next(p for p in props if p["id"] == f"tower_post_f_{side}")
                x, z = post["at"][0], post["at"][2] - 0.17
            else:
                guide = next(p for p in props if p["id"] == "guide_rod_r")
                x, z = 0, guide["at"][2]
            size = [0.14, 0.034, 0.3] if side else [0.34, 0.034, 0.12]
            cable = f"cable_{side}" if side else "cable_main"
            for i in range(20):
                prop = {"id": f"stack_plate_{i + 1}{suffix}", "kind": "box",
                        "at": [x, round(0.055 + i * 0.038, 4), z], "size": size,
                        "finish": "rubber", "edge": 0.003}
                if i >= 20 - selected:
                    prop["slide"] = {"cable": cable, "axis": "y", "ratio": 0.45 if side else 0.5,
                                     "rest": 0.45 if side else 0.68, "max": 0.72 if side else 0.75}
                props.append(prop)
            if side:
                # The rope travels over two top pulleys, then down to the adjustable one.
                sign = -1 if side == "r" else 1
                wheel_x = sign * 1.18
                wheel_radius, upper_y = 0.048, 2.02
                for part, wx in (("outer", x), ("inner", wheel_x)):
                    props.append({"id": f"stack_cable_wheel_{part}{suffix}", "kind": "cylinder",
                                  "at": [wx, upper_y, z], "axis": "z", "radius": wheel_radius,
                                  "length": 0.024, "finish": "steel", "edge": 0.004})
                props.append({"id": f"stack_cable_vertical{suffix}", "kind": "cylinder",
                              "at": [x + sign * wheel_radius, 1.405, z], "axis": "y",
                              "radius": 0.003, "length": 1.23, "finish": "steel"})
                props.append({"id": f"stack_cable_upper{suffix}", "kind": "cylinder",
                              "at": [(x + wheel_x) / 2, upper_y + wheel_radius, z],
                              "axis": "x", "radius": 0.003, "length": abs(x - wheel_x), "finish": "steel"})
                for p in props:
                    if p["id"] == f"pulley_wheel{suffix}":
                        p["axis"] = "z"
                        p["at"][0] = wheel_x
                    if p["id"] == f"cable{suffix}":
                        p["at"][0] = wheel_x
                        p["pulley"] = {"wheel": f"pulley_wheel{suffix}", "radius": wheel_radius,
                                       "feed": [wheel_x - sign * wheel_radius, upper_y, z]}
                    if p["id"].startswith("handle_") and p["id"].endswith(suffix) and "aim" in p:
                        p["aim"][0] = wheel_x
            else:
                wire = next(p for p in props if p["id"] == "cable_stack_run")
                wire["at"][1], wire["length"] = 1.28, 1.62
    return props


def run(plates: int, selected: int, radius: float, length: float) -> None:
    setups = {}
    for name in sorted(SETUPS):
        path = ROOT / "setups" / f"{name}.json"
        doc = json.loads(path.read_text())
        doc[name]["props"] = configure(name, doc[name]["props"], plates, selected, radius, length)
        setups[name] = doc[name]
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    for folder in ("clips", "female"):
        for path in (ROOT / folder).glob("*.json"):
            doc = json.loads(path.read_text())
            embedded = doc.get("setups", {})
            changed = False
            for name in embedded.keys() & setups.keys():
                embedded[name] = copy.deepcopy(setups[name])
                changed = True
            if changed:
                path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--barbell-plates", type=int, default=3, choices=range(1, 7), help="plates per side (1–6)")
    parser.add_argument("--stack-plates", type=int, default=6, choices=range(1, 21), help="selected cable stack plates (1–20)")
    parser.add_argument("--dumbbell-radius", type=float, default=0.105, help="head radius in metres")
    parser.add_argument("--dumbbell-length", type=float, default=0.095, help="length of each head in metres")
    args = parser.parse_args()
    if not 0.06 <= args.dumbbell_radius <= 0.16 or not 0.04 <= args.dumbbell_length <= 0.18:
        parser.error("dumbbell radius must be 0.06–0.16 m and head length 0.04–0.18 m")
    run(args.barbell_plates, args.stack_plates, args.dumbbell_radius, args.dumbbell_length)


if __name__ == "__main__":
    main()
