"""``import ./app.css`` (scoped) and ``import global ./app.css`` at the top of a .vel file."""

import re
from pathlib import Path

import pytest

from teloce.build import build_project
from teloce.compiler.compiler import Compiler
from teloce.sfc.parser import SFCParser

BODY = "<template><p class=\"x\">hi</p></template>\n<script>export default {};</script>\n"


def component(tmp_path: Path, head: str, css: dict[str, str] | None = None, name: str = "Card.vel", extra: str = "") -> Path:
    for file_name, text in (css or {"app.css": ".x { color: red; }"}).items():
        (tmp_path / file_name).write_text(text, encoding="utf-8")
    path = tmp_path / name
    path.write_text(head + BODY + extra, encoding="utf-8")
    return path


def parse(path: Path):
    parser = SFCParser()
    result = parser.parse(path.read_text(encoding="utf-8"), str(path))
    return result, parser


@pytest.mark.parametrize("head", ["import ./app.css\n", 'import "./app.css"\n', "import './app.css';\n", "import  ./app.css  \n"])
def test_imports_are_scoped_by_default_in_every_syntax(tmp_path, head):
    result, parser = parse(component(tmp_path, head))
    assert not parser.errors
    assert [(s.scoped, s.css.strip()) for s in result.styles] == [(True, ".x { color: red; }")]


@pytest.mark.parametrize("head", ["import global ./app.css\n", 'import global "./app.css"\n'])
def test_global_imports_are_not_scoped(tmp_path, head):
    result, parser = parse(component(tmp_path, head))
    assert not parser.errors
    assert [s.scoped for s in result.styles] == [False]


def test_imports_come_before_inline_styles_so_inline_rules_win(tmp_path):
    path = component(tmp_path, "import ./app.css\nimport global ./reset.css\n", {"app.css": ".a{}", "reset.css": ".r{}"},
                     extra="<style scoped>.inline{}</style>\n")
    result, _ = parse(path)
    assert [(s.scoped, s.css.strip()) for s in result.styles] == [(True, ".a{}"), (False, ".r{}"), (True, ".inline{}")]


def test_import_lines_inside_blocks_are_left_alone(tmp_path):
    path = tmp_path / "C.vel"
    path.write_text('<template><p>import ./nope.css</p></template>\n<script>\nimport "./nope.css";\nexport default {};\n</script>\n')
    result, parser = parse(path)
    assert not parser.errors and not any(style.css for style in result.styles)


@pytest.mark.parametrize(
    "head, message",
    [
        ("import ./missing.css\n", "CSS file not found"),
        ("import ./theme.scss\n", "Only .css files"),
        ("import app.css\n", "must be relative"),
        ("import /abs/app.css\n", "must be relative"),
    ],
)
def test_bad_imports_are_reported_with_the_line(tmp_path, head, message):
    _, parser = parse(component(tmp_path, head))
    assert len(parser.errors) == 1 and message in parser.errors[0] and ":1:" in parser.errors[0]


def test_large_scoped_imports_warn_but_global_ones_do_not(tmp_path):
    big = {"app.css": ".x { color: red; }\n" * 5000}
    _, scoped = parse(component(tmp_path, "import ./app.css\n", big))
    assert any("import global" in w for w in scoped.warnings)
    _, shared = parse(component(tmp_path, "import global ./app.css\n", big))
    assert not [w for w in shared.warnings if "KB" in w]


def test_compiled_css_is_scoped_unless_global(tmp_path):
    path = component(tmp_path, "import ./app.css\nimport global ./reset.css\n", {"app.css": ".x { color: red; }", "reset.css": "body { margin: 0; }"})
    compiler = Compiler({"source_filename": "Card.vel"})
    css = compiler.compile(path.read_text(encoding="utf-8"), str(path))["css"]
    assert re.search(r"\.x\[data-v-[a-z0-9]+\]\s*\{", css), css
    assert re.search(r"(^|\n)body\s*\{\s*margin: 0", css) and "body[data-v-" not in css


def test_same_named_components_in_different_folders_get_different_scopes(tmp_path):
    for folder, color in (("a", "red"), ("b", "blue")):
        (tmp_path / "src" / folder).mkdir(parents=True)
        (tmp_path / "src" / folder / "Card.vel").write_text(
            f'<template><div class="x">{folder}</div></template>\n<script>export default {{}};</script>\n<style scoped>.x {{ color: {color}; }}</style>\n')
    build_project(tmp_path, options={"dev": True})
    ids = {folder: set(re.findall(r"data-v-[a-z0-9]+", (tmp_path / "dist/src" / folder / "Card.js").read_text())) for folder in "ab"}
    assert len(ids["a"]) == 1 and len(ids["b"]) == 1 and ids["a"] != ids["b"]


def test_build_picks_up_css_edits_and_hashes_production_css(tmp_path):
    (tmp_path / "src").mkdir()
    css = tmp_path / "src" / "app.css"
    css.write_text(".x { color: red; }")
    (tmp_path / "src" / "App.vel").write_text("import ./app.css\n" + BODY)
    build_project(tmp_path, options={"dev": True})
    assert "red" in (tmp_path / "dist/src/App.js").read_text()
    css.write_text(".x { color: green; }")
    build_project(tmp_path, options={"dev": True})  # incremental: the .vel is unchanged, its CSS is not
    assert "green" in (tmp_path / "dist/src/App.js").read_text()
    build_project(tmp_path, options={"hash_assets": True, "extract_css": True, "minify": False})
    hashed = [p.name for p in (tmp_path / "dist").rglob("*.css") if re.search(r"\.[0-9a-f]{8}\.css$", p.name)]
    assert hashed, "production CSS should be content-hashed"
