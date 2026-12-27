# Directive Audit

Status: Phase 1 baseline, recorded before Phase 2 fixes. No runtime or compiler
fixes were made during this audit; later changes do not alter these baseline
results.

## Method and limits

The audit distinguishes behavior covered by passing repository tests from
combinations that those tests do not exercise. Most DOM assertions run in
jsdom, not a browser. This environment has Node and jsdom but does not have
Playwright or Chromium, so real-browser checks are **not tested**. Component
tags and slots are also not systematically tested for the directive cases
below; those cases are marked **not tested** rather than inferred from native
element coverage.

| Directive | Case | Result | Test file | Notes |
| --- | --- | --- | --- | --- |
| `v-if`, `v-else-if`, `v-else` | Initial native-element rendering | pass | `tests/generated/test_generated_javascript.py` | Generated fixture includes all three forms. |
| `v-if`, `v-else-if`, `v-else` | Branch changes and removal cleanup | not tested | — | The branch-update regression cases use `<if condition>`, not the `v-if` aliases. |
| `v-if`, `v-else-if`, `v-else` | Updates of each `v-else-if` predicate | not tested | — | Fixture checks the initial branch only. |
| `<if condition>` | Initial render, branch update and removed listener cleanup | pass | `tests/integration/test_compiled_runtime_audit.py` | Covered in jsdom using native children. |
| `<if condition>` | Component-tag and slot content cases | not tested | — | |
| `v-for` | Initial render, row scope, keyed reorder and row update | pass | `tests/integration/test_compiled_runtime_audit.py` | `keyed-list` checks retained nodes and updated row text. |
| `<for each>` | Initial render | pass | `tests/generated/test_generated_javascript.py` | Fixture includes `<for each="item in items">`. |
| `<for each>` | Collection updates and cleanup | not tested | — | The reorder test uses the long-form `<for>` attributes, not `each`. |
| `:key` | Stable node identity after reorder | pass | `tests/integration/test_compiled_runtime_audit.py` | Covered by `keyed-list`. |
| `v-virtual-for` | Bounded initial render with zero overscan | pass | `tests/runtime/compiled.test.mjs` | Also exercised by the optimized and unoptimized runtime audit. |
| `v-virtual-for` | Scrolling updates, row cleanup and component/slot usage | not tested | `tests/runtime/compiled.test.mjs` | The test unmounts but does not assert viewport-driven updates or cleanup effects. |
| `v-memo` | Initial fixture render | pass | `tests/generated/test_generated_javascript.py` | Present in the documented-directives fixture; no focused assertion of memo behavior. |
| `v-memo` | Dependency changes, skipped updates and cleanup | not tested | — | |
| `@event`, `v-on` | Native event handlers, updates and listener cleanup | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | Compiled runtime event tests include removal cleanup. |
| `@event`, `v-on` | `.prevent`, `.stop`, `.once`, `.enter` | pass | `tests/runtime/compiled.test.mjs` | `.prevent`/`.once`, `.enter`, and `v-on:click.stop` are in the regression cases. |
| `@event`, `v-on` | `.self` modifier | not tested | — | |
| `@event`, `v-on` | Component-tag handlers and handlers in slots | not tested | — | |
| `:attr`, `v-bind` | Native attributes, class, style and boolean attributes | pass | `tests/runtime/compiled.test.mjs` | Binding test covers rendering and reactive updates. |
| `$attrs` | Forwarded attributes and rejection of unsafe attributes | pass | `tests/integration/test_compiled_runtime_audit.py` | `forwarded-attributes` checks safe title and rejects unsafe URL/event attributes. |
| `:class`, `:style` | Native class/style bindings | pass | `tests/runtime/compiled.test.mjs` | Covered with other bindings. |
| `:attr`, `v-bind`, `$attrs`, `:class`, `:style` | Component-tag/slot forwarding and updates | not tested | — | Native-element coverage does not establish component behavior. |
| `v-model` | Native text input, checkbox, checkbox array, radio and single select | pass | `tests/runtime/compiled.test.mjs` | Includes state writes and watcher teardown. |
| `v-model` | Runtime `.trim`, `.number` and IME composition behavior | pass | `tests/runtime/compiled.test.mjs` | Runtime control tests use normalized `data-teloce-model` attributes. |
| `v-model` | Source syntax `.trim`, `.number` and `.lazy` compilation | not tested | — | The native directive modifier syntax is not directly compiled and asserted by these runtime tests. |
| `v-model.lazy` | Native control event choice | not tested | — | The select test checks selection synchronization and watcher teardown, not the `.lazy` modifier. |
| `v-model` | Textarea, number input and multiple select | not tested | — | |
| `v-model` | `:model` alias | pass | `tests/generated/test_generated_javascript.py` | Fixture includes the alias; reactive behavior is not asserted separately. |
| `v-model` | Component model prop, emitted update and native child-input isolation | not tested | — | The proposal reports this as a known gap; no in-repository reproduction was run in Phase 1. |
| `v-model` | Model on a component tag or through a slot | not tested | — | |
| `v-show`, `:show` | Initial display and binding update | pass | `tests/runtime/compiled.test.mjs` | Native binding coverage includes `v-show`; generated fixture includes `:show`. |
| `v-hide` | Initial display, updates and cleanup | not tested | — | |
| `v-show`, `:show`, `v-hide` | Component-tag and slot cases | not tested | — | |
| `v-text` | Initial text rendering | pass | `tests/runtime/compiled.test.mjs`; `tests/generated/test_generated_javascript.py` | |
| `v-text` | Reactive updates and teardown | not tested | — | |
| `v-html` | Initial HTML rendering and sanitization | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | Covers sanitized HTML and unsafe SVG URL removal. |
| `v-html` | Reactive replacement and teardown | not tested | — | |
| `transition:`, `in:`, `out:` | Enter/exit hooks and parsed options | pass | `tests/runtime/compiled.test.mjs` | jsdom tests stub the Web Animations API. |
| `transition:`, `in:`, `out:` | Real-browser animation behavior and custom transitions | not tested | — | No browser run or custom-transition integration case. |
| `animate:flip` | Reorder animation and cleanup | not tested | `tests/generated/test_generated_javascript.py` | The syntax occurs in the generated fixture, but no focused behavior assertion was found. |
| `use:action` | Native action mount, update and destroy | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | Covers returned-resource cleanup and removal. |
| `use:action` | Actions on component tags or slot content | not tested | — | |
| `custom v-name.modifiers` | Native custom directive mount, update, modifiers and cleanup | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_standalone_directive_contracts.py` | Also covers resource receiver preservation and loop scope. |
| `custom v-name.modifiers` | Component-tag and slot cases | not tested | — | |
| `v-data-table` | Native directive delegation and table-instance unmount | pass | `tests/runtime/compiled.test.mjs` | |
| `v-data-table` | `src` loading, empty/error states, reactive updates and cleanup | not tested | `tests/runtime/data-table.test.mjs` | Table utilities have CSV/fetch tests; directive-level `src` state coverage was not found. |
| `v-scrolly` | Steps added after binding, keyboard activation, observer cleanup and queued callbacks | pass | `tests/runtime/compiled.test.mjs` | |
| `v-step` | Step discovery and activation within scrolly | pass | `tests/runtime/compiled.test.mjs` | Covered as children of `v-scrolly`, not independently. |
| `v-chart-annotation` | Initial annotation text and managed-node cleanup | pass | `tests/runtime/compiled.test.mjs` | |
| `v-chart-annotation` | Reactive updates and component/slot usage | not tested | — | |
| `poll` | Fetch, state application, stop on unmount and stale-response handling | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | Includes timer and cleanup scenarios. |
| `live` | Adapter callbacks, stale callback rejection and unmount cleanup | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | WebSocket stale-callback scenario is also covered. |
| `data-teloce-link` | URL handling, navigation, updates and cleanup | not tested | — | The runtime contract describes the SPA link marker; no focused test was identified in this audit. |
| Supported SSR directives | SSR output for documented conditional/list/binding/model constructs | pass | `tests/integration/test_ast_ssr.py`; `tests/integration/test_ssr.py` | SSR suites passed; real-browser hydration is tracked separately below. |
| Supported SSR directives | Browser hydration and event behavior after hydration | not tested | `tests/integration/test_ssr_hydration_browser.py` | Browser tests were skipped because Playwright/Chromium are unavailable. |
| All listed directives | Component tags and component slots where relevant | not tested | — | No systematic component/slot directive matrix exists in the current suite. |

## Runtime and documentation inventory

The runtime contract and `docs/directives.md` include the listed template
directives. The runtime also implements deferred-rendering boundary markers
(`data-teloce-defer`, flush payloads and hydration markers) documented under
SSR/streaming; these are runtime markers rather than additional template
directives in the proposal's audit list. `data-teloce-link` is in the runtime
contract and was audited above.

## Commands and results

| Command | Result |
| --- | --- |
| `npm run test:runtime` | 173 passed, 0 failed. jsdom logged its expected unsupported canvas `toDataURL` warning during a passing chart-export test. |
| `pytest -q tests/integration/test_compiled_runtime_audit.py tests/integration/test_standalone_directive_contracts.py tests/integration/test_ssr_hydration_browser.py tests/integration/test_model_sync_browser.py` | 67 passed, 5 skipped. Browser/model checks were skipped. |
| `pytest -q tests/integration/test_ast_ssr.py tests/integration/test_ssr.py tests/integration/test_runtime_update_regressions.py tests/integration/test_runtime_late_render.py` | 47 passed, 2 skipped. |
| `pytest -q tests/generated/test_generated_javascript.py` | 8 passed. |

The standalone `npm run test:generated` command is not the supported entry
point: it requires fixture projects prepared by
`tests/generated/test_generated_javascript.py`. The pytest wrapper above ran
that suite successfully.
