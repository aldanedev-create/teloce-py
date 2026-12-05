"""
Dev command - starts the development server.

Starts a development server with hot reload and HMR.
"""

from pathlib import Path
from typing import Any

from teloce.build.builder import Builder
from teloce.cli.server import start_dev_server
from teloce.debug.overlay import format_build_errors, normalize_build_errors
from teloce.project.configuration import ProjectConfiguration
from teloce.project.discovery import ProjectDiscovery
from teloce.watcher.watcher import FileWatcher


def dev_command(args: Any) -> int:
    """
    Start the development server.
    
    Args:
        args: Command-line arguments.
        
    Returns:
        Exit code.
    """
    print("🐛 Teloce Development Server")
    print("=" * 40)
    
    # Discover project
    discovery = ProjectDiscovery()
    discovery.discover()
    
    print(f"📁 Project: {discovery.get_project_name()}")
    print(f"📂 Root: {discovery.root_dir}")
    
    # Load configuration
    config = ProjectConfiguration()
    config.load(discovery.config_file)
    
    # Get dev server config
    server_config = config.get_server_config()
    port = args.port if args.port is not None else server_config.get('port', 5173)
    host = args.host if args.host is not None else server_config.get('host', 'localhost')
    build_config = config.get_build_config()
    out_dir = build_config.get('out_dir', 'dist')
    output_dir = Path(out_dir) if Path(out_dir).is_absolute() else discovery.root_dir / out_dir
    hmr = not args.no_hmr and server_config.get('hmr', True)
    
    print(f"🌐 Server: http://{host}:{port}")
    print(f"🔄 HMR: {'Enabled' if hmr else 'Disabled'}")
    print()
    
    # Build initially
    print("📦 Building project...")
    builder = Builder({
        'dev': True,
        'jobs': build_config.get('jobs', 'auto'),
        'persistent_workers': build_config.get('persistent_workers', False),
        'direct_dom_updates': build_config.get('direct_dom_updates', True),
        'source_maps': True,
        'clean': False,
        'incremental': True,
        'static_dir': build_config.get('static_dir', 'static'),
        'html_mode': build_config.get('html_mode', False),
        'source_extensions': build_config.get('source_extensions'),
        'source_roots': build_config.get('source_roots'),
        'spa': build_config.get('spa', 'auto'),
        'spa_mode': build_config.get('spa_mode', 'hash'),
        'spa_base': build_config.get('spa_base', '/'),
        'spa_pages': build_config.get('spa_pages'),
        'spa_router': build_config.get('spa_router'),
        'spa_routes': build_config.get('spa_routes', {}),
    })
    result = builder.build((discovery.root_dir or Path.cwd()), output_dir)
    initial_errors = []
    if result['errors']:
        initial_errors = normalize_build_errors(result['errors'], discovery.root_dir)
        print(f"❌ Initial build failed: {len(initial_errors)} error{'s' if len(initial_errors) != 1 else ''}")
        print(format_build_errors(initial_errors))
        if not hmr:
            # Nothing would rebuild or show the errors, so there is nothing to keep running for.
            builder.close()
            return 1
        print("   The browser will show these errors. Fix them and save to rebuild.")
    server = start_dev_server(host, port, output_dir, proxy_target=getattr(args, 'proxy', None), hmr=hmr)
    server.set_build_errors(initial_errors)
    
    # Set up watcher
    if hmr:
        print("👀 Watching for changes...")
        watcher = FileWatcher()
        
        # Watch .vel files
        js_dir = discovery.get_js_dir()
        if js_dir:
            watcher.add_path(js_dir)
        
        # Watch templates
        templates_dir = discovery.get_templates_dir()
        if templates_dir:
            watcher.add_path(templates_dir)
        
        def on_change(event):
            print(f"📝 File changed: {event.path}")
            result = builder.build(discovery.root_dir, output_dir)
            if result['errors']:
                records = normalize_build_errors(result['errors'], discovery.root_dir)
                print(f"❌ Rebuild failed: {len(records)} error{'s' if len(records) != 1 else ''}")
                print(format_build_errors(records))
                server.notify_build_error(records)
                return
            server.notify_reload()
            print("✅ Rebuild complete")
        
        watcher.on_change(on_change)
    
    print()
    print("✅ Development server started!")
    print(f"📍 http://{host}:{port}")
    print()
    print("Press Ctrl+C to stop")
    
    try:
        # Start watcher
        if hmr:
            watcher.start()
        else:
            # Keep running
            import time
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        server.shutdown()
        server.server_close()
        print("\n🛑 Server stopped")
    finally:
        builder.close()
    
    return 0
