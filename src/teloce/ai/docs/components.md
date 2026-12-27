# Components

Components can be imported locally and mounted by the generated entry module. Use `props` for inputs, `emits` for outputs, and slots for content supplied by the parent.

```html
<script>
import UserCard from "./components/UserCard.vel";
export default { components: { UserCard } };
</script>
<template><UserCard :user="user" /></template>
```

Keep reusable components small. Put server data access in Python endpoints and pass data through JSON or props rather than embedding secrets in browser code.

## Props

Props are inputs owned by the parent:

```html
<script>
export default {
  props: {
    title: { type: String, required: true },
    compact: { type: Boolean, default: false }
  }
};
</script>
```

Do not mutate a prop in the child. Copy it into local state when the child must
edit it, or emit an event and let the parent update the source of truth.

## Events and slots

```html
<button @click="$emit('select', user.id)">Select</button>
<slot></slot>
```

Use events for child-to-parent communication and slots for parent-provided
markup. Keep server mutations in explicit API calls so loading and error states
are visible in the UI.

## Component `v-model`

`v-model` on a child component passes the parent value as `modelValue` and
assigns the payload of the child's `update:modelValue` event:

```html
<template><NameEditor v-model="name" /></template>
```

The child declares the prop and emits the matching event when it wants the
parent to update its value:

```js
export default {
  props: ["modelValue"],
  methods: {
    rename(value) { this.$emit("update:modelValue", value); }
  }
};
```

Native input events inside the child do not update the parent's model unless
the child emits `update:modelValue`. Avoid component names that match native
HTML tags (for example, `Button` or `Input`); the compiler reports these
collisions because HTML parsing treats tag names case-insensitively. Prefer
names such as `UiButton` and `UiInput`.

## Import rules

Use relative local `.vel` imports. The builder resolves dependencies and
reports missing or escaping imports. Test an entry component and its imported
components together rather than compiling only the leaf component.
