"""
Plugin registry - manages registered plugins.

Provides plugin registration, discovery, and management.
"""

from collections.abc import Callable
from typing import Any

from teloce.plugins.api import Plugin, PluginAPI


class PluginRegistry:
    """
    Registry for plugins.
    
    Manages plugin registration and lifecycle.
    """
    
    def __init__(self):
        self._plugins: dict[str, Plugin] = {}
        self._api: PluginAPI | None = None
    
    def set_api(self, api: PluginAPI) -> None:
        """Set the plugin API."""
        self._api = api
        # Registries are often assembled before the API is attached.  Ensure
        # those already-registered plugins receive their install lifecycle.
        for plugin in self._plugins.values():
            if not getattr(plugin, '_teloce_installed', False):
                try:
                    plugin.install(api)
                except Exception:
                    # Give a partially installed plugin a chance to unregister
                    # anything it added before propagating the install error.
                    try:
                        plugin.uninstall()
                    finally:
                        plugin._teloce_installed = False
                    raise
                plugin._teloce_installed = True
    
    def get_api(self) -> PluginAPI | None:
        """Get the plugin API."""
        return self._api
    
    def register(self, plugin: Plugin) -> None:
        """
        Register a plugin.
        
        Args:
            plugin: The plugin to register.
        """
        if plugin.name in self._plugins:
            # Plugin already registered, skip
            return
        
        # Install the plugin
        if self._api:
            try:
                plugin.install(self._api)
            except Exception:
                try:
                    plugin.uninstall()
                finally:
                    plugin._teloce_installed = False
                raise
            plugin._teloce_installed = True
        self._plugins[plugin.name] = plugin
    
    def unregister(self, name: str) -> bool:
        """
        Unregister a plugin.
        
        Args:
            name: The plugin name.
            
        Returns:
            True if the plugin was unregistered, False otherwise.
        """
        plugin = self._plugins.pop(name, None)
        if plugin:
            if getattr(plugin, '_teloce_installed', False):
                plugin.uninstall()
                plugin._teloce_installed = False
            return True
        return False
    
    def get(self, name: str) -> Plugin | None:
        """Get a plugin by name."""
        return self._plugins.get(name)
    
    def get_all(self) -> list[Plugin]:
        """Get all registered plugins."""
        return list(self._plugins.values())
    
    def has(self, name: str) -> bool:
        """Check if a plugin is registered."""
        return name in self._plugins
    
    def clear(self) -> None:
        """Clear all plugins."""
        for plugin in list(self._plugins.values()):
            if getattr(plugin, '_teloce_installed', False):
                plugin.uninstall()
                plugin._teloce_installed = False
        self._plugins.clear()
    
    def get_directives(self) -> dict[str, Any]:
        """Get all registered directives from plugins."""
        result = {}
        for plugin in self._plugins.values():
            if hasattr(plugin, 'directives'):
                result.update(plugin.directives)
        return result
    
    def get_filters(self) -> dict[str, Callable]:
        """Get all registered filters from plugins."""
        result = {}
        for plugin in self._plugins.values():
            if hasattr(plugin, 'filters'):
                result.update(plugin.filters)
        return result
    
    def get_hooks(self) -> dict[str, list[Callable]]:
        """Get all registered hooks from plugins."""
        result: dict[str, list[Callable]] = {}
        for plugin in self._plugins.values():
            if hasattr(plugin, 'hooks'):
                for name, hook in plugin.hooks.items():
                    if name not in result:
                        result[name] = []
                    result[name].append(hook)
        return result
