# Teloce UI

`teloce/ui` is a small set of accessible, responsive components for Teloce
single-file components. It has no Node dependency and does not require enabling
a plugin. Import only what a component uses:

```html
<script>
import { UiButton, UiCard, UiForm, UiInput } from "teloce/ui";

export default {
  components: { UiButton, UiCard, UiForm, UiInput },
  methods: {
    signedIn() { location.assign("/dashboard"); },
  },
};
</script>

<template>
  <UiCard title="Sign in">
    <UiForm action="/login" @success="signedIn">
      <UiInput name="email" label="Email" type="email" />
      <UiInput name="password" label="Password" type="password" />
      <UiButton type="submit">Sign in</UiButton>
    </UiForm>
  </UiCard>
</template>
```

The build emits only imported UI components and their dependencies. Unknown
`teloce/ui` component names fail the build. Component names use the `Ui` prefix
to avoid collisions with native HTML elements.

## Components

| Component | Props | Events | Slots |
| --- | --- | --- | --- |
| `UiButton` | `variant` (`primary`, `secondary`, `danger`), `type`, `busy`, `disabled` | `press` | default |
| `UiInput` | `modelValue`, `name`, `label`, `type`, `error`, `disabled` | `update:modelValue` | — |
| `UiTextarea` | `modelValue`, `name`, `label`, `rows`, `error`, `disabled` | `update:modelValue` | — |
| `UiSelect` | `modelValue`, `name`, `label`, `options` (`{value, label}`), `error`, `disabled` | `update:modelValue` | — |
| `UiCheckbox` | `modelValue` (boolean), `name`, `label`, `error`, `disabled` | `update:modelValue` | — |
| `UiForm` | `action`, `method` (defaults to `post`) | `success`, `error` | default |
| `UiCard` | `title` | — | default, `footer` |
| `UiModal` | `open`, `title` | `close` | default, `footer` |
| `UiAlert` | `type` (`info`, `success`, `warning`, `error`), `dismissible` | `close` | default |
| `UiTable` | `rows`, `columns`, `src`, `searchable`, `pageSize` | `rowclick` | `empty` |
| `UiNavbar` | `brand`, `links` (`{href, label}`) | — | default |

`UiInput`, `UiTextarea`, `UiSelect`, and `UiCheckbox` support `v-model`.
`UiButton` uses a native button and defaults to `type="button"`. Set
`type="submit"` inside a form. `busy` disables the button and displays a
loading indicator.

`UiForm` prevents duplicate submissions, reports native validity, disables
submit buttons while sending, and submits `FormData` with same-origin
credentials. It reads a CSRF token from a `csrf-token` or `csrfmiddlewaretoken`
meta tag, or from a hidden `csrf_token`, `csrfmiddlewaretoken`, or `_csrf` form
field, and sends it as `X-CSRFToken`. A successful JSON or text response emits
`success` with its parsed result. A failed response emits `error` and displays
server errors below matching controls. It accepts an `errors` object and
FastAPI-style `detail` arrays (including `loc` and `msg` fields); unmatched or
general errors are shown at the top of the form.

`UiModal` is absent from the DOM unless `open` is true. It focuses a control
when opened, keeps Tab navigation inside the dialog, closes on Escape, emits
`close`, and restores focus to the previously active element. The parent should
set `open` to false when it handles `close`.

`UiTable` accepts `columns` as objects with `key` and `label`. It renders cell
values as escaped text, supports local search and pagination, and emits the
clicked row on `rowclick`. When `src` is set, it fetches same-origin JSON. The
response may be an array or an object containing a `rows` or `items` array.
Loading, empty, and request-error states are rendered by the component. Give
the table a scrollable container and keyboard focus when columns can overflow;
the built-in table wrapper scrolls horizontally on narrow screens.

`UiNavbar` collapses its links behind a keyboard-operable toggle at narrow
viewport widths. `UiAlert` uses an alert role for errors and a status role for
other messages. `UiCard` provides a padded named `footer` slot for secondary
content.

## Theme and styling

The component styles use these CSS custom properties:

`--ui-accent`, `--ui-danger`, `--ui-bg`, `--ui-surface`, `--ui-text`,
`--ui-border`, `--ui-radius`, `--ui-space`, and `--ui-font`.

Defaults follow `prefers-color-scheme`. Set `data-ui-theme="light"` or
`data-ui-theme="dark"` on the root element to choose a theme explicitly.
Component styles include visible keyboard focus, native form controls, and
layouts that fit narrow screens. Production builds may emit an aggregate CSS
file; include the emitted stylesheet using the build manifest or your
framework's asset integration.

Runnable Flask examples are in [`examples/ui-login`](../examples/ui-login) and
[`examples/ui-users`](../examples/ui-users). They demonstrate CSRF-protected
forms, server field errors, authentication, and user CRUD.
