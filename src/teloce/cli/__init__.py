"""
CLI package for Teloce.

Provides command-line interface for Teloce.
"""

from teloce.cli.build import build_command
from teloce.cli.create import create_command
from teloce.cli.debug import debug_command
from teloce.cli.dev import dev_command
from teloce.cli.doctor import doctor_command
from teloce.cli.lint import lint_command
from teloce.cli.main import main
from teloce.cli.watch import watch_command

__all__ = [
    "build_command",
    "create_command",
    "debug_command",
    "dev_command",
    "doctor_command",
    "lint_command",
    "main",
    "watch_command",
]