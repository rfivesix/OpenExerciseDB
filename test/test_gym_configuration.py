import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gym_configuration", ROOT / "build/configure_gym_equipment.py")
gym = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gym)


class GymConfigurationTest(unittest.TestCase):
    def test_setup_generation_is_idempotent_and_embedded_consistently(self):
        for name in gym.SETUPS:
            path = ROOT / "animations/setups" / f"{name}.json"
            data = json.loads(path.read_text())[name]
            generated = gym.configure(name, data["props"], 3, 6, 0.105, 0.095)
            self.assertEqual(generated, data["props"], name)
            for folder in ("clips", "female"):
                for motion_path in (ROOT / "animations" / folder).glob("*.json"):
                    motion = json.loads(motion_path.read_text())
                    if name in motion.get("setups", {}):
                        self.assertEqual(motion["setups"][name], data, str(motion_path))

    def test_selected_cable_stack_plates_move_together(self):
        path = ROOT / "animations/setups/dual_cable_crossover.json"
        data = json.loads(path.read_text())["dual_cable_crossover"]
        props = gym.configure("dual_cable_crossover", data["props"], 1, 4, 0.1, 0.1)
        for side in ("r", "l"):
            plates = [p for p in props if p["id"].startswith("stack_plate_") and p["id"].endswith("_" + side)]
            self.assertEqual(len(plates), 20)
            self.assertEqual(sum("slide" in p for p in plates), 4)


if __name__ == "__main__":
    unittest.main()
