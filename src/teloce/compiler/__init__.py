"""
Teloce-Py compiler package.

The compiler transforms .vel Single File Components into JavaScript.
"""

from teloce.compiler.compiler import compile, compile_file, compile_project
from teloce.compiler.diagnostics import Diagnostic, DiagnosticLevel, Diagnostics
from teloce.compiler.generator import Generator
from teloce.compiler.lexer import Lexer, Token, TokenType
from teloce.compiler.optimizer import Optimizer
from teloce.compiler.parser import Parser
from teloce.compiler.source_map import SourceMapGenerator
from teloce.compiler.transformer import Transformer

__all__ = [
    "Diagnostic",
    "DiagnosticLevel",
    "Diagnostics",
    "Generator",
    "Lexer",
    "Optimizer",
    "Parser",
    "SourceMapGenerator",
    "Token",
    "TokenType",
    "Transformer",
    "compile",
    "compile_file",
    "compile_project",
]