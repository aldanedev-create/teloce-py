"""
SFC (Single File Component) package.

Parses .vel files into component structures.
"""

from teloce.sfc.component import Component, ComponentScript, ComponentStyle
from teloce.sfc.parser import SFCParser, parse_sfc, parse_sfc_result
from teloce.sfc.script import ScriptParser
from teloce.sfc.sections import SFCSections
from teloce.sfc.style import StyleParser
from teloce.sfc.template import TemplateParser

__all__ = [
    "Component",
    "ComponentScript",
    "ComponentStyle",
    "SFCParser",
    "SFCSections",
    "ScriptParser",
    "StyleParser",
    "TemplateParser",
    "parse_sfc",
    "parse_sfc_result",
]
