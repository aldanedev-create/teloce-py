"""
Component AST nodes.

Defines nodes for custom components and component-related structures.
"""

from dataclasses import dataclass, field
from typing import Any

from teloce.ast.nodes import ASTNode, NodeType


@dataclass(init=False)
class ComponentReference(ASTNode):
    """
    Reference to a custom component.
    """
    name: str = ""
    props: dict[str, str] = field(default_factory=dict)
    children: list[ASTNode] = field(default_factory=list)
    slots: dict[str, list[ASTNode]] = field(default_factory=dict)
    
    def __init__(self, name: str, props: dict[str, str] | None = None,
                 children: list[ASTNode] | None = None,
                 slots: dict[str, list[ASTNode]] | None = None,
                 line: int = 0, column: int = 0):
        super().__init__(NodeType.COMPONENT, line, column)
        self.name = name
        self.props = props or {}
        self.children = children or []
        self.slots = slots or {}
    
    def accept(self, visitor):
        return visitor.visit_component(self)


@dataclass(init=False)
class ComponentSlot(ASTNode):
    """
    Slot definition inside a component.
    """
    name: str = "default"
    fallback: list[ASTNode] = field(default_factory=list)
    
    def __init__(self, name: str = "default", fallback: list[ASTNode] | None = None,
                 line: int = 0, column: int = 0):
        super().__init__(NodeType.SLOT, line, column)
        self.name = name
        self.fallback = fallback or []
    
    def accept(self, visitor):
        return visitor.visit_slot(self)


@dataclass(init=False)
class ComponentProp(ASTNode):  # type: ignore[misc]  # custom __init__ sets all fields
    """
    Prop definition for a component.
    """
    name: str = ""
    type: str | None = None  # type: ignore[assignment]  # prop type, not NodeType
    required: bool = False
    default: Any = None
    validator: str | None = None
    
    def __init__(self, name: str, type: str | None = None, required: bool = False,
                 default: Any | None = None, validator: str | None = None,
                 line: int = 0, column: int = 0):
        super().__init__(NodeType.ATTRIBUTE, line, column)
        self.name = name
        self.type = type
        self.required = required
        self.default = default
        self.validator = validator
    
    def accept(self, visitor):
        return visitor.visit_attribute(self)
