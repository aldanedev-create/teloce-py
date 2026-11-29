"""
Project package for Teloce.

Handles project discovery, scanning, configuration, and paths.
"""

from teloce.project.configuration import ProjectConfiguration
from teloce.project.discovery import ProjectDiscovery
from teloce.project.paths import ProjectPaths
from teloce.project.scanner import ProjectScanner

__all__ = [
    "ProjectConfiguration",
    "ProjectDiscovery",
    "ProjectPaths",
    "ProjectScanner",
]