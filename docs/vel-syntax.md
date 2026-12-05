# `.vel` syntax

A Single File Component has up to three sections:

```html
<template>...</template>
<script>export default { ... };</script>
<style scoped>...</style>
```

The original Teloce forms remain supported:

```html
<if condition="user">Welcome {{ user.name }}</if>
<for each="item in items" :key="item.id">{{ item.name }}</for>
<button @click.prevent="save">Save</button>
<input :model="email">
```

npm-style aliases are also supported:

```html
<p v-if="ready">Ready</p>
<li v-for="item in items" :key="item.id">{{ item.name }}</li>
<input v-model="email">
<button v-on:click="save">Save</button>
```

Component scripts use the Teloce object API: `data`, `methods`, `computed`, `watch`, lifecycle hooks, `props`, and `emits`. JavaScript is the component language. TypeScript is deliberately not required by the Python compiler.

Use `:class`, `v-bind:class`, object class maps, and scoped styles for presentation. Use `v-text` for escaped text and reserve `v-html` for trusted, sanitized HTML.

## CSS imports

Keep large stylesheets out of the `.vel` file by importing them at the top, outside the `<template>`, `<script>` and `<style>` blocks:

```html
import ./card.css
import global ./reset.css

<template>...</template>
```

- `import ./card.css` is **scoped to this component**, like `<style scoped>`. This is the default.
- `import global ./reset.css` is applied as written.
- The path is relative (`./` or `../`), quoted or bare, and must end in `.css`. A missing file, another extension or a
  non-relative path is a compile error that names the line.
- Imported CSS comes before inline `<style>` blocks, so inline rules win.
- Editing an imported CSS file rebuilds the components that import it.
- A scoped import is copied for every component that imports it. A scoped file over 64 KB produces a warning:
  use `import global` for shared CSS such as resets, themes and utility classes.
- In production the extracted CSS files are content-hashed (`Card.4cb5f267.css`). Scope attributes (`data-v-...`) are
  derived from the component's project-relative path, so two components named `Card` in different folders no longer
  share a scope.

## Native form model synchronization

`v-model` initializes native controls from state and synchronizes later programmatic changes on both direct and fallback rendering paths. Bindings inside keyed `v-for` rows use the row's live scope. You do not need to re-key a form merely to clear its fields.

```html
<input v-model="form.name">
<input v-model.trim="form.note">
<input v-model.number="form.quantity">
<input v-model.lazy="form.draft">
```

`.trim` and `.number` normalize writes to state while preserving equivalent text already in the control, including trailing spaces and number formatting. `.lazy` commits on `change`; an unrelated rerender preserves the focused, uncommitted edit, while a changed model value synchronizes from state. Native IME composition delays model writes and DOM value replacement until composition ends (or the later `change` for `.lazy`). Unknown/undefined model values leave existing input untouched; `null` clears ordinary text controls.

Boolean/array checkboxes, radio groups, single-selects and multi-selects synchronize on initial mount and state changes. Listeners, including composition handlers, are removed when controls unmount. These guarantees describe native controls, not a new custom-component `v-model` contract.
