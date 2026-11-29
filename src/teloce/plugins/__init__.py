"""
Plugins package for Teloce.

Provides plugin system for extending Teloce.
"""

from teloce.plugins.api import Plugin, PluginAPI
from teloce.plugins.directives import DirectivePlugin
from teloce.plugins.filters import FilterPlugin
from teloce.plugins.hooks import Hook, HookPlugin
from teloce.plugins.registry import PluginRegistry

__all__ = [
    "DirectivePlugin",
    "FilterPlugin",
    "Hook",
    "HookPlugin",
    "Plugin",
    "PluginAPI",
    "PluginRegistry",
]