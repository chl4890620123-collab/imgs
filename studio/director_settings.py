"""Director controls for reproducible Blender shot composition and grading.

The settings are plain JSON so they remain editable without paid services or
external APIs. Existing scene recipes are upgraded in-place with safe defaults.
"""
from __future__ import annotations

import json
from pathlib import Path

SHOT_SIZES = {
    "wide": {"label": "와이드", "lens": 24, "distance": 1.35},
    "medium": {"label": "미디엄", "lens": 35, "distance": 1.0},
    "close": {"label": "클로즈업", "lens": 50, "distance": 0.72},
    "portrait": {"label": "인물 클로즈업", "lens": 85, "distance": 0.58},
}
ANGLES = {
    "eye": {"label": "아이레벨", "z": 0.0, "roll": 0.0},
    "low": {"label": "로우 앵글", "z": -1.1, "roll": 0.0},
    "high": {"label": "하이 앵글", "z": 2.0, "roll": 0.0},
    "dutch": {"label": "더치 앵글", "z": 0.0, "roll": 8.0},
}
MOVEMENTS = {
    "static": "고정",
    "push_in": "돌리 인",
    "pull_out": "돌리 아웃",
    "pan_left": "팬 좌",
    "pan_right": "팬 우",
    "tilt_up": "틸트 업",
    "tilt_down": "틸트 다운",
}
COLOR_LOOKS = {
    "neutral": {"label": "Neutral", "look": "AgX - Medium High Contrast", "contrast": 1.0, "saturation": 1.0},
    "film_noir": {"label": "Film Noir", "look": "AgX - Medium High Contrast", "contrast": 1.35, "saturation": 0.12},
    "teal_orange": {"label": "Teal & Orange", "look": "AgX - Medium High Contrast", "contrast": 1.18, "saturation": 1.16},
    "warm": {"label": "Warm Cinema", "look": "AgX - Medium High Contrast", "contrast": 1.08, "saturation": 1.08},
    "cold": {"label": "Cold Thriller", "look": "AgX - Medium High Contrast", "contrast": 1.28, "saturation": 0.82},
}


def default_director_settings() -> dict:
    return {
        "shot_size": "medium",
        "angle": "eye",
        "movement": "static",
        "lens_mm": 35.0,
        "exposure": 0.0,
        "gamma": 1.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "temperature": 6500,
        "color_look": "neutral",
        "key_light_energy": 950.0,
        "fill_light_energy": 320.0,
        "rim_light_energy": 500.0,
        "shadow_softness": 5.0,
        "depth_of_field": False,
        "focus_distance": 6.0,
        "f_stop": 2.8,
    }


def apply_director_settings(recipe_path: str | Path, settings: dict) -> dict:
    path = Path(recipe_path)
    recipe = json.loads(path.read_text(encoding="utf-8"))
    values = default_director_settings()
    values.update(settings or {})
    if values["shot_size"] not in SHOT_SIZES or values["angle"] not in ANGLES:
        raise ValueError("지원하지 않는 샷 크기 또는 카메라 앵글입니다.")
    if values["movement"] not in MOVEMENTS or values["color_look"] not in COLOR_LOOKS:
        raise ValueError("지원하지 않는 카메라 움직임 또는 색감 프리셋입니다.")
    for key, low, high in (
        ("lens_mm", 10, 200), ("exposure", -5, 5), ("gamma", 0.1, 3),
        ("contrast", 0, 2), ("saturation", 0, 2), ("temperature", 2000, 12000),
        ("key_light_energy", 0, 100000), ("fill_light_energy", 0, 100000),
        ("rim_light_energy", 0, 100000), ("shadow_softness", 0.1, 100),
        ("focus_distance", 0.1, 1000), ("f_stop", 0.1, 32),
    ):
        value = float(values[key])
        if not low <= value <= high:
            raise ValueError(f"{key} 값은 {low}~{high} 범위여야 합니다.")
        values[key] = value

    camera = recipe.setdefault("camera", {})
    camera["director"] = values
    camera["focal_length_mm"] = values["lens_mm"]
    values["color_look_name"] = COLOR_LOOKS[values["color_look"]]["look"]
    camera["director"] = values
    lights = recipe.setdefault("lights", [])
    for light in lights:
        name = str(light.get("name", "")).lower()
        if "key" in name:
            light["energy"] = values["key_light_energy"]
            light["size"] = values["shadow_softness"]
        elif "rim" in name or "back" in name:
            light["energy"] = values["rim_light_energy"]
        elif "fill" in name:
            light["energy"] = values["fill_light_energy"]
    path.write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    return values
