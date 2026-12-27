# Directive Audit

Status: Post-fix audit snapshot updated from current repository evidence.
Only cases with passing automated assertions are marked pass; source presence,
fixtures and skipped browser runs are not used as pass evidence.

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
| `v-if`, `v-else-if`, `v-else` | Branch changes and removal cleanup | pass | `tests/integration/test_browser_e2e.py`; `tests/integration/test_standalone_browser.py`; `tests/runtime/dom.test.mjs` | Real Chromium coverage toggles `v-if` branches and cleans up component children; standalone/DOM loop and condition helpers exercise branch swaps and removed listeners. |
| `v-if`, `v-else-if`, `v-else` | Updates of each `v-else-if` predicate | not tested | `tests/integration/test_standalone_browser.py` | The browser case selects an initial `v-else-if` branch, but no test changes each predicate reactively. |
| `<if condition>` | Initial render, branch update and removed listener cleanup | pass | `tests/integration/test_compiled_runtime_audit.py` | Covered in jsdom using native children. |
| `<if condition>` | Component-tag and slot content cases | not tested | — | |
| `v-for` | Initial render, row scope, keyed reorder and row update | pass | `tests/integration/test_compiled_runtime_audit.py`; `tests/integration/test_browser_e2e.py`; `tests/runtime/dom.test.mjs` | The jsdom audit checks retained nodes and updated row text; Chromium checks keyed reorder and live row events. |
| `<for each>` | Initial render | pass | `tests/generated/test_generated_javascript.py` | Fixture includes `<for each="item in items">`. |
| `<for each>` | Collection updates and cleanup | not tested | — | The reorder test uses the long-form `<for>` attributes, not `each`. |
| `:key` | Stable node identity after reorder | pass | `tests/integration/test_compiled_runtime_audit.py` | Covered by `keyed-list`. |
| `v-virtual-for` | Bounded initial render with zero overscan | pass | `tests/runtime/compiled.test.mjs` | Also exercised by the optimized and unoptimized runtime audit. |
| `v-virtual-for` | Scrolling updates, row cleanup and component/slot usage | not tested | `tests/runtime/compiled.test.mjs` | The test unmounts but does not assert viewport-driven updates or cleanup effects. |
| `v-memo` | Initial fixture render | not tested | `tests/generated/test_generated_javascript.py` | Present in the documented-directives fixture, but no focused assertion of memo behavior. |
| `v-memo` | Dependency changes, skipped updates and cleanup | not tested | — | |
| `@event`, `v-on` | Native event handlers, updates and listener cleanup | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | Compiled runtime event tests include removal cleanup. |
| `@event`, `v-on` | `.prevent`, `.stop`, `.once`, `.enter` | pass | `tests/runtime/compiled.test.mjs` | `.prevent`/`.once`, `.enter`, and `v-on:click.stop` are in the regression cases. |
| `@event`, `v-on` | `.self` modifier | pass | `tests/runtime/dom.test.mjs` | The modifier unit test distinguishes bubbled child clicks from direct element clicks. |
| `@event`, `v-on` | Component-tag handlers and handlers in slots | not tested | — | |
| `:attr`, `v-bind` | Native attributes, class, style and boolean attributes | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_direct_dom.py`; `tests/integration/test_model_sync_browser.py` | Binding and direct-DOM/browser cases cover native attribute updates, including title; class/style setup remains covered by jsdom and fixtures. |
| `$attrs` | Forwarded attributes and rejection of unsafe attributes | pass | `tests/integration/test_compiled_runtime_audit.py` | `forwarded-attributes` checks safe title and rejects unsafe URL/event attributes. |
| `:class`, `:style` | Native class/style bindings | pass | `tests/runtime/compiled.test.mjs` | Covered with other bindings. |
| `:attr`, `v-bind`, `$attrs`, `:class`, `:style` | Component-tag/slot forwarding and updates | not tested | — | Native-element coverage does not establish component behavior. |
| `v-model` | Native text input, checkbox, checkbox array, radio and single select | pass | `tests/runtime/compiled.test.mjs` | Includes state writes and watcher teardown. |
| `v-model` | Runtime `.trim`, `.number` and IME composition behavior | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_model_sync_browser.py` | Runtime control tests and real Chromium state/DOM parity cover trim, number and composition behavior. |
| `v-model` | Source syntax `.trim`, `.number` and `.lazy` compilation | pass | `tests/integration/test_model_sync_browser.py`; `tests/compiler/test_template_lexer_parity.py` | Chromium compilation exercises all three native modifier forms; lexer parity includes modifier syntax. |
| `v-model.lazy` | Native control event choice | pass | `tests/integration/test_model_sync_browser.py` | Chromium `.lazy` coverage verifies input remains uncommitted until `change`. |
| `v-model` | Textarea, number input and multiple select | pass | `tests/integration/test_model_sync_browser.py` | Chromium coverage checks textarea, number coercion and array-backed multiple select. |
| `v-model` | `:model` alias | pass | `tests/generated/test_generated_javascript.py`; `tests/integration/test_standalone_browser.py` | Fixture includes the alias and Chromium exercises the standalone `:model`/input path. |
| `v-model` | Component model prop, emitted update and native child-input isolation | not tested | `tests/integration/test_component_imports.py`; `tests/integration/test_ui_components.py` | Component prop forwarding and `update:modelValue` emission are now covered, but the combined native child-input isolation case is not separately asserted. |
| `v-model` | Model on a component tag or through a slot | not tested | — | |
| `v-show`, `:show` | Initial display and binding update | not tested | `tests/generated/test_generated_javascript.py` | The generated fixture contains both forms, but no focused runtime assertion covers initial display or reactive updates. |
| `v-hide` | Initial display, updates and cleanup | not tested | — | |
| `v-show`, `:show`, `v-hide` | Component-tag and slot cases | not tested | — | |
| `v-text` | Initial text rendering | pass | `tests/runtime/compiled.test.mjs`; `tests/generated/test_generated_javascript.py` | |
| `v-text` | Reactive updates and teardown | pass | `tests/integration/test_compiled_runtime_audit.py`; `tests/integration/test_direct_dom.py` | jsdom direct-text coverage preserves the text node while updating it; Chromium direct-DOM coverage verifies reactive text/attribute updates. |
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
| `v-scrolly` | Steps added after binding, keyboard activation, observer cleanup and queued callbacks | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_runtime_late_render.py` | jsdom cleanup tests and Chromium late-render step discovery are both covered. |
| `v-step` | Step discovery and activation within scrolly | pass | `tests/runtime/compiled.test.mjs` | Covered as children of `v-scrolly`, not independently. |
| `v-chart-annotation` | Initial annotation text and managed-node cleanup | pass | `tests/runtime/compiled.test.mjs` | |
| `v-chart-annotation` | Reactive updates and component/slot usage | not tested | — | |
| `poll` | Fetch, state application, stop on unmount and stale-response handling | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | Includes timer and cleanup scenarios. |
| `live` | Adapter callbacks, stale callback rejection and unmount cleanup | pass | `tests/runtime/compiled.test.mjs`; `tests/integration/test_compiled_runtime_audit.py` | WebSocket stale-callback scenario is also covered. |
| `data-teloce-link` | URL handling, navigation, updates and cleanup | not tested | — | The runtime contract describes the SPA link marker; no focused test was identified in this audit. |
| Supported SSR directives | SSR output for documented conditional/list/binding/model constructs | pass | `tests/integration/test_ast_ssr.py`; `tests/integration/test_ssr.py` | SSR suites passed; real-browser hydration is tracked separately below. |
| Supported SSR directives | Browser hydration and event behavior after hydration | pass | `tests/integration/test_ssr_hydration_browser.py` | Real Chromium coverage preserves hydrated nodes and focus, hydrates `v-for` rows and signal state, handles post-hydration events, and reports mismatches. |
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
| `pytest -q tests/integration/test_compiled_runtime_audit.py tests/integration/test_standalone_directive_contracts.py tests/integration/test_ssr_hydration_browser.py tests/integration/test_model_sync_browser.py tests/integration/test_component_imports.py tests/integration/test_runtime_late_render.py` | 105 passed, 6 skipped. The skipped cases were separate environment-gated browser/model variants. |
| `TELOCE_BROWSER_TESTS=1 pytest -q tests/integration/test_model_sync_browser.py tests/integration/test_browser_e2e.py -k 'model_state_sync or npm_style_long_form or conditional_branch or conditional_component or keyed_loop or keyed_reconciliation or direct_dom_updates or shared_runtime_nested_component_slots'` | 10 passed. Real Chromium cases covered reactive native models, `v-if`, keyed/reordered lists and component-slot browser behavior. |
| `TELOCE_BROWSER_TESTS=1 pytest -q tests/integration/test_ssr_hydration_browser.py` | 4 passed. Real Chromium covered hydration node/focus preservation, `v-for` rows, signal state, post-hydration events and mismatch reporting. |
| `pytest -q tests/generated/test_generated_javascript.py` | 8 passed. |

The standalone `npm run test:generated` command is not the supported entry
point: it requires fixture projects prepared by
`tests/generated/test_generated_javascript.py`. The pytest wrapper above ran
that suite successfully.
