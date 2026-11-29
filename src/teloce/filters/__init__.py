"""
Filters package for Teloce templates.

Provides template filters for transforming values in templates.
"""

from teloce.filters.arrays import ArrayFilters
from teloce.filters.dates import DateFilters
from teloce.filters.numbers import NumberFilters
from teloce.filters.objects import ObjectFilters
from teloce.filters.registry import Filter, FilterRegistry
from teloce.filters.strings import StringFilters

__all__ = [
    "ArrayFilters",
    "DateFilters",
    "Filter",
    "FilterRegistry",
    "NumberFilters",
    "ObjectFilters",
    "StringFilters",
]