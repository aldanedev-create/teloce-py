from pathlib import Path

from teloce.build import build_project

ROOT = Path(__file__).resolve().parent


if __name__ == "__main__":
    result = build_project(ROOT, options={"dev": True, "source_maps": True})
    if result["failed"]:
        raise SystemExit("\n".join(str(item.get("error", item)) for item in result["errors"]))
    print(f"Compiled {result['compiled']} project and UI component(s)")
