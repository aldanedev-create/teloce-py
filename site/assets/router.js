(() => {
  "use strict";

  const listeners = new Set();

  function normalizePath(path) {
    const compact = String(path || "/").replace(/\/+/g, "/");
    if (compact === "/") return "/";
    return compact.replace(/\/+$/, "");
  }

  function current() {
    const hash = window.location.hash.startsWith("#")
      ? window.location.hash.slice(1)
      : "/";
    const queryStart = hash.indexOf("?");
    const path = normalizePath(queryStart < 0 ? hash : hash.slice(0, queryStart));
    const query = new URLSearchParams(queryStart < 0 ? "" : hash.slice(queryStart + 1));
    return { path, query };
  }

  function url(path, query = {}) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        params.set(key, String(value));
      }
    }
    const suffix = params.size ? `?${params.toString()}` : "";
    return `#${normalizePath(path)}${suffix}`;
  }

  function navigate(path, query = {}) {
    const next = url(path, query);
    if (window.location.hash !== next) window.location.hash = next;
  }

  function notify() {
    const route = current();
    for (const listener of listeners) listener(route);
  }

  function subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  window.addEventListener("hashchange", notify);
  window.TeloceSiteRouter = { current, navigate, subscribe, url };
})();
