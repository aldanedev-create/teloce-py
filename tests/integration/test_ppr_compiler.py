"""Compiler and shell-render contracts for deferred (PPR) boundaries."""

import json

import pytest

from teloce.server import Renderer, SSRCompileError, compile_program


def renderer(tmp_path, source, name="App.html"):
    program = compile_program(source, name)
    (tmp_path / "App.ssr.json").write_text(json.dumps(program))
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "ssr": {
                    "version": 1,
                    "entries": {"App.html": {"artifact": "App.ssr.json"}},
                }
            }
        )
    )
    return Renderer(tmp_path)


DEFER_SHELL = """<template><main>
<h1>{{ title }}</h1>
<Defer id="activity"><ul><li v-for="row in rows">{{ row }}</li></ul></Defer>
</main></template>"""


def test_defer_program_is_version_two(tmp_path):
    program = compile_program(DEFER_SHELL, "App.html")
    assert program["version"] == 2
    node = next(
        child for child in program["nodes"][0]["children"] if child["op"] == "defer"
    )
    assert node["id"] == "activity"
    assert node["error"] == []


def test_program_without_defer_stays_version_one():
    program = compile_program("<template><p>{{ title }}</p></template>", "App.html")
    assert program["version"] == 1
    assert "defer" not in json.dumps(program["nodes"])


def test_defer_fallback_and_error_templates_are_separate():
    program = compile_program(
        '<template><Defer id="feed"><p>Ready</p><template #fallback><p class="loading">Wait</p></template><template #error><p class="failed">Broken</p></template></Defer></template>',
        "App.html",
    )
    node = program["nodes"][0]
    assert [child["op"] for child in node["children"]] == ["element"]
    assert node["children"][0]["tag"] == "p"
    assert node["fallback"][0]["attributes"] == {"class": "loading"}
    assert node["error"][0]["attributes"] == {"class": "failed"}


def test_shell_render_without_deferred_data_is_hydratable(tmp_path):
    render = renderer(tmp_path, DEFER_SHELL)
    result = render.render("App.html", {"title": "Home"})
    assert "<h1>Home</h1>" in result.html
    assert result.deferred == ("activity",)
    # The shell never renders boundary content without its loader result.
    assert "<li>" not in result.html
    assert "<ul>" not in result.html


def test_golden_shell_html(tmp_path):
    """Byte-exact shell markup: the boundary envelope is part of the contract."""
    render = renderer(
        tmp_path,
        '<template><main><h1>{{ title }}</h1><Defer id="activity" class="region"><p>Rows</p><template #fallback><p class="skeleton">Loading</p></template></Defer><p>After</p></main></template>',
    )
    result = render.render("App.html", {"title": "Docs"})
    assert result.html == (
        '<main><h1>Docs</h1>'
        '<div data-teloce-defer="activity" data-teloce-defer-state="pending" class="region" hidden="">'
        '<template data-teloce-defer-fallback><p class="skeleton">Loading</p></template>'
        '<script type="application/json" data-teloce-defer-props>'
        '{"__teloce_shell": {"title": "Docs"}}'
        "</script></div>"
        "<p>After</p></main>"
    )
    assert result.deferred == ("activity",)


def test_deferred_boundary_html_renders_with_loader_data(tmp_path):
    render = renderer(tmp_path, DEFER_SHELL)
    result = render.render_boundary("App.html", "activity", {"rows": ["One", "<Two>"]})
    assert result == '<ul><li>One</li><li>&lt;Two&gt;</li></ul>'


def test_deferred_boundary_props_are_public_data_only(tmp_path):
    render = renderer(tmp_path, DEFER_SHELL)
    with pytest.raises(ValueError, match="plain JSON"):
        render.boundary_props("App.html", "activity", {"rows": [object()]})


@pytest.mark.parametrize(
    "source,code",
    [
        (
            '<template><ul><li v-for="row in rows"><Defer id="inner"><p>{{ row }}</p></Defer></li></ul></template>',
            "SSR_DEFER_SCOPE",
        ),
        (
            '<template><Defer id="outer"><Defer id="inner"><p>x</p></Defer></Defer></template>',
            "SSR_DEFER_SCOPE",
        ),
        (
            '<template><section v-if="open"><Defer id="inner"><p>x</p></Defer></section></template>',
            "SSR_DEFER_SCOPE",
        ),
        ('<template><Defer><p>x</p></Defer></template>', "SSR_DEFER_ID"),
        (
            '<template><Defer id="a b"><p>x</p></Defer></template>',
            "SSR_DEFER_ID",
        ),
        (
            '<template><Defer id="a"><p>x</p></Defer><Defer id="a"><p>y</p></Defer></template>',
            "SSR_DEFER_DUPLICATE",
        ),
        (
            (
                '<template><Defer id="a"><p>x</p><template #fallback><p>f</p></template>'
                "<template #fallback><p>f</p></template></Defer></template>"
            ),
            "SSR_DEFER_TEMPLATE",
        ),
    ],
)
def test_defer_diagnostics(source, code):
    with pytest.raises(SSRCompileError) as failure:
        compile_program(source, "App.html")
    assert failure.value.diagnostic["code"] == code
    assert failure.value.diagnostic["component"] == "App.html"
    assert failure.value.diagnostic["line"] >= 1


def test_defer_diagnostic_points_at_the_tag_column():
    source = "<template>\n  <main>\n    <Defer><p>x</p></Defer>\n  </main>\n</template>"
    with pytest.raises(SSRCompileError) as failure:
        compile_program(source, "App.html")
    assert failure.value.diagnostic["line"] == 3
    assert failure.value.diagnostic["column"] == 5


def test_cacheable_shell_rejects_request_data(tmp_path):
    render = renderer(
        tmp_path, '<template><Defer id="a"><p>{{ request.path }}</p></Defer></template>'
    )
    with pytest.raises(SSRCompileError) as failure:
        compile_program(
            '<template><Defer id="a"><p>{{ request.path }}</p></Defer></template>',
            "App.html",
            cacheable=True,
        )
    assert failure.value.diagnostic["code"] == "SSR_DEFER_CACHE"
    # Without the marker the same program compiles.
    assert render is not None


def test_cacheable_shell_accepts_public_data():
    program = compile_program(
        '<template><h1>{{ title }}</h1><Defer id="a"><p>{{ title }}</p></Defer></template>',
        "App.html",
        cacheable=True,
    )
    assert program["cacheable"] is True
