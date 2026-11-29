"""
Debug package for Teloce.

Provides debugging utilities including error handling, formatting, and suggestions.
"""

from teloce.debug.errors import ErrorCode, ErrorHandler, TeloceError
from teloce.debug.formatter import ErrorFormatter
from teloce.debug.suggestions import Suggestion, SuggestionEngine

__all__ = [
    "ErrorCode",
    "ErrorFormatter",
    "ErrorHandler",
    "Suggestion",
    "SuggestionEngine",
    "TeloceError",
]