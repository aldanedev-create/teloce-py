# Lesson 50: packaged UI components and component `v-model`

Teloce includes `teloce/ui`, a small library of responsive, accessible
components. The compiler builds only the components imported by your `.vel`
files, so you can use the library without Node or a manually enabled plugin.
This lesson also shows how `v-model` carries a value across a component
boundary.

Install Teloce and Flask (`python -m pip install -e . Flask` when working
from this repository checkout).

## 1. Import the components you use

In `static/js/App.vel`, import components from the package and register them
on the component:

```html
<script>
import { UiButton, UiCard, UiForm, UiInput } from "teloce/ui";

export default {
  components: { UiButton, UiCard, UiForm, UiInput },
  data() {
    return { email: "", password: "" };
  },
  methods: {
    signedIn(result) {
      location.assign(result?.next || "/dashboard");
    },
  },
};
</script>
```

The `Ui` prefix is intentional. Component names that collide with native
elements such as `Button` or `Input` are ambiguous to HTML parsers. Use the
documented component names; an unknown `teloce/ui` import fails the build with
an actionable error.

## 2. Bind a child input to parent state

Use `v-model` on an input component just as you would on a native control:

```html
<template>
  <main class="login-page">
    <UiCard title="Sign in" @success="signedIn">
      <UiForm action="/login" method="post">
        <UiInput
          v-model="email"
          name="email"
          label="Email"
          type="email"
        />
        <UiInput
          v-model="password"
          name="password"
          label="Password"
          type="password"
        />
        <UiButton type="submit">Sign in</UiButton>
      </UiForm>
    </UiCard>
  </main>
</template>
```

For a child component, `v-model` passes the current value as `modelValue`,
listens for `update:modelValue`, and assigns the event's emitted value to the
parent expression. The child must emit that event when its value changes.
Native input events inside the child do not independently overwrite the
parent's model.

`UiInput` supplies a native labeled input and emits `update:modelValue`.
`UiForm` gathers named controls into `FormData`, prevents duplicate submits,
shows a submitting state, and emits `success` or `error`. Attach the success
handler to the surrounding `UiCard` as shown: the form event bubbles to the
card, while the slotted form content remains in its parent component's scope.

## 3. Add CSRF protection in Flask

`UiForm` sends a token from a CSRF meta tag or hidden form field in the
`X-CSRFToken` header. Create and validate the token on the server:

```python
import os

from flask import Flask, abort, jsonify, render_template, request, session
from teloce.security import SAFE_METHODS, csrf_token, validate_csrf

app = Flask(__name__)
app.secret_key = os.environ["APP_SECRET_KEY"]

@app.before_request
def ensure_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = csrf_token()

@app.before_request
def protect_mutations():
    if request.method not in SAFE_METHODS and not validate_csrf(
        request.method,
        expected=session.get("csrf_token"),
        headers=request.headers,
        form=request.form,
        cookies=request.cookies,
    ):
        abort(403)

@app.context_processor
def inject_csrf_token():
    return {"csrf_token": session.get("csrf_token", "")}
```

Put the token in the page shell so the form can read it:

```html
<meta name="csrf-token" content="{{ csrf_token }}">
```

The form displays server errors from either an `errors` object or a FastAPI
`detail` response, associates field messages with their controls, and focuses
the first invalid field. Keep authentication and authorization on the server;
the UI component does not authenticate users.

## 4. Build and customize

Run `teloce build` from the project root. Only imported UI components and their
dependencies are emitted. The component styles use light and dark theme
variables, visible keyboard focus, and narrow-screen layouts. Set
`data-ui-theme="light"` or `data-ui-theme="dark"` on the document root to
override the system theme.

For a complete working example, inspect
[`examples/ui-login`](../../examples/ui-login/README.md). It includes Flask
routes, a CSRF-protected form, field-specific server errors, and a success
redirect. The component and theme reference is in [Teloce UI](../ui.md).
