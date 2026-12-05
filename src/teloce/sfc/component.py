"""
Component data structures.

Represents a parsed .vel component with all its parts.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ComponentScript:
    """
    Parsed script section of a component.
    """
    data: str | None = None
    # The object expression is kept for backwards compatibility, while the
    # complete function body preserves local variables used by ``return``.
    # Without this, compact data functions such as
    # ``data() { const defaults = ...; return { ...defaults }; }`` lose the
    # local declaration during code generation.
    data_body: str | None = None
    methods: dict[str, str] = field(default_factory=dict)
    method_params: dict[str, str] = field(default_factory=dict)
    method_async: dict[str, bool] = field(default_factory=dict)
    # ``use:name`` handlers declared as a component option. They run against
    # the mounted element, exactly like module-scope actions, but stay local to
    # the component and can use ``this``.
    actions: dict[str, str] = field(default_factory=dict)
    action_params: dict[str, str] = field(default_factory=dict)
    action_async: dict[str, bool] = field(default_factory=dict)
    computed: dict[str, str] = field(default_factory=dict)
    props: dict[str, Any] = field(default_factory=dict)
    lifecycle: dict[str, str] = field(default_factory=dict)
    lifecycle_params: dict[str, str] = field(default_factory=dict)
    lifecycle_async: dict[str, bool] = field(default_factory=dict)
    watch: dict[str, str] = field(default_factory=dict)
    watch_params: dict[str, str] = field(default_factory=dict)
    watch_async: dict[str, bool] = field(default_factory=dict)
    emits: list[str] = field(default_factory=list)
    name: str | None = None
    raw: str = ""
    module_code: str = ""
    imports: list[Any] = field(default_factory=list)
    line: int = 0
    lang: str = "js"
    setup: bool = False
    # Raw JavaScript option source used by browser-only runtime integrations
    # such as query-state synchronization. Keeping it raw avoids pretending
    # that arbitrary option expressions are JSON.
    query_state: str | None = None
    
    @property
    def has_data(self) -> bool:
        return self.data is not None and self.data.strip() != ""
    
    @property
    def has_methods(self) -> bool:
        return len(self.methods) > 0
    
    @property
    def has_computed(self) -> bool:
        return len(self.computed) > 0


@dataclass
class ComponentStyle:
    """
    Parsed style section of a component.
    """
    css: str = ""
    scoped: bool = False
    line: int = 0
    lang: str = "css"
    module: bool = False
    
    @property
    def has_css(self) -> bool:
        return self.css.strip() != ""


@dataclass
class Component:
    """
    Complete parsed component.
    """
    name: str
    template: Any  # AST nodes
    script: ComponentScript
    style: ComponentStyle
    styles: list[ComponentStyle] = field(default_factory=list)
    filename: str = ""
    raw_source: str = ""
    scope_key: str = ""
    
    @property
    def scope_name(self) -> str:
        """Identity used for scope attributes and style ids: the project-relative path when known, else the name.

        Two components with the same name in different folders must not share a scope.
        """
        if self.scope_key:
            return self.scope_key
        if self.filename and not self.filename.startswith("<") and not Path(self.filename).is_absolute():
            return Path(self.filename).as_posix()
        return self.name

    def __post_init__(self):
        if not self.name:
            self.name = "Component"
        if not self.styles:
            self.styles = [self.style] if self.style.has_css else []
    
    @property
    def script_data(self) -> str | None:
        return self.script.data
    
    @property
    def script_methods(self) -> dict[str, str]:
        return self.script.methods
    
    @property
    def script_computed(self) -> dict[str, str]:
        return self.script.computed
    
    @property
    def has_style(self) -> bool:
        return self.style.has_css
