"""
Array filters for Teloce templates.

Provides filters for array manipulation.
"""

from collections import defaultdict
from typing import Any


class ArrayFilters:
    """Array filters for templates."""
    
    @staticmethod
    def join(value: list[Any], separator: str = ', ') -> str:
        """Join array elements with a separator."""
        if not value:
            return ''
        return separator.join(str(item) for item in value)
    
    @staticmethod
    def first(value: list[Any]) -> Any | None:
        """Get the first element of an array."""
        if not value:
            return None
        return value[0]
    
    @staticmethod
    def last(value: list[Any]) -> Any | None:
        """Get the last element of an array."""
        if not value:
            return None
        return value[-1]
    
    @staticmethod
    def pluck(value: list[dict], key: str) -> list[Any]:
        """Extract a property from an array of objects."""
        if not value:
            return []
        return [item.get(key) for item in value if isinstance(item, dict)]
    
    @staticmethod
    def where(value: list[dict], key: str, operator: str, compare: Any) -> list[dict]:
        """Filter an array of objects by a property."""
        if not value:
            return []
        
        operators = {
            'eq': lambda a, b: a == b,
            'neq': lambda a, b: a != b,
            'gt': lambda a, b: a > b,
            'gte': lambda a, b: a >= b,
            'lt': lambda a, b: a < b,
            'lte': lambda a, b: a <= b,
            'in': lambda a, b: a in b,
            'nin': lambda a, b: a not in b,
        }
        
        op_func = operators.get(operator)
        if not op_func:
            return value
        
        return [item for item in value if isinstance(item, dict) and op_func(item.get(key), compare)]
    
    @staticmethod
    def order_by(value: list[dict], key: str, direction: str = 'asc') -> list[dict]:
        """Sort an array of objects by a property."""
        if not value:
            return []
        
        reverse = direction.lower() == 'desc'
        return sorted(
            value,
            key=lambda x: str(x.get(key) or '') if isinstance(x, dict) else '',
            reverse=reverse,
        )
    
    @staticmethod
    def group_by(value: list[dict], key: str) -> dict:
        """Group an array of objects by a property."""
        if not value:
            return {}
        
        result = defaultdict(list)
        for item in value:
            if isinstance(item, dict):
                result[item.get(key)].append(item)
        
        return dict(result)
    
    @staticmethod
    def get_all() -> dict:
        """Get all array filters."""
        return {
            'join': ArrayFilters.join,
            'first': ArrayFilters.first,
            'last': ArrayFilters.last,
            'pluck': ArrayFilters.pluck,
            'where': ArrayFilters.where,
            'orderBy': ArrayFilters.order_by,
            'groupBy': ArrayFilters.group_by,
        }
    
    @staticmethod
    def get_description(name: str) -> str:
        """Get filter description."""
        descriptions = {
            'join': 'Join array elements with a separator',
            'first': 'Get the first element',
            'last': 'Get the last element',
            'pluck': 'Extract a property from an array of objects',
            'where': 'Filter an array of objects by a property',
            'orderBy': 'Sort an array of objects by a property',
            'groupBy': 'Group an array of objects by a property',
        }
        return descriptions.get(name, '')