# Errors and diagnostics

Compiler errors identify the source file and the failing phase when possible. Common causes are mismatched template tags, invalid component structure, unresolved local imports, malformed directives, and unsupported script syntax.

When debugging:

1. run `teloce build` or call `compile_file` for one component;
2. read the diagnostic before inspecting generated code;
3. validate the smallest failing component;
4. run browser tests for event, loop, and router behavior.

## Readable CLI diagnostics

Compile one file while developing:

```bash
teloce compile static/js/App.vel
```

The command reports the severity, diagnostic code, source path, line and
column when the parser knows them, and a concrete `Fix:` suggestion. For
example, an unclosed component tells you to check matching template, script,
style, and HTML closing tags. Use the machine-readable form for an editor or
CI integration:

```bash
teloce compile static/js/App.vel --json
```

The JSON result keeps `errors`, `warnings`, `info`, and `hints`, including
`filename`, `line`, `column`, `code`, `suggestions`, and `notes`. Fix the first
error before chasing later generated-code or browser errors; later messages
may be consequences of the first malformed block.

## Common diagnostics

| Problem | Likely cause | Check |
|---|---|---|
| Missing mount output | HTML selector or generated asset path is wrong | Browser network tab and mount point |
| Mismatched closing tag | Invalid SFC template structure | Pair every non-void tag |
| Import cannot be resolved | Incorrect relative path or unsupported external import | Build from the entry component |
| UI does not update | State was not changed through reactive data/signal | Confirm the event and state value |
| API works but UI is empty | Response shape differs from the expression | Inspect network response JSON |
| Styles do not apply | Wrong output path or selector scope | Inspect generated CSS and DOM marker |

Compiler diagnostics are not a substitute for server logs or browser console
errors. Capture both when reporting an issue.

## Security diagnostics (`S1001`–`S1010`)

Security findings use the `S` prefix and are warnings in normal mode and
errors in strict mode (`security.strict = true` or `teloce build
--strict-security`). They cover unsafe `v-html` (`S1001`), dynamic/static
dangerous URLs (`S1002`), missing `rel` on `_blank` links (`S1003`), inline
scripts/events and dangerous expressions (`S1004`), client-side secrets
(`S1005`), missing SRI (`S1006`), unsafe redirects (`S1007`), prototype
pollution (`S1008`), unsafe iframes (`S1009`) and credential storage (`S1010`).

Fix the source with `teloce/secure` helpers (`sanitize`, `safeUrl`,
`safeRedirect`) or add an audited suppression with a code and reason:

```html
<!-- teloce-ignore S1001: reviewed static marketing markup -->
<div v-html="body"></div>
```

```bash
teloce build --security-report --strict-security
```

The full rule table, suppression syntax and report format are in
[Security diagnostics](security/security-diagnostics.md).
