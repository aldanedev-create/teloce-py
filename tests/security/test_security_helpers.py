"""Tests for server-side security helpers: redirects, CSRF, CSP, SRI, headers, config, secrets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from teloce.security import (
    SecurityConfig,
    build_csp_policy,
    compute_sri,
    csrf_cookie_settings,
    csrf_token,
    extract_csrf_token,
    format_headers_file,
    generate_csp_artifact,
    load_security_config,
    redact_secret,
    safe_next_url,
    scan_project,
    scan_text,
    security_headers,
    validate_csrf,
    verify_csrf,
)
from teloce.security.suppressions import find_suppression, parse_suppressions


class TestSafeNextUrl:
    @pytest.mark.parametrize(
        "value",
        [
            "/dashboard",
            "/settings?tab=security#top",
            "relative/path",
            "?next=1",
        ],
    )
    def test_relative_targets_are_preserved(self, value):
        assert safe_next_url(value) == value

    @pytest.mark.parametrize(
        "value",
        [
            "https://evil.example/phish",
            "http://evil.example",
            "//evil.example/path",
            "/\\evil.example",
            "\\\\evil.example",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "https://app.test@evil.example/",
            "/%2f%2fevil.example",
            "https://evil.example\n/ok",
            "java\tscript:alert(1)",
            "&#106;avascript:alert(1)",
            "&amp;#106;avascript:alert(1)",
        ],
    )
    def test_unsafe_targets_fall_back(self, value):
        assert safe_next_url(value, "/login") == "/login"

    def test_same_origin_absolute_becomes_relative(self):
        assert safe_next_url("https://app.test/inside?x=1", base_url="https://app.test/") == "/inside?x=1"

    def test_allowed_origins_and_hosts(self):
        assert (
            safe_next_url(
                "https://partner.test/callback?ok=1",
                allowed_origins=["https://partner.test"],
            )
            == "https://partner.test/callback?ok=1"
        )
        assert (
            safe_next_url("https://docs.partner.test/guide", allowed_hosts=["docs.partner.test"])
            == "https://docs.partner.test/guide"
        )
        assert safe_next_url("https://evil.test/", allowed_origins=["https://partner.test"]) == "/"


class TestCsrf:
    def test_tokens_are_random_and_verifiable(self):
        first = csrf_token()
        second = csrf_token()
        assert first != second
        assert len(first) >= 20
        assert verify_csrf(first, first)
        assert not verify_csrf(first, second)
        assert not verify_csrf(None, first)
        assert not verify_csrf(first, "")

    def test_extract_prefers_header_then_form_then_cookie(self):
        headers = {"x-csrftoken": "header-token"}
        assert extract_csrf_token(headers, {"csrftoken": "cookie-token"}, {"csrf_token": "form-token"}) == "header-token"
        assert extract_csrf_token({}, {"csrftoken": "cookie-token"}, {"csrf_token": "form-token"}) == "form-token"
        assert extract_csrf_token({}, "csrftoken=cookie-token") == "cookie-token"
        assert extract_csrf_token({}, "theme=dark; csrftoken=cookie-token; other=1") == "cookie-token"
        assert extract_csrf_token({}, {}, {}) is None

    def test_validate_safe_methods_and_mutating_methods(self):
        token = csrf_token()
        assert validate_csrf("GET") is True
        assert validate_csrf("HEAD") is True
        assert validate_csrf("POST") is False
        assert validate_csrf("POST", expected=token, headers={"X-CSRFToken": token}) is True
        assert validate_csrf("POST", expected=token, headers={"X-CSRFToken": "wrong"}) is False
        assert validate_csrf("DELETE", expected=token, form={"csrf_token": token}) is True
        # Double-submit fallback uses the cookie as expected token.
        assert validate_csrf("POST", headers={"X-CSRFToken": "abc"}, cookies={"csrftoken": "abc"}) is True
        assert validate_csrf("POST", headers={"X-CSRFToken": "abc"}, cookies={"csrftoken": "other"}) is False

    def test_cookie_settings_reject_unsafe_combinations(self):
        settings = csrf_cookie_settings(secure=True, httponly=False, samesite="Lax", max_age=3600)
        assert settings == {
            "path": "/",
            "secure": True,
            "httponly": False,
            "samesite": "Lax",
            "max_age": 3600,
        }
        with pytest.raises(ValueError):
            csrf_cookie_settings(samesite="None", secure=False)
        with pytest.raises(ValueError):
            csrf_cookie_settings(samesite="invalid")


class TestCspAndIntegrity:
    def test_compute_sri(self):
        assert compute_sri(b"", "sha256") == "sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU="
        assert compute_sri("hello", "sha384").startswith("sha384-")
        with pytest.raises(ValueError):
            compute_sri("x", "md5")

    def test_build_policy_defaults_and_hashes(self):
        policy = build_csp_policy(
            script_hashes=["'sha256-abc'"],
            style_hashes=["'sha256-def'"],
            nonce="abc123",
        )
        assert "default-src 'self'" in policy["policy"]
        assert "object-src 'none'" in policy["policy"]
        assert "base-uri 'self'" in policy["policy"]
        assert "frame-ancestors 'none'" in policy["policy"]
        assert "form-action 'self'" in policy["policy"]
        assert "'sha256-abc'" in policy["directives"]["script-src"]
        assert "'sha256-def'" in policy["directives"]["style-src"]
        assert "'nonce-abc123'" in policy["directives"]["script-src"]
        assert policy["nonce"] == "abc123"
        assert policy["verified"] is False

    def test_build_policy_rejects_unsafe_eval_and_bad_nonce(self):
        with pytest.raises(ValueError):
            build_csp_policy(SecurityConfig(csp_extra_directives={"script-src": "'self' 'unsafe-eval'"}))
        with pytest.raises(ValueError):
            build_csp_policy(nonce='bad" nonce')

    def test_headers_and_headers_file(self):
        headers = security_headers({"headers": {"hsts": True}})
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "Content-Security-Policy" in headers
        assert headers["Strict-Transport-Security"].startswith("max-age=31536000")
        assert "includeSubDomains" in headers["Strict-Transport-Security"]
        text = format_headers_file(headers)
        assert text.startswith("/*\n")
        assert "  X-Content-Type-Options: nosniff\n" in text

    def test_headers_skip_hsts_by_default_and_support_report_only(self):
        default_headers = security_headers()
        assert "Strict-Transport-Security" not in default_headers
        report_only = security_headers({"csp": {"report_only": True}})
        assert "Content-Security-Policy-Report-Only" in report_only
        assert "Content-Security-Policy" not in report_only

    def test_collect_csp_inputs_hashes_inline_code_and_flags_handlers(self, tmp_path: Path):
        (tmp_path / "index.html").write_text(
            "<!doctype html><html><head><style>body{color:red}</style></head>"
            "<body><button onclick=\"alert(1)\">x</button><a href=\"javascript:alert(1)\">y</a>"
            "<script>window.__x = 1</script></body></html>",
            encoding="utf-8",
        )
        artifact = generate_csp_artifact(tmp_path, SecurityConfig())
        codes = {item["code"] for item in artifact["limitations"]}
        assert "CSP_INLINE_EVENT_HANDLERS" in codes
        assert "CSP_JAVASCRIPT_URL" in codes
        assert artifact["blocking"] is True
        assert artifact["inline_hashes"]["script-src"]
        assert artifact["inline_hashes"]["style-src"]


class TestConfigLoading:
    def test_defaults_and_overrides(self):
        config = load_security_config(overrides={"strict": True, "csp": {"enabled": False}})
        assert config.strict is True
        assert config.csp_enabled is False
        assert config.secrets_scan is True

    def test_json_config_and_pyproject_merge(self, tmp_path: Path):
        (tmp_path / "teloce.config.json").write_text(
            json.dumps({"security": {"secrets": {"scan": False}, "csp": {"script_src": ["'self'", "https://cdn.example"]}}}),
            encoding="utf-8",
        )
        (tmp_path / "pyproject.toml").write_text(
            "[tool.teloce.security]\nstrict = true\n\n"
            "[tool.teloce.security.secrets]\nscan = true\n",
            encoding="utf-8",
        )
        config = load_security_config(tmp_path)
        assert config.strict is True
        # teloce.config.json is the project-native config and wins over
        # pyproject.toml; explicit overrides win over both.
        assert config.secrets_scan is False
        assert config.csp_script_src == ["'self'", "https://cdn.example"]
        overridden = load_security_config(tmp_path, {"strict": False, "secrets": {"scan": False}})
        assert overridden.strict is False
        assert overridden.secrets_scan is False


class TestSuppressions:
    def test_valid_suppression_requires_reason_and_code(self):
        source = (
            "<!-- teloce-ignore S1001: reviewed by security -->\n"
            "<!-- teloce-ignore S1001 -->\n"
            "// teloce-ignore S1010: token is non-sensitive\n"
            "/* teloce-ignore S1002, S1003: partner links */\n"
        )
        suppressions = parse_suppressions(source, "App.vel")
        assert [(item.codes, item.reason) for item in suppressions] == [
            (("S1001",), "reviewed by security"),
            (("S1010",), "token is non-sensitive"),
            (("S1002", "S1003"), "partner links"),
        ]
        first = suppressions[0]
        assert find_suppression(suppressions, "S1001", first.line + 1) is first
        assert find_suppression(suppressions, "S1001", first.line + 5) is None
        assert find_suppression(suppressions, "S1002", first.line + 1) is None


class TestSecretScanner:
    FAKE_AWS = "AKIA1234567890ABCDEF"
    FAKE_GENERIC = "api_key = 's3cr3tValu3xyz'"

    def test_scan_text_finds_and_redacts_without_echoing_secret(self):
        findings, suppressed = scan_text(
            f"const aws = '{self.FAKE_AWS}';\n{self.FAKE_GENERIC}\n",
            "App.vel",
        )
        rules = {finding.rule for finding in findings}
        assert "aws-access-key" in rules
        assert "generic-secret" in rules
        assert suppressed == []
        rendered = json.dumps([finding.to_dict() for finding in findings], ensure_ascii=False)
        assert self.FAKE_AWS not in rendered
        assert "s3cr3tValu3xyz" not in rendered
        assert "…" in rendered

    def test_placeholders_and_disabled_scan_are_ignored(self):
        findings, _ = scan_text(
            "const aws = 'AKIAIOSFODNN7EXAMPLE';\napi_key = 'your_api_key_here';\n",
            "App.vel",
        )
        assert findings == []
        disabled = SecurityConfig(secrets_scan=False)
        findings, _ = scan_text(f"const aws = '{self.FAKE_AWS}';", "App.vel", disabled)
        assert findings == []

    def test_suppression_comment_and_config_suppression(self):
        findings, suppressed = scan_text(
            f"// teloce-ignore S1005: fake fixture value\nconst aws = '{self.FAKE_AWS}';\n",
            "App.vel",
        )
        assert findings == []
        assert suppressed and suppressed[0]["reason"] == "fake fixture value"
        config = SecurityConfig(secret_suppressions=[{"pattern": r"AKIA1234", "reason": "test fixture"}])
        findings, suppressed = scan_text(f"const aws = '{self.FAKE_AWS}';", "App.vel", config)
        assert findings == []
        assert suppressed and suppressed[0]["reason"] == "test fixture"

    def test_custom_pattern_and_redact(self):
        config = SecurityConfig(secret_patterns=[{"name": "internal", "pattern": r"INT-[0-9]{6}", "severity": "high"}])
        findings, _ = scan_text("const id = 'INT-123456';", "App.vel", config)
        assert [finding.rule for finding in findings] == ["internal"]
        assert redact_secret("abcdefghij") == "abcd…ij"
        assert redact_secret("short") == "***"

    def test_scan_project_skips_tests_and_ignored_directories(self, tmp_path: Path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "App.vel").write_text(f"const key = '{self.FAKE_AWS}';\n", encoding="utf-8")
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_secret.py").write_text(f"KEY = '{self.FAKE_AWS}'\n", encoding="utf-8")
        (tmp_path / "node_modules").mkdir()
        (tmp_path / "node_modules" / "dep.js").write_text(f"const key = '{self.FAKE_AWS}';\n", encoding="utf-8")
        result = scan_project(tmp_path)
        assert result.status == "findings"
        assert [finding.file for finding in result.findings] == ["src/App.vel"]
        assert result.files_scanned == 1
        assert result.to_dict()["limitations"]
