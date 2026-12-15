"""Чекер: клик проходит, если точка внутри box. Команды без координат проходят сразу."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples.json"


def inside(x: int, y: int, box: list) -> bool:
    left, top, width, height = box
    return left <= x <= left + width and top <= y <= top + height


def main() -> int:
    data = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    bad = 0
    for ex in data["examples"]:
        shot = ROOT / ex["shot"]
        print(ex["id"], "скрин есть" if shot.is_file() else "нет скрина " + ex["shot"])
        for step in ex["steps"]:
            if step.get("action") != "click":
                print("  ок", step.get("action"), step.get("text") or step.get("keys") or "")
                continue
            box = step.get("box")
            if not box:
                print("  жду рамку:", step.get("target"))
                bad += 1
                continue
            point = step.get("point")
            if not point:
                print("  рамка есть, точки модели нет:", step.get("target"), box)
                continue
            ok = inside(int(point[0]), int(point[1]), box)
            print("  клик", step.get("target"), "внутри" if ok else "мимо", point, box)
            if not ok:
                bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
