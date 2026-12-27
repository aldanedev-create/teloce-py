# Lesson 51: a searchable Flask users manager

This lesson combines `teloce/ui` with Flask endpoints to make a small users
admin page. It covers remote table data, local search and pagination, form
errors, CSRF protection, and safe redirects. The complete runnable app is
[`examples/ui-users`](../../examples/ui-users/).

## 1. Load a table from a Python endpoint

Import the components that the page uses. `UiTable` can fetch its own rows
from a same-origin JSON endpoint:

```html
<script>
import { UiButton, UiCard, UiForm, UiInput, UiNavbar, UiSelect, UiTable } from "teloce/ui";
import { safeRedirect as validateRedirect, safeUrl as validateUrl } from "teloce/secure";

export default {
  props: ["mode", "user"],
  components: { UiButton, UiCard, UiForm, UiInput, UiNavbar, UiSelect, UiTable },
  data() {
    return {
      columns: [
        { key: "name", label: "Name" },
        { key: "email", label: "Email" },
        { key: "role", label: "Role" },
      ],
      navigation: [
        { href: "/users", label: "Users" },
        { href: "/users/new", label: "Create user" },
      ],
      roles: [
        { value: "member", label: "Member" },
        { value: "admin", label: "Admin" },
      ],
    };
  },
  methods: {
    createUser() { location.assign(validateRedirect("/users/new")); },
    editUser(user) { location.assign(validateRedirect("/users/" + user.id)); },
    saved(result) {
      location.assign(validateRedirect(result?.next, { fallback: "/users" }));
    },
  },
};
</script>
```

```html
<template>
  <main>
    <UiNavbar brand="Accounts" :links="navigation" />
    <UiCard title="Users">
      <p>Select a row to edit or delete that user.</p>
      <UiButton @press="createUser">Create user</UiButton>
    </UiCard>
    <UiTable
      :rows="[]"
      :columns="columns"
      src="/api/users"
      searchable
      page-size="10"
      @rowclick="editUser"
    />
  </main>
</template>
```

The endpoint may return an array or an object with a `rows` or `items` array:

```python
@app.get("/api/users")
def list_users():
    return jsonify(rows=users)
```

`UiTable` renders loading, empty, and request-error states, escapes cell
content, and keeps horizontal scrolling inside the table on narrow screens.
Search and pagination run in the browser. `rowclick` emits the selected row,
so the `editUser` method receives the row value rather than a DOM event.

## 2. Add create and edit forms

Use `UiForm` for mutations and name each control to match the keys expected by
the server:

```html
<UiCard title="Edit user" @success="saved">
  <UiForm
    :action="validateUrl(mode === 'create' ? '/api/users' : '/api/users/' + user.id)"
    method="post"
  >
    <UiInput name="name" label="Name" :model-value="user.name" />
    <UiInput name="email" label="Email" type="email" :model-value="user.email" />
    <UiSelect
      name="role"
      label="Role"
      :options="roles"
      :model-value="user.role"
    />
    <UiButton type="submit">Save user</UiButton>
  </UiForm>
</UiCard>
```

When fields are owned by local parent state, use component `v-model` instead
of `:model-value`; it passes `modelValue` down and assigns each
`update:modelValue` payload back to the parent. For server-rendered edit pages,
one-way `:model-value` bindings are useful when the form submission itself is
the source of truth.

`UiForm` sends `FormData` with same-origin credentials, reads the CSRF token
from the page meta tag or a hidden field, and displays field-level errors
returned as `{"errors": {"email": "Already in use"}}` or FastAPI-style
`detail` entries. A successful response can include the next page:

```python
@app.post("/api/users/<int:user_id>")
def update_user(user_id):
    values, errors = validate_user(request.form)
    if errors:
        return jsonify(errors=errors), 422
    update_record(user_id, values)
    return jsonify(ok=True, next=url_for("list_users"))
```

Use the same CSRF validation for create, update, and delete routes. Validate
all submitted values and enforce authorization in Flask; client-side field
errors are for usability, not a security boundary.

## 3. Validate redirects and run the example

The complete example imports `safeUrl` for form actions and `safeRedirect`
before navigating to a server-provided `next` value. Use these helpers instead
of assigning untrusted URLs directly to `location`.

Run the example from the repository root:

```bash
python examples/ui-users/app.py
```

The app builds its `.vel` files and serves Flask on port `5004`. Try creating,
searching, editing, and deleting users. The example uses in-memory records for
learning; replace them with a database and real authentication before using
this pattern in production. See [Teloce UI](../ui.md) for every component's
props, events, slots, and theme options.
