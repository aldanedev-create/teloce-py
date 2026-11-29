"""
Directive registry for managing and resolving directives.
"""


from teloce.directives.base import (
    Directive,
    DirectiveContext,
    DirectiveHandler,
    DirectiveType,
)


class DirectiveRegistry:
    """
    Registry for all directives.
    """
    
    def __init__(self):
        self._directives: dict[str, Directive] = {}
        self._by_type: dict[DirectiveType, list[Directive]] = {
            DirectiveType.EVENT: [],
            DirectiveType.BIND: [],
            DirectiveType.CONDITIONAL: [],
            DirectiveType.LOOP: [],
            DirectiveType.SLOT: [],
            DirectiveType.COMPONENT: [],
            DirectiveType.CUSTOM: [],
        }
        self._handler: DirectiveHandler = DirectiveHandler()
    
    def register(self, directive: Directive):
        """Register a directive."""
        previous = self._directives.get(directive.name)
        if previous is not None:
            existing = self._by_type.get(previous.type, [])
            self._by_type[previous.type] = [item for item in existing if item.name != directive.name]
        self._directives[directive.name] = directive
        self._by_type[directive.type].append(directive)
        self._handler.register(directive)
    
    def get(self, name: str) -> Directive | None:
        """Get a directive by name."""
        return self._directives.get(name)
    
    def get_by_type(self, type: DirectiveType) -> list[Directive]:
        """Get directives by type."""
        return list(self._by_type.get(type, []))
    
    def has(self, name: str) -> bool:
        """Check if a directive exists."""
        return name in self._directives
    
    def process(self, name: str, value: str, context: DirectiveContext) -> str | None:
        """Process a directive."""
        return self._handler.process(name, value, context)
    
    def register_builtin(self):
        """Register all built-in directives."""
        from teloce.directives.advanced import (
            AnnotationDirective,
            LiveDirective,
            MemoDirective,
            PollDirective,
            ScrollyDirective,
            StepDirective,
            UseDirective,
            VirtualForDirective,
        )
        from teloce.directives.bind import BindDirective
        from teloce.directives.events import EventDirective
        from teloce.directives.for_ import ForDirective
        from teloce.directives.if_ import IfDirective
        from teloce.directives.model import ModelDirective
        from teloce.directives.show import ShowDirective
        
        self.register(EventDirective())
        self.register(ModelDirective())
        self.register(BindDirective())
        self.register(ShowDirective())
        self.register(IfDirective())
        self.register(ForDirective())
        for directive in (
            VirtualForDirective(), MemoDirective(), ScrollyDirective(),
            StepDirective(), AnnotationDirective(), PollDirective(),
            LiveDirective(), UseDirective(),
        ):
            self.register(directive)
    
    def clear(self):
        """Clear all directives."""
        self._directives.clear()
        for directives in self._by_type.values():
            directives.clear()
