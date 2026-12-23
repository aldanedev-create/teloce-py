from pathlib import Path

from teloce.build import build_project

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    result = build_project(
        ROOT,
        options={
            "dev": True,
            "source_maps": True,
            "minify": False,
            "bundle": False,
            "clean": True,
            "security_report": True,
        },
    )
    print(f"Compiled {result['compiled']} component(s)")
    report = result.get("security_report") or {}
    diagnostics = report.get("diagnostics", {})
    print(
        "Security diagnostics: "
        f"{diagnostics.get('errors', 0)} error(s), "
        f"{diagnostics.get('warnings', 0)} warning(s), "
        f"{diagnostics.get('suppressed', 0)} suppressed"
    )
