"""Build integration tests for security reports, CSP, headers, SRI and strict mode."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from teloce.build.builder import Builder
from teloce.security import compute_sri


def make_project(root: Path, *, app: str | None = None, config: dict | None = None) -> None:
    (root / "templates").mkdir(parents=True, exist_ok=True)
    (root / "templates" / "index.html").write_text(
        "<!doctype html><html><head></head><body>"
        '<div id="app"></div><script type="module" src="/static/App.js"></script>'
        "</body></html>",
        encoding="utf-8",
    )
    (root / "App.vel").write_text(
        app
        or (
            "<template>\n"
            '  <main class="app"><h1>{{ title }}</h1>'
            '<a href="https://example.com/docs" target="_blank">Docs</a></main>\n'
            "</template>\n"
            "<script setup>\n"
            'import { sanitize } from "teloce/secure";\n'
            'const title = "Security Demo";\n'
            'const body = sanitize("<b>ok</b>");\n'
            "</script>\n"
            "<style>\n.app { color: #333; }\n</style>\n"
        ),
        encoding="utf-8",
    )
    if config is not None:
        (root / "teloce.config.json").write_text(json.dumps(config), encoding="utf-8")


def build(root: Path, **options) -> dict:
    defaults = {
        "minify": False,
        "bundle": False,
        "clean": True,
        "spa": False,
        "source_maps": False,
    }
    return Builder({**defaults, **options}).build(root, root / "dist")


class TestSecurityReportBuild:
    def test_report_outputs_and_manifest_integrity(self, tmp_path: Path):
        make_project(tmp_path)
        result = build(tmp_path, security_report=True)
        assert result["failed"] == 0, result["errors"]
        out = tmp_path / "dist"

        report_path = out / "security-report.json"
        headers_path = out / "_headers"
        csp_path = out / "security" / "csp.json"
        assert report_path.is_file()
        assert headers_path.is_file()
        assert csp_path.is_file()

        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report["version"] == 1
        assert report["strict"] is False
        assert report["files_scanned"] >= 2
        assert report["diagnostics"]["errors"] == 0
        assert report["diagnostics"]["warnings"] >= 1  # S1003 auto-fixed target=_blank link
        assert report["diagnostics"]["suppressed"] == 0
        assert report["secrets"]["status"] == "clean"
        assert report["integrity"]["status"] == "generated"
        assert report["integrity"]["algorithm"] == "sha384"
        assert report["csp"]["status"] == "generated"
        assert report["csp"]["verified"] is False
        assert report["outputs"]["report"] == "security-report.json"
        assert report["limitations"]

        assets = report["integrity"]["assets"]
        assert "App.js" in assets
        assert "static/secure.js" in assets
        for relative, metadata in assets.items():
            assert metadata["integrity"] == compute_sri((out / relative).read_bytes(), "sha384")
            assert metadata["integrity"].startswith("sha384-")

        headers_text = headers_path.read_text(encoding="utf-8")
        assert headers_text.startswith("/*\n")
        assert "X-Content-Type-Options: nosniff" in headers_text
        assert "Content-Security-Policy:" in headers_text
        assert "Strict-Transport-Security" not in headers_text

        csp = json.loads(csp_path.read_text(encoding="utf-8"))
        assert "default-src 'self'" in csp["policy"]
        assert csp["inline_hashes"]["style-src"]  # component CSS is hashed for style-src

        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["integrity"] == assets
        for entry in manifest["files"]:
            if entry["output"] in assets:
                assert entry["integrity"] == assets[entry["output"]]["integrity"]

    def test_rel_transform_applied_to_compiled_output(self, tmp_path: Path):
        make_project(
            tmp_path,
            app='<template><a href="https://example.com" target="_blank">x</a></template>',
        )
        result = build(tmp_path)
        assert result["failed"] == 0
        code = (tmp_path / "dist" / "App.js").read_text(encoding="utf-8")
        assert "noopener" in code and "noreferrer" in code

    def test_secret_findings_are_reported_redacted(self, tmp_path: Path):
        fake = "AKIA1234567890ABCDEF"
        make_project(
            tmp_path,
            app=(
                "<template><p>{{ value }}</p></template>\n"
                f"<script setup>const value = '{fake}';</script>\n"
            ),
        )
        result = build(tmp_path, security_report=True)
        assert result["failed"] == 0
        report_text = (tmp_path / "dist" / "security-report.json").read_text(encoding="utf-8")
        assert fake not in report_text
        report = json.loads(report_text)
        assert report["secrets"]["status"] == "findings"
        assert report["secrets"]["findings"]
        assert report["secrets"]["findings"][0]["redacted"]
        assert any(item["code"] == "S1005" for item in report["diagnostics"]["findings"])
        assert any(item["code"] == "S1005" for item in result["security"]["findings"])

    def test_suppressed_findings_are_counted(self, tmp_path: Path):
        make_project(
            tmp_path,
            app=(
                "<template>\n"
                "<!-- teloce-ignore S1001: reviewed markup -->\n"
                '<div v-html="body"></div>\n'
                "</template>\n"
                '<script setup>const body = "<b>x</b>";</script>\n'
            ),
        )
        result = build(tmp_path, security_report=True)
        report = result["security_report"]
        assert report["diagnostics"]["suppressed"] == 1
        assert report["diagnostics"]["suppressed_findings"][0]["reason"] == "reviewed markup"

    def test_csp_disabled_and_hsts_enabled(self, tmp_path: Path):
        make_project(
            tmp_path,
            config={
                "security": {
                    "csp": {"enabled": False},
                    "headers": {"hsts": True},
                }
            },
        )
        result = build(tmp_path, security_report=True)
        assert result["failed"] == 0
        report = result["security_report"]
        assert report["csp"]["status"] == "disabled"
        headers_text = (tmp_path / "dist" / "_headers").read_text(encoding="utf-8")
        assert "Strict-Transport-Security: max-age=31536000; includeSubDomains" in headers_text
        assert "Content-Security-Policy:" not in headers_text

    def test_integrity_can_be_disabled(self, tmp_path: Path):
        make_project(tmp_path, config={"security": {"integrity": False}})
        result = build(tmp_path, security_report=True)
        assert result["security_report"]["integrity"]["status"] == "skipped"
        manifest = json.loads((tmp_path / "dist" / "manifest.json").read_text(encoding="utf-8"))
        assert "integrity" not in manifest


class TestStrictSecurityBuild:
    def test_strict_mode_fails_build_on_findings(self, tmp_path: Path):
        make_project(
            tmp_path,
            app='<template><div v-html="body"></div></template><script setup>const body = input;</script>',
        )
        result = build(tmp_path, security={"strict": True})
        assert result["failed"] >= 1
        assert any("S1001" in str(item) for item in result["errors"])

    def test_strict_mode_from_project_config(self, tmp_path: Path):
        make_project(
            tmp_path,
            app='<template><div v-html="body"></div></template><script setup>const body = input;</script>',
            config={"security": {"strict": True}},
        )
        result = build(tmp_path)
        assert result["failed"] >= 1

    def test_strict_report_records_errors_and_fails(self, tmp_path: Path):
        make_project(
            tmp_path,
            app='<template><div v-html="body"></div></template><script setup>const body = input;</script>',
        )
        result = build(tmp_path, security={"strict": True}, security_report=True)
        report = json.loads((tmp_path / "dist" / "security-report.json").read_text(encoding="utf-8"))
        assert report["strict"] is True
        assert report["diagnostics"]["errors"] >= 1
        assert any(item["file"] == "<security>" for item in result["errors"])

    def test_strict_mode_does_not_reuse_non_strict_cache(self, tmp_path: Path):
        make_project(
            tmp_path,
            app='<template><div v-html="body"></div></template><script setup>const body = input;</script>',
        )
        first = build(tmp_path)
        assert first["failed"] == 0
        second = build(tmp_path, security={"strict": True})
        assert second["failed"] >= 1

    def test_embed_script_uses_explicit_postmessage_origin(self, tmp_path: Path):
        make_project(tmp_path)
        result = build(tmp_path, embed={"enabled": True})
        assert result["failed"] == 0
        index = (tmp_path / "dist" / "index.html").read_text(encoding="utf-8")
        assert 'postMessage({type:"teloce:embed-resize",height:entries[0].contentRect.height},targetOrigin)' in index
        assert 'height:entries[0].contentRect.height},"*")' not in index

    def test_strict_mode_passes_for_sanitized_markup(self, tmp_path: Path):
        make_project(
            tmp_path,
            app=(
                "<template><div v-html=\"sanitize(body)\"></div></template>\n"
                '<script setup>\nimport { sanitize } from "teloce/secure";\n'
                'const body = "<b>x</b>";\n</script>\n'
            ),
        )
        result = build(tmp_path, security={"strict": True})
        assert result["failed"] == 0, result["errors"]


class TestSecurityCli:
    def test_cli_security_report(self, tmp_path: Path):
        make_project(tmp_path)
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
        completed = subprocess.run(
            [sys.executable, "-m", "teloce", "build", "--security-report", "--no-bundle", "--no-minify"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
            check=False,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert "Security Report" in completed.stdout
        assert "Files scanned:" in completed.stdout
        assert "Security diagnostics:" in completed.stdout
        assert "Secret scanning:" in completed.stdout
        assert "Asset integrity:" in completed.stdout
        assert "Content Security Policy:" in completed.stdout
        assert (tmp_path / "dist" / "security-report.json").is_file()
        assert (tmp_path / "dist" / "_headers").is_file()
        assert (tmp_path / "dist" / "security" / "csp.json").is_file()

    def test_cli_strict_security_fails(self, tmp_path: Path):
        make_project(
            tmp_path,
            app='<template><div v-html="body"></div></template><script setup>const body = input;</script>',
        )
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
        completed = subprocess.run(
            [sys.executable, "-m", "teloce", "build", "--strict-security", "--security-report", "--no-bundle", "--no-minify"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
            check=False,
        )
        assert completed.returncode == 1, completed.stdout + completed.stderr
        assert "S1001" in completed.stdout
        assert (tmp_path / "dist" / "security-report.json").is_file()
