"""
Router compiler - compiles router configuration.

Parses and validates router configuration for client-side routing.
"""

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Route:
    """A route definition."""
    path: str
    component: str
    name: str | None = None
    children: list['Route'] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    props: bool = False
    redirect: str | None = None


@dataclass
class RouterConfig:
    """Router configuration."""
    routes: list[Route] = field(default_factory=list)
    mode: str = "hash"  # hash | history
    base: str = "/"
    link_active_class: str = "active"
    link_exact_active_class: str = "exact-active"


class RouterCompiler:
    """
    Compiles router configuration.
    
    Parses and validates route definitions.
    """
    
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
    
    def compile(self, config: dict[str, Any]) -> RouterConfig | None:
        """
        Compile router configuration.
        
        Args:
            config: The router configuration dictionary
            
        Returns:
            A RouterConfig object or None if compilation fails.
        """
        self.errors = []
        self.warnings = []
        
        if not config:
            self.errors.append("Router configuration is empty")
            return None
        
        # Extract routes
        mode = config.get('mode', 'hash')
        if mode not in {'hash', 'history'}:
            self.errors.append("Router mode must be 'hash' or 'history'")
        routes_data = config.get('routes', [])
        if not isinstance(routes_data, list):
            self.errors.append("Router 'routes' must be a list")
            return None
        if not routes_data:
            self.errors.append("No routes defined")
            return None
        
        routes = self._parse_routes(routes_data)
        if not routes:
            self.errors.append("Failed to parse routes")
            return None
        
        # Validate routes
        self._validate_routes(routes)
        
        if self.errors:
            return None
        
        return RouterConfig(
            routes=routes,
            mode=mode,
            base=config.get('base', '/'),
            link_active_class=config.get('link_active_class', 'active'),
            link_exact_active_class=config.get('link_exact_active_class', 'exact-active'),
        )
    
    def _parse_routes(self, routes_data: list[dict[str, Any]], prefix: str = "") -> list[Route]:
        """Parse route definitions."""
        routes = []
        
        for route_data in routes_data:
            if not isinstance(route_data, dict):
                self.errors.append("Each route must be an object")
                continue
            path = route_data.get('path', '')
            component = route_data.get('component', '')
            name = route_data.get('name')
            children_data = route_data.get('children', [])
            meta = route_data.get('meta', {})
            props = route_data.get('props', False)
            redirect = route_data.get('redirect')
            
            if not isinstance(path, str) or not path:
                self.errors.append("Route missing 'path' field")
                continue
            if component and (not isinstance(component, str) or not re.fullmatch(r'[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*', component)):
                self.errors.append(f"Route '{path}' has an invalid JavaScript component reference")
                continue
            if redirect is not None and not isinstance(redirect, str):
                self.errors.append(f"Route '{path}' redirect must be a string")
                continue
            if name is not None and not isinstance(name, str):
                self.errors.append(f"Route '{path}' name must be a string")
                continue
            if not isinstance(children_data, list):
                self.errors.append(f"Route '{path}' children must be a list")
                continue
            if not isinstance(meta, dict):
                self.errors.append(f"Route '{path}' meta must be an object")
                continue
            if not isinstance(props, bool):
                self.errors.append(f"Route '{path}' props must be a boolean")
                continue
            
            if not component and not redirect:
                self.errors.append(f"Route '{path}' missing 'component' or 'redirect' field")
                continue
            
            # Normalize path
            if prefix and path:
                if path.startswith('/'):
                    full_path = path
                else:
                    full_path = f"{prefix}/{path}" if prefix != '/' else f"/{path}"
            else:
                full_path = path if path.startswith('/') else f"/{path}"
            
            # Parse children
            children = []
            if children_data:
                children = self._parse_routes(children_data, full_path)
            
            route = Route(
                path=full_path,
                component=component,
                name=name,
                children=children,
                meta=meta,
                props=props,
                redirect=redirect,
            )
            routes.append(route)
        
        return routes
    
    def _validate_routes(
        self,
        routes: list[Route],
        parent_path: str = "",
        names: set | None = None,
        paths: set | None = None,
    ) -> None:
        """Validate routes for common issues."""
        names = names if names is not None else set()
        paths = paths if paths is not None else set()
        for route in routes:
            if route.name:
                if route.name in names:
                    self.errors.append(f"Duplicate route name '{route.name}'")
                names.add(route.name)
            if route.path in paths:
                self.errors.append(f"Duplicate route path '{route.path}'")
            paths.add(route.path)
            if not route.component and not route.redirect:
                self.warnings.append(f"Route '{route.path}' has no component or redirect")
            
            # Validate children
            if route.children:
                self._validate_routes(route.children, route.path, names, paths)
    
    def has_errors(self) -> bool:
        """Check if there are compilation errors."""
        return len(self.errors) > 0
