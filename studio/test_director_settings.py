from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from director_settings import (
    ANGLES, COLOR_LOOKS, MOVEMENTS, SHOT_SIZES,
    apply_director_settings, default_director_settings,
)


class DirectorSettingsTests(unittest.TestCase):
    def test_settings_are_persisted_into_existing_scene_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "camera": {"location": [6, -9, 6], "target": [0, 0, 1]},
                "lights": [
                    {"name": "Key light", "energy": 950},
                    {"name": "Fill light", "energy": 320},
                    {"name": "Rim light", "energy": 500},
                ],
                "objects": [],
            }), encoding="utf-8")
            values = default_director_settings()
            values.update({
                "shot_size": "close", "angle": "low", "movement": "push_in",
                "lens_mm": 50, "color_look": "teal_orange",
                "exposure": -0.5, "contrast": 1.2, "saturation": 1.1,
            })
            applied = apply_director_settings(path, values)
            recipe = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(recipe["camera"]["director"]["shot_size"], "close")
            self.assertEqual(recipe["camera"]["director"]["angle"], "low")
            self.assertEqual(recipe["camera"]["director"]["movement"], "push_in")
            self.assertEqual(recipe["camera"]["focal_length_mm"], 50)
            self.assertEqual(recipe["camera"]["director"]["color_look_name"],
                             COLOR_LOOKS["teal_orange"]["look"])
            self.assertEqual(recipe["lights"][0]["energy"], values["key_light_energy"])
            self.assertEqual(recipe["lights"][1]["energy"], values["fill_light_energy"])
            self.assertEqual(recipe["lights"][2]["energy"], values["rim_light_energy"])
            self.assertEqual(applied["lens_mm"], 50)

    def test_rejects_invalid_enum_and_out_of_range_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.json"
            path.write_text(json.dumps({
                "camera": {}, "lights": [], "objects": [],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                apply_director_settings(path, {"angle": "impossible"})
            with self.assertRaises(ValueError):
                apply_director_settings(path, {"exposure": 99})

    def test_supported_control_catalogs_are_not_empty(self):
        self.assertTrue(SHOT_SIZES)
        self.assertTrue(ANGLES)
        self.assertTrue(MOVEMENTS)
        self.assertTrue(COLOR_LOOKS)


if __name__ == "__main__":
    unittest.main()
