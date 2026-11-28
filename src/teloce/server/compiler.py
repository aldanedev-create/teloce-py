"""Generate portable, validated SSR instructions from Teloce's canonical AST."""

from __future__ import annotations


import re

from teloce.ast.nodes import (
    ElementNode,
    TextNode,
    InterpolationNode,
    ForNode,
    IfNode,
    ComponentNode,
    SlotNode,
)
from teloce.server.expressions import compile_expression
from teloce.sfc.parser import SFCParser
from teloce.css.hashing import HashGenerator

# Programs without a deferred boundary keep version 1 and render byte-identically.
# A program that contains `<Defer>` is version 2 so a renderer that does not know
# the `defer` op rejects the artifact instead of dropping boundary content.
VERSION = 1
DEFER_VERSION = 2
DEFER_TAG = "defer"
DEFER_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


class SSRCompileError(ValueError):
    def __init__(self, message, *, filename, line=1, column=1, code="SSR_UNSUPPORTED"):
        self.diagnostic = {
            "category": "compile",
            "code": code,
            "message": message,
            "component": filename,
            "line": line,
            "column": column,
        }
        super().__init__(f"{filename}:{line}:{column}: {message}")


def mentions_request(encoded):
    """Whether an expression tree reads the server-only ``request`` scope."""
    if isinstance(encoded, dict):
        return any(mentions_request(item) for item in encoded.values())
    if isinstance(encoded, list):
        return any(mentions_request(item) for item in encoded)
    return encoded == "request"


def compile_program(source, filename="<input>", *, components=None, cacheable=False):
    parser = SFCParser({"html_mode": True})
    component = parser.parse(source, filename)
    if component is None:
        raise SSRCompileError("; ".join(parser.errors), filename=filename)
    offset = parser._last_sections.template_line - 1
    imports = components or {}
    scope = (
        HashGenerator().generate_scope_id(component.name)
        if component.style.scoped
        else None
    )
    deferred = []

    def column(node):
        return (node.column or 1) + (
            parser._last_sections.template_column - 1 if (node.line or 1) == 1 else 0
        )

    def expression(value, node):
        try:
            return compile_expression(value)
        except ValueError as error:
            raise SSRCompileError(
                str(error),
                filename=filename,
                line=(node.line or 1) + offset,
                column=column(node),
            ) from error

    def require_top_level_defer(node, *, in_list=False, in_condition=False):
        location = {
            "line": (node.line or 1) + offset,
            "column": column(node),
        }
        tag = getattr(node, "tag", None) or getattr(node, "name", None)
        if isinstance(tag, str) and tag.lower() == DEFER_TAG and (in_list or in_condition):
            raise SSRCompileError(
                "<Defer> is only allowed at the top level of a template",
                filename=filename,
                code="SSR_DEFER_SCOPE",
                **location,
            )
        child_list = isinstance(node, ForNode)
        child_condition = isinstance(node, IfNode)
        for child in getattr(node, "children", []):
            require_top_level_defer(
                child,
                in_list=in_list or child_list,
                in_condition=in_condition or child_condition,
            )
        for child in getattr(node, "else_children", []):
            require_top_level_defer(child, in_list=in_list, in_condition=True)

    def encode(node, *, boundary=False):
        """Encode one node.

        ``boundary`` marks the subtree of one boundary, so a `<Defer>` inside
        it can be rejected as nested.
        """
        location = {"line": (node.line or 1) + offset, "column": column(node)}
        record = {"location": location}
        children = lambda nodes: [encode(item) for item in nodes]
        if isinstance(node, TextNode):
            return {**record, "op": "text", "value": node.value}
        if isinstance(node, InterpolationNode):
            return {
                **record,
                "op": "expression",
                "value": expression(node.expression, node),
            }
        if isinstance(node, IfNode):
            return {
                **record,
                "op": "if",
                "value": expression(node.condition, node),
                "children": children(node.children),
                "else": children(node.else_children),
            }
        if isinstance(node, ForNode):
            if node.virtual:
                raise SSRCompileError(
                    "Virtual lists are browser-only", filename=filename, **location
                )
            rows = children(node.children)
            key_source = (
                node.key
                if not node.key
                or not node.key.isidentifier()
                or node.key == node.item
                or node.key in {"index", getattr(node, "index", "index")}
                else f"{node.item}.{node.key}"
            )
            key = expression(key_source, node) if key_source and node.key != "index" else None
            if key and rows and rows[0]["op"] == "element":
                rows[0]["bindings"]["data-teloce-key"] = key
            return {
                **record,
                "op": "for",
                "item": node.item,
                "index": getattr(node, "index", "index"),
                "value": expression(node.collection, node),
                "key": key,
                "children": rows,
            }
        if isinstance(node, SlotNode):
            return {
                **record,
                "op": "slot",
                "name": node.name,
                "children": children(node.children),
            }
        if isinstance(node, (ComponentNode, ElementNode)):
            tag = node.name if isinstance(node, ComponentNode) else node.tag
            attributes = dict(
                node.props if isinstance(node, ComponentNode) else node.attributes
            )
            if tag.lower() == DEFER_TAG:
                return encode_defer(node, attributes, boundary=boundary)
            if tag == "slot":
                return {
                    **record,
                    "op": "slot",
                    "name": attributes.get("name", "default"),
                    "children": children(node.children),
                }
            bindings = {
                binding.name: expression(binding.value, binding)
                for binding in getattr(node, "bindings", [])
            }
            dynamic_component = None
            if tag == "component":
                dynamic_component = bindings.pop("is", None)
                if dynamic_component is None:
                    raise SSRCompileError(
                        "Dynamic components require an :is expression",
                        filename=filename,
                        **location,
                    )
            for name, value in list(attributes.items()):
                if name.startswith(":"):
                    bindings[name[1:]] = expression(value, node)
                    del attributes[name]
                elif name.startswith("@") or name.startswith("v-on:"):
                    del attributes[name]
                elif name.startswith("v-") or name.startswith("use:"):
                    raise SSRCompileError(
                        f"Unsupported SSR directive: {name}",
                        filename=filename,
                        **location,
                    )
            if "model" in bindings:
                model = bindings.pop("model")
                if attributes.get("type", "").lower() == "checkbox":
                    bindings["checked"] = model
                else:
                    bindings["value"] = model
            if any(name in {"html", "bind", "is"} or name.startswith("on") for name in bindings):
                raise SSRCompileError(
                    "Raw HTML and spreads are not supported in SSR",
                    filename=filename,
                    **location,
                )
            if dynamic_component is not None:
                return {
                    **record,
                    "op": "dynamic_component",
                    "tag": "component",
                    "component": dynamic_component,
                    "attributes": attributes,
                    "bindings": bindings,
                    "children": children(node.children),
                }
            if tag in imports:
                return {
                    **record,
                    "op": "component",
                    "tag": tag,
                    "entry": imports[tag],
                    "attributes": attributes,
                    "bindings": bindings,
                    "children": children(node.children),
                }
            if isinstance(node, ComponentNode) or tag[:1].isupper():
                raise SSRCompileError(
                    f"Component {tag} needs a manifest import",
                    filename=filename,
                    **location,
                )
            if tag.lower() in {"script", "object", "embed"}:
                raise SSRCompileError(
                    f"Unsafe SSR element: {tag}", filename=filename, **location
                )
            if scope:
                attributes[scope] = ""
            return {
                **record,
                "op": "element",
                "tag": tag,
                "attributes": attributes,
                "bindings": bindings,
                "children": children(node.children),
            }
        raise SSRCompileError(
            f"Unsupported SSR node: {type(node).__name__}",
            filename=filename,
            **location,
        )

    def encode_defer(node, attributes, *, boundary):
        location = {"line": (node.line or 1) + offset, "column": column(node)}
        if boundary:
            raise SSRCompileError(
                "<Defer> cannot contain another <Defer>",
                filename=filename,
                code="SSR_DEFER_SCOPE",
                **location,
            )
        identifier = attributes.pop("id", None)
        if not identifier:
            raise SSRCompileError(
                "<Defer> requires an id", filename=filename, code="SSR_DEFER_ID", **location
            )
        if not DEFER_ID.match(identifier):
            raise SSRCompileError(
                f"<Defer> id {identifier!r} must start with a letter or underscore and "
                "contain only letters, digits, '-' and '_'",
                filename=filename,
                code="SSR_DEFER_ID",
                **location,
            )
        if identifier in deferred:
            raise SSRCompileError(
                f"Duplicate <Defer> id {identifier!r}",
                filename=filename,
                code="SSR_DEFER_DUPLICATE",
                **location,
            )
        for name in attributes:
            if name.startswith(":") or name.startswith("v-") or name.startswith("@"):
                raise SSRCompileError(
                    "<Defer> accepts only static attributes",
                    filename=filename,
                    code="SSR_DEFER_ATTRIBUTE",
                    **location,
                )
        fallback = []
        errors = []
        content = []
        for child in node.children:
            if isinstance(child, ElementNode) and child.tag.lower() == "template":
                names = [name for name in child.attributes if name in {"fallback", "error"}]
                if names:
                    target = {"fallback": fallback, "error": errors}[names[0]]
                    if target:
                        raise SSRCompileError(
                            f"<Defer> id {identifier!r} has more than one #{names[0]} template",
                            filename=filename,
                            code="SSR_DEFER_TEMPLATE",
                            **location,
                        )
                    for item in child.children:
                        target.append(encode(item))
                    continue
            content.append(encode(child, boundary=True))
        if cacheable and any(
            mentions_request(item) for item in [*content, *fallback, *errors]
        ):
            raise SSRCompileError(
                "A cacheable shell cannot read request data; serve that value from a loader",
                filename=filename,
                code="SSR_DEFER_CACHE",
                **location,
            )
        deferred.append(identifier)
        return {
            **{"location": location},
            "op": "defer",
            "id": identifier,
            "attributes": attributes,
            "children": content,
            "fallback": fallback,
            "error": errors,
        }

    # Version 1 only allows a boundary at the top level of a template: a row or
    # a conditional branch has no stable id in the shell the client receives.
    for item in component.template:
        require_top_level_defer(item)
    nodes = [encode(item) for item in component.template]
    return {
        "version": DEFER_VERSION if deferred else VERSION,
        "component": filename,
        "nodes": nodes,
        "imports": imports,
        **({"cacheable": True} if cacheable else {}),
    }
