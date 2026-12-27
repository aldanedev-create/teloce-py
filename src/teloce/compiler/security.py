"""Compiler security diagnostics (S1001-S1010) and safe template transforms."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from teloce.ast.nodes import (
    ASTNode,
    ElementNode,
    ForNode,
    IfNode,
    InterpolationNode,
)
from teloce.javascript.tree_sitter_backend import parse_tree
from teloce.security.config import SecurityConfig
from teloce.security.secrets import scan_text
from teloce.security.suppressions import (
    Suppression,
    find_suppression,
    parse_suppressions,
)
from teloce.security.urls import _is_dangerous_url

__all__ = [
    "SECURITY_CODES",
    "SecurityAnalyzer",
    "SecurityFinding",
    "analyze_source",
    "apply_security_transformations",
]

SECURITY_CODES: dict[str, str] = {
    "S1001": "Unsafe HTML rendering",
    "S1002": "Unsafe dynamic URL",
    "S1003": "Missing safe link attributes",
    "S1004": "Dangerous inline event or script pattern",
    "S1005": "Potential client-side secret",
    "S1006": "External resource missing integrity",
    "S1007": "Unsafe redirect construction",
    "S1008": "Potential prototype pollution",
    "S1009": "Unsafe iframe configuration",
    "S1010": "Insecure credential storage",
}

_URL_ATTRIBUTES = {"href", "src", "action", "formaction", "xlink:href", "poster", "background", "cite"}
_URL_BINDING_NAMES = _URL_ATTRIBUTES | {"srcset"}
_CREDENTIAL_KEY_RE = re.compile(
    r"(?i)(?:token|auth|session|secret|password|passwd|credential|jwt|api[_-]?key|access[_-]?key|refresh[_-]?token|id[_-]?token)"
)
_EXTERNAL_TAGS_WITH_INTEGRITY = {"script", "link"}
_CALL_NAME_RE = re.compile(r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")


@dataclass
class SecurityFinding:
    """One compiler security diagnostic before severity assignment."""

    code: str
    message: str
    line: int | None = None
    column: int | None = None
    suggestions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    rule: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "line": self.line,
            "column": self.column,
            "suggestions": self.suggestions,
            "notes": self.notes,
            "rule": self.rule,
        }


def _decode_basic(value: str) -> str:
    text = str(value or "")
    for _ in range(2):
        text = re.sub(
            r"&(?:#x([0-9a-f]+)|#(\d+)|(colon|tab|newline|amp));?",
            lambda match: (
                chr(int(match.group(1), 16)) if match.group(1) and int(match.group(1), 16) <= 0x10FFFF
                else chr(int(match.group(2), 10)) if match.group(2) and int(match.group(2), 10) <= 0x10FFFF
                else ":" if (match.group(3) or "").lower() == "colon"
                else "\t" if (match.group(3) or "").lower() == "tab"
                else "\n" if (match.group(3) or "").lower() == "newline"
                else "&" if (match.group(3) or "").lower() == "amp"
                else match.group(0)
            ),
            text,
            flags=re.IGNORECASE,
        )
    return text


def _is_external(value: str) -> bool:
    text = _decode_basic(str(value or "")).strip()
    if not text:
        return False
    if text.startswith("//"):
        return True
    return bool(re.match(r"^https?://", text, re.IGNORECASE))


def _literal_string(expression: str) -> str | None:
    text = str(expression or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        try:
            value = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            return None
        return value if isinstance(value, str) else None
    return None


def _split_top_level(text: str, separator: str = ",") -> list[str]:
    parts: list[str] = []
    start = 0
    depth = 0
    quote = ""
    escaped = False
    for index, character in enumerate(text):
        if quote:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = ""
            continue
        if character in "'\"`":
            quote = character
        elif character in "([{":
            depth += 1
        elif character in ")]}":
            depth = max(0, depth - 1)
        elif character == separator and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _top_level_call(expression: str) -> tuple[str, str] | None:
    text = str(expression or "").strip()
    match = _CALL_NAME_RE.match(text)
    if not match:
        return None
    name = match.group(0)
    index = match.end()
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text) or text[index] != "(":
        return None
    depth = 0
    quote = ""
    escaped = False
    start = index + 1
    for position in range(index, len(text)):
        character = text[position]
        if quote:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = ""
            continue
        if character in "'\"`":
            quote = character
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                if text[position + 1:].strip():
                    return None
                return name, text[start:position]
    return None


def _strip_quoted(expression: str) -> str:
    result: list[str] = []
    quote = ""
    escaped = False
    for character in str(expression or ""):
        if quote:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = ""
            result.append(" ")
            continue
        if character in "'\"`":
            quote = character
            result.append(" ")
        else:
            result.append(character)
    return "".join(result)


def _dangerous_member(expression: str) -> str | None:
    text = _strip_quoted(expression)
    match = re.search(r"(?<![\w$])(__proto__|prototype|constructor)(?![\w$])", text)
    return match.group(1) if match else None


def _node_text(source_bytes: bytes, node: Any) -> str:
    return source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _parse_secure_imports(script: str, language: str = "js") -> tuple[dict[str, str], set[str]]:
    """Return local bindings for ``teloce/secure`` helpers and namespace names."""

    local: dict[str, str] = {}
    namespaces: set[str] = set()
    if "teloce/secure" not in script:
        return local, namespaces
    try:
        tree = parse_tree(script, "typescript" if language in {"ts", "tsx"} else "js").root_node
    except Exception:  # noqa: BLE001 - fallback below
        tree = None
    if tree is not None:
        encoded = script.encode("utf-8")
        for node in _walk(tree):
            if node.type != "import_statement":
                continue
            source_node = node.child_by_field_name("source")
            if source_node is None:
                continue
            specifier = _node_text(encoded, source_node).strip("'\"")
            if specifier not in {"teloce/secure", "teloce/secure.js"}:
                continue
            for child in _walk(node):
                if child.type == "import_specifier":
                    name_node = child.child_by_field_name("name")
                    alias_node = child.child_by_field_name("alias")
                    if name_node is None:
                        continue
                    imported = _node_text(encoded, name_node)
                    local_name = _node_text(encoded, alias_node) if alias_node is not None else imported
                    local[local_name] = imported
                elif child.type == "namespace_import":
                    for sub in _walk(child):
                        if sub.type == "identifier":
                            namespaces.add(_node_text(encoded, sub))
                            break
        if local or namespaces:
            return local, namespaces
    # Conservative regex fallback for source the grammar could not parse.
    match = re.search(r"import\s*\{([^}]+)\}\s*from\s*['\"]teloce/secure(?:\.js)?['\"]", script)
    if match:
        for item in match.group(1).split(","):
            parts = re.split(r"\s+as\s+", item.strip())
            if parts and parts[0]:
                local[parts[-1].strip()] = parts[0].strip()
    ns_match = re.search(r"import\s*\*\s*as\s+([A-Za-z_$][\w$]*)\s+from\s*['\"]teloce/secure(?:\.js)?['\"]", script)
    if ns_match:
        namespaces.add(ns_match.group(1))
    return local, namespaces


def _walk(node: Any):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


class _ScriptAnalyzer:
    """Tree-sitter based analysis of a component script or plain JS/TS file."""

    def __init__(
        self,
        source: str,
        filename: str,
        config: SecurityConfig,
        *,
        base_line: int,
        suppressions: list[Suppression],
        sink,
    ) -> None:
        self.source = source
        self.filename = filename
        self.config = config
        self.base_line = base_line
        self.suppressions = suppressions
        self.sink = sink
        self.language = "ts" if filename.lower().endswith((".ts", ".tsx")) else "js"
        self._secure_locals, self._secure_namespaces = _parse_secure_imports(
            source, self.language
        )

    def _is_secure_call(self, expression: str, allowed: set[str]) -> bool:
        call = _top_level_call(expression)
        if call is None:
            return False
        name, _args = call
        if "." in name:
            namespace, _, helper = name.partition(".")
            return namespace in self._secure_namespaces and helper in allowed
        return self._secure_locals.get(name) in allowed

    def _location(self, node: Any) -> tuple[int, int]:
        row, column = node.start_point
        return self.base_line + int(row), int(column) + 1

    def analyze(self) -> None:
        if not self.source.strip():
            return
        try:
            tree = parse_tree(self.source, "typescript" if self.language == "ts" else "js").root_node
        except Exception:  # noqa: BLE001 - analysis is best-effort, never breaks compilation
            return
        encoded = self.source.encode("utf-8")
        for node in _walk(tree):
            kind = node.type
            if kind == "call_expression":
                self._call(node, encoded)
            elif kind == "new_expression":
                self._new(node, encoded)
            elif kind == "assignment_expression":
                self._assignment(node, encoded)
            elif kind == "member_expression":
                self._member(node, encoded)
            elif kind == "subscript_expression":
                self._subscript(node, encoded)

    def _add(self, code: str, message: str, node: Any, *, suggestions: list[str] | None = None, rule: str = "") -> None:
        line, column = self._location(node)
        self.sink(code, message, line, column, suggestions or [], rule)

    def _call(self, node: Any, encoded: bytes) -> None:
        function = node.child_by_field_name("function")
        arguments = node.child_by_field_name("arguments")
        if function is None:
            return
        name = _node_text(encoded, function).strip()
        args = _node_text(encoded, arguments)[1:-1] if arguments is not None else ""
        arg_list = _split_top_level(args) if args.strip() else []
        if name in {"eval", "window.eval", "globalThis.eval", "self.eval"}:
            self._add(
                "S1004",
                "eval() executes arbitrary strings as code and is blocked by a strict CSP.",
                node,
                suggestions=["Replace eval() with explicit parsing or data handling."],
            )
        elif name in {"document.write", "document.writeln"}:
            self._add(
                "S1004",
                f"{name}() injects HTML into the document and can execute attacker-controlled markup.",
                node,
                suggestions=["Build DOM nodes explicitly or use Teloce templates with escaped interpolation."],
            )
        elif name.endswith("postMessage"):
            if len(arg_list) < 2 or arg_list[1].strip() in {'"*"', "'*'", "`*`"}:
                self._add(
                    "S1004",
                    "postMessage() uses a wildcard or missing target origin; any window can receive the message.",
                    node,
                    suggestions=['Use postMessage() from "teloce/secure" with an explicit targetOrigin.'],
                )
        elif name in {"localStorage.setItem", "sessionStorage.setItem"}:
            if arg_list:
                key = _literal_string(arg_list[0])
                if key and _CREDENTIAL_KEY_RE.search(key):
                    self._add(
                        "S1010",
                        f"Storing credential-like key {key!r} in {name.split('.')[0]} exposes it to injected scripts.",
                        node,
                        suggestions=["Use tokenStore from teloce/secure or a server-managed HttpOnly session cookie."],
                    )
        elif name in {"location.replace", "location.assign", "window.location.replace", "window.location.assign",
                      "document.location.replace", "document.location.assign"}:
            self._redirect_call(node, name, arg_list)
        elif name in {"element.insertAdjacentHTML", "insertAdjacentHTML"} or name.endswith(".insertAdjacentHTML"):
            if len(arg_list) >= 2 and _literal_string(arg_list[1]) is None:
                self._add(
                    "S1001",
                    "insertAdjacentHTML() writes dynamic HTML into the page.",
                    node,
                    suggestions=["Sanitize with sanitize() from teloce/secure or use text interpolation."],
                )
        elif name in {"Object.setPrototypeOf", "Reflect.setPrototypeOf"}:
            self._add(
                "S1008",
                f"{name}() mutates an object prototype and can enable prototype pollution.",
                node,
                suggestions=["Avoid changing prototypes; use plain data and safeSet() from teloce/secure."],
            )

    def _new(self, node: Any, encoded: bytes) -> None:
        constructor = node.child_by_field_name("constructor")
        if constructor is None:
            return
        name = _node_text(encoded, constructor).strip()
        if name in {"Function", "window.Function", "globalThis.Function"}:
            self._add(
                "S1004",
                "new Function() compiles strings into executable code and is blocked by a strict CSP.",
                node,
                suggestions=["Use explicit functions or a constrained parser instead of dynamic code generation."],
            )

    def _redirect_call(self, node: Any, name: str, arg_list: list[str]) -> None:
        if not arg_list:
            return
        if self._is_secure_call(arg_list[0], {"safeRedirect"}):
            return
        literal = _literal_string(arg_list[0])
        if literal is not None and not _is_dangerous_url(literal):
            return
        self._add(
            "S1007",
            f"{name}() redirects to a dynamic value; validate it to prevent open redirects.",
            node,
            suggestions=["Validate the target with safeRedirect() from teloce/secure or safe_next_url() on the server."],
        )

    def _assignment(self, node: Any, encoded: bytes) -> None:
        left = node.child_by_field_name("left")
        right = node.child_by_field_name("right")
        if left is None or right is None:
            return
        left_text = _node_text(encoded, left).strip()
        right_text = _node_text(encoded, right).strip()
        html_suffixes = (".innerHTML", ".outerHTML", '["innerHTML"]', "['innerHTML']")
        if left_text.endswith(html_suffixes) and _literal_string(right_text) is None:
            self._add(
                "S1001",
                f"Assigning dynamic content to {left_text} renders unsanitized HTML.",
                node,
                suggestions=["Use sanitize() from teloce/secure, trusted(html, reason) after review, or textContent."],
            )
        if left_text in {
            "location", "window.location", "document.location",
            "location.href", "window.location.href", "document.location.href",
            "location.pathname", "location.search", "location.hash",
        }:
            literal = _literal_string(right_text)
            if literal is None or _is_dangerous_url(literal):
                self._add(
                    "S1007",
                    f"Assigning a dynamic value to {left_text} can create an open redirect or script URL.",
                    node,
                    suggestions=["Use safeRedirect() from teloce/secure or validate the target on the server."],
                )
        storage = re.match(r"^(localStorage|sessionStorage)\.([A-Za-z_$][\w$]*)$", left_text)
        if storage and _CREDENTIAL_KEY_RE.search(storage.group(2)):
            self._add(
                "S1010",
                f"Storing credential-like key {storage.group(2)!r} in {storage.group(1)} exposes it to injected scripts.",
                node,
                suggestions=["Use tokenStore from teloce/secure or a server-managed HttpOnly session cookie."],
            )
        if "__proto__" in left_text or re.search(r"\.prototype\.", left_text):
            self._add(
                "S1008",
                f"Assignment to prototype-sensitive path {left_text!r} can enable prototype pollution.",
                node,
                suggestions=["Use safeSet() from teloce/secure and reject __proto__/prototype/constructor keys."],
            )

    def _member(self, node: Any, encoded: bytes) -> None:
        property_node = node.child_by_field_name("property")
        if property_node is None:
            return
        prop = _node_text(encoded, property_node).strip()
        text = _node_text(encoded, node).strip()
        if prop == "__proto__":
            self._add(
                "S1008",
                "Access to __proto__ can mutate or traverse the prototype chain.",
                node,
                suggestions=["Use safeGet()/safeSet() from teloce/secure and avoid prototype access."],
            )
        elif prop == "prototype" and text.endswith(".constructor.prototype"):
            self._add(
                "S1008",
                "Access to constructor.prototype can lead to prototype pollution.",
                node,
                suggestions=["Avoid constructor.prototype access; use safeSet() for nested writes."],
            )

    def _subscript(self, node: Any, encoded: bytes) -> None:
        index = node.child_by_field_name("index")
        if index is None:
            return
        key = _literal_string(_node_text(encoded, index))
        if key in {"__proto__", "prototype", "constructor"}:
            self._add(
                "S1008",
                f"Bracket access to {key!r} can traverse or mutate prototypes.",
                node,
                suggestions=["Use safeGet()/safeSet() from teloce/secure and reject dangerous property names."],
            )


class SecurityAnalyzer:
    """Analyze one parsed component and collect S-series findings."""

    def __init__(
        self,
        config: SecurityConfig,
        filename: str,
        source: str,
        component: Any,
    ) -> None:
        self.config = config
        self.filename = filename
        self.source = source
        self.component = component
        self.suppressions = parse_suppressions(source, filename)
        self.findings: list[SecurityFinding] = []
        self.used_suppressions: list[Suppression] = []
        self._seen: set[tuple[Any, ...]] = set()
        self._secure_locals, self._secure_namespaces = _parse_secure_imports(
            getattr(component.script, "raw", "") or "",
            getattr(component.script, "lang", "js") or "js",
        )
        self._template_base_line = self._section_line(source, "template", getattr(component, "template", None))
        self._script_base_line = self._section_line(source, "script", getattr(component.script, "raw", None))

    @staticmethod
    def _section_line(source: str, tag: str, body: Any) -> int:
        match = re.search(rf"<{tag}\b[^>]*>", source, re.IGNORECASE)
        if not match:
            return 1
        position = match.end()
        if isinstance(body, str) and body:
            found = source.find(body, position)
            if found >= 0:
                return source.count("\n", 0, found) + 1
        while position < len(source) and source[position].isspace():
            position += 1
        return source.count("\n", 0, position) + 1

    def _add(
        self,
        code: str,
        message: str,
        line: int | None,
        column: int | None,
        suggestions: list[str] | None = None,
        *,
        rule: str = "",
        skip_suppression: bool = False,
    ) -> None:
        if not skip_suppression:
            suppression = find_suppression(self.suppressions, code, line)
            if suppression is not None:
                if suppression not in self.used_suppressions:
                    self.used_suppressions.append(suppression)
                return
        key = (code, line, column, message)
        if key in self._seen:
            return
        self._seen.add(key)
        self.findings.append(
            SecurityFinding(
                code=code,
                message=message,
                line=line,
                column=column,
                suggestions=list(suggestions or []),
                rule=rule,
            )
        )

    def _template_location(self, node: ASTNode) -> tuple[int | None, int | None]:
        line = self._template_base_line + node.line - 1 if getattr(node, "line", 0) else None
        column = getattr(node, "column", None) or None
        return line, column

    def _is_secure_call(self, expression: str, allowed: set[str]) -> bool:
        call = _top_level_call(expression)
        if call is None:
            return False
        name, _args = call
        if "." in name:
            namespace, _, helper = name.partition(".")
            return namespace in self._secure_namespaces and helper in allowed
        return self._secure_locals.get(name) in allowed

    def _check_html_expression(self, expression: str, line: int | None, column: int | None) -> None:
        call = _top_level_call(expression)
        if call is not None:
            name, args = call
            local_kind = None
            if "." in name:
                namespace, _, helper = name.partition(".")
                if namespace in self._secure_namespaces:
                    local_kind = helper
            else:
                local_kind = self._secure_locals.get(name)
            if local_kind == "sanitize":
                return
            if local_kind == "trusted":
                if len(_split_top_level(args)) >= 2:
                    return
                self._add(
                    "S1001",
                    "trusted() requires a non-empty reason as its second argument.",
                    line,
                    column,
                    ['Call trusted(html, "why this HTML is safe") after reviewing the markup.'],
                )
                return
        self._add(
            "S1001",
            "v-html renders dynamic HTML and can execute injected scripts or handlers.",
            line,
            column,
            ['Sanitize the value with sanitize() from "teloce/secure", or use text interpolation instead.'],
        )

    def _check_expression(self, expression: str, line: int | None, column: int | None) -> None:
        """Check inline event/binding expressions for dangerous script patterns."""

        text = str(expression or "")
        if not text.strip():
            return
        if re.search(r"(?<![\w$.])(?:eval|Function)\s*\(", text) or re.search(
            r"\bnew\s+Function\s*\(", text
        ):
            self._add(
                "S1004",
                "Dynamic code evaluation in a template expression can execute attacker-controlled script.",
                line,
                column,
                ["Move logic into a component method and avoid eval()/new Function()."],
            )
        if re.search(r"\bdocument\s*\.\s*write(?:ln)?\s*\(", text):
            self._add(
                "S1004",
                "document.write() in a template expression can inject arbitrary markup.",
                line,
                column,
                ["Render content through the template or a sanitized binding."],
            )
        if re.search(r"\bpostMessage\s*\(", text) and re.search(
            r"postMessage\s*\([^)]*,\s*[\"']\*[\"']\s*\)", text
        ):
            self._add(
                "S1004",
                "postMessage() uses a wildcard target origin; any window can receive the message.",
                line,
                column,
                ["Pass an explicit target origin and use onMessage with allowedOrigins."],
            )
        if re.search(r"\b(?:innerHTML|outerHTML)\s*=|insertAdjacentHTML\s*\(", text):
            self._add(
                "S1001",
                "Direct HTML injection in a template expression can execute injected markup.",
                line,
                column,
                ["Use sanitize() from \"teloce/secure\" or text interpolation instead."],
            )
        if re.search(r"\b(?:localStorage|sessionStorage)\s*(?:\.\s*setItem\s*\(|\[\s*[\"'][^\"']*[\"']\s*\]\s*=|\.\s*[A-Za-z_$][\w$]*\s*=)", text) and _CREDENTIAL_KEY_RE.search(text):
            self._add(
                "S1010",
                "Template expression stores a credential-like value in browser storage.",
                line,
                column,
                ["Use tokenStore from teloce/secure or a server-managed HttpOnly session cookie."],
            )
        redirect = re.search(
            r"\b(?:window\s*\.\s*)?location(?:\.href)?\s*=\s*(?!=)([^;]+)|"
            r"\b(?:window\s*\.\s*)?location\s*\.\s*(?:replace|assign)\s*\(\s*([^)]*)\)",
            text,
        )
        if redirect:
            target = (redirect.group(1) or redirect.group(2) or "").strip()
            literal = _literal_string(target)
            if literal is None or _is_dangerous_url(literal):
                self._add(
                    "S1007",
                    "Template expression assigns a dynamic redirect target.",
                    line,
                    column,
                    ["Use safeRedirect() from teloce/secure and validate redirects on the server."],
                )
        if re.search(r"\bObject\s*\.\s*setPrototypeOf\s*\(", text):
            self._add(
                "S1008",
                "Object.setPrototypeOf() in a template expression can enable prototype pollution.",
                line,
                column,
                ["Use safeSet() and avoid mutating prototypes."],
            )

    def _check_url_expression(self, name: str, expression: str, line: int | None, column: int | None, tag: str) -> None:
        if self._is_secure_call(expression, {"safeUrl", "safeRedirect"}):
            return
        literal = _literal_string(expression)
        if literal is not None:
            allow_data = tag == "img" and name == "src"
            if not _is_dangerous_url(literal, allow_data_images=allow_data):
                return
            self._add(
                "S1002",
                f"Static URL in {name} uses a dangerous scheme or control characters.",
                line,
                column,
                ['Use an http(s), mailto, tel or relative URL, or validate it with safeUrl().'],
            )
            return
        self._add(
            "S1002",
            f"Dynamic :{name} binding is not validated for dangerous URL schemes.",
            line,
            column,
            ['Wrap the value with safeUrl() from "teloce/secure" or validate it before binding.'],
        )

    def _walk_template(self, nodes: list[ASTNode]) -> None:
        for node in nodes:
            if isinstance(node, ElementNode):
                line, column = self._template_location(node)
                tag = str(node.tag).lower()
                attributes = node.attributes or {}
                if tag == "script":
                    self._add(
                        "S1004",
                        "Inline <script> elements inside a Teloce template bypass the module compiler.",
                        line,
                        column,
                        ["Move JavaScript into the component <script> block or a module import."],
                    )
                for name, value in attributes.items():
                    lower = name.lower()
                    if re.fullmatch(r"on[a-z]{3,}", lower):
                        self._add(
                            "S1004",
                            f"Inline event attribute {name!r} executes a string as JavaScript.",
                            line,
                            column,
                            [f"Use Teloce's @{lower[2:]} directive with a method or expression."],
                        )
                    if lower in _URL_ATTRIBUTES:
                        allow_data = tag == "img" and lower == "src"
                        if value and _is_dangerous_url(str(value), allow_data_images=allow_data):
                            self._add(
                                "S1002",
                                f"Static {name} attribute uses a dangerous URL scheme or control characters.",
                                line,
                                column,
                                ["Use an http(s), mailto, tel or relative URL; validate dynamic values with safeUrl()."],
                            )
                    if lower == "srcset" and value:
                        for candidate in str(value).split(","):
                            url = candidate.strip().split()[0] if candidate.strip() else ""
                            if url and _is_dangerous_url(url, allow_data_images=(tag == "img")):
                                self._add(
                                    "S1002",
                                    "Static srcset contains a dangerous URL.",
                                    line,
                                    column,
                                    ["Remove the unsafe candidate or validate it with safeUrl()."],
                                )
                                break
                if tag in {"a", "area"}:
                    target = str(attributes.get("target", "")).strip().lower()
                    href = str(attributes.get("href", ""))
                    dynamic_href = any(binding.name.lower() in {"href", "xlink:href"} for binding in node.bindings)
                    if target == "_blank" and (_is_external(href) or dynamic_href):
                        rel_tokens = {token.lower() for token in str(attributes.get("rel", "")).split()}
                        missing = [token for token in ("noopener", "noreferrer") if token not in rel_tokens]
                        if missing:
                            self._add(
                                "S1003",
                                "External target=\"_blank\" link is missing rel=\"noopener noreferrer\".",
                                line,
                                column,
                                ['Add rel="noopener noreferrer" (Teloce also adds it automatically).'],
                            )
                if tag in _EXTERNAL_TAGS_WITH_INTEGRITY:
                    url = str(attributes.get("src" if tag == "script" else "href", ""))
                    rel = str(attributes.get("rel", "")).lower().split()
                    applies = tag == "script" or "stylesheet" in rel or "preload" in rel or "modulepreload" in rel
                    if applies and _is_external(url) and not str(attributes.get("integrity", "")).strip():
                        self._add(
                            "S1006",
                            f"External {tag} resource is missing Subresource Integrity (integrity).",
                            line,
                            column,
                            ["Add an integrity=\"sha384-...\" hash or vendor the asset in the build."],
                        )
                if tag == "iframe":
                    sandbox = str(attributes.get("sandbox", ""))
                    tokens = set(sandbox.lower().split())
                    if "sandbox" not in attributes:
                        self._add(
                            "S1009",
                            "iframe has no sandbox attribute.",
                            line,
                            column,
                            ['Add sandbox="" (and only the capabilities the embed needs).'],
                        )
                    elif "allow-scripts" in tokens and "allow-same-origin" in tokens:
                        self._add(
                            "S1009",
                            "iframe sandbox combines allow-scripts and allow-same-origin, which lets embedded content remove its own sandbox.",
                            line,
                            column,
                            ["Remove allow-same-origin or serve the embed from a separate origin."],
                        )
                    if "srcdoc" in attributes or any(binding.name.lower() == "srcdoc" for binding in node.bindings):
                        self._add(
                            "S1009",
                            "iframe srcdoc can execute inline markup in the host origin.",
                            line,
                            column,
                            ["Avoid srcdoc or render only strictly sanitized content."],
                        )
                for binding in node.bindings:
                    b_line = self._template_base_line + binding.line - 1 if binding.line else line
                    b_col = binding.column or column
                    name = binding.name.lower()
                    if name == "html":
                        self._check_html_expression(binding.value, b_line, b_col)
                    elif name in _URL_BINDING_NAMES:
                        self._check_url_expression(name, binding.value, b_line, b_col, tag)
                    elif name == "srcdoc":
                        self._add(
                            "S1009",
                            "Dynamic :srcdoc binding can inject HTML into an iframe.",
                            b_line,
                            b_col,
                            ["Avoid srcdoc bindings; use a sandboxed URL instead."],
                        )
                    member = _dangerous_member(binding.value)
                    if member:
                        self._add(
                            "S1008",
                            f"Expression accesses prototype-sensitive member {member!r}.",
                            b_line,
                            b_col,
                            ["Use safeGet()/safeSet() and avoid __proto__, prototype and constructor access."],
                        )
                    self._check_expression(binding.value, b_line, b_col)
                for event in node.events:
                    e_line = self._template_base_line + event.line - 1 if event.line else line
                    e_col = event.column or column
                    member = _dangerous_member(event.handler)
                    if member:
                        self._add(
                            "S1008",
                            f"Event expression accesses prototype-sensitive member {member!r}.",
                            e_line,
                            e_col,
                            ["Avoid __proto__, prototype and constructor in template expressions."],
                        )
                    self._check_expression(event.handler, e_line, e_col)
                self._walk_template(node.children)
            elif isinstance(node, InterpolationNode):
                line, column = self._template_location(node)
                member = _dangerous_member(node.expression)
                if member:
                    self._add(
                        "S1008",
                        f"Interpolation accesses prototype-sensitive member {member!r}.",
                        line,
                        column,
                        ["Use safeGet() or a computed value instead of prototype-sensitive access."],
                    )
            elif isinstance(node, ForNode):
                line, column = self._template_location(node)
                for expression in (node.collection, node.key):
                    member = _dangerous_member(expression)
                    if member:
                        self._add(
                            "S1008",
                            f"Loop expression accesses prototype-sensitive member {member!r}.",
                            line,
                            column,
                            ["Avoid prototype-sensitive access in loop expressions."],
                        )
                self._walk_template(node.children)
            elif isinstance(node, IfNode):
                line, column = self._template_location(node)
                member = _dangerous_member(node.condition)
                if member:
                    self._add(
                        "S1008",
                        f"Conditional accesses prototype-sensitive member {member!r}.",
                        line,
                        column,
                        ["Avoid prototype-sensitive access in conditions."],
                    )
                self._walk_template(node.children)
                self._walk_template(node.else_children)

    def analyze(self) -> tuple[list[SecurityFinding], list[Suppression]]:
        self.findings = []
        self.used_suppressions = []
        self._seen = set()
        self._walk_template(getattr(self.component, "template", []) or [])

        script = getattr(self.component.script, "raw", "") or ""
        if script.strip():
            analyzer = _ScriptAnalyzer(
                script,
                self.filename,
                self.config,
                base_line=self._script_base_line,
                suppressions=self.suppressions,
                sink=lambda code, message, line, column, suggestions, rule="": self._add(
                    code, message, line, column, suggestions, rule=rule
                ),
            )
            analyzer.analyze()

        secret_findings, secret_suppressed = scan_text(
            self.source, self.filename, self.config, suppressions=self.suppressions
        )
        for item in secret_suppressed:
            if item.get("code") == "S1005":
                line = int(item.get("line") or 1)
                column = int(item.get("column") or 1)
                suppression = find_suppression(self.suppressions, "S1005", line)
                if suppression is None:
                    suppression = Suppression(
                        ("S1005",), str(item.get("reason") or "configured suppression"), line, column,
                        self.filename, "config",
                    )
                if suppression not in self.used_suppressions:
                    self.used_suppressions.append(suppression)
        for finding in secret_findings:
            self._add(
                "S1005",
                f"Possible client-side secret ({finding.rule}): {finding.redacted}. Browser-delivered values are public.",
                finding.line,
                finding.column,
                ["Remove the secret from client source, rotate it, and keep it on the server."],
                rule=finding.rule,
                skip_suppression=True,
            )

        self.findings.sort(key=lambda item: (item.line or 0, item.column or 0, item.code))
        return self.findings, self.used_suppressions


def _merge_rel(node: ElementNode) -> bool:
    attributes = node.attributes
    rel = str(attributes.get("rel", ""))
    tokens = rel.split()
    lowered = {token.lower() for token in tokens}
    changed = False
    for token in ("noopener", "noreferrer"):
        if token not in lowered:
            tokens.append(token)
            changed = True
    if changed:
        attributes["rel"] = " ".join(tokens)
    return changed


def apply_security_transformations(nodes: list[ASTNode]) -> None:
    """Apply safe, non-breaking template hardening (S1003 rel attributes)."""

    def walk(items: list[ASTNode]) -> None:
        for node in items:
            if isinstance(node, ElementNode):
                tag = str(node.tag).lower()
                if tag in {"a", "area"}:
                    target = str(node.attributes.get("target", "")).strip().lower()
                    href = str(node.attributes.get("href", ""))
                    dynamic_href = any(binding.name.lower() in {"href", "xlink:href"} for binding in node.bindings)
                    if target == "_blank" and (_is_external(href) or dynamic_href):
                        _merge_rel(node)
                walk(node.children)
            elif isinstance(node, ForNode):
                walk(node.children)
            elif isinstance(node, IfNode):
                walk(node.children)
                walk(node.else_children)

    walk(nodes)


class _HtmlSecurityScanner(HTMLParser):
    """Lightweight security checks for standalone HTML documents."""

    def __init__(self, sink: Any) -> None:
        super().__init__(convert_charrefs=True)
        self.sink = sink

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._check(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._check(tag, attrs)

    def _check(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line, column = self.getpos()
        tag = tag.lower()
        values = {name.lower(): (value or "") for name, value in attrs}
        if tag == "script":
            src = values.get("src", "").strip()
            if not src:
                self.sink(
                    "S1004",
                    "Inline <script> elements execute JavaScript outside the module pipeline.",
                    line,
                    column,
                    ["Move JavaScript into a module file and load it with a <script type=\"module\" src> tag."],
                    "",
                )
            elif _is_external(src) and not values.get("integrity", "").strip():
                self.sink(
                    "S1006",
                    "External script resource is missing Subresource Integrity (integrity).",
                    line,
                    column,
                    ['Add an integrity="sha384-..." hash or vendor the asset.'],
                    "",
                )
        if tag == "link":
            rel = values.get("rel", "").lower().split()
            href = values.get("href", "").strip()
            applies = "stylesheet" in rel or "preload" in rel or "modulepreload" in rel
            if applies and _is_external(href) and not values.get("integrity", "").strip():
                self.sink(
                    "S1006",
                    "External link resource is missing Subresource Integrity (integrity).",
                    line,
                    column,
                    ['Add an integrity="sha384-..." hash or vendor the asset.'],
                    "",
                )
        for name, value in values.items():
            if re.fullmatch(r"on[a-z]{3,}", name):
                self.sink(
                    "S1004",
                    f"Inline event attribute {name!r} executes a string as JavaScript.",
                    line,
                    column,
                    [f"Use a Teloce @{name[2:]} directive with a module handler."],
                    "",
                )
            if (
                name in _URL_ATTRIBUTES
                and value
                and _is_dangerous_url(value, allow_data_images=(tag == "img" and name == "src"))
            ):
                self.sink(
                    "S1002",
                    f"Static {name} attribute uses a dangerous URL scheme or control characters.",
                    line,
                    column,
                    ["Use an http(s), mailto, tel or relative URL; validate dynamic values with safeUrl()."],
                    "",
                )
            if name == "srcset" and value:
                for candidate in value.split(","):
                    url = candidate.strip().split()[0] if candidate.strip() else ""
                    if url and _is_dangerous_url(url, allow_data_images=(tag == "img")):
                        self.sink(
                            "S1002",
                            "Static srcset contains a dangerous URL.",
                            line,
                            column,
                            ["Remove the unsafe candidate or validate it with safeUrl()."],
                            "",
                        )
                        break
        if tag in {"a", "area"}:
            target = values.get("target", "").strip().lower()
            href = values.get("href", "")
            if target == "_blank" and _is_external(href):
                rel_tokens = {token.lower() for token in values.get("rel", "").split()}
                if not {"noopener", "noreferrer"} <= rel_tokens:
                    self.sink(
                        "S1003",
                        "External target=\"_blank\" link is missing rel=\"noopener noreferrer\".",
                        line,
                        column,
                        ['Add rel="noopener noreferrer".'],
                        "",
                    )
        if tag == "iframe":
            sandbox = values.get("sandbox", "")
            tokens = set(sandbox.lower().split())
            if "sandbox" not in values:
                self.sink(
                    "S1009",
                    "iframe has no sandbox attribute.",
                    line,
                    column,
                    ['Add sandbox="" (and only the capabilities the embed needs).'],
                    "",
                )
            elif "allow-scripts" in tokens and "allow-same-origin" in tokens:
                self.sink(
                    "S1009",
                    "iframe sandbox combines allow-scripts and allow-same-origin, which lets embedded content remove its own sandbox.",
                    line,
                    column,
                    ["Remove allow-same-origin or serve the embed from a separate origin."],
                    "",
                )
            if "srcdoc" in values:
                self.sink(
                    "S1009",
                    "iframe srcdoc can execute inline markup in the host origin.",
                    line,
                    column,
                    ["Avoid srcdoc or render only strictly sanitized content."],
                    "",
                )


def _analyze_html_document(
    source: str,
    filename: str,
    config: SecurityConfig,
    suppressions: list[Suppression],
) -> tuple[list[SecurityFinding], list[Suppression]]:
    findings: list[SecurityFinding] = []
    used: list[Suppression] = []

    def sink(
        code: str,
        message: str,
        line: int | None,
        column: int | None,
        suggestions: list[str],
        rule: str = "",
    ) -> None:
        suppression = find_suppression(suppressions, code, line)
        if suppression is not None:
            if suppression not in used:
                used.append(suppression)
            return
        findings.append(SecurityFinding(code, message, line, column, list(suggestions), [], rule))

    scanner = _HtmlSecurityScanner(sink)
    try:
        scanner.feed(source)
        scanner.close()
    except Exception:  # noqa: BLE001 - malformed HTML must not fail analysis
        pass
    secret_findings, secret_suppressed = scan_text(source, filename, config, suppressions=suppressions)
    for item in secret_suppressed:
        if item.get("code") == "S1005":
            line = int(item.get("line") or 1)
            suppression = find_suppression(suppressions, "S1005", line)
            if suppression is None:
                suppression = Suppression(
                    ("S1005",), str(item.get("reason") or "configured suppression"), line,
                    int(item.get("column") or 1), filename, "config",
                )
            if suppression not in used:
                used.append(suppression)
    for finding in secret_findings:
        findings.append(
            SecurityFinding(
                "S1005",
                f"Possible client-side secret ({finding.rule}): {finding.redacted}. Browser-delivered values are public.",
                finding.line,
                finding.column,
                ["Remove the secret from client source, rotate it, and keep it on the server."],
                [],
                finding.rule,
            )
        )
    findings.sort(key=lambda item: (item.line or 0, item.column or 0, item.code))
    return findings, used


def analyze_source(
    source: str,
    filename: str,
    config: SecurityConfig | dict[str, Any] | None = None,
) -> tuple[list[SecurityFinding], list[Suppression]]:
    """Analyze one .vel/.html/.js/.ts source file for security findings."""

    resolved = SecurityConfig.from_mapping(config)
    suppressions = parse_suppressions(source, filename)
    suffix = Path(filename).suffix.lower()
    if suffix in {".vel", ".html", ".htm"} or "<template" in source:
        from teloce.sfc.parser import SFCParser

        parser = SFCParser({"html_mode": suffix in {".html", ".htm"}})
        component = parser.parse(source, filename)
        if component is not None:
            return SecurityAnalyzer(resolved, filename, source, component).analyze()
        if suffix in {".html", ".htm"} or "<html" in source.lower():
            return _analyze_html_document(source, filename, resolved, suppressions)
    # Plain script module or a component that failed to parse: analyze the
    # script-shaped source directly with tree-sitter.
    findings: list[SecurityFinding] = []
    used: list[Suppression] = []

    def sink(code: str, message: str, line: int | None, column: int | None, suggestions: list[str], rule: str = "") -> None:
        suppression = find_suppression(suppressions, code, line)
        if suppression is not None:
            if suppression not in used:
                used.append(suppression)
            return
        findings.append(SecurityFinding(code, message, line, column, list(suggestions), [], rule))

    _ScriptAnalyzer(
        source, filename, resolved, base_line=1, suppressions=suppressions, sink=sink
    ).analyze()
    secret_findings, secret_suppressed = scan_text(source, filename, resolved, suppressions=suppressions)
    for item in secret_suppressed:
        if item.get("code") == "S1005":
            line = int(item.get("line") or 1)
            suppression = find_suppression(suppressions, "S1005", line)
            if suppression is None:
                suppression = Suppression(
                    ("S1005",), str(item.get("reason") or "configured suppression"), line,
                    int(item.get("column") or 1), filename, "config",
                )
            if suppression not in used:
                used.append(suppression)
    for finding in secret_findings:
        findings.append(
            SecurityFinding(
                "S1005",
                f"Possible client-side secret ({finding.rule}): {finding.redacted}. Browser-delivered values are public.",
                finding.line,
                finding.column,
                ["Remove the secret from client source, rotate it, and keep it on the server."],
                [],
                finding.rule,
            )
        )
    findings.sort(key=lambda item: (item.line or 0, item.column or 0, item.code))
    return findings, used
