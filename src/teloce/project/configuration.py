"""
Project configuration - manages project configuration.

Loads and manages configuration settings for the project.
"""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast


class ProjectConfiguration:
    """
    Manages project configuration.
    """
    
    def __init__(self):
        self.config: dict[str, Any] = {}
        self.config_file: Path | None = None
        self._defaults = {
            'compiler': {
                'source_maps': True,
                'minify': False,
                'dev': True,
                'target': 'es2020',
            },
            'build': {
                'out_dir': 'dist',
                'static_dir': 'static',
                'clean': True,
                'minify': True,
                'hash_assets': True,
                'extract_css': True,
                'css_bundle': True,
                'shared_runtime': True,
                # Target safe bindings/regions by default; unsupported layouts
                # automatically retain compatibility reconciliation.
                'direct_dom_updates': True,
                'jobs': 1,
                'persistent_workers': False,
                'strict_dependency_analysis': False,
                # Discover static/js/pages automatically. Set false for a
                # deliberately multi-page build or true to require a router.
                'spa': 'auto',
                'spa_mode': 'hash',
                'spa_base': '/',
                'spa_pages': None,
                'spa_router': None,
                'spa_routes': {},
                'lazy_components': [],
                'tree_shake': True,
                'bundle': True,
                'bundler': 'minifyjs',
                'minifier': 'minifyjs',
                'code_splitting': True,
                'target': 'es2020',
                'charset': 'utf8',
                'external': [],
                'packages': 'bundle',
                'define': {},
                'drop': [],
                'ssr': False,
                'static': False,
                'report': 'build-report.json',
                'embed': {'enabled': False, 'aspect_ratio': '16/9', 'remove_chrome': True},
            },
            'server': {
                'port': 5173,
                'host': 'localhost',
                'hmr': True,
            },
            'watch': {
                'enabled': True,
                'debounce': 300,
            },
        }
    
    def load(self, config_file: str | Path | None = None) -> dict[str, Any]:
        """
        Load configuration from a file.
        
        Args:
            config_file: Path to the configuration file.
            
        Returns:
            The loaded configuration.
        """
        if config_file:
            self.config_file = Path(config_file)
        
        if not self.config_file:
            self.config = deepcopy(self._defaults)
            return self.config
        
        try:
            with open(self.config_file) as f:
                loaded_config = json.load(f)
            
            # Merge with defaults
            self.config = self._merge_configs(self._defaults, loaded_config)
            return self.config
        except (OSError, ValueError, TypeError):
            self.config = deepcopy(self._defaults)
            return self.config
    
    def save(self, config_file: str | Path | None = None) -> bool:
        """
        Save configuration to a file.
        
        Args:
            config_file: Path to the configuration file.
            
        Returns:
            True if saved successfully, False otherwise.
        """
        if config_file:
            self.config_file = Path(config_file)
        
        if not self.config_file:
            return False
        
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.config, f, indent=2)
            return True
        except (OSError, TypeError):
            return False
    
    def get(self, key: str, default: Any | None = None) -> Any:
        """Get a configuration value."""
        keys = key.split('.')
        value: Any = self.config
        
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
            else:
                return default
        
        return value if value is not None else default
    
    def set(self, key: str, value: Any) -> None:
        """Set a configuration value."""
        keys = key.split('.')
        target = self.config
        
        for k in keys[:-1]:
            if k not in target or not isinstance(target[k], dict):
                target[k] = {}
            target = target[k]
        
        target[keys[-1]] = value
    
    def _merge_configs(self, defaults: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        """Merge two configurations."""
        result = deepcopy(defaults)
        
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_configs(result[key], value)
            else:
                result[key] = value
        
        return result
    
    def get_compiler_config(self) -> dict[str, Any]:
        """Get compiler configuration."""
        return cast(dict[str, Any], self.get('compiler', {}))
    
    def get_build_config(self) -> dict[str, Any]:
        """Get build configuration."""
        return cast(dict[str, Any], self.get('build', {}))
    
    def get_server_config(self) -> dict[str, Any]:
        """Get server configuration."""
        return cast(dict[str, Any], self.get('server', {}))
