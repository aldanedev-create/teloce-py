# Secret scanning

Browser-delivered code and values embedded in frontend builds are public. The
secret scanner finds common accidental credentials in client-facing source and
build inputs, redacts matches, and records suppressions. It is a safety net,
not a guarantee: a clean scan does not prove no secret is present.

## What is scanned

`scan_project(root, config, exclude_paths=[...])` walks the project and scans
text files with client-facing/build extensions (`.vel`, `.html`, `.js`, `.ts`,
`.json`, `.toml`, `.yaml`, `.env`, `.css`-adjacent config formats, etc.; see
`_TEXT_EXTENSIONS` in `src/teloce/security/secrets.py`). It skips binary files,
files larger than 2 MB, and common generated/dependency/test/doc directories:
`.git`, `node_modules`, `dist`, `build`, `.venv`, `venv`, `__pycache__`,
`coverage`, `xerj-data`, `tests`, `test`, `__tests__`, `docs`, `benchmarks`.
The build report also excludes the configured output directory.

Built-in patterns:

- private key headers;
- AWS access key IDs (`AKIA...`, `ASIA...`, `AIDA...`, `AROA...`);
- GitHub tokens (`ghp_...`, `github_pat_...`);
- Slack tokens (`xox[baprs]-...`);
- Google API keys (`AIza...`);
- Stripe secret keys (`sk_live_...`, `rk_test_...`);
- JWTs (`eyJ...`);
- database URLs with embedded credentials;
- generic `api_key`/`secret`/`token`/`password`/... assignments with a quoted
  value of 8+ characters.

Placeholder-like values (`example`, `placeholder`, `changeme`, `your_...`,
`dummy`, `redacted`, `replace_me`, `***`, `xxxxxx`, `<...>`) are ignored.

## Redaction

Findings never echo the full secret. `redact_secret(value)` keeps a short
prefix/suffix (`abcd…ij`) or returns `***` for short values. The report and
`scan_text()` output contain only the redacted form, rule name, file, line and
column.

```python
from teloce.security import scan_project, scan_text

findings, suppressed = scan_text('const key = "AKIA1234567890ABCDEF";', "App.vel")
for finding in findings:
    print(finding.rule, finding.redacted, finding.line)
```

## Configuration

```json
{
  "security": {
    "secrets": {
      "scan": true,
      "patterns": [
        {
          "name": "internal-token",
          "pattern": "INT-[0-9]{6}",
          "severity": "high",
          "message": "Internal token"
        }
      ],
      "suppressions": [
        { "pattern": "AKIA1234", "reason": "documented test fixture" }
      ]
    }
  }
}
```

or in `pyproject.toml`:

```toml
[tool.teloce.security.secrets]
scan = true
```

Set `scan = false` to disable the scanner (the build report then shows zero
findings; this is not recommended). Custom patterns are Python regular
expressions with optional `ignore_case`, `severity`, `message` and
`value_group` fields. Invalid regexes are ignored rather than crashing a build.

## Suppressions

Inline suppression comments must include the code `S1005` and a non-empty
reason:

```js
// teloce-ignore S1005: fake value used in documentation
const key = "AKIA1234567890ABCDEF";
```

HTML/block comments work too:

```html
<!-- teloce-ignore S1005: example fixture -->
```

A bare `teloce-ignore S1005` without a reason is ignored, so the finding is
still reported. Config suppressions require both `pattern` and `reason`.
Suppressed findings appear in the report under `secrets.suppressions` and are
counted in `diagnostics.suppressed`.

## Report output

`teloce build --security-report` writes `security-report.json` with:

```json
{
  "secrets": {
    "status": "clean",
    "files_scanned": 42,
    "findings": [],
    "suppressions": [],
    "skipped_binary": 0,
    "limitations": [
      "Browser-delivered code and values embedded in frontend builds are public.",
      "A clean scan cannot prove that no secret is present."
    ]
  }
}
```

Compiler diagnostics also emit `S1005` for findings in component source, with
the same redaction.

## What to do when a secret is found

1. Treat it as compromised: revoke/rotate it immediately, even if it was only
   in a development build or source map.
2. Remove it from source and history (rewrite git history if needed).
3. Replace it with a server-side secret injected at runtime, not a build-time
   client value.
4. If the value is a deliberate test fixture, add an explained suppression or
   move it under an ignored test directory.

## Limitations

- Regex-based scanning only catches known formats and simple assignments; it
  will miss custom encodings, split strings, binary blobs and secrets fetched
  at runtime.
- Scanning is not a substitute for secret management, least-privilege tokens and
  rotation.
- Anything shipped to the browser is public, including values in source maps,
  HTML comments and JSON embedded in pages.
- Suppressions are trusted developer assertions; review them in code review.
- `.env` files are scanned when present; do not commit real `.env` files.

## Tests

`tests/security/test_security_helpers.py::TestSecretScanner` and
`tests/security/test_security_build.py::TestSecurityReportBuild::test_secret_findings_are_reported_redacted`.
