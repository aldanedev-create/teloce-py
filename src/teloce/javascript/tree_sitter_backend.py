"""Tree-sitter backend for source-aware JavaScript and TypeScript parsing.

The public Teloce parser API intentionally remains dependency-compatible with
older projects.  This module is the structural backend used when the
Tree-sitter wheels are installed.  It never evaluates source code and it keeps
all source offsets so callers can preserve the author's JavaScript exactly.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from threading import local
from typing import Any

from .parser import (
    JavaScriptSyntaxError,
    JSNode,
    JSProgram,
    JSToken,
    tokenize_javascript,
)

try:  # The imports are optional for source checkouts and constrained installs.
    import tree_sitter_javascript as _javascript
    import tree_sitter_typescript as _typescript
    from tree_sitter import Language, Parser

    TREE_SITTER_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised in minimal installations
    Language = Any  # type: ignore[assignment,misc]
    Parser = Any  # type: ignore[assignment,misc]
    _javascript = None  # type: ignore[assignment]
    _typescript = None  # type: ignore[assignment]
    TREE_SITTER_AVAILABLE = False


class TreeSitterUnavailable(ImportError):
    """Raised when the optional structural parser is not installed."""


@dataclass(frozen=True)
class TreeSitterProgram:
    """A parsed source file and its Tree-sitter tree."""

    source: str
    language: str
    tree: Any

    @property
    def root_node(self) -> Any:
        return self.tree.root_node


_LANGUAGE_ALIASES = {
    "js": "javascript",
    "javascript": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "typescript": "typescript",
    "tsx": "tsx",
}

_KIND_MAP = {
    "program": "Program",
    "import_statement": "ImportDeclaration",
    "export_statement": "ExportDeclaration",
    "lexical_declaration": "VariableDeclaration",
    "variable_declaration": "VariableDeclaration",
    "variable_declarator": "VariableDeclarator",
    "function_declaration": "FunctionDeclaration",
    "generator_function_declaration": "FunctionDeclaration",
    "class_declaration": "ClassDeclaration",
    "return_statement": "ReturnStatement",
    "throw_statement": "ThrowStatement",
    "if_statement": "IfStatement",
    "for_statement": "ForStatement",
    "for_in_statement": "ForInStatement",
    "for_of_statement": "ForOfStatement",
    "while_statement": "WhileStatement",
    "do_statement": "DoWhileStatement",
    "switch_statement": "SwitchStatement",
    "try_statement": "TryStatement",
    "break_statement": "BreakStatement",
    "continue_statement": "ContinueStatement",
    "debugger_statement": "DebuggerStatement",
    "empty_statement": "EmptyStatement",
    "expression_statement": "ExpressionStatement",
    "statement_block": "BlockStatement",
    "object": "ObjectExpression",
    "array": "ArrayExpression",
    "pair": "Property",
    "method_definition": "MethodDefinition",
    "arrow_function": "ArrowFunctionExpression",
    "function": "FunctionExpression",
    "call_expression": "CallExpression",
    "new_expression": "NewExpression",
    "member_expression": "MemberExpression",
    "subscript_expression": "MemberExpression",
    "assignment_expression": "AssignmentExpression",
    "augmented_assignment_expression": "AssignmentExpression",
    "binary_expression": "BinaryExpression",
    "ternary_expression": "ConditionalExpression",
    "unary_expression": "UnaryExpression",
    "await_expression": "AwaitExpression",
    "yield_expression": "YieldExpression",
    "update_expression": "UpdateExpression",
    "spread_element": "SpreadElement",
    "rest_pattern": "RestElement",
    "identifier": "Identifier",
    "property_identifier": "Identifier",
    "shorthand_property_identifier_pattern": "Identifier",
    "shorthand_property_identifier": "Identifier",
    "formal_parameters": "FormalParameters",
    "arguments": "Arguments",
    "parenthesized_expression": "ParenthesizedExpression",
    "template_string": "TemplateLiteral",
    "template_substitution": "TemplateSubstitution",
    "string": "Literal",
    "number": "Literal",
    "regex": "Literal",
    "true": "Literal",
    "false": "Literal",
    "null": "Literal",
    "undefined": "Identifier",
}

_IGNORED_TOP_LEVEL = {"hash_bang_line", "comment"}


def is_available() -> bool:
    """Return whether the Tree-sitter parser and grammars can be imported."""

    return TREE_SITTER_AVAILABLE


def _canonical_language(language: str) -> str:
    value = str(language or "js").strip().lower()
    try:
        return _LANGUAGE_ALIASES[value]
    except KeyError as exc:
        raise ValueError(
            f"Unsupported JavaScript language {language!r}; use js, jsx, ts, or tsx"
        ) from exc


@lru_cache(maxsize=3)
def _language(language: str) -> Any:
    if not TREE_SITTER_AVAILABLE:
        raise TreeSitterUnavailable(
            "Tree-sitter is unavailable; install tree-sitter, "
            "tree-sitter-javascript, and tree-sitter-typescript"
        )
    canonical = _canonical_language(language)
    if canonical == "javascript":
        return Language(_javascript.language())
    if canonical == "typescript":
        return Language(_typescript.language_typescript())
    return Language(_typescript.language_tsx())


_parser_state = local()


def parse_tree(source: str, language: str = "js") -> TreeSitterProgram:
    """Parse JavaScript/TypeScript without executing it."""

    canonical = _canonical_language(language)
    parsers = getattr(_parser_state, "parsers", None)
    if parsers is None:
        parsers = _parser_state.parsers = {}
    parser = parsers.get(canonical)
    if parser is None:
        parser = parsers[canonical] = Parser(_language(canonical))
    source = str(source)
    encoded = source.encode("utf-8")
    trees = getattr(_parser_state, "trees", None)
    if trees is None:
        trees = _parser_state.trees = OrderedDict()
        _parser_state.tree_bytes = 0
    key = (canonical, source)
    tree = trees.get(key)
    if tree is None:
        tree = parser.parse(encoded)
        # Bound both count and retained source size. Large modules are parsed
        # normally without retaining their trees in a long-running watcher.
        if len(encoded) <= 131072:
            trees[key] = tree
            _parser_state.tree_bytes += len(encoded)
            while len(trees) > 32 or _parser_state.tree_bytes > 1048576:
                old_key, _ = trees.popitem(last=False)
                _parser_state.tree_bytes -= len(old_key[1].encode("utf-8"))
    else:
        trees.move_to_end(key)
    # Tree.edit() is public: callers receive their own tree so edits cannot
    # corrupt cached analysis used by another compiler stage.
    tree = tree.copy()
    return TreeSitterProgram(str(source), canonical, tree)


class _OffsetTable:
    """Byte-offset and line tables for one source text, built once.

    Tree-sitter reports UTF-8 byte offsets.  Re-encoding the whole source for
    every node made conversion quadratic; for ASCII text (the common case)
    byte offsets already equal character offsets.
    """

    __slots__ = ("ascii", "cum", "line_bytes", "line_chars")

    def __init__(self, source: str):
        self.ascii = source.isascii()
        self.cum: list[int] | None = None
        self.line_bytes: list[bytes] | None = None
        self.line_chars: list[str] | None = None
        if not self.ascii:
            cum = [0]
            total = 0
            for ch in source:
                total += len(ch.encode("utf-8"))
                cum.append(total)
            self.cum = cum
            lines = source.splitlines(keepends=True)
            self.line_chars = lines
            self.line_bytes = [line.encode("utf-8") for line in lines]


@lru_cache(maxsize=8)
def _offset_table(source: str) -> _OffsetTable:
    return _OffsetTable(source)


def _byte_to_char(source: str, byte_offset: int) -> int:
    """Convert Tree-sitter's UTF-8 byte offset to a Python string offset."""

    table = _offset_table(source)
    if table.ascii:
        return max(0, min(byte_offset, len(source)))
    # number of complete characters that end at or before byte_offset
    assert table.cum is not None  # populated whenever source is not ASCII
    return bisect_right(table.cum, max(0, byte_offset)) - 1


def _point_to_line_column(source: str, point: tuple[int, int]) -> tuple[int, int]:
    row, byte_column = point
    table = _offset_table(source)
    if table.ascii:
        # splitlines() may break on more separators than \n, but tree-sitter
        # rows are counted on \n only, so keep the historical lookup for the
        # rare ASCII separators (\r, \v, \f, \x1c-\x1e) to stay identical.
        if _SIMPLE_LINES(source):
            return row + 1, min(byte_column, _line_length(source, row)) + 1
        lines = source.splitlines(keepends=True)
        line = lines[row] if 0 <= row < len(lines) else ""
        return row + 1, min(byte_column, len(line)) + 1
    char_lines = table.line_chars
    assert char_lines is not None and table.line_bytes is not None  # set for non-ASCII
    if 0 <= row < len(char_lines):
        column = len(table.line_bytes[row][:byte_column].decode("utf-8", errors="ignore"))
    else:
        column = 0
    return row + 1, column + 1


_EXOTIC_LINE_BREAKS = re.compile("[\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")


@lru_cache(maxsize=8)
def _SIMPLE_LINES(source: str) -> bool:
    return _EXOTIC_LINE_BREAKS.search(source) is None


@lru_cache(maxsize=8)
def _line_starts(source: str) -> tuple[int, ...]:
    starts = [0]
    find = source.find
    index = find("\n")
    while index != -1:
        starts.append(index + 1)
        index = find("\n", index + 1)
    return tuple(starts)


def _line_length(source: str, row: int) -> int:
    """Length of line ``row`` including its trailing newline (like splitlines(True))."""

    starts = _line_starts(source)
    if not 0 <= row < len(starts):
        return 0
    end = starts[row + 1] if row + 1 < len(starts) else len(source)
    return end - starts[row]


def _walk(node: Any) -> Iterator[Any]:
    yield node
    for child in node.children:
        yield from _walk(child)


def _first_error(program: TreeSitterProgram) -> Any | None:
    if not program.root_node.has_error:
        return None
    for node in _walk(program.root_node):
        if node.type == "ERROR" or getattr(node, "is_missing", False):
            return node
    return program.root_node


def _unclosed_delimiter_token(source: str) -> JSToken | None:
    """Return the innermost opener left unmatched by the authored source.

    Tree-sitter reports some truncated files as one root ``ERROR`` node rather
    than inserting a missing closing token. The lexical pass is used only to
    improve that diagnostic; it never decides whether valid JavaScript is
    accepted. Strings, comments, and regular-expression literals are already
    handled as opaque tokens by Teloce's lexer.
    """
    pairs = {"{": "}", "[": "]", "(": ")"}
    closers = set(pairs.values())
    stack: list[tuple[str, JSToken]] = []
    try:
        tokens = tokenize_javascript(source)
    except JavaScriptSyntaxError:
        return None
    for token in tokens:
        if token.value in pairs:
            stack.append((pairs[token.value], token))
        elif token.value in closers:
            if not stack or stack[-1][0] != token.value:
                return None
            stack.pop()
    return stack[-1][1] if stack else None


def _error_for(program: TreeSitterProgram, node: Any) -> JavaScriptSyntaxError:
    opener = _unclosed_delimiter_token(program.source)
    if opener is not None:
        return JavaScriptSyntaxError(
            f"Unclosed delimiter {opener.value!r}",
            opener,
            f"Close the {opener.value!r} delimiter before the end of the file.",
        )
    start = _byte_to_char(program.source, node.start_byte)
    end = max(start + 1, _byte_to_char(program.source, node.end_byte))
    line, column = _point_to_line_column(program.source, node.start_point)
    value = program.source[start:end] or str(getattr(node, "type", "syntax error"))
    token = JSToken("error", value, start, end, line, column)
    if getattr(node, "is_missing", False):
        suggestion = f"Add the missing {node.type!r} token."
        message = f"Missing JavaScript token {node.type!r}"
    else:
        suggestion = (
            "Check the syntax immediately before this location and the expected "
            "matching delimiter."
        )
        message = f"Invalid {program.language} syntax near {value!r}"
    return JavaScriptSyntaxError(message, token, suggestion)


def validate_tree(program: TreeSitterProgram) -> TreeSitterProgram:
    """Raise a source-located Teloce error if the tree contains syntax errors."""

    error = _first_error(program)
    if error is not None:
        raise _error_for(program, error)
    return program


def parse_valid_tree(source: str, language: str = "js") -> TreeSitterProgram:
    """Parse and validate a source file."""

    return validate_tree(parse_tree(source, language))


def _node_name(node: Any, source: str) -> str | None:
    if node.type in {"identifier", "property_identifier"}:
        return source[
            _byte_to_char(source, node.start_byte):
            _byte_to_char(source, node.end_byte)
        ]
    name_node = node.child_by_field_name("name")
    if name_node is not None:
        return source[
            _byte_to_char(source, name_node.start_byte):
            _byte_to_char(source, name_node.end_byte)
        ]
    if node.type in {"lexical_declaration", "variable_declaration"}:
        for child in _walk(node):
            if child is node:
                continue
            if child.type in {"identifier", "property_identifier"}:
                return source[
                    _byte_to_char(source, child.start_byte):
                    _byte_to_char(source, child.end_byte)
                ]
    return None


def _convert_node(node: Any, source: str, deep: bool = True) -> JSNode:
    start = _byte_to_char(source, node.start_byte)
    end = _byte_to_char(source, node.end_byte)
    line, column = _point_to_line_column(source, node.start_point)
    kind = _KIND_MAP.get(node.type, node.type)
    named_children = list(node.named_children)
    # Preserve the stable Teloce AST shape for the nodes that existing
    # generator/editor consumers inspect. Tree-sitter exposes a declarator's
    # name and initializer as siblings; Teloce's historical AST stores the
    # initializer as the declarator's only child.
    if node.type == "variable_declarator":
        value_node = node.child_by_field_name("value")
        named_children = [value_node] if value_node is not None else []
    elif node.type in {"function_declaration", "generator_function_declaration", "function"}:
        body_node = node.child_by_field_name("body")
        named_children = [body_node] if body_node is not None else []
    if deep:
        children = tuple(_convert_node(child, source) for child in named_children if child is not None)
    else:
        children = ()
    return JSNode(kind, source[start:end], start, end, line, column, children, _node_name(node, source))


def to_teloce_program(program: TreeSitterProgram) -> JSProgram:
    """Convert a validated Tree-sitter tree into Teloce's stable AST shape."""

    body = tuple(
        _convert_node(node, program.source)
        for node in program.root_node.named_children
        if node.type not in _IGNORED_TOP_LEVEL
    )
    return JSProgram(program.source, body)


def to_shallow_program(program: TreeSitterProgram) -> JSProgram:
    """Like :func:`to_teloce_program` but converts only top-level statements.

    Callers that look at statement kind, source span and position (import and
    export scanning, module-code extraction) do not need every nested node
    converted to a Python object.  Top-level fields are identical to the deep
    conversion; ``children`` is left empty.
    """

    body = tuple(
        _convert_node(node, program.source, deep=False)
        for node in program.root_node.named_children
        if node.type not in _IGNORED_TOP_LEVEL
    )
    return JSProgram(program.source, body)


def parse_shallow_teloce_program(source: str, language: str = "js") -> JSProgram:
    """Parse with Tree-sitter and return only the top-level statements."""

    return to_shallow_program(parse_valid_tree(source, language))


def parse_as_teloce_program(source: str, language: str = "js") -> JSProgram:
    """Parse source with Tree-sitter and return Teloce's source AST."""

    return to_teloce_program(parse_valid_tree(source, language))


def default_export_object_source(source: str, language: str = "js") -> str | None:
    """Return the object literal in ``export default {}`` safely.

    This handles both a direct object export and a single-call wrapper such as
    ``defineComponent({ ... })``.  It uses AST field spans rather than regular
    expressions, so strings, comments, nested objects, and template literals
    cannot terminate the object early.
    """

    program = parse_valid_tree(source, language)
    for statement in program.root_node.named_children:
        if statement.type != "export_statement":
            continue
        value = statement.child_by_field_name("value")
        if value is None:
            continue
        if value.type == "object":
            return source[
                _byte_to_char(source, value.start_byte):
                _byte_to_char(source, value.end_byte)
            ]
        if value.type == "call_expression":
            arguments = value.child_by_field_name("arguments")
            if arguments is not None:
                for child in arguments.named_children:
                    if child.type == "object":
                        return source[
                            _byte_to_char(source, child.start_byte):
                            _byte_to_char(source, child.end_byte)
                        ]
    return None
