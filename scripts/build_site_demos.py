#!/usr/bin/env python3
"""Compile static, per-component demos for the Teloce documentation website."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from teloce.build.builder import Builder

ROOT = Path(__file__).resolve().parents[1]
COMPONENT_DIR = ROOT / "src" / "teloce" / "ui" / "components"
SITE = ROOT / "site"
DEMO_ROOT = SITE / "demos" / "ui"
METADATA = SITE / "content" / "ui-components.json"
COMPONENT_ORDER = (
    "UiButton",
    "UiInput",
    "UiForm",
    "UiCard",
    "UiAlert",
    "UiTextarea",
    "UiSelect",
    "UiCheckbox",
    "UiModal",
    "UiTable",
    "UiNavbar",
)

DEMO_SOURCES = {
    "UiButton": """<template>
  <main>
    <UiButton @press="count++">Pressed {{ count }} times</UiButton>
    <UiButton variant="secondary">Secondary</UiButton>
    <UiButton variant="danger">Danger</UiButton>
    <output aria-live="polite">{{ count }}</output>
  </main>
</template>
<script>
import { UiButton } from "teloce/ui";
export default {
  components: { UiButton },
  data() { return { count: 0 }; },
};
</script>
""",
    "UiInput": """<template>
  <main>
    <UiInput v-model="email" name="email" label="Email" type="email" />
    <p>Current value: <output>{{ email }}</output></p>
  </main>
</template>
<script>
import { UiInput } from "teloce/ui";
export default {
  components: { UiInput },
  data() { return { email: "hello@example.com" }; },
};
</script>
""",
    "UiForm": """<template>
  <main>
    <UiForm action="./index.html" method="get" @success="message = 'Static demo request succeeded.'">
      <UiInput name="email" label="Email" type="email" />
      <UiButton type="submit">Submit demo form</UiButton>
    </UiForm>
    <p role="status">{{ message }}</p>
  </main>
</template>
<script>
import { UiButton, UiForm, UiInput } from "teloce/ui";
export default {
  components: { UiButton, UiForm, UiInput },
  data() { return { message: "" }; },
};
</script>
""",
    "UiCard": """<template>
  <main>
    <UiCard title="Account summary">
      <p>Your content goes in the default slot.</p>
      <template #footer><small>Secondary content uses the footer slot.</small></template>
    </UiCard>
  </main>
</template>
<script>
import { UiCard } from "teloce/ui";
export default { components: { UiCard } };
</script>
""",
    "UiAlert": """<template>
  <main>
    <UiAlert type="success" dismissible @close="message = 'Alert dismissed.'">
      Your changes have been saved.
    </UiAlert>
    <p role="status">{{ message }}</p>
  </main>
</template>
<script>
import { UiAlert } from "teloce/ui";
export default {
  components: { UiAlert },
  data() { return { message: "" }; },
};
</script>
""",
    "UiTextarea": """<template>
  <main>
    <UiTextarea v-model="notes" name="notes" label="Notes" :rows="4" />
    <p>Characters: <output>{{ notes.length }}</output></p>
  </main>
</template>
<script>
import { UiTextarea } from "teloce/ui";
export default {
  components: { UiTextarea },
  data() { return { notes: "Edit this text." }; },
};
</script>
""",
    "UiSelect": """<template>
  <main>
    <UiSelect v-model="plan" name="plan" label="Plan" :options="plans" />
    <p>Selected plan: <output>{{ plan }}</output></p>
  </main>
</template>
<script>
import { UiSelect } from "teloce/ui";
export default {
  components: { UiSelect },
  data() {
    return {
      plan: "starter",
      plans: [
        { value: "starter", label: "Starter" },
        { value: "team", label: "Team" },
      ],
    };
  },
};
</script>
""",
    "UiCheckbox": """<template>
  <main>
    <UiCheckbox v-model="accepted" name="accepted" label="Accept the terms" />
    <p>Accepted: <output>{{ accepted }}</output></p>
  </main>
</template>
<script>
import { UiCheckbox } from "teloce/ui";
export default {
  components: { UiCheckbox },
  data() { return { accepted: false }; },
};
</script>
""",
    "UiModal": """<template>
  <main>
    <button id="modal-trigger" type="button" @click="open = true">Open dialog</button>
    <p role="status">{{ message }}</p>
    <UiModal :open="open" title="Example dialog" @close="closeModal">
      <p>Press Escape or use the close button. Focus returns to the trigger.</p>
      <template #footer><UiButton @press="closeModal">Done</UiButton></template>
    </UiModal>
  </main>
</template>
<script>
import { UiButton, UiModal } from "teloce/ui";
export default {
  components: { UiButton, UiModal },
  data() { return { open: false, message: "" }; },
  methods: {
    closeModal() { this.open = false; this.message = "Dialog closed."; },
  },
};
</script>
""",
    "UiTable": """<template>
  <main>
    <UiTable :rows="rows" :columns="columns" searchable :page-size="2" @rowclick="selected = $event.detail.name" />
    <p role="status">Selected row: {{ selected || "none" }}</p>
  </main>
</template>
<script>
import { UiTable } from "teloce/ui";
export default {
  components: { UiTable },
  data() {
    return {
      selected: "",
      columns: [{ key: "name", label: "Name" }, { key: "role", label: "Role" }],
      rows: [
        { id: 1, name: "Ari", role: "Designer" },
        { id: 2, name: "Sam", role: "Engineer" },
        { id: 3, name: "Lee", role: "Writer" },
      ],
    };
  },
};
</script>
""",
    "UiNavbar": """<template>
  <main>
    <UiNavbar brand="Teloce demo" :links="links">
      <a href="#contact">Contact</a>
    </UiNavbar>
    <p id="contact">Resize the preview to see the responsive menu toggle.</p>
  </main>
</template>
<script>
import { UiNavbar } from "teloce/ui";
export default {
  components: { UiNavbar },
  data() {
    return {
      links: [
        { href: "#overview", label: "Overview" },
        { href: "#guide", label: "Guide" },
      ],
    };
  },
};
</script>
""",
}


def _component_api(name: str, source: str) -> dict:
    props_match = re.search(r"props\s*:\s*\[([^\]]*)\]", source, re.DOTALL)
    if not props_match:
        raise ValueError(f"Could not find declared props in {name}.vel")
    props = re.findall(r"""['"]([^'"]+)['"]""", props_match.group(1))
    events = list(dict.fromkeys(re.findall(r"""\$emit\(\s*['"]([^'"]+)['"]""", source)))
    slots = []
    for attributes in re.findall(r"<slot\b([^>]*)>", source):
        slot_match = re.search(r"""\bname\s*=\s*['"]([^'"]+)['"]""", attributes)
        slot = slot_match.group(1) if slot_match else "default"
        if slot not in slots:
            slots.append(slot)
    return {"props": props, "events": events, "slots": slots}


def _component_slug(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name.removeprefix("Ui")).lower()


def _page_html(name: str, stylesheet_names: list[str]) -> str:
    stylesheets = "\n".join(
        f'    <link rel="stylesheet" href="./{stylesheet}">'
        for stylesheet in stylesheet_names
    )
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{name} demo · Teloce UI</title>
    <script>
      const theme = new URLSearchParams(location.search).get("theme");
      if (theme === "light" || theme === "dark") document.documentElement.dataset.uiTheme = theme;
    </script>
{stylesheets}
    <style>
      body {{ background: var(--ui-bg); color: var(--ui-text); font-family: var(--ui-font); margin: 0; padding: 1rem; }}
      #app {{ margin: 0 auto; max-width: 52rem; }}
    </style>
  </head>
  <body>
    <main id="app"></main>
    <script type="module">
      import {{ mount }} from "./static/js/App.js";
      mount("#app");
    </script>
  </body>
</html>
"""


def build_site_demos() -> list[dict]:
    metadata = []
    for name in COMPONENT_ORDER:
        component_path = COMPONENT_DIR / f"{name}.vel"
        if not component_path.is_file():
            raise FileNotFoundError(
                f"UI component source does not exist: {component_path}"
            )
        source = component_path.read_text(encoding="utf-8")
        demo_source = DEMO_SOURCES[name]
        slug = _component_slug(name)
        with tempfile.TemporaryDirectory(prefix=f"teloce-site-{slug}-") as temporary:
            project = Path(temporary)
            app_source = project / "static" / "js" / "App.vel"
            app_source.parent.mkdir(parents=True)
            app_source.write_text(demo_source, encoding="utf-8")
            result = Builder({"dev": True, "clean": True, "source_maps": False}).build(
                project
            )
            if result["failed"]:
                details = "\n".join(
                    str(item.get("error", item)) for item in result["errors"]
                )
                raise RuntimeError(f"Could not build {name} demo:\n{details}")
            output = project / "dist"
            stylesheets = sorted(path.name for path in output.glob("styles*.css"))
            if not (output / "static" / "js" / "App.js").is_file():
                raise FileNotFoundError(f"Compiled App.js missing from {name} demo")
            import_match = re.search(
                r"""import\s+\{([^}]+)\}\s+from\s+["']teloce/ui["']""",
                demo_source,
            )
            if not import_match:
                raise ValueError(f"Could not find teloce/ui imports in {name} demo")
            requested_components = {
                component.strip() for component in import_match.group(1).split(",")
            }
            component_output = (
                output / "static" / "js" / "_teloce" / "ui" / "components"
            )
            compiled_components = {path.stem for path in component_output.glob("*.js")}
            if compiled_components != requested_components:
                raise RuntimeError(
                    f"{name} demo emitted unexpected UI components: "
                    f"expected={sorted(requested_components)}, "
                    f"found={sorted(compiled_components)}"
                )
            destination = DEMO_ROOT / slug
            destination.mkdir(parents=True, exist_ok=True)
            shutil.copytree(output, destination, dirs_exist_ok=True)
            (destination / "index.html").write_text(
                _page_html(name, stylesheets), encoding="utf-8"
            )

        metadata.append(
            {
                "name": name,
                "title": name,
                "slug": slug,
                "path": f"/ui/{slug}",
                "collection": "ui",
                "sourcePath": component_path.relative_to(ROOT).as_posix(),
                "sourceUrl": (
                    "https://github.com/aldanedev-create/teloce-py/blob/main/"
                    f"{component_path.relative_to(ROOT).as_posix()}"
                ),
                "source": source,
                "demoSource": demo_source,
                "demoUrl": f"demos/ui/{slug}/index.html",
                **_component_api(name, source),
            }
        )

    METADATA.parent.mkdir(parents=True, exist_ok=True)
    METADATA.write_text(
        json.dumps(metadata, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    search_index = SITE / "content" / "search-index.json"
    records = json.loads(search_index.read_text(encoding="utf-8"))
    records = [record for record in records if record["collection"] != "ui"]
    for component in metadata:
        records.append(
            {
                "id": component["path"],
                "path": component["path"],
                "title": component["title"],
                "collection": "ui",
                "content": " ".join(
                    [
                        component["name"],
                        " ".join(component["props"]),
                        " ".join(component["events"]),
                        " ".join(component["slots"]),
                        component["source"],
                        component["demoSource"],
                    ]
                ),
            }
        )
    search_index.write_text(
        json.dumps(records, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return metadata


def main() -> int:
    components = build_site_demos()
    print(
        f"Built {len(components)} Teloce UI component demos into {DEMO_ROOT.relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
