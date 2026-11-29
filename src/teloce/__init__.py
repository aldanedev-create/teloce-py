"""
Teloce-Py - A Python compiler for Teloce .vel Single File Components

Teloce-Py transforms .vel files into self-contained vanilla JavaScript
without requiring Node.js, npm, or a CDN.
"""

from teloce.version import __version__

__all__ = [
    "__version__",
    "compile",
    "compile_file",
    "compile_project",
]

from teloce.compiler.compiler import compile, compile_file, compile_project
from teloce.data import DataShapeError, frontend_json, to_frontend_data
from teloce.ssr import (
    render_ssr,
    render_static,
    render_static_component,
    to_jinax_template,
)

__all__ = [
    "DataShapeError",
    "__version__",
    "compile",
    "compile_file",
    "compile_project",
    "frontend_json",
    "render_ssr",
    "render_static",
    "render_static_component",
    "to_frontend_data",
    "to_jinax_template",
]
