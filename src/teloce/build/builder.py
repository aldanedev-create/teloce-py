"""
Builder - builds the project.

Orchestrates the build process for .vel files.
"""

import copy
import hashlib
import inspect
import json
import os
import posixpath
import re
import shutil
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from importlib.resources import files as package_files
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional

from minifyjs import Options as MinifyJSOptions
from minifyjs import __version__ as minifyjs_version

from teloce.build.assets import AssetManager
from teloce.build.bundler import ModuleBundler
from teloce.build.esbuild import EsbuildBundler
from teloce.build.manifest import ManifestGenerator
from teloce.build.minifyjs import (
    MinifyJSBundler,
    TeloceMinifyJSAdapter,
    rewrite_module_paths,
)
from teloce.build.writer import FileWriter
from teloce.compiler.compiler import Compiler
from teloce.compiler.generator import (
    SAFE_EXPRESSION_RUNTIME,
    SHARED_DOM_RUNTIME,
    Generator,
)
from teloce.compiler.minifier import minify_css, minify_js
from teloce.compiler.optimizer import Optimizer
from teloce.compiler.runtime_imports import teloce_ui_imports
from teloce.components.dependency_graph import DependencyGraph
from teloce.javascript.tree_sitter_backend import parse_tree
from teloce.compiler.runtime_imports import rewrite_teloce_imports
from teloce.sfc.parser import SFCParser
from teloce.sfc.script import ScriptParser
from teloce.javascript.ts_transpile import rewrite_ts_specifiers
from teloce.javascript.ts_transpile import transpile as transpile_ts
from teloce.project.extensions import (
    normalize_source_extensions,
    source_extension_pattern,
)
from teloce.project.scanner import ProjectScanner
from teloce.router.facade import generate_spa_router
from teloce.ssr import to_jinax_template

# Options that only affect how a build is scheduled, not what it produces.
_OUTPUT_NEUTRAL_OPTIONS = frozenset({"jobs", "parallel_min_files", "persistent_workers"})


# --- parallel compilation workers -------------------------------------------------
# Module-level so they can be pickled by ProcessPoolExecutor on every platform
# (fork, forkserver and spawn).
_WORKER_BUILDER: "Builder | None" = None


def _init_compile_worker(builder: "Builder") -> None:
    global _WORKER_BUILDER
    _WORKER_BUILDER = builder


def _compile_one(task):
    """Compile one component in a worker; errors travel as text."""
    path, source = task
    _WORKER_BUILDER._source_texts = {Path(path): source}
    try:
        if path.lower().endswith('.ts'):
            result = _WORKER_BUILDER._compile_ts_file(Path(path))
        else:
            result = _WORKER_BUILDER._compile_file(Path(path))
        # Drop the full compiler result: only these keys are used by the parent
        # and shipping generated code back would double the IPC cost.
        return path, {
            'output': result['output'],
            'size': result['size'],
            'source_hash': result['source_hash'],
            'security': result.get('security'),
        }, None
    except Exception as e:  # noqa: BLE001 - reported by the parent per file
        return path, None, str(e)


_RUNTIME_MODULE_FILES = {"data", "network", "secure", "signals", "scheduler", "table"}


def _module_specifiers(source: str) -> List[str]:
    """Return every literal module specifier in a JavaScript module.

    Uses the same tree-sitter walk as :func:`rewrite_module_paths`, so static
    imports, re-exports, dynamic ``import()`` and ``require()`` are all seen and
    ordinary string literals are never mistaken for module requests.
    """
    try:
        root = parse_tree(source).root_node
    except Exception:  # noqa: BLE001 - a parse failure must not fail the build
        return []
    data = source.encode("utf-8")
    specifiers: List[str] = []
    stack = [root]
    while stack:
        node = stack.pop()
        literal = None
        if node.type in ("import_statement", "export_statement"):
            literal = node.child_by_field_name("source")
        elif node.type == "call_expression":
            function = node.child_by_field_name("function")
            arguments = node.child_by_field_name("arguments")
            if function is not None and arguments is not None and function.text in (b"import", b"require"):
                children = arguments.named_children
                if len(children) == 1 and children[0].type == "string":
                    literal = children[0]
        if literal is not None:
            specifiers.append(data[literal.start_byte + 1:literal.end_byte - 1].decode("utf-8"))
        stack.extend(node.named_children)
    return specifiers


_COMPOSITION_RUNTIME = r"""
function __applyWrappers(wrappers, dev, routerModule) {
  const undo = [];
  for (const [name, options] of wrappers) {
    if (name === "StrictMode" && dev) undo.push(__strictMode(options));
    if (name === "Router") undo.push(__router(options, routerModule));
  }
  return () => undo.reverse().forEach((fn) => fn && fn());
}
function __strictMode() { console.info("[teloce] StrictMode: mounting twice in development to expose missing cleanup"); return () => {}; }
// Same wiring Flaxon puts in its page script: mount the router into the outlet, then handle [data-teloce-link].
function __mountRouter(routerModule) {
  if (!routerModule) return;
  const view = document.querySelector("[data-teloce-router-view], #router-view");
  window.__TELOCE_ROUTER__ = routerModule;
  return view ? routerModule.mount(view, {}) : undefined;
}
function __router(options, routerModule) {
  const hashMode = options.mode === "hash";
  const emit = () => window.dispatchEvent(new CustomEvent("teloce:navigate", { detail: { path: hashMode ? location.hash.slice(1) || "/" : location.pathname } }));
  const onClick = (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target && event.target.closest ? event.target.closest("a[data-teloce-link]") : null;
    if (!link || link.hasAttribute("download") || (link.target && link.target.toLowerCase() !== "_self")) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || !["http:", "https:"].includes(url.protocol)) return;
    if (routerModule) {
      if (!routerModule.resolve(url.pathname + url.search)) return;   // unknown to the SPA: let the server handle it
      event.preventDefault();
      routerModule.push(url.pathname + url.search + url.hash);
      return;
    }
    event.preventDefault();
    if (hashMode) location.hash = "#" + url.pathname; else history.pushState({}, "", url.pathname + url.search + url.hash);
    emit();
  };
  document.addEventListener("click", onClick);
  if (!routerModule) { window.addEventListener("popstate", emit); window.addEventListener("hashchange", emit); }
  return () => { document.removeEventListener("click", onClick); window.removeEventListener("popstate", emit); window.removeEventListener("hashchange", emit); };
}
"""


class Builder:
    """
    Builds the project.
    
    Orchestrates compilation of .vel files.
    """
    
    def __init__(self, options: Optional[Dict[str, Any]] = None):
        requested = dict(options or {})
        mode = requested.get("mode") or ("development" if requested.get("dev") else "production")
        # Keep the programmatic Builder defaults backward compatible.  The
        # CLI passes ``production=True`` explicitly; applications that call
        # Builder directly opt into release defaults with ``mode=production``
        # or the boolean flag.
        production = bool(requested.get("production", False) or requested.get("mode") == "production")
        release_defaults = {
            "minify": True,
            "hash_assets": True,
            "extract_css": True,
            "tree_shake": True,
            "bundle": True,
            "clean": True,
        } if production and mode == "production" and requested.get("dev") is not True else {}
        # A project build always emits one reusable browser runtime by default.
        # Consumers may explicitly opt out when they need a self-contained
        # single-file artifact, but ordinary Flask/FastAPI/Django/Flaxon builds
        # should not duplicate runtime helpers into every component module.
        self.options = {
            "shared_runtime": True,
            "minifier": "minifyjs" if production else "teloce",
            "bundler": "minifyjs",
            "direct_dom_updates": True,
            # Unsupported templates retain automatic compatibility reconciliation.
            "mode": mode,
            # A pages directory is enough to opt a project into the file-based
            # SPA router. False remains available for libraries and
            # multi-page projects that intentionally do not want a router.
            "spa": "auto",
            **release_defaults,
            **requested,
        }
        if self.options['minifier'] not in ('teloce', 'minifyjs'):
            raise ValueError('minifier must be teloce or minifyjs')
        if self.options['bundler'] not in ('teloce', 'minifyjs', 'esbuild'):
            raise ValueError('bundler must be teloce, minifyjs or esbuild')
        self.native_adapter = TeloceMinifyJSAdapter(MinifyJSOptions(
            compress=True, mangle=True, format='esm',
            target=self.options.get('target') or 'es2020',
            legal_comments=self.options.get('legal_comments'),
        ))
        self.production = production and mode == "production" and not self.options.get("dev", False)
        self.source_extensions = normalize_source_extensions(
            self.options.get("source_extensions"),
            html_mode=bool(self.options.get("html_mode", False)),
        )
        self.options["source_extensions"] = list(self.source_extensions)
        # Release builds must not ship development diagnostics unless the caller
        # explicitly asks for them. Non-release builds keep the historical
        # default so their reported mode is unchanged.
        if self.production:
            self.options.setdefault("dev", False)
        self.compiler = Compiler(self.options)
        self.writer = FileWriter()
        self.manifest = ManifestGenerator()
        self.scanner = ProjectScanner(self.source_extensions)
        self.dependency_graph = DependencyGraph()
        self.clean_output = bool(self.options.get("clean", False))
        self.hash_assets = bool(self.options.get("hash_assets", False))
        self.extract_css = bool(self.options.get("extract_css", self.production))
        self.assets = AssetManager(self.hash_assets)
        self.max_asset_size = int(self.options.get("max_asset_size", 0) or 0)
        # Incremental output must be invalidated when compiler behavior
        # changes. Without a tool fingerprint, an editable installation can
        # serve stale JavaScript after a generator/runtime fix.
        self.compiler_signature = self._compiler_signature()
        
        # Both are set at the top of build(); helpers only run during a build.
        self.root_dir: Path = None  # type: ignore[assignment]
        self.out_dir: Path = None  # type: ignore[assignment]
        self.stats: Dict[str, Any] = {}
        self._source_texts: Dict[Path, str] = {}
        self._dependency_imports: Dict[str, Dict[str, Any]] = {}
        self._runtime_source: Optional[str] = None
        self._pool: ProcessPoolExecutor | None = None
        self._pool_key: tuple | None = None
        self._previous_inputs: set[Path] = set()
        self._dependency_resolution_signature: str | None = None
        self._invalidated_inputs: set[str] = set()
        from teloce.security.config import SecurityConfig

        self.security_config = SecurityConfig()
    
    def build(self, root_dir: str | Path, out_dir: str | Path | None = None) -> Dict[str, Any]:
        """
        Build the project.
        
        Args:
            root_dir: The project root directory.
            out_dir: The output directory.
            
        Returns:
            Build statistics and results.
        """
        start_time = time.time()
        self._source_texts = {}
        self._runtime_source = None
        self.writer.clear()
        
        self.root_dir = Path(root_dir).resolve()
        self.out_dir = Path(out_dir).resolve() if out_dir else self.root_dir / 'dist'
        from teloce.security.config import load_security_config

        self.security_config = load_security_config(
            self.root_dir, self.options.get("security")
        )

        if self.clean_output:
            self._clean_generated_output()
        
        # Ensure output directory exists
        self.out_dir.mkdir(parents=True, exist_ok=True)
        
        # Scan component source roots. A list is used by Flaxon modules so a
        # feature can own its pages and components without a separate build.
        # The output directory is frequently inside the project (for example
        # ``public`` on Vercel).  Never treat generated .vel files there as
        # new source files on the same build.
        # The CLI passes the configured static source directory.  Keep the
        # programmatic API's historical root scan unless callers opt in, so
        # existing projects that keep components elsewhere remain compatible.
        configured_roots = self.options.get("source_roots")
        if configured_roots:
            if isinstance(configured_roots, (str, Path)):
                configured_roots = [configured_roots]
            vel_files = []
            seen_sources: set[Path] = set()
            for configured in configured_roots:
                source_root = Path(configured)
                if not source_root.is_absolute():
                    source_root = self.root_dir / source_root
                source_root = source_root.resolve()
                try:
                    source_root.relative_to(self.root_dir.resolve())
                except ValueError as exc:
                    raise ValueError("source_roots must stay inside the project root") from exc
                for source_file in self.scanner.scan(source_root, exclude_paths=[self.out_dir]):
                    resolved = source_file.resolve()
                    if resolved not in seen_sources:
                        seen_sources.add(resolved)
                        vel_files.append(source_file)
            vel_files.sort(key=lambda item: item.as_posix().lower())
        else:
            source_root = self.root_dir
            static_dir = self.options.get("static_dir")
            if static_dir:
                configured_source = self.root_dir / str(static_dir)
                if configured_source.is_dir():
                    source_root = configured_source
            vel_files = self.scanner.scan(source_root, exclude_paths=[self.out_dir])
            self._prepare_composition_roots(vel_files)
        try:
            ui_build_files, ui_compiled = self._prepare_teloce_ui_components(vel_files)
            ui_build_error = None
        except (OSError, ValueError, RuntimeError) as error:
            ui_build_files, ui_compiled = [], 0
            ui_build_error = str(error)
        cache = self._load_build_cache()
        ts_files = self._ts_source_files(source_root) if self.options.get('typescript', True) else []
        source_hashes = {
            # Hash the decoded source exactly as the compiler reads it. This
            # avoids false cache misses from Windows CRLF normalization.
            path.relative_to(self.root_dir).as_posix(): self._source_digest(path, self._read_source(path))
            for path in [*vel_files, *ts_files]
        }
        self._previous_inputs = {self.root_dir / name for name in cache}
        self._build_dependency_graph(vel_files, ts_files)
        ssr_names = None
        if self.options.get('ssr_entries') is not None:
            ssr_names = set()
            for entry in self.options['ssr_entries']:
                name = Path(entry).as_posix()
                if name not in source_hashes:
                    raise ValueError(f'SSR entry was not found: {name}')
                ssr_names.add(name)
                ssr_names.update(self.dependency_graph.get_all_dependencies(name))
        if self.options.get('ssr') not in (False, None, 'legacy') and not self.options.get('shared_runtime', True):
            raise ValueError('AST SSR requires shared_runtime for the explicit hydration contract')
        changed_inputs = {
            name for name, digest in source_hashes.items()
            if cache.get(name, {}).get('source_hash') != digest
        } | (set(cache) - set(source_hashes))
        if self.security_config.strict:
            changed_inputs |= set(source_hashes) | set(cache)
        self._invalidated_inputs = set(changed_inputs)
        for name in changed_inputs:
            self._invalidated_inputs.update(self.dependency_graph.get_all_dependents(name))
        
        # A heterogeneous bag returned as Dict[str, Any]; annotating it keeps
        # every results['files'].append() usable without a union type.
        results: Dict[str, Any] = {
            'minifier': self.options.get('minifier'),
            'minifyjs_version': minifyjs_version,
            'mode': ('development' if self.options.get('dev', False)
                     else 'static' if self.options.get('static', False)
                     else 'production'),
            'total': len(vel_files),
            'compiled': 0,
            'failed': 0,
            'errors': [],
            'files': [],
            'dependencies': {
                component: sorted(self.dependency_graph.get_dependencies(component))
                for component in sorted(self.dependency_graph._components)
            },
            'dependency_cycle': self.dependency_graph.has_cycle()[1],
            'cache_hits': 0,
            'cache_misses': 0,
            'build_signature': self.compiler_signature,
            'dependency_imports': self._dependency_imports,
            'dependency_resolution_signature': self._dependency_resolution_signature,
            'security': {
                'findings': [],
                'suppressed': [],
                'strict': bool(self.security_config.strict),
            },
        }
        results["files"].extend(ui_build_files)
        results["total"] += ui_compiled
        results["compiled"] += ui_compiled
        results["cache_misses"] += ui_compiled
        if ui_build_error:
            results["failed"] += 1
            results["errors"].append({"file": "<teloce/ui>", "error": ui_build_error})
        if self.options.get('shared_runtime'):
            # Generated browser modules live below dist/static. Keep the
            # shared runtime in that same public tree so Flask, Django,
            # FastAPI and other hosts that expose only ``dist/static`` can
            # resolve its relative ESM imports.
            runtime_source = self._shared_runtime_source()
            runtime_path = self._shared_runtime_path()
            runtime_path.parent.mkdir(parents=True, exist_ok=True)
            self.writer.write_js(runtime_path, runtime_source)
            results['runtime'] = runtime_path.relative_to(self.out_dir).as_posix()
            results['runtime_size'] = runtime_path.stat().st_size
            results['files'].append({
                'input': '<shared-runtime>',
                'output': results['runtime'],
                'size': results['runtime_size'],
            })
            # Signals are a first-class part of the shared runtime. Keep their
            # scheduler dependency beside the barrel so generated components
            # can use ``signal()``/``effect()`` without per-component setup.
            runtime_package = package_files("teloce.runtime")
            for runtime_name in ("scheduler.js", "signals.js", "data.js", "table.js", "network.js", "secure.js"):
                runtime_module_path = runtime_path.parent / runtime_name
                runtime_module_source = runtime_package.joinpath(runtime_name).read_text(encoding="utf-8")
                if self.options.get('minify', False):
                    runtime_module_source = self._minify_generated_js(runtime_module_source)
                self.writer.write_js(runtime_module_path, runtime_module_source)
                results['files'].append({
                    'input': f'<shared-runtime>/{runtime_name}',
                    'output': runtime_module_path.relative_to(self.out_dir).as_posix(),
                    'size': runtime_module_path.stat().st_size,
                })
        
        # Compile each .vel file.  Files that cannot be reused from the
        # incremental cache are compiled up front, optionally in parallel
        # (``jobs`` option); the loop below then assembles results in the
        # original order so output is identical to a sequential build.
        ts_reusable = {f: self._reusable_ts_output(f, cache) for f in ts_files}
        precompiled = self._compile_parallel(
            [f for f in vel_files
             if not self._can_reuse_cached(f, cache, source_hashes, changed_inputs)]
            + [f for f in ts_files if ts_reusable[f] is None]
        )
        for vel_file in vel_files:
            try:
                input_name = vel_file.relative_to(self.root_dir).as_posix()
                cached = cache.get(input_name)
                can_reuse = self._can_reuse_cached(vel_file, cache, source_hashes, changed_inputs)
                if can_reuse:
                    assert cached is not None  # _can_reuse_cached requires a cache hit
                    result_info = {
                        'input': input_name,
                        'output': cached['output'],
                        'size': cached.get('size', (self.out_dir / cached['output']).stat().st_size),
                        'source_hash': cached['source_hash'],
                    }
                    results['cache_hits'] += 1
                else:
                    if vel_file in precompiled:
                        info, error = precompiled[vel_file]
                        if error is not None:
                            raise Exception(error)
                        result = info
                    else:
                        result = self._compile_file(vel_file)
                    result_info = {
                        'input': input_name,
                        'output': result['output'],
                        'size': result['size'],
                        'source_hash': result['source_hash'],
                    }
                    results['compiled'] += 1
                    results['cache_misses'] += 1
                    security_info = result.get('security')
                    if isinstance(security_info, dict):
                        for finding in security_info.get('findings', []) or []:
                            results['security']['findings'].append({**finding, 'file': input_name})
                        for item in security_info.get('suppressed', []) or []:
                            results['security']['suppressed'].append({**item, 'file': input_name})
                results['files'].append(result_info)
                if self.options.get('ssr') and (ssr_names is None or input_name in ssr_names):
                    ssr_output = cached.get('ssr_output') if can_reuse and cached else None
                    if not ssr_output or not (self.out_dir / ssr_output).is_file():
                        ssr_output = self._write_ssr_file(vel_file, self._read_source(vel_file))
                    results['files'].append({
                        'input': input_name,
                        'output': ssr_output,
                        'size': (self.out_dir / ssr_output).stat().st_size,
                        'source_hash': source_hashes[input_name],
                    })
            except Exception as e:
                results['failed'] += 1
                results['errors'].append({
                    'file': str(vel_file),
                    'error': str(e),
                    'diagnostic': getattr(e, 'diagnostic', None),
                })

        if ts_files:
            self._compile_ts_modules(ts_files, ts_reusable, precompiled, results)

        results['components'] = self._component_manifest(vel_files, results)
        registered_styles = {
            str(item.get('output', '')) for item in results['files']
            if str(item.get('output', '')).endswith('.css')
        }
        for stylesheet in sorted(self.out_dir.rglob('*.css')):
            relative = stylesheet.relative_to(self.out_dir).as_posix()
            if relative in registered_styles:
                continue
            results['files'].append({
                'input': '<generated-css>',
                'output': relative,
                'size': stylesheet.stat().st_size,
            })
            registered_styles.add(relative)
        self._write_css_bundle(results)
        
        # Copy assets
        assets_copied = self.assets.copy_assets(
            self.root_dir,
            self.out_dir,
            asset_directories=[self.options.get('static_dir', 'static')],
        )
        copied_asset_paths = self.assets.get_copied_assets()
        results['assets_copied'] = assets_copied
        results['asset_map'] = dict(self.assets.asset_map)
        # Local modules imported by component scripts must exist before the
        # bundler resolves the entry, and before asset accounting is finalized.
        self._copy_script_modules(results)
        self._rewrite_teloce_imports_in_modules()
        self._write_hashed_aliases(results)
        self._process_html_entries(results)
        static_root = str(self.options.get("static_dir", "static")).strip("/\\")
        pages_relative = str(
            self.options.get("spa_pages") or f"{static_root}/js/pages"
        )
        spa_enabled = self._spa_enabled(pages_relative)
        results["spa"] = spa_enabled
        if spa_enabled and not results['failed']:
            try:
                router_relative = str(self.options.get("spa_router") or f"{static_root}/js/router.js")
                router_path = self.out_dir / router_relative
                generate_spa_router(
                    router_path,
                    self.out_dir / pages_relative,
                    mode=self.options.get("spa_mode", "hash"),
                    base=self.options.get("spa_base", "/"),
                    route_overrides=self.options.get("spa_routes", {}),
                    minify=bool(self.options.get("minify", False)),
                )
                router_info = {
                    "input": "<spa-router>",
                    "output": router_path.relative_to(self.out_dir).as_posix(),
                    "size": router_path.stat().st_size,
                }
                results["files"].append(router_info)
                results["spa_router"] = router_info["output"]
            except Exception as error:
                results['failed'] += 1
                results['errors'].append({"file": "<spa-router>", "error": str(error)})
        self._rewrite_generated_asset_map(results)
        # Generated modules can already contain hashed imports.  Copied
        # application assets (images, fonts, user JS/CSS, etc.) need the same
        # rewrite pass so a production build never points at a filename that
        # was replaced by AssetManager.
        self._rewrite_generated_references(results)
        asset_files: list[dict[str, Any]] = []
        for copied in copied_asset_paths:
            copied_path = Path(copied)
            try:
                relative = copied_path.relative_to(self.out_dir).as_posix()
            except ValueError:
                continue
            if copied_path.is_file():
                asset_files.append({
                    'output': relative,
                    'size': copied_path.stat().st_size,
                })
        results['asset_files'] = asset_files
        results['asset_bytes'] = sum(int(item['size']) for item in asset_files)
        results['total_bytes'] = (
            sum(int(file_info.get('size', 0)) for file_info in results['files'])
            + results['asset_bytes']
        )
        results['size_warnings'] = [
            {
                'output': file_info.get('output'),
                'size': file_info.get('size'),
                'limit': self.max_asset_size,
                'message': f"Generated asset exceeds {self.max_asset_size} bytes",
            }
            for file_info in results['files']
            if self.max_asset_size and int(file_info.get('size', 0)) > self.max_asset_size
        ]
        if self.max_asset_size:
            results['size_warnings'].extend({
                'output': item['output'],
                'size': item['size'],
                'limit': self.max_asset_size,
                'message': f"Copied asset exceeds {self.max_asset_size} bytes",
            } for item in asset_files if int(item['size']) > self.max_asset_size)
        has_bundle_input = bool(vel_files or ts_files or any(Path(path).suffix == '.js' for path in copied_asset_paths))
        if self.options.get('bundle', False) and has_bundle_input and not results['failed']:
            try:
                entry = self.options.get('bundle_entry')
                if not entry:
                    # Bundle the browser bootstrap when present, so its shared
                    # helpers and component imports are optimized together.
                    main_name = (Path(self.options.get('static_dir', 'static')) / 'js' / 'main.js').as_posix()
                    main_entry = self.out_dir / self.assets.asset_map.get(main_name, main_name)
                    default_entry = main_entry if main_entry.is_file() else self.out_dir / self.options.get('static_dir', 'static') / 'js' / 'App.js'
                    if default_entry.exists():
                        entry = default_entry
                    else:
                        generated_entries = [
                            self.out_dir / str(file_info['output'])
                            for file_info in results['files']
                            if self._is_source_input(str(file_info.get('input', '')))
                            and str(file_info.get('output', '')).endswith('.js')
                        ]
                        app_entries = [
                            path for path in generated_entries
                            if path.stem.split('.')[0].lower() == 'app'
                        ]
                        entry = (sorted(app_entries)[0] if app_entries
                                 else sorted(generated_entries)[0]
                                 if generated_entries else next(self.out_dir.rglob('*.js')))
                entry = self._resolve_bundle_entry(entry)
                output = self.options.get('bundle_output')
                native_bundler = None
                if self.options.get('bundler') == 'minifyjs':
                    native_bundler = MinifyJSBundler(self.root_dir)
                    bundle_path = native_bundler.bundle(
                        entry, output,
                        splitting=bool(self.options.get('code_splitting', True)),
                        minify=bool(self.options.get('minify', False)),
                        sourcemap=bool(self.options.get('source_maps', False)),
                        metafile=(self.out_dir / 'minifyjs-meta.json') if self.options.get('report') else None,
                        target=self.options.get('target'), drop=self.options.get('drop'),
                        legal_comments=self.options.get('legal_comments'), charset=self.options.get('charset'),
                        hash_assets=self.hash_assets, external=self.options.get('external'),
                        packages=self.options.get('packages', 'bundle'), define=self.options.get('define'),
                        tree_shaking=bool(self.options.get('tree_shake', True)),
                    )
                    bundle_result = native_bundler.result
                    assert bundle_result is not None  # bundle() populates .result
                    results['bundler'] = 'minifyjs'
                    results['minifyjs_version'] = minifyjs_version
                    results['bundle_outputs'] = [
                        {'output': Path(item['path']).relative_to(self.out_dir.resolve()).as_posix(),
                         'size': item['bytes']} for item in bundle_result.output_files
                    ]
                    results['bundle_bytes'] = bundle_result.minified_bytes
                elif self.options.get('bundler') == 'esbuild':
                    bundle_path = EsbuildBundler(self.root_dir).bundle(
                        entry,
                        output,
                        splitting=bool(self.options.get('code_splitting', True)),
                        minify=bool(self.options.get('minify', False)),
                        sourcemap=bool(self.options.get('source_maps', False)),
                        metafile=(self.out_dir / 'esbuild-meta.json') if self.options.get('report') else None,
                        target=self.options.get('target'),
                        drop=self.options.get('drop'),
                        legal_comments=self.options.get('legal_comments'),
                        charset=self.options.get('charset'),
                        hash_assets=self.hash_assets,
                    )
                else:
                    bundle_path = ModuleBundler(self.out_dir).bundle(entry, output)
                    if self.options.get('minify', False):
                        bundle_path.write_text(
                            self._minify_generated_js(bundle_path.read_text(encoding='utf-8')),
                            encoding='utf-8',
                        )
                if native_bundler is None:
                    bundle_path = self._finalize_bundle_path(bundle_path)
                results['bundle'] = bundle_path.relative_to(self.out_dir).as_posix()
                default_export = native_bundler is None or any(
                    'default' in info.get('exports', [])
                    and info.get('entryPoint')
                    and (self.root_dir / info['entryPoint']).resolve() == Path(entry).resolve()
                    for info in (bundle_result.metafile.get('outputs', {})
                                 if bundle_result is not None else {}).values()
                )
                self._map_bundle_entry(results, entry, results['bundle'], default_export=default_export)
                emitted = results.get('bundle_outputs') or [{
                    'output': results['bundle'], 'size': bundle_path.stat().st_size}]
                for item in emitted:
                    results['files'].append({'input': str(entry), **item})
                    results['total_bytes'] += item['size']
                    if self.max_asset_size and item['size'] > self.max_asset_size:
                        results['size_warnings'].append({**item, 'limit': self.max_asset_size,
                            'message': f"Generated asset exceeds {self.max_asset_size} bytes"})
            except Exception as error:
                results['failed'] += 1
                results['errors'].append({'file': str(entry), 'error': str(error)})

        # The bundler only optimizes the graph reachable from its entry; every
        # other generated module still needs the release minifier.
        self._minify_generated_artifacts(results)

        # Write the host entrypoint after the final asset map is known. This
        # is what makes a template reference the hashed component or bundle,
        # and it also injects extracted component stylesheets exactly once.
        if self.options.get('dev', False) or (self.root_dir / 'templates' / 'index.html').exists():
            self._write_dev_entrypoint()

        from teloce.plugins.builtin import emit_plugins
        plugins = emit_plugins(self.out_dir, results, self.options,
                               self._minify_module if self.options.get("minify") else None)
        if plugins:
            results["plugins"] = plugins

        # Generate the manifest after assets and optional bundling are complete.
        ssr_entries = {}
        for item in results['files']:
            if str(item.get('output', '')).endswith('.ssr.json'):
                source = item['input']
                compiled_client = str(Path(item['output']).with_suffix('').with_suffix('.js'))
                stable_client = str(Path(source).with_suffix('.js'))
                client = self.assets.asset_map.get(stable_client, compiled_client)
                ssr_entries[source] = {'artifact': item['output'], 'client': client, 'assets': [client]}
                ssr_entries[client] = ssr_entries[source]
                ssr_entries[compiled_client] = ssr_entries[source]
                ssr_entries[stable_client] = ssr_entries[source]
        if ssr_entries:
            # Write a preliminary manifest so a Renderer can resolve the
            # artifacts, then emit a static shell for every program that
            # declares a deferred boundary.
            results['ssr'] = {'version': 1, 'entries': ssr_entries}
            self.writer.write_json(
                self.out_dir / 'manifest.json',
                self._manifest_with_entries(results),
            )
            try:
                from teloce.server import Renderer, SSRRequest
                from teloce.server.document import build_stream_document

                renderer = Renderer(self.out_dir)
                for source, item in list(ssr_entries.items()):
                    program = renderer.programs.get(source)
                    if program is None or program.get('version') != 2:
                        item['program_version'] = 1
                        item['deferred'] = []
                        continue
                    item['program_version'] = 2
                    item['deferred'] = renderer.deferred_ids(source)
                    shell_name = str(Path(source).with_suffix('.shell.html'))
                    result = renderer.render(source, {}, request=SSRRequest())
                    (self.out_dir / shell_name).write_text(
                        build_stream_document(self.out_dir, renderer, result),
                        encoding='utf-8',
                    )
                    item['shell'] = shell_name
                    results['files'].append({
                        'input': source,
                        'output': shell_name,
                        'size': (self.out_dir / shell_name).stat().st_size,
                    })
            except (ValueError, KeyError, OSError):
                # A build with inconsistent SSR artifacts should still report
                # its own diagnostics rather than fail here.
                pass
        manifest = self._manifest_with_entries(results)
        self.writer.write_json(self.out_dir / 'manifest.json', manifest)
        if self.options.get('security_report'):
            from teloce.security.report import (
                apply_integrity_to_manifest,
                generate_security_report,
            )

            security_report = generate_security_report(
                self.root_dir, self.out_dir, self.security_config, results=results
            )
            if security_report['integrity'].get('assets'):
                apply_integrity_to_manifest(manifest, security_report['integrity']['assets'])
            self.writer.write_json(self.out_dir / 'security-report.json', security_report)
            self.writer.write_json(self.out_dir / 'manifest.json', manifest)
            results['security_report'] = security_report
            results['security_report_path'] = 'security-report.json'
            if self.security_config.strict and security_report['diagnostics']['findings']:
                message = (
                    "Strict security mode: "
                    f"{len(security_report['diagnostics']['findings'])} security diagnostic(s) found"
                )
                if not any(item.get('file') == '<security>' for item in results['errors']):
                    results['errors'].append({'file': '<security>', 'error': message})
                if results['failed'] == 0:
                    results['failed'] += 1
        report_path = self.options.get('report')
        if report_path:
            report = {
                'mode': ('development' if self.options.get('dev', False)
                         else 'static' if self.options.get('static', False)
                         else 'production'),
                'duration_seconds': round(time.time() - start_time, 4),
                'bundler': results.get('bundler', self.options.get('bundler')),
                'minifier': self.options.get('minifier'),
                'minifyjs_version': minifyjs_version,
                'bundle_bytes': results.get('bundle_bytes', 0),
                'bundle_outputs': results.get('bundle_outputs', []),
                'total_bytes': results['total_bytes'],
                'asset_bytes': results.get('asset_bytes', 0),
                'files': results['files'],
                'asset_files': results.get('asset_files', []),
                'assets_copied': results.get('assets_copied', 0),
                'size_warnings': results['size_warnings'],
            }
            report_target = Path(report_path)
            if not report_target.is_absolute():
                report_target = self.out_dir / report_target
            self.writer.write_json(report_target, report)
            results['report'] = report_target.relative_to(self.out_dir).as_posix() if report_target.is_relative_to(self.out_dir) else str(report_target)
        
        results['duration'] = time.time() - start_time
        self.stats = results
        
        return results

    def _component_manifest(self, vel_files: List[Path], results: Dict[str, Any]) -> Dict[str, Any]:
        """Build a predictable component discovery manifest.

        The manifest records source-to-output relationships without making the
        browser runtime discover files dynamically. This is useful to editors,
        diagnostics, asset audits, and future bundlers.
        """
        by_input = {str(item.get('input')): item for item in results.get('files', []) if item.get('input') and str(item.get('output', '')).endswith('.js')}
        components: Dict[str, Any] = {}
        lazy = {str(item) for item in self.options.get('lazy_components', []) or []}
        for path in vel_files:
            source_name = path.relative_to(self.root_dir).as_posix()
            item = by_input.get(source_name)
            if not item:
                continue
            name = path.stem
            manifest_name = name
            if manifest_name in components:
                # Two folders may legitimately contain ``Card.vel`` (for
                # example ``admin/Card.vel`` and ``site/Card.vel``). Keep the
                # convenient short key for the first component, then use a
                # stable source-qualified key instead of silently overwriting
                # the earlier manifest entry.
                manifest_name = f"{name}@{source_name}"
                suffix = 2
                while manifest_name in components:
                    manifest_name = f"{name}@{source_name}#{suffix}"
                    suffix += 1
            output = str(item.get('output', ''))
            css_candidate = output[:-3] + '.css' if output.endswith('.js') else ''
            css = css_candidate if css_candidate and (self.out_dir / css_candidate).is_file() else None
            imports = sorted(self.dependency_graph.get_dependencies(source_name))
            components[manifest_name] = {
                'name': name,
                'source': source_name,
                'js': output,
                'css': css,
                'imports': imports,
                'lazy': name in lazy,
            }
        return components

    def _write_css_bundle(self, results: Dict[str, Any]) -> None:
        """Write one deduplicated stylesheet for extracted component CSS.

        Individual component CSS files remain available for tooling and
        debugging. The generated entrypoint links the aggregate once, which
        prevents duplicate rules when several pages import the same component.
        """
        if not self.extract_css or not self.out_dir or self.options.get('css_bundle', True) is False:
            return
        styles = []
        seen = set()
        for item in results.get('files', []):
            output = str(item.get('output', ''))
            if not output.endswith('.css') or str(item.get('input', '')).startswith('<'):
                continue
            path = self.out_dir / output
            if not path.is_file():
                continue
            content = path.read_text(encoding='utf-8').strip()
            if content and content not in seen:
                seen.add(content)
                styles.append(content)
        if not styles:
            return
        content = '\n'.join(styles) + '\n'
        filename = 'styles.css'
        if self.hash_assets:
            filename = f"styles.{hashlib.sha256(content.encode('utf-8')).hexdigest()[:8]}.css"
        path = self.out_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        relative = path.relative_to(self.out_dir).as_posix()
        results['files'].append({'input': '<component-css-bundle>', 'output': relative, 'size': path.stat().st_size})
        static_dir = self.options.get("static_dir", "static").strip("/\\")
        self.assets.asset_map[f"{static_dir}/styles.css"] = relative

    def _spa_enabled(self, pages_relative: str) -> bool:
        """Resolve the SPA setting without making normal apps configure routes.

        spa accepts True/False and the default auto. In auto mode a project is
        considered an SPA when its configured pages directory exists in the
        source tree. This lets a developer create
        static/js/pages/HomePage.vel and run the normal build command.
        """
        setting = self.options.get("spa", "auto")
        if isinstance(setting, str):
            normalized = setting.strip().lower()
            if normalized in {"false", "0", "no", "off"}:
                return False
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized != "auto":
                raise ValueError(
                    "Invalid build option 'spa'; use true, false, or 'auto'"
                )
        elif setting is False:
            return False
        elif setting is not True and setting is not None:
            raise ValueError(
                "Invalid build option 'spa'; use true, false, or 'auto'"
            )
        if not self.root_dir:
            return False
        pages_path = self.root_dir / pages_relative
        if not pages_path.is_dir():
            return False
        return any(
            path.is_file() and path.suffix.lower() in {*self.source_extensions, ".js"}
            for path in pages_path.rglob("*")
        )

    def _load_build_cache(self) -> Dict[str, Dict[str, Any]]:
        """Read prior component metadata for safe incremental development builds."""
        if not self.out_dir or self.clean_output:
            return {}
        manifest_path = self.out_dir / 'manifest.json'
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        if manifest.get('build_signature') != self.compiler_signature:
            return {}
        self._dependency_imports = manifest.get('dependency_imports', {})
        self._dependency_resolution_signature = manifest.get('dependency_resolution_signature')
        cache: Dict[str, Dict[str, Any]] = {}
        for item in manifest.get('files', []):
            input_name = item.get('input')
            output_name = str(item.get('output', ''))
            if not input_name or not (
                self._is_source_input(str(input_name)) or str(input_name).lower().endswith('.ts')
            ):
                continue
            # SSR emits a second record for the same input; the JavaScript
            # record is the cache authority for incremental compilation.
            if input_name not in cache or output_name.endswith('.js'):
                cache[input_name] = item
        return cache

    def _compiler_signature(self) -> str:
        """Return a stable fingerprint for code and options used by this build.

        Incremental output is only safe when the compiler, build orchestration,
        runtime helpers, and output-affecting options are unchanged.  The old
        fingerprint only covered two Python modules, so an editable install
        could silently serve stale output after a builder/runtime change.
        """
        sources = [
            Path(inspect.getfile(Compiler)),
            Path(inspect.getfile(Generator)),
            Path(inspect.getfile(Optimizer)),
            Path(inspect.getfile(parse_tree)),
            Path(inspect.getfile(FileWriter)),
            Path(inspect.getfile(Builder)),
            Path(inspect.getfile(TeloceMinifyJSAdapter)),
            Path(inspect.getfile(AssetManager)),
            Path(inspect.getfile(ManifestGenerator)),
            Path(inspect.getfile(transpile_ts)),
        ]
        package_root = Path(__file__).resolve().parents[1]
        sources.extend(package_root / name for name in ("compiler/parser.py", "expressions/parser.py", "expressions/lexer.py", "expressions/generator.py", "sfc/parser.py"))
        server_root = package_root / "server"
        sources.extend(server_root / name for name in ("compiler.py", "expressions.py", "renderer.py"))
        digest = hashlib.sha256()
        digest.update(minifyjs_version.encode())
        for source in sources:
            try:
                digest.update(source.resolve().read_bytes())
            except OSError:
                digest.update(str(source).encode('utf-8'))
        # Shared runtime modules are package data rather than Python source;
        # include them so an editable runtime fix invalidates component cache
        # entries on the next development build.
        try:
            runtime_package = package_files("teloce.runtime")
            for runtime_name in ("scheduler.js", "signals.js", "data.js", "table.js", "network.js", "compiled.js"):
                digest.update(runtime_name.encode("utf-8"))
                digest.update(runtime_package.joinpath(runtime_name).read_bytes())
        except OSError:
            digest.update(b"runtime-unavailable")
        try:
            digest.update(Path(inspect.getfile(minify_js)).read_bytes())
        except OSError:
            digest.update(b"minifier-unavailable")

        # Options such as minification, hashing, source maps, and plugin
        # configuration change generated output.  Registries may contain
        # arbitrary objects, so represent those by stable type names rather
        # than memory-address-bearing repr() values.
        def serializable(value: Any) -> Any:
            if isinstance(value, dict):
                return {str(key): serializable(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
            if isinstance(value, set):
                return [serializable(item) for item in sorted(value, key=str)]
            if isinstance(value, (list, tuple)):
                return [serializable(item) for item in value]
            try:
                json.dumps(value)
            except (TypeError, ValueError):
                return f"<{type(value).__module__}.{type(value).__qualname__}>"
            return value

        # Scheduling knobs never change generated output, so they must not
        # invalidate the incremental cache (e.g. ``--jobs 4`` after ``--jobs 1``).
        output_options = {
            key: value for key, value in self.options.items()
            if key not in _OUTPUT_NEUTRAL_OPTIONS
        }
        digest.update(json.dumps(serializable(output_options), sort_keys=True, separators=(",", ":")).encode("utf-8"))
        return digest.hexdigest()

    def _shared_runtime_path(self) -> Path:
        """Return the public runtime path associated with the configured source tree."""
        static_dir = Path(str(self.options.get("static_dir", "static")))
        if static_dir.is_absolute() or ".." in static_dir.parts:
            raise ValueError("static_dir must be a relative path inside the build output")
        filename = "teloce-runtime.js"
        if self.hash_assets:
            digest = hashlib.sha256(self._shared_runtime_source().encode("utf-8")).hexdigest()[:8]
            filename = f"teloce-runtime.{digest}.js"
        return self.out_dir / static_dir / filename

    def _shared_runtime_source(self) -> str:
        """Build the single runtime barrel emitted for generated modules."""
        if self._runtime_source is not None:
            return self._runtime_source
        runtime_package = package_files("teloce.runtime")
        compiled_runtime = runtime_package.joinpath("compiled.js").read_text(encoding="utf-8")
        runtime_source = (
            "// Shared Teloce runtime helpers generated by Teloce-Py\n"
            + SAFE_EXPRESSION_RUNTIME
            + SHARED_DOM_RUNTIME
            + compiled_runtime
            # These helpers are intentionally exported from the barrel so
            # every generated component imports the same module instance.
            + '\nexport { __safeEvaluate, __runEventExpression, __setSafePath };\n'
            + 'export { createSignal, createComputed, createEffect, createMemo, batch, untracked, isSignal, isComputed, toSignal, getValue } from "./signals.js";\n'
            + 'export { createSignal as signal, createComputed as computed, createEffect as effect } from "./signals.js";\n'
            + 'export * from "./data.js";\n'
            + 'export * from "./table.js";\n'
            + 'export * from "./network.js";\n'
        )
        self._runtime_source = self._minify_generated_js(runtime_source) if self.options.get("minify", False) else runtime_source
        return self._runtime_source

    def _minify_generated_js(self, source: str) -> str:
        """Optimize compiler-owned JS using the selected production backend."""
        # Let the bundler optimize once, after it resolves the module graph.
        if self.options.get('bundle') and self.options.get('bundler') == 'minifyjs':
            return source
        return self._minify_module(source)

    def _minify_module(self, source: str, *, source_name: str = 'generated.js',
                       source_map: Optional[Dict[str, Any]] = None) -> str:
        """Minify one module unconditionally, with the configured backend.

        ``_minify_generated_js`` defers to the bundler when one is configured,
        which is only correct for files the bundler actually reads.  Everything
        else - the shared runtime, non-entry component modules, alias shims and
        plugin bundles - has to be optimized here.
        """
        if self.options.get('minifier') == 'minifyjs':
            return self.native_adapter.transform(
                source, source_name=source_name, source_map=source_map
            ).code
        return minify_js(source)

    def _minify_generated_artifacts(self, results: Dict[str, Any]) -> None:
        """Minify generated modules the production bundler does not own.

        With ``bundler=minifyjs`` the bundler only rewrites the graph reachable
        from the bundle entry.  Every other emitted module - the shared runtime
        barrel and its sibling modules, plus each component module that is not
        the entry - was previously shipped in authored formatting, so a release
        build was only partially minified.
        """
        if not self.options.get('minify', False) or not self.out_dir:
            return
        if not (self.options.get('bundle') and self.options.get('bundler') == 'minifyjs'):
            # Every other backend minifies while writing.
            return
        bundled = {str(item.get('output', '')) for item in results.get('bundle_outputs') or []}
        bundled.add(str(results.get('bundle') or ''))
        delta = 0
        for file_info in results.get('files', []):
            output = str(file_info.get('output', ''))
            input_name = str(file_info.get('input', ''))
            if not output.endswith('.js') or output in bundled:
                continue
            if not (input_name.startswith('<shared-runtime>') or self._is_source_input(input_name)):
                continue
            path = self.out_dir / output
            if not path.is_file():
                continue
            before = path.stat().st_size
            self._minify_module_file(path)
            after = path.stat().st_size
            file_info['size'] = after
            delta += after - before
            for warning in results.get('size_warnings', []):
                if warning.get('output') == output:
                    warning['size'] = after
        if delta:
            results['total_bytes'] = int(results.get('total_bytes', 0)) + delta
        if self.max_asset_size:
            # Minification only shrinks, so a stale warning is the only risk.
            results['size_warnings'] = [
                warning for warning in results.get('size_warnings', [])
                if int(warning.get('size', 0)) > self.max_asset_size
            ]

    def _minify_module_file(self, path: Path) -> None:
        """Minify an emitted module in place, keeping its source map honest."""
        source = path.read_text(encoding='utf-8')
        map_path = path.with_name(path.name + '.map')
        source_map = None
        if map_path.is_file():
            if f'sourceMappingURL={map_path.name}' not in source:
                # The module was replaced (a bundle alias shim) and the map
                # describes code that no longer lives here. Leave both alone
                # rather than publishing a map for the wrong file.
                return
            try:
                source_map = json.loads(map_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                source_map = None
        if source_map is None:
            self.writer.write_js(path, self._minify_module(source, source_name=path.name))
            return
        source = source.split('\n//# sourceMappingURL=')[0]
        transformed = self.native_adapter.transform(source, source_name=path.name, source_map=source_map)
        code = transformed.code.rstrip() + f"\n//# sourceMappingURL={map_path.name}"
        composed = json.loads(transformed.map or '{}')
        composed.update({key: value for key, value in source_map.items() if key.startswith('x_')})
        composed['file'] = path.name
        self.writer.write_json(map_path, composed)
        self.writer.write_js(path, code)

    @staticmethod
    def _minify_generated_css(source: str) -> str:
        """Compact extracted component CSS without changing quoted values."""
        return minify_css(source)

    def _rewrite_generated_asset_map(self, results: Dict[str, Any]) -> None:
        """Add generated hashed outputs to the public asset map."""
        for file_info in results.get('files', []):
            input_name = str(file_info.get('input', ''))
            output_name = str(file_info.get('output', ''))
            if self._is_source_input(input_name) and output_name.endswith('.js'):
                self.assets.asset_map[str(Path(input_name).with_suffix('.js')).replace('\\', '/')] = output_name
                css_output = output_name[:-3] + '.css'
                if (self.out_dir / css_output).exists():
                    self.assets.asset_map[css_output] = css_output
        results['asset_map'] = dict(self.assets.asset_map)

    def _rewrite_generated_references(self, results: Dict[str, Any]) -> None:
        """Rewrite generated module/CSS references to hashed static assets.

        Hashing copied JavaScript/CSS is only safe when imports and ``url()``
        references are updated as well.  Generated `.vel` modules are the
        only files that can reliably be rewritten without parsing arbitrary
        application JavaScript, so source-module references are handled here
        and page references are handled by ``_write_dev_entrypoint``.
        """
        if not self.hash_assets or not self.root_dir or not self.out_dir:
            return
        mappings = list(self.assets.asset_map.items())
        generated = [
            file_info for file_info in results.get('files', [])
            if self._is_source_input(str(file_info.get('input', '')))
            and str(file_info.get('output', '')).endswith('.js')
        ]
        for file_info in generated:
            output = self.out_dir / str(file_info['output'])
            if not output.is_file():
                continue
            content = output.read_text(encoding='utf-8')
            for source_name, target_name in mappings:
                source_path = self.out_dir / source_name
                target_path = self.out_dir / target_name
                if not target_path.exists() or source_name == target_name:
                    continue
                original = Path(os.path.relpath(source_path, output.parent)).as_posix()
                replacement = Path(os.path.relpath(target_path, output.parent)).as_posix()
                if not original.startswith('.'):
                    original = './' + original
                if not replacement.startswith('.'):
                    replacement = './' + replacement
                for quote in ('"', "'"):
                    content = content.replace(f'{quote}{original}{quote}', f'{quote}{replacement}{quote}')
            output.write_text(content, encoding='utf-8')
            file_info['size'] = output.stat().st_size

        # Authored JS assets also import hashed modules and lazy chunks. Parse
        # specifiers so a matching application string is never rewritten.
        for copied in self.assets.copied_assets:
            output = Path(copied)
            if output.suffix not in ('.js', '.mjs') or not output.is_file():
                continue
            replacements = {}
            for source_name, target_name in mappings:
                target = self.out_dir / target_name
                if source_name == target_name or not target.is_file():
                    continue
                original = Path(os.path.relpath(self.out_dir / source_name, output.parent)).as_posix()
                replacement = Path(os.path.relpath(target, output.parent)).as_posix()
                replacements[original if original.startswith('.') else './' + original] = (
                    replacement if replacement.startswith('.') else './' + replacement)
            content = output.read_text(encoding='utf-8')
            rewritten = rewrite_module_paths(content, replacements)
            if rewritten != content:
                output.write_text(rewritten, encoding='utf-8')

        # CSS url() references may point at images/fonts that were hashed by
        # AssetManager.  Use a relative replacement from each stylesheet.
        for css in self.out_dir.rglob('*.css'):
            content = css.read_text(encoding='utf-8')
            for source_name, target_name in mappings:
                source_path = self.out_dir / source_name
                target_path = self.out_dir / target_name
                if not target_path.exists() or source_name == target_name:
                    continue
                original = Path(os.path.relpath(source_path, css.parent)).as_posix()
                replacement = Path(os.path.relpath(target_path, css.parent)).as_posix()
                content = content.replace(f'url({original})', f'url({replacement})')
                content = content.replace(f'url("{original}")', f'url("{replacement}")')
                content = content.replace(f"url('{original}')", f"url('{replacement}')")
            css.write_text(content, encoding='utf-8')

    def _finalize_bundle_path(self, bundle_path: Path) -> Path:
        """Apply the production content hash to a single-file bundle.

        Esbuild handles hashes itself when splitting is enabled. The built-in
        dependency bundler, and esbuild's single-file mode, both produce one
        file that can safely be renamed after generation because it contains
        no relative chunk imports.
        """
        bundle_path = Path(bundle_path)
        if not self.hash_assets or not bundle_path.is_file():
            return bundle_path
        if re.search(r"\.[0-9a-f]{8}(?:-[0-9a-f]+)?\.js$", bundle_path.name):
            return bundle_path
        digest = hashlib.sha256(bundle_path.read_bytes()).hexdigest()[:8]
        hashed = bundle_path.with_name(f"{bundle_path.stem}.{digest}{bundle_path.suffix}")
        if hashed != bundle_path:
            if hashed.exists():
                hashed.unlink()
            bundle_path.replace(hashed)
        return hashed

    def _map_bundle_entry(self, results: Dict[str, Any], entry: str | Path,
                          bundle_output: str, *, default_export: bool = True) -> None:
        """Point the public source entry at the final bundle when possible."""
        if not self.out_dir:
            return
        entry_path = Path(entry)
        if not entry_path.is_absolute():
            entry_path = self.out_dir / entry_path
        try:
            entry_name = entry_path.resolve().relative_to(self.out_dir.resolve()).as_posix()
        except ValueError:
            return
        asset_map = dict(self.assets.asset_map)
        for source_name, output_name in list(asset_map.items()):
            if output_name == entry_name or source_name == entry_name:
                asset_map[source_name] = bundle_output
        asset_map[entry_name] = bundle_output
        self.assets.asset_map = asset_map
        results['asset_map'] = asset_map
        # A stable logical alias is kept for framework templates that are
        # rendered by Flask/Django/FastAPI rather than by dist/index.html.
        for source_name, output_name in asset_map.items():
            if not source_name.endswith('.js') or output_name != bundle_output:
                continue
            alias = self.out_dir / source_name
            target = self.out_dir / output_name
            if alias == target or not target.is_file():
                continue
            relative = Path(os.path.relpath(target, alias.parent)).as_posix()
            if not relative.startswith('.'):
                relative = './' + relative
            exports = f'export * from "{relative}";'
            if default_export:
                exports += f' export {{ default }} from "{relative}";'
            content = exports + '\n'
            if self.options.get('minify', False):
                content = self._minify_module(content)
            alias.write_text(content, encoding='utf-8')

    def _write_hashed_aliases(self, results: Dict[str, Any]) -> None:
        """Emit stable logical module shims for hashed production outputs."""
        if not self.hash_assets or not self.out_dir:
            results['asset_aliases'] = []
            return
        aliases = []
        for file_info in results.get('files', []):
            input_name = str(file_info.get('input', ''))
            output_name = str(file_info.get('output', ''))
            if not self._is_source_input(input_name) or not output_name.endswith('.js'):
                continue
            logical_name = str(Path(input_name).with_suffix('.js')).replace('\\', '/')
            if logical_name == output_name:
                continue
            alias = self.out_dir / logical_name
            target = self.out_dir / output_name
            if not target.is_file():
                continue
            relative = Path(os.path.relpath(target, alias.parent)).as_posix()
            if not relative.startswith('.'):
                relative = './' + relative
            content = f'export * from "{relative}"; export {{ default }} from "{relative}";\n'
            if self.options.get('minify', False):
                content = self._minify_module(content)
            alias.parent.mkdir(parents=True, exist_ok=True)
            alias.write_text(content, encoding='utf-8')
            size = alias.stat().st_size
            aliases.append({'output': logical_name, 'target': output_name, 'size': size})
        results['asset_aliases'] = aliases

    # ---- composition roots (main.vel): a component tree with no <template>/<script> --------------------------------
    _WRAPPERS = ("StrictMode", "Router")

    def _prepare_composition_roots(self, vel_files: List[Path]) -> None:
        """Turn ``main.vel`` (a bare component tree) into a normal component that the pipeline compiles."""
        self._composition_roots: Dict[str, Dict[str, Any]] = {}
        for path in list(vel_files):
            if path.name != 'main.vel':
                continue
            source = path.read_text(encoding='utf-8')
            if '<template' in source or '<script' in source:
                continue  # an ordinary component that happens to be called main.vel
            chain = self._parse_composition_chain(source, path)
            leaf = chain[-1][0]
            wrappers = chain[:-1]
            target = self._resolve_component_name(leaf, vel_files, path)
            relative = Path(os.path.relpath(target, path.parent)).as_posix()
            if not relative.startswith('.'):
                relative = './' + relative
            dev = bool(self.options.get('dev', False)) and not self.hash_assets
            router_import = None
            router_attrs = next((opts for name, opts in wrappers if name == 'Router'), None)
            if router_attrs is not None:
                # <Router mode="history" base="/app"> takes the place of the spa_mode / spa_base options.
                if router_attrs.get('mode'):
                    self.options['spa_mode'] = router_attrs['mode']
                if router_attrs.get('base'):
                    self.options['spa_base'] = router_attrs['base']
                if any('pages' in p.relative_to(self.root_dir).parts for p in vel_files):
                    static_root = str(self.options.get('static_dir', 'static')).strip('/\\')
                    out_router = Path(str(self.options.get('spa_router') or f'{static_root}/js/router.js'))
                    out_main = path.relative_to(self.root_dir).with_suffix('.js')
                    router_import = Path(os.path.relpath(out_router, out_main.parent)).as_posix()
                    if not router_import.startswith('.'):
                        router_import = './' + router_import
            self._source_texts[path] = self._composition_sfc(
                leaf, relative, wrappers, dev, str(self.options.get('mount_target', '#app')),
                router_import, bool(self.options.get('self_mount', False)),
            )
            self._composition_roots[path.relative_to(self.root_dir).as_posix()] = {'leaf': leaf, 'wrappers': [w[0] for w in wrappers]}

    def _parse_composition_chain(self, source: str, path: Path) -> List[tuple]:
        chain: List[tuple] = []
        for match in re.finditer(r'<(/?)([A-Za-z][\w-]*)([^>]*?)(/?)>', source):
            closing, name, attrs, selfclosing = match.groups()
            if closing:
                continue
            options = dict(re.findall(r'([\w:-]+)\s*=\s*"([^"]*)"', attrs))
            chain.append((name, options))
            if selfclosing:
                break
        if not chain:
            raise ValueError(f'{path}: main.vel must contain a component tree such as <StrictMode><Router><App /></Router></StrictMode>')
        for name, _ in chain[:-1]:
            if name not in self._WRAPPERS:
                raise ValueError(f'{path}: <{name}> wraps other components but is not a built-in wrapper ({", ".join(self._WRAPPERS)})')
        return chain

    def _resolve_component_name(self, name: str, vel_files: List[Path], origin: Path) -> Path:
        candidates = [p for p in vel_files if p.stem == name and p != origin]
        if len(candidates) == 1:
            return candidates[0]
        if not candidates:
            import difflib

            stems = sorted({p.stem for p in vel_files if p != origin})
            hint = difflib.get_close_matches(name, stems, n=3)
            raise ValueError(f'{origin}: no component named "{name}" was found' + (f' (did you mean {", ".join(hint)}?)' if hint else ''))
        listing = ', '.join(sorted(p.relative_to(self.root_dir).as_posix() for p in candidates))
        raise ValueError(f'{origin}: "{name}" is ambiguous. Matches: {listing}. Use a path or rename one.')

    def _composition_sfc(
        self, leaf: str, relative: str, wrappers: List[tuple], dev: bool, target: str,
        router_import: Optional[str] = None, self_mount: bool = False,
    ) -> str:
        wrapper_code = json.dumps([[name, options] for name, options in wrappers])
        router_line = f'import __teloceRouterModule from "{router_import}";\n' if router_import else ''
        router_ref = '__teloceRouterModule' if router_import else 'null'
        auto = (
            f'let __started = false;\nqueueMicrotask(() => {{\n  if (__started) return;\n  __started = true;\n'
            f'  const el = document.querySelector({json.dumps(target)});\n'
            f'  if (el) (el.hasAttribute("data-teloce-ssr") ? hydrate : mount)(el);\n}});\n'
        ) if self_mount else ''
        strict = ',\n  methods: { __teloceStrict() {} }' if dev and any(n == 'StrictMode' for n, _ in wrappers) else ''
        return (
            f'<template><{leaf} /></template>\n<script>\nimport {leaf} from "{relative}";\n{router_line}'
            f'const __dev = {"true" if dev else "false"};\nconst __wrappers = {wrapper_code};\n'
            + _COMPOSITION_RUNTIME
            + auto
            + f'export default {{\n  components: {{ {leaf} }},\n'
            f'  created() {{ this.__undo = __applyWrappers(__wrappers, __dev, {router_ref}); }},\n'
            f'  mounted() {{ this.__unmountRouter = __mountRouter({router_ref}); }},\n'
            f'  unmounted() {{ if (this.__unmountRouter) this.__unmountRouter(); if (this.__undo) this.__undo(); }}{strict}\n}};\n</script>\n'
        )

    def _manifest_with_entries(self, results: Dict[str, Any]) -> Dict[str, Any]:
        manifest = self.manifest.generate(results, self.out_dir)
        roots = getattr(self, '_composition_roots', {})
        if roots and self.out_dir:
            css = sorted(p.relative_to(self.out_dir).as_posix() for p in self.out_dir.rglob('*.css'))
            entries: Dict[str, Any] = {}
            for file_info in results.get('files', []):
                source_name = str(file_info.get('input', ''))
                if source_name in roots:
                    output = str(file_info.get('output', ''))
                    entries['main'] = {'source': source_name, 'file': output, 'css': css, **roots[source_name]}
            manifest['entries'] = entries
        return manifest

    def _process_html_entries(self, results: Dict[str, Any]) -> None:
        """Write processed COPIES of the configured HTML files into the output folder (sources are never modified)."""
        pages = self.options.get('html') or []
        roots = getattr(self, '_composition_roots', {})
        if not pages or not roots or not self.out_dir:
            return
        replacements = {}
        for file_info in results.get('files', []):
            source_name = str(file_info.get('input', ''))
            if source_name in roots:
                replacements[Path(source_name).name] = Path(str(file_info['output'])).name
        for page in [pages] if isinstance(pages, str) else pages:
            source = (self.root_dir / page).read_text(encoding='utf-8')

            def rewrite(tag: re.Match, mapping: Dict[str, str] = replacements) -> str:
                text: str = tag.group(0)
                if ' src' not in text:
                    return text
                for old, new in mapping.items():
                    text = re.sub(r'(?<![\w.-])' + re.escape(old) + r'(?=["\'\s)}])', new, text)
                return text

            target = self.out_dir / page
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(re.sub(r'<script\b[^>]*>', rewrite, source), encoding='utf-8')

    def _source_digest(self, path: Path, source: str) -> str:
        """Hash a source file as compiled. A component's digest also covers the CSS files it imports."""
        digest = hashlib.sha256(source.encode('utf-8'))
        if path.suffix.lower() in {'.vel', '.html'}:
            digest.update(SFCParser().style_import_signature(source, str(path)))
        return digest.hexdigest()

    def _rewrite_teloce_imports_in_modules(self) -> None:
        """Point ``teloce/...`` imports in emitted plain ``.js`` and ``.ts`` modules at the shared runtime.

        Component output is rewritten by the compiler. Authored ``.js`` modules (copied) and ``.ts`` modules
        (transpiled) keep their imports verbatim, so hooks, stores and API helpers that write
        ``import { createSignal } from "teloce/signals"`` would 404 in the browser.
        """
        if not self.out_dir or not self.options.get('shared_runtime'):
            return
        runtime_path = self._shared_runtime_path()
        runtime_dir = runtime_path.parent.resolve()
        for js_file in sorted(self.out_dir.rglob('*.js')):
            if js_file.parent.resolve() == runtime_dir and (
                js_file.name.startswith('teloce-runtime') or js_file.stem in _RUNTIME_MODULE_FILES
            ):
                continue
            try:
                text = js_file.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                continue
            if 'teloce' not in text:
                continue
            relative = Path(os.path.relpath(runtime_path, js_file.parent)).as_posix()
            if not relative.startswith('.'):
                relative = './' + relative
            rewritten = rewrite_teloce_imports(text, relative)
            if rewritten != text:
                js_file.write_text(rewritten, encoding='utf-8')

    def _copy_script_modules(self, results: Dict[str, Any]) -> None:
        """Emit the local modules a component ``<script>`` imports.

        A component may import a sibling module
        (``import { focus } from './actions.js'``).  The compiled module keeps
        that specifier verbatim, so unless the target is emitted next to it the
        browser 404s - and the production bundler cannot resolve the entry at
        all.  Component imports are rewritten by ``_resolve_component_imports``
        and ``.ts`` sources are compiled separately; this pass handles the rest.
        """
        if not self.out_dir or not self.root_dir:
            return
        pending: List[Path] = []
        for file_info in results.get('files', []):
            input_name = str(file_info.get('input', ''))
            output_name = str(file_info.get('output', ''))
            if not output_name.endswith('.js') or not input_name or input_name.startswith('<'):
                continue
            if not (self.root_dir / input_name).is_file():
                continue
            output_path = self.out_dir / output_name
            if output_path.is_file():
                pending.append(output_path)
        seen: set[Path] = set()
        while pending:
            module = pending.pop(0)
            if module in seen:
                continue
            seen.add(module)
            try:
                source = module.read_text(encoding='utf-8')
            except OSError:
                continue
            for specifier in _module_specifiers(source):
                if not specifier.startswith('.'):
                    continue
                target = (module.parent / specifier).resolve()
                if target.suffix in {'', '.ts', '.tsx', '.vel', '.html', '.css'}:
                    # Extensionless and non-module requests cannot be emitted
                    # as-is; .ts/.vel targets are already produced by the build.
                    continue
                if not target.is_file():
                    copied = self._copy_script_module(target, results)
                    if copied is None:
                        continue
                    target = copied
                pending.append(target)

    def _copy_script_module(self, target: Path, results: Dict[str, Any]) -> Optional[Path]:
        """Mirror one imported local module into the build output."""
        try:
            relative = target.relative_to(self.out_dir.resolve()).as_posix()
        except ValueError:
            try:
                relative = target.relative_to(self.root_dir.resolve()).as_posix()
            except ValueError:
                # Imports that escape the project root cannot be mirrored; the
                # authored specifier stays as written.
                return None
        source = self.root_dir / relative
        if not source.is_file() or relative in self.assets.asset_map:
            # Authored assets under ``static/`` are already copied (and hashed);
            # ``_rewrite_generated_references`` repoints the import at them.
            return None
        destination = self.out_dir / relative
        if destination.resolve() == source.resolve():
            return None
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        results['files'].append({
            'input': relative, 'output': relative, 'size': destination.stat().st_size,
        })
        self.assets.copied_assets.append(str(destination))
        return destination

    def _resolve_bundle_entry(self, entry: str | Path) -> Path:
        """Resolve a logical or hashed bundle entry to an output file."""
        if not self.out_dir:
            return Path(entry)
        candidate = Path(entry)
        if not candidate.is_absolute():
            candidate = self.out_dir / candidate
        if candidate.is_file():
            return candidate
        try:
            logical_name = candidate.relative_to(self.out_dir).as_posix()
        except ValueError:
            logical_name = candidate.as_posix()
        mapped = self.assets.asset_map.get(logical_name)
        if mapped:
            mapped_path = self.out_dir / mapped
            if mapped_path.is_file():
                return mapped_path
        if candidate.suffix == '.js':
            candidates = sorted(candidate.parent.glob(f'{candidate.stem}.*.js'))
            if len(candidates) == 1:
                return candidates[0]
        return candidate

    def _generated_css_outputs(self) -> List[str]:
        """Return generated stylesheet paths for the build entrypoint."""
        if not self.out_dir:
            return []
        aggregate = sorted(
            path.relative_to(self.out_dir).as_posix()
            for path in self.out_dir.rglob('styles*.css')
            if path.is_file()
        )
        if aggregate:
            return aggregate
        return sorted(
            path.relative_to(self.out_dir).as_posix()
            for path in self.out_dir.rglob('*.css')
            if path.is_file() and path.name != 'styles.css'
        )

    def _write_dev_entrypoint(self) -> None:
        """Create a framework-neutral entrypoint with rewritten assets."""
        template = self.root_dir / 'templates' / 'index.html'
        if not template.exists():
            return
        html = template.read_text(encoding='utf-8')
        # Resolve the static URL forms emitted by the Flask, Django, and
        # FastAPI scaffolds. Unknown server-side template syntax is preserved.
        html = re.sub(r"\{\{\s*url_for\(['\"]static['\"],\s*filename=['\"]([^'\"]+)['\"]\)\s*\}\}", r"/static/\1", html)
        html = re.sub(r"\{\%\s*static\s+['\"]([^'\"]+)['\"]\s*\%\}", r"/static/\1", html)
        html = re.sub(r"\{\{\s*url_for\(['\"]static['\"],\s*path=['\"]([^'\"]+)['\"]\)\s*\}\}", r"/static/\1", html)
        embed = self.options.get('embed') or {}
        if isinstance(embed, bool):
            embed = {'enabled': embed}
        if embed.get('enabled'):
            if embed.get('remove_chrome', True):
                html = re.sub(r'<(?:header|nav|footer)\b[^>]*>[\s\S]*?</(?:header|nav|footer)>', '', html, flags=re.I)
                html = re.sub(r'<[^>]+data-teloce-chrome(?:="[^"]*")?[^>]*>[\s\S]*?</[^>]+>', '', html, flags=re.I)
            ratio = str(embed.get('aspect_ratio', '16/9')).strip()
            if not re.fullmatch(r'\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?', ratio):
                raise ValueError("embed.aspect_ratio must be a safe ratio such as '16/9'")
            embed_style = f'<style data-teloce-embed>html,body{{margin:0;min-height:100%;}}#app{{width:100%;aspect-ratio:{ratio};overflow:hidden;}}</style>'
            embed_script = '<script>if (typeof ResizeObserver === "function") { const targetOrigin = (() => { try { return new URL(document.referrer).origin; } catch (_) { return location.origin; } })(); new ResizeObserver(entries=>parent!==window&&parent.postMessage({type:"teloce:embed-resize",height:entries[0].contentRect.height},targetOrigin)).observe(document.documentElement); }</script>'
            html = embed_style + embed_script + '\n' + html
        for source_name, output_name in sorted(self.assets.asset_map.items(), key=lambda item: len(item[0]), reverse=True):
            html = html.replace(f"/{source_name}", f"/{output_name}")
            html = html.replace(f"'{source_name}'", f"'{output_name}'").replace(f'"{source_name}"', f'"{output_name}"')
        if self.extract_css:
            links = []
            for css_path in self._generated_css_outputs():
                href = f'/{css_path}'
                if href not in html and f'"{css_path}"' not in html and f"'{css_path}'" not in html:
                    links.append(f'<link rel="stylesheet" href="{href}">')
            if links:
                injection = "\n".join(links)
                if re.search(r'</head\s*>', html, re.I):
                    html = re.sub(r'</head\s*>', injection + '\n</head>', html, count=1, flags=re.I)
                else:
                    html = injection + '\n' + html
        self.writer.write_html(self.out_dir / 'index.html', html)

    def _clean_generated_output(self) -> None:
        """Remove only the explicitly configured generated output directory."""
        root = self.root_dir.resolve()
        output = self.out_dir.resolve()
        if output in {root, root.parent}:
            raise ValueError("Refusing to clean a project root or its parent")
        if output.exists():
            shutil.rmtree(output)
    
    def _can_reuse_cached(self, vel_file: Path, cache: Dict[str, Dict[str, Any]],
                          source_hashes: Dict[str, str], changed_inputs: set) -> bool:
        """True when the previous build output for this file is still valid."""
        input_name = vel_file.relative_to(self.root_dir).as_posix()
        cached = cache.get(input_name)
        dependency_changed = input_name in self._invalidated_inputs
        return bool(
            self.options.get('incremental', self.options.get('dev', False))
            and not self.clean_output
            and cached
            and cached.get('source_hash') == source_hashes[input_name]
            and not dependency_changed
            and cached.get('output')
            and (self.out_dir / cached['output']).is_file()
        )

    def _resolve_jobs(self, pending: int) -> int:
        """Worker-process count: 'auto' (default, all cores; small builds stay sequential), an integer, or 0/'auto' for all cores."""
        raw = self.options.get('jobs', 'auto')
        if raw is None or raw is False or raw == '':
            return 1
        if isinstance(raw, str) and raw.strip().lower() == 'auto':
            jobs = os.cpu_count() or 1
        else:
            try:
                jobs = int(raw)
            except (TypeError, ValueError):
                return 1
            if jobs <= 0:
                jobs = os.cpu_count() or 1
        # Process start-up costs more than compiling a handful of files.
        if pending < int(self.options.get('parallel_min_files', 32)):
            return 1
        return max(1, min(jobs, pending))

    def _compile_parallel(self, files: List[Path]) -> Dict[Path, Any]:
        """Compile ``files`` in a process pool; returns {path: (info, error)}.

        Returns an empty/partial mapping when parallelism is off or the pool
        fails; the caller compiles any missing file sequentially, so a broken
        pool can never lose a file.
        """
        jobs = self._resolve_jobs(len(files))
        if jobs <= 1:
            return {}
        worker = copy.copy(self)
        # Workers only call _compile_file; keep the pickled payload tiny even
        # with very large projects.
        worker.dependency_graph = DependencyGraph()
        worker.stats = {}
        worker._source_texts = {}
        worker._pool = None
        worker._pool_key = None
        worker._dependency_imports = {}
        paths = [(str(f), self._read_source(f)) for f in files]
        chunk = max(1, min(64, len(paths) // (jobs * 4) or 1))
        done: Dict[Path, Any] = {}
        persistent = bool(self.options.get('persistent_workers') and self.options.get('dev'))
        key = (jobs, str(self.root_dir), str(self.out_dir), self.compiler_signature)
        pool = None
        try:
            if persistent:
                if self._pool_key != key:
                    self.close()
                    self._pool = ProcessPoolExecutor(max_workers=jobs, initializer=_init_compile_worker, initargs=(worker,))
                    self._pool_key = key
                pool = self._pool
            else:
                pool = ProcessPoolExecutor(max_workers=jobs, initializer=_init_compile_worker, initargs=(worker,))
            assert pool is not None  # both branches assign a live pool
            for path, info, error in pool.map(_compile_one, paths, chunksize=chunk):
                done[Path(path)] = (info, error)
        except Exception:  # Broken pool/pickling/resource limits: retry missing files sequentially.
            if persistent:
                self.close()
        finally:
            if pool is not None and not persistent:
                pool.shutdown(wait=True, cancel_futures=True)
        return done

    def _ts_source_files(self, source_root: Path) -> List[Path]:
        """Find authored .ts modules (never .d.ts, node_modules or the output dir)."""
        roots = self.options.get("source_roots") or [source_root]
        if isinstance(roots, (str, Path)):
            roots = [roots]
        found: Dict[Path, None] = {}
        for configured in roots:
            base = Path(configured)
            if not base.is_absolute():
                base = self.root_dir / base
            if not base.is_dir():
                continue
            for ts_file in sorted(base.rglob("*.ts")):
                if (ts_file.name.endswith(".d.ts") or "node_modules" in ts_file.parts
                        or self.out_dir in ts_file.parents):
                    continue
                found[ts_file] = None
        return list(found)

    def _compile_ts_file(self, ts_file: Path) -> Dict[str, Any]:
        """Compile one .ts module to a browser-ready .js file (pure Python, no Node)."""
        source = self._read_source(ts_file)
        code = transpile_ts(source, str(ts_file))
        if self.options.get('minify', False):
            code = self._minify_generated_js(code)
        output_path = (self.out_dir / ts_file.relative_to(self.root_dir)).with_suffix('.js')
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.writer.write_js(output_path, code)
        return {
            'output': output_path.relative_to(self.out_dir).as_posix(),
            'size': output_path.stat().st_size,
            'source_hash': hashlib.sha256(source.encode('utf-8')).hexdigest(),
        }

    def _reusable_ts_output(self, ts_file: Path, cache: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Previous build record for an unchanged .ts file, else None.

        A .ts module is transpiled on its own (imports are only re-pointed from
        .ts to .js), so it depends on nothing but its own text and the
        compiler signature already baked into the cache.
        """
        if not self.options.get('incremental', self.options.get('dev', False)) or self.clean_output:
            return None
        try:
            cached = cache.get(ts_file.relative_to(self.root_dir).as_posix())
            if not cached or not cached.get('output') or not (self.out_dir / cached['output']).is_file():
                return None
            digest = hashlib.sha256(self._read_source(ts_file).encode('utf-8')).hexdigest()
            if cached.get('source_hash') != digest:
                return None
            return {
                'output': cached['output'],
                'size': cached.get('size', (self.out_dir / cached['output']).stat().st_size),
                'source_hash': digest,
            }
        except Exception:
            return None  # let the normal compile path report any real problem

    def _compile_ts_modules(self, ts_files: List[Path], reusable: Dict[Path, Optional[Dict[str, Any]]],
                            precompiled: Dict[Path, Any], results: Dict[str, Any]) -> None:
        """Record .ts outputs: reuse unchanged ones, take pool results, compile the rest."""
        for ts_file in ts_files:
            input_name = ts_file.relative_to(self.root_dir).as_posix()
            results['total'] += 1
            try:
                info = reusable.get(ts_file)
                if info is not None:
                    results['cache_hits'] += 1
                else:
                    if ts_file in precompiled:
                        info, error = precompiled[ts_file]
                        if error is not None:
                            raise Exception(error)
                    else:
                        info = self._compile_ts_file(ts_file)
                    results['compiled'] += 1
                    results['cache_misses'] += 1
                results['files'].append({
                    'input': input_name,
                    'output': info['output'],
                    'size': info['size'],
                    'source_hash': info['source_hash'],
                })
            except Exception as e:
                results['failed'] += 1
                results['errors'].append({'file': str(ts_file), 'error': str(e)})

    def _prepare_teloce_ui_components(
        self, vel_files: Sequence[Path]
    ) -> tuple[list[dict[str, Any]], int]:
        """Build only the packaged UI components requested by project sources."""
        if self.options.get("_skip_teloce_ui_build"):
            return [], 0

        requested: set[str] = set()
        for path in vel_files:
            source = self._read_source(path)
            script = re.search(r"<script[^>]*>(.*?)</script>", source, re.DOTALL)
            if script:
                requested.update(name for name, _ in teloce_ui_imports(script.group(1)))
        if not requested:
            return [], 0

        ui_package = package_files("teloce.ui").joinpath("components")
        sources: dict[PurePosixPath, str] = {}
        pending = {PurePosixPath(f"{name}.vel") for name in requested}
        while pending:
            relative = pending.pop()
            if relative in sources:
                continue
            if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".vel":
                raise ValueError(f"Invalid teloce/ui component path: {relative}")
            resource = ui_package.joinpath(*relative.parts)
            if not resource.is_file():
                raise ValueError(
                    f"Unknown teloce/ui component '{relative.stem}'; "
                    "check the component name and import it from teloce/ui."
                )
            source = resource.read_text(encoding="utf-8")
            sources[relative] = source
            script = re.search(r"<script[^>]*>(.*?)</script>", source, re.DOTALL)
            if not script:
                continue
            parsed_script = ScriptParser(
                {"source_extensions": self.source_extensions}
            ).parse(script.group(1), str(relative))
            pending.update(
                PurePosixPath(f"{name}.vel")
                for name, _ in teloce_ui_imports(script.group(1))
            )
            imports = parsed_script.imports
            for item in imports:
                if item.source.startswith(".") and Path(item.source).suffix in {"", ".vel"}:
                    dependency_specifier = (
                        item.source if item.source.endswith(".vel") else item.source + ".vel"
                    )
                    dependency = PurePosixPath(posixpath.normpath(
                        str(relative.parent / dependency_specifier)
                    ))
                    if dependency.is_absolute() or ".." in dependency.parts:
                        raise ValueError(
                            f"teloce/ui component dependency escapes its package: {item.source}"
                        )
                    pending.add(dependency)

        static_dir = Path(str(self.options.get("static_dir", "static")))
        if static_dir.is_absolute() or ".." in static_dir.parts:
            raise ValueError("static_dir must be a relative path inside the build output")
        package_output = static_dir / "js" / "_teloce" / "ui" / "components"
        with tempfile.TemporaryDirectory(prefix="teloce-ui-build-") as temporary:
            temporary_root = Path(temporary)
            temporary_sources = temporary_root / package_output
            for relative, source in sources.items():
                staged = temporary_sources / Path(*relative.parts)
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_text(source, encoding="utf-8")

            def copy_css_resources(directory, relative=PurePosixPath(".")):
                for child in directory.iterdir():
                    child_relative = relative / child.name
                    if child.is_dir():
                        copy_css_resources(child, child_relative)
                    elif child.name.endswith(".css"):
                        staged = temporary_sources / Path(*child_relative.parts)
                        staged.parent.mkdir(parents=True, exist_ok=True)
                        staged.write_text(child.read_text(encoding="utf-8"), encoding="utf-8")

            copy_css_resources(ui_package)
            source_root = package_output.as_posix()
            ui_builder = Builder({
                **self.options,
                "clean": True,
                "bundle": False,
                "spa": False,
                "source_roots": [source_root],
                "_skip_teloce_ui_build": True,
            })
            ui_result = ui_builder.build(temporary_root)
            if ui_result["failed"]:
                errors = "; ".join(str(item.get("error", item)) for item in ui_result["errors"])
                raise RuntimeError(f"Could not build teloce/ui components: {errors}")

            temporary_output = temporary_root / "dist"
            generated_dir = temporary_output / package_output
            generated_css = {
                str(item.get("output", ""))
                for item in ui_result.get("files", [])
                if str(item.get("output", "")).startswith(package_output.as_posix() + "/")
                and str(item.get("output", "")).endswith(".css")
            }
            ui_files: list[dict[str, Any]] = []
            for generated in sorted(generated_dir.rglob("*")):
                relative_output = generated.relative_to(temporary_output)
                if generated.suffix != ".js" and relative_output.as_posix() not in generated_css:
                    continue
                destination = self.out_dir / relative_output
                destination.parent.mkdir(parents=True, exist_ok=True)
                if generated.suffix == ".js" and self.options.get("shared_runtime"):
                    nested_runtime = ui_builder._shared_runtime_path()
                    old_runtime = Path(
                        os.path.relpath(nested_runtime, generated.parent)
                    ).as_posix()
                    target_runtime = Path(
                        os.path.relpath(self._shared_runtime_path(), destination.parent)
                    ).as_posix()
                    if not old_runtime.startswith("."):
                        old_runtime = "./" + old_runtime
                    if not target_runtime.startswith("."):
                        target_runtime = "./" + target_runtime
                    code = generated.read_text(encoding="utf-8").replace(
                        json.dumps(old_runtime), json.dumps(target_runtime)
                    )
                    destination.write_text(code, encoding="utf-8")
                else:
                    shutil.copy2(generated, destination)
                input_name = (
                    f"teloce-ui:{relative_output.stem}"
                    if generated.suffix == ".css"
                    else f"<teloce/ui:{relative_output.name}>"
                )
                ui_files.append({
                    "input": input_name,
                    "output": relative_output.as_posix(),
                    "size": destination.stat().st_size,
                })

        return ui_files, int(ui_result.get("compiled", 0))

    def _compile_file(self, vel_file: Path) -> Dict[str, Any]:
        """Compile a single Teloce component source file."""
        source = self._read_source(vel_file)
        output_path = self._output_path(vel_file)
        component_imports = self._resolve_component_imports(vel_file, source)
        compiler_options = {**self.options, "source_filename": vel_file.relative_to(self.root_dir).as_posix()}
        compiler_options["security"] = self.security_config
        # MinifyJS owns production optimization after resolving imports. Never
        # pre-minify its inputs with the legacy whitespace compressor.
        if self.options.get('minifier') == 'minifyjs' or (self.options.get('bundle') and self.options.get('bundler') == 'minifyjs'):
            compiler_options['minify'] = False
        compiler_options["component_imports"] = component_imports
        compiler_options["inline_css"] = not self.extract_css
        if self.options.get('shared_runtime'):
            runtime_path = self._shared_runtime_path()
            compiler_options['shared_runtime_import'] = Path(os.path.relpath(runtime_path, output_path.parent)).as_posix()
            if not compiler_options['shared_runtime_import'].startswith('.'):
                compiler_options['shared_runtime_import'] = './' + compiler_options['shared_runtime_import']
        result = Compiler(compiler_options).compile(source, str(vel_file))
        
        if not result['success']:
            raise Exception(result['diagnostics']['errors'])
        
        # Write output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        code = result['code']
        if self.options.get('typescript', True):
            # ``import x from "./util.ts"`` -> ``./util.js`` (the .ts is emitted below).
            code = rewrite_ts_specifiers(code)
        source_map = result.get('map')
        if source_map:
            source_map['file'] = output_path.name
            source_map['sources'] = [vel_file.relative_to(self.root_dir).as_posix()]
        if self.options.get('minify', False):
            if self.options.get('minifier') == 'minifyjs' and not (
                self.options.get('bundle') and self.options.get('bundler') == 'minifyjs'
            ):
                transformed = self.native_adapter.transform(code, source_name=output_path.name,
                                                            source_map=source_map)
                code = transformed.code
                if transformed.map:
                    composed = json.loads(transformed.map)
                    composed.update({key: value for key, value in (source_map or {}).items()
                                     if key.startswith('x_')})
                    source_map = composed
                    source_map['file'] = output_path.name
                    result['map'] = source_map
            else:
                code = self._minify_generated_js(code)
        if source_map:
            code += f"\n//# sourceMappingURL={output_path.name}.map"
        self.writer.write_js(output_path, code)

        if result.get('map'):
            self.writer.write_json(output_path.with_suffix('.js.map'), result['map'])
        
        # Write CSS
        if result.get('css'):
            css_path = output_path.with_suffix('.css')
            css = self._minify_generated_css(result['css']) if self.options.get('minify', False) else result['css']
            self.writer.write_css(css_path, css)
        
        return {
            'output': output_path.relative_to(self.out_dir).as_posix(),
            'size': output_path.stat().st_size,
            'source_hash': self._source_digest(vel_file, source),
            'result': result,
            'security': result.get('security'),
        }

    def _write_ssr_file(self, vel_file: Path, source: str) -> str:
        """Emit validated AST render instructions, or explicitly requested legacy output."""
        if self.options.get('ssr') == 'legacy':
            match = re.search(r'<template(?:\s[^>]*)?>([\s\S]*?)</template\s*>', source, re.I)
            if not match:
                raise ValueError(f"Missing SSR template: {vel_file}")
            output_path = self._output_path(vel_file).with_suffix('.html')
            self.writer.write_html(output_path, to_jinax_template(match.group(1).strip()))
        else:
            from teloce.server import compile_program
            output_path = self._output_path(vel_file).with_suffix('.ssr.json')
            imports = {
                name: (self._output_path(vel_file).parent / path).resolve().relative_to(self.out_dir.resolve()).as_posix()
                for name, path in self._resolve_component_imports(vel_file, source).items()
            }
            program = compile_program(source, vel_file.relative_to(self.root_dir).as_posix(), components=imports)
            self.writer.write_json(output_path, program)
        return output_path.relative_to(self.out_dir).as_posix()

    def _resolve_component_imports(self, vel_file: Path, source: str) -> Dict[str, str]:
        """Resolve local component imports to paths in the build output."""
        resolved: Dict[str, str] = {}
        script_match = re.search(r'<script(?:\s[^>]*)?>([\s\S]*?)</script\s*>', source, re.I)
        source = script_match.group(1) if script_match else source
        output_path = self._output_path(vel_file)
        extensions = source_extension_pattern(self.source_extensions)
        pattern = re.compile(rf'(?m)^\s*import\s+([A-Za-z_$][\w$]*)(?:\s*,\s*\{{[^}}]*\}})?\s+from\s+[\'\"]([^\'\"]+{extensions})[\'\"]\s*;?')
        for match in pattern.finditer(source):
            name, import_path = match.groups()
            if not import_path.startswith('.'):
                continue
            requested = (vel_file.parent / import_path).resolve()
            candidates = self._source_candidates(requested)
            child = next((candidate for candidate in candidates if candidate.is_file()), None)
            if child is None:
                raise FileNotFoundError(f"Component import not found: {import_path} in {vel_file}")
            child_output = self._output_path(child)
            specifier = Path(os.path.relpath(child_output, output_path.parent)).as_posix()
            if not specifier.startswith('.'):
                specifier = './' + specifier
            resolved[name] = specifier
        named_pattern = re.compile(rf'(?m)^\s*import\s*\{{([^}}]+)\}}\s*from\s+[\'\"]([^\'\"]+{extensions})[\'\"]\s*;?')
        for match in named_pattern.finditer(source):
            import_path = match.group(2)
            requested = (vel_file.parent / import_path).resolve()
            candidates = self._source_candidates(requested)
            child = next((candidate for candidate in candidates if candidate.is_file()), None)
            if child is None:
                raise FileNotFoundError(f"Component import not found: {import_path} in {vel_file}")
            child_output = self._output_path(child)
            specifier = Path(os.path.relpath(child_output, output_path.parent)).as_posix()
            if not specifier.startswith('.'):
                specifier = './' + specifier
            for item in match.group(1).split(','):
                parts = re.split(r'\s+as\s+', item.strip())
                name = parts[-1].strip()
                if name:
                    resolved[name] = specifier
        ui_component_root = package_files("teloce.ui").joinpath("components")
        ui_output = (
            self.out_dir
            / str(self.options.get("static_dir", "static"))
            / "js"
            / "_teloce"
            / "ui"
            / "components"
        )
        for imported, local in teloce_ui_imports(source):
            resource = ui_component_root.joinpath(f"{imported}.vel")
            if not resource.is_file():
                raise FileNotFoundError(
                    f"Unknown teloce/ui component '{imported}' in {vel_file}"
                )
            child_output = ui_output / f"{imported}.js"
            specifier = Path(os.path.relpath(child_output, output_path.parent)).as_posix()
            if not specifier.startswith("."):
                specifier = "./" + specifier
            resolved[local] = specifier
        return resolved

    def _read_source(self, path: Path) -> str:
        """Read authored source once per build, including hashing and SSR."""
        path = Path(path)
        if path not in self._source_texts:
            self._source_texts[path] = path.read_text(encoding='utf-8')
        return self._source_texts[path]

    def _build_dependency_graph(
        self, vel_files: List[Path], ts_files: Sequence[Path] = ()
    ) -> None:
        """Reuse unchanged import analysis, resolving against the current file set."""
        self.dependency_graph.clear()
        known = {path.resolve(): path.relative_to(self.root_dir).as_posix()
                 for path in [*vel_files, *ts_files]}
        resolution_signature = hashlib.sha256("\0".join(sorted(known.values())).encode()).hexdigest()
        resolution_unchanged = resolution_signature == self._dependency_resolution_signature
        records = {}
        for path, name in known.items():
            self.dependency_graph.add_component(name)
            source = self._read_source(path)
            digest = hashlib.sha256(source.encode('utf-8')).hexdigest()
            cached = self._dependency_imports.get(name, {})
            if resolution_unchanged and cached.get('source_hash') == digest and 'resolved' in cached:
                records[name] = cached
                for dependency in cached['resolved']:
                    self.dependency_graph.add_dependency(name, dependency)
                continue
            if cached.get('source_hash') == digest:
                imports = cached['imports']
            else:
                script = re.search(r'<script(?:\s[^>]*)?>([\s\S]*?)</script\s*>', source, re.I)
                script_source = script.group(1) if script else (source if path.suffix == '.ts' else '')
                program = parse_tree(script_source, 'ts' if path.suffix == '.ts' or re.search(r'<script[^>]*lang=[\"\']ts', source) else 'js')
                imports = []
                nodes = [program.root_node]
                while nodes:
                    node = nodes.pop()
                    literal = None
                    if node.type in {'import_statement', 'export_statement'}:
                        literal = node.child_by_field_name('source')
                    elif node.type == 'call_expression':
                        function = node.child_by_field_name('function')
                        arguments = node.child_by_field_name('arguments')
                        if function and function.text == b'import' and arguments and len(arguments.named_children) == 1:
                            candidate = arguments.named_children[0]
                            if candidate.type == 'string':
                                literal = candidate
                    if literal:
                        specifier = literal.text[1:-1].decode('utf-8')
                        if specifier not in imports:
                            imports.append(specifier)
                    nodes.extend(reversed(node.named_children))
            records[name] = {'source_hash': digest, 'imports': imports, 'resolved': []}
            for specifier in imports:
                if not specifier.startswith('.'):
                    continue
                requested = (path.parent / specifier).resolve()
                candidates = [requested]
                if requested.suffix == '.js':
                    candidates.append(requested.with_suffix('.ts'))
                if requested.suffix == '':
                    candidates.extend([requested.with_suffix('.ts'), requested / 'index.ts'])
                candidates.extend(self._source_candidates(requested))
                child = next((candidate for candidate in candidates if candidate in known or candidate in self._previous_inputs), None)
                # Keep missing imports as dependencies so deleting an input
                # invalidates its unchanged parents rather than serving stale JS.
                if child is None and requested.suffix.lower() in {*self.source_extensions, '.ts'}:
                    child = requested
                if child is not None and child.is_relative_to(self.root_dir):
                    dependency = child.relative_to(self.root_dir).as_posix()
                    self.dependency_graph.add_dependency(name, dependency)
                    records[name]["resolved"].append(dependency)
        self._dependency_imports = records
        self._dependency_resolution_signature = resolution_signature

    def _output_path(self, vel_file: Path) -> Path:
        """Return a stable or content-hashed output path for a component."""
        relative = vel_file.relative_to(self.root_dir)
        if not self.hash_assets:
            return (self.out_dir / relative).with_suffix('.js')
        digest = hashlib.sha256(vel_file.read_bytes()).hexdigest()[:8]
        return self.out_dir / relative.parent / f"{relative.stem}.{digest}.js"

    def _is_source_input(self, value: str | Path) -> bool:
        return Path(value).suffix.lower() in self.source_extensions

    def _source_candidates(self, requested: Path) -> list[Path]:
        candidates = [requested]
        if requested.suffix == "":
            for extension in self.source_extensions:
                candidates.extend(
                    [requested.with_suffix(extension), requested / f"index{extension}"]
                )
        elif requested.suffix.lower() not in self.source_extensions:
            candidates.extend(
                requested.with_suffix(extension) for extension in self.source_extensions
            )
        return candidates
    
    def close(self) -> None:
        """Release an optional development worker pool deterministically."""
        pool, self._pool = self._pool, None
        self._pool_key = None
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def get_stats(self) -> Dict[str, Any]:
        """Get build statistics."""
        return self.stats
    
    def clean(self) -> None:
        """Clean the build directory."""
        if self.out_dir and self.out_dir.exists():
            import shutil
            shutil.rmtree(self.out_dir)
