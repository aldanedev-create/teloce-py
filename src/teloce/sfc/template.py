"""
Template parser for .vel components.

Parses the <template> section of a .vel file.
"""


from teloce.ast.nodes import ASTNode
from teloce.compiler.lexer import Lexer
from teloce.compiler.parser import Parser


class TemplateParser:
    """
    Parses the template section of a .vel component.
    """
    
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
    
    def parse(self, source: str, filename: str = "<input>") -> list[ASTNode]:
        """
        Parse the template section into an AST.
        
        Args:
            source: The template source code
            filename: The source filename
            
        Returns:
            A list of AST nodes.
        """
        self.errors = []
        self.warnings = []
        
        if not source or not source.strip():
            self.warnings.append(f"Empty template in {filename}")
            return []
        
        try:
            # Lex the template
            lexer = Lexer(source)
            tokens = lexer.tokenize()
            
            if lexer.has_errors:
                self.errors.extend(lexer.errors)
                return []
            
            # Parse the tokens
            parser = Parser(tokens)
            ast = parser.parse()
            
            if parser.has_errors:
                self.errors.extend(parser.errors)
                return []
            
            return ast
            
        except Exception as e:  # noqa: BLE001 - collected as a diagnostic, not raised
            self.errors.append(f"Error parsing template in {filename}: {e!s}")
            return []
    
    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0
