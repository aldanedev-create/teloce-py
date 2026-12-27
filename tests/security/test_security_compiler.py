"""Compiler S-series security diagnostics, suppressions, strict mode and transforms."""

from __future__ import annotations

from teloce.compiler.compiler import Compiler
from teloce.compiler.security import analyze_source


def compile_source(template: str, script: str = "", **options) -> dict:
    source = f"<template>\n{template}\n</template>\n<script setup>\n{script}\n</script>\n"
    return Compiler({"dev": False, **options}).compile(source, "App.vel")


def compile_template_only(template: str, **options) -> dict:
    source = f"<template>\n{template}\n</template>\n"
    return Compiler({"dev": False, **options}).compile(source, "App.vel")


def codes(result: dict) -> list[str]:
    return [item["code"] for item in result["diagnostics"]["warnings"] + result["diagnostics"]["errors"]]


def messages(result: dict, code: str) -> list[dict]:
    return [item for item in result["diagnostics"]["warnings"] + result["diagnostics"]["errors"] if item.get("code") == code]


class TestHtmlAndUrls:
    def test_v_html_is_flagged_unless_sanitized_or_reviewed(self):
        unsafe = compile_source('<div v-html="payload"></div>', 'const payload = input;')
        assert "S1001" in codes(unsafe)
        assert unsafe["success"] is True

        sanitized = compile_source(
            '<div v-html="sanitize(payload)"></div>',
            'import { sanitize } from "teloce/secure";\nconst payload = input;',
        )
        assert "S1001" not in codes(sanitized)

        aliased = compile_source(
            '<div v-html="clean(payload)"></div>',
            'import { sanitize as clean } from "teloce/secure";\nconst payload = input;',
        )
        assert "S1001" not in codes(aliased)

        namespaced = compile_source(
            '<div v-html="secure.sanitize(payload)"></div>',
            'import * as secure from "teloce/secure";\nconst payload = input;',
        )
        assert "S1001" not in codes(namespaced)

        reviewed = compile_source(
            '<div v-html="trusted(payload, \'generated from a fixed template\')"></div>',
            'import { trusted } from "teloce/secure";\nconst payload = input;',
        )
        assert "S1001" not in codes(reviewed)

        missing_reason = compile_source(
            '<div v-html="trusted(payload)"></div>',
            'import { trusted } from "teloce/secure";\nconst payload = input;',
        )
        assert "S1001" in codes(missing_reason)

    def test_dynamic_url_bindings_require_safe_url(self):
        unsafe = compile_source('<a :href="next">go</a><img :src="avatar">', "const next = target; const avatar = url;")
        assert codes(unsafe).count("S1002") >= 2

        safe = compile_source(
            '<a :href="safeUrl(next)">go</a>',
            'import { safeUrl } from "teloce/secure";\nconst next = target;',
        )
        assert "S1002" not in codes(safe)

    def test_static_dangerous_urls_are_flagged(self):
        result = compile_source(
            '<a href="javascript:alert(1)">x</a>'
            '<img src="java&#x09;script:alert(1)">'
            '<a href="//evil.example/x">y</a>'
            '<img srcset="https://ok.example/a.png 1x, javascript:alert(1) 2x">'
        )
        assert codes(result).count("S1002") >= 4

    def test_blank_external_link_gets_rel_and_diagnostic(self):
        result = compile_source('<a href="https://example.com" target="_blank">docs</a>')
        assert "S1003" in codes(result)
        assert "noopener" in result["code"] and "noreferrer" in result["code"]
        assert "rel=\\\"noopener noreferrer\\\"" in result["code"] or "rel=\\\\\"noopener noreferrer\\\\\"" in result["code"]

    def test_blank_link_with_rel_has_no_diagnostic(self):
        result = compile_source('<a href="https://example.com" target="_blank" rel="noopener noreferrer">docs</a>')
        assert "S1003" not in codes(result)

    def test_safe_relative_urls_are_not_flagged(self):
        result = compile_source('<a href="/docs">docs</a><a href="mailto:hi@example.com">mail</a>')
        assert "S1002" not in codes(result)


class TestScriptAndExpressionDiagnostics:
    def test_inline_script_and_event_attributes(self):
        result = compile_template_only('<script>window.x = 1</script><button onclick="alert(1)">x</button>')
        assert codes(result).count("S1004") >= 2

    def test_event_expression_patterns(self):
        result = compile_source(
            '<button @click="eval(value)">a</button>'
            '<button @click="localStorage.setItem(\'token\', value)">b</button>'
            '<button @click="location.href = next">c</button>'
            '<button @click="postMessage(value, \'*\')">d</button>'
            '<button @click="el.innerHTML = value">e</button>',
            "const value = x; const next = y; const el = node;",
        )
        found = codes(result)
        assert "S1004" in found
        assert "S1010" in found
        assert "S1007" in found
        assert "S1001" in found

    def test_script_patterns(self):
        result = compile_source(
            "<p>{{ value }}</p>",
            """
const value = input;
function run(el, msg) {
  eval(input);
  document.write(input);
  new Function(input);
  parent.postMessage(msg, "*");
  el.innerHTML = input;
  el.insertAdjacentHTML("beforeend", input);
  Object.setPrototypeOf({}, input);
  localStorage.setItem("authToken", input);
  sessionStorage.password = input;
  location.href = input;
  location.replace(input);
}
""",
        )
        found = codes(result)
        for expected in ("S1004", "S1001", "S1008", "S1010", "S1007"):
            assert expected in found, f"missing {expected}: {found}"

    def test_safe_script_patterns_are_not_flagged(self):
        result = compile_source(
            "<p>{{ value }}</p>",
            """
const value = input;
function go() {
  const total = 1 + 2;
  localStorage.setItem("theme", "dark");
  location.href = "/account";
  location.replace("/home");
  el.textContent = input;
}
""",
        )
        found = codes(result)
        for unexpected in ("S1004", "S1010", "S1007", "S1001"):
            assert unexpected not in found, f"unexpected {unexpected}: {found}"

    def test_imported_safe_redirect_and_url_helpers_are_not_flagged(self):
        result = compile_source(
            '<UiForm :action="validateUrl(path)" />',
            """
import { safeRedirect as validateRedirect, safeUrl as validateUrl } from "teloce/secure";
function go(path) { location.assign(validateRedirect(path)); }
""",
        )
        assert "S1002" not in codes(result)
        assert "S1007" not in codes(result)

    def test_prototype_member_access_in_templates(self):
        result = compile_source(
            '<p>{{ user.__proto__.role }}</p>'
            '<button @click="item.constructor.prototype.x = 1">x</button>'
            '<a :title="obj.__proto__">y</a>',
            "const user = data; const item = data; const obj = data;",
        )
        assert codes(result).count("S1008") >= 3

    def test_external_script_and_link_require_integrity(self):
        missing = compile_template_only(
            '<script src="https://cdn.example/lib.js"></script>'
            '<link rel="stylesheet" href="https://cdn.example/site.css">'
        )
        assert codes(missing).count("S1006") >= 2
        present = compile_template_only(
            '<script src="https://cdn.example/lib.js" integrity="sha384-abc"></script>'
            '<link rel="stylesheet" href="https://cdn.example/site.css" integrity="sha384-def">'
        )
        assert "S1006" not in codes(present)

    def test_iframe_checks(self):
        missing = compile_source('<iframe src="https://embed.example"></iframe>')
        assert "S1009" in codes(missing)
        combined = compile_source('<iframe src="https://embed.example" sandbox="allow-scripts allow-same-origin"></iframe>')
        assert "S1009" in codes(combined)
        srcdoc = compile_source('<iframe sandbox="" srcdoc="<b>x</b>"></iframe>')
        assert "S1009" in codes(srcdoc)
        good = compile_source('<iframe src="https://embed.example" sandbox="allow-scripts"></iframe>')
        assert "S1009" not in codes(good)

    def test_secret_scan_in_component_source(self):
        result = compile_source(
            "<p>{{ value }}</p>",
            "const value = 'AKIA1234567890ABCDEF';",
        )
        assert "S1005" in codes(result)
        finding = messages(result, "S1005")[0]
        assert "AKIA1234567890ABCDEF" not in finding["message"]
        assert "S1005" in [item["code"] for item in result["security"]["findings"]]


class TestSuppressionsAndStrictMode:
    def test_template_and_script_suppressions(self):
        result = compile_source(
            "<!-- teloce-ignore S1001: static trusted marketing copy -->\n"
            '<div v-html="payload"></div>\n'
            "<!-- teloce-ignore S1002: validated by the server -->\n"
            '<a :href="next">go</a>',
            "const payload = input;\nconst next = target;\nconst value = input;\n"
            "// teloce-ignore S1010: non-sensitive UI token\n"
            'localStorage.setItem("token", value);', 
        )
        found = codes(result)
        assert "S1001" not in found
        assert "S1002" not in found
        assert "S1010" not in found
        suppressed = result["security"]["suppressed"]
        assert {item["codes"][0] for item in suppressed} == {"S1001", "S1002", "S1010"}
        assert all(item["reason"] for item in suppressed)

    def test_suppression_without_reason_is_ignored(self):
        result = compile_source(
            "<!-- teloce-ignore S1001 -->\n<div v-html=\"payload\"></div>",
            "const payload = input;",
        )
        assert "S1001" in codes(result)

    def test_strict_mode_turns_findings_into_errors(self):
        result = compile_source('<div v-html="payload"></div>', "const payload = input;", security_strict=True)
        assert result["success"] is False
        errors = result["diagnostics"]["errors"]
        assert any(item["code"] == "S1001" for item in errors)
        assert result["security"]["strict"] is True

    def test_strict_mode_accepts_sanitized_html(self):
        result = compile_source(
            '<div v-html="sanitize(payload)"></div>',
            'import { sanitize } from "teloce/secure";\nconst payload = input;',
            security_strict=True,
        )
        assert result["success"] is True
        assert result["diagnostics"]["errors"] == []

    def test_development_prefix_and_release_silence(self):
        dev = Compiler({"dev": True}).compile(
            "<template><div v-html=\"x\"></div></template><script setup>const x = y;</script>",
            "App.vel",
        )
        dev_messages = [item["message"] for item in dev["diagnostics"]["warnings"] if item["code"] == "S1001"]
        assert dev_messages and dev_messages[0].startswith("[Teloce StrictMode] ")

        release = Compiler({"dev": False}).compile(
            "<template><div v-html=\"x\"></div></template><script setup>const x = y;</script>",
            "App.vel",
        )
        release_messages = [item["message"] for item in release["diagnostics"]["warnings"] if item["code"] == "S1001"]
        assert release_messages and not release_messages[0].startswith("[Teloce StrictMode] ")


class TestAnalyzeSource:
    def test_plain_javascript_file(self):
        findings, used = analyze_source(
            "export function go(el, next) {\n  el.innerHTML = next;\n  location.href = next;\n}\n",
            "static/js/app.js",
        )
        assert {finding.code for finding in findings} >= {"S1001", "S1007"}
        assert all(finding.line for finding in findings)
        assert used == []

    def test_html_file_uses_template_analysis(self):
        findings, _ = analyze_source(
            '<!doctype html><html><body><button onclick="alert(1)">x</button></body></html>',
            "templates/index.html",
        )
        assert any(finding.code == "S1004" for finding in findings)
