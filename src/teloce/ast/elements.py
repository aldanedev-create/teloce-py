"""
Element factory and utilities.

Provides utilities for creating and working with element nodes.
"""


from teloce.ast.nodes import ElementNode

# HTML void elements (self-closing)
VOID_ELEMENTS = {
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
    'link', 'meta', 'param', 'source', 'track', 'wbr',
    'command', 'keygen', 'menuitem'
}

# Container elements (can have children)
CONTAINER_ELEMENTS = {
    'div', 'span', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'a', 'button', 'form', 'input', 'label', 'select', 'textarea',
    'ul', 'ol', 'li', 'table', 'tr', 'td', 'th', 'thead', 'tbody',
    'section', 'article', 'header', 'footer', 'nav', 'main', 'aside',
    'figure', 'figcaption', 'blockquote', 'pre', 'code', 'em', 'strong',
    'i', 'b', 'u', 's', 'small', 'mark', 'del', 'ins', 'sub', 'sup',
    'iframe', 'video', 'audio', 'canvas', 'svg', 'template'
}

HTML_NATIVE_ELEMENTS = frozenset("""
a abbr address area article aside audio b base bdi bdo blockquote body br button
canvas caption center cite code col colgroup data datalist dd del details dfn dialog
dir div dl dt em embed fieldset figcaption figure font footer form frame frameset h1
h2 h3 h4 h5 h6 head header hgroup hr html i iframe img input ins kbd label legend li
link main map mark marquee menu meta meter nav noframes noscript object ol optgroup
option output p param picture pre progress q rp rt ruby s samp script search section
select slot small source span strike strong style sub summary sup table tbody td
template textarea tfoot th thead time title tr track tt u ul var video wbr xmp
""".split())


class ElementFactory:
    """
    Factory for creating element nodes.
    """
    
    @staticmethod
    def is_void(tag: str) -> bool:
        """Check if a tag is a void element."""
        return tag.lower() in VOID_ELEMENTS
    
    @staticmethod
    def is_container(tag: str) -> bool:
        """Check if a tag is a container element."""
        return tag.lower() in CONTAINER_ELEMENTS or tag.lower() not in VOID_ELEMENTS
    
    @staticmethod
    def create(tag: str, attributes: dict | None = None,
               children: list | None = None, line: int = 0, column: int = 0) -> ElementNode:
        """Create an element node."""
        return ElementNode(tag, attributes, children=children or [], line=line, column=column)
    
    @staticmethod
    def create_void(tag: str, attributes: dict | None = None,
                    line: int = 0, column: int = 0) -> ElementNode:
        """Create a void (self-closing) element."""
        return ElementNode(tag, attributes, children=[], line=line, column=column)


class VoidElement:
    """
    Represents a void (self-closing) HTML element.
    """
    
    @staticmethod
    def is_void(tag: str) -> bool:
        return tag.lower() in VOID_ELEMENTS
    
    @staticmethod
    def get_all() -> set[str]:
        return VOID_ELEMENTS.copy()


class ContainerElement:
    """
    Represents a container HTML element that can have children.
    """
    
    @staticmethod
    def is_container(tag: str) -> bool:
        return tag.lower() in CONTAINER_ELEMENTS or tag.lower() not in VOID_ELEMENTS
    
    @staticmethod
    def get_all() -> set[str]:
        return CONTAINER_ELEMENTS.copy()
