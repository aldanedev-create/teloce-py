/**
 * Teloce secure browser helpers.
 *
 * These helpers reduce common client-side security mistakes. They are not a
 * replacement for backend authorization, a secure deployment or a Content
 * Security Policy. Keep this module dependency-free: generated projects import
 * it directly from the shared runtime.
 * @module
 */
/** @import {DynamicValue, DynamicRecord} from './contracts.js' */

/** @typedef {Record<string, DynamicValue>} SanitizeOptions */
/** @typedef {{allowedProtocols?: string[], allowRelative?: boolean,
 *   allowProtocolRelative?: boolean, allowData?: boolean,
 *   allowDataImages?: boolean, allowedOrigins?: string[], base?: string}} UrlOptions */
/** @typedef {{allowedOrigins?: string[], allowedDestinations?: string[],
 *   fallback?: string, base?: string}} RedirectOptions */
/** @typedef {{toString(): string, readonly reason: string}} TrustedHtml */

const TRUSTED_HTML = Symbol.for("teloce.trustedHtml");
const BLOCKED_KEYS = new Set(["__proto__", "prototype", "constructor", "caller", "callee", "arguments"]);

/** @type {Record<string, string>} */
const HTML_ESCAPES = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
  "`": "&#96;",
};

const URL_ATTRIBUTES = new Set([
  "href", "src", "action", "formaction", "xlink:href", "poster",
  "background", "cite", "data", "srcset",
]);

const DANGEROUS_TAGS = new Set([
  "script", "style", "iframe", "frame", "frameset", "object", "embed",
  "link", "meta", "base", "form", "input", "button", "textarea", "select",
  "option", "optgroup", "template", "noscript", "math", "foreignobject",
  "animate", "animatemotion", "animatetransform", "set", "use", "audio",
  "video", "source", "track", "canvas", "marquee", "portal",
]);

const DEFAULT_ALLOWED_TAGS = new Set([
  "a", "abbr", "b", "blockquote", "br", "caption", "cite", "code", "col",
  "colgroup", "dd", "del", "details", "div", "dl", "dt", "em", "figcaption",
  "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "ins",
  "kbd", "li", "mark", "ol", "p", "pre", "q", "s", "samp", "small", "span",
  "strong", "sub", "summary", "sup", "table", "tbody", "td", "tfoot", "th",
  "thead", "time", "tr", "u", "ul", "var", "wbr",
  // A small, passive SVG subset keeps trusted inline icons working without
  // allowing script, foreignObject or animation elements.
  "svg", "path", "circle", "rect", "line", "polyline", "polygon", "g",
  "text", "tspan",
]);

const DEFAULT_ALLOWED_ATTRIBUTES = new Set([
  "alt", "class", "colspan", "height", "href", "id", "rel", "role",
  "rowspan", "src", "srcset", "target", "title", "width", "xlink:href",
  // Passive SVG presentation attributes.
  "viewbox", "fill", "stroke", "stroke-width", "d", "cx", "cy", "r", "x",
  "y", "points", "rx", "ry", "transform", "xmlns", "aria-hidden",
]);

/**
 * Escape text for an HTML text context. Do not use for JavaScript, CSS or
 * URL values.
 * @param {DynamicValue} value
 * @returns {string}
 */
export const escapeHtml = value => String(value ?? "").replace(/[&<>"'`]/g, character => HTML_ESCAPES[character] || character);

/**
 * Escape text for a quoted HTML attribute value.
 * @param {DynamicValue} value
 * @returns {string}
 */
export const escapeAttribute = value => escapeHtml(value);

/**
 * Decode the small set of HTML entities that can hide a URL scheme.
 * @param {string} value
 * @returns {string}
 */
const decodeSchemeEntities = value => {
  let text = String(value);
  for (let pass = 0; pass < 2; pass += 1) {
    text = text.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(colon|tab|newline|amp));?/gi, (match, hex, decimal, named) => {
      if (hex) { const code = Number.parseInt(hex, 16); return Number.isFinite(code) && code <= 0x10ffff ? String.fromCodePoint(code) : match; }
      if (decimal) { const code = Number.parseInt(decimal, 10); return Number.isFinite(code) && code <= 0x10ffff ? String.fromCodePoint(code) : match; }
      const lower = String(named || "").toLowerCase();
      if (lower === "colon") return ":";
      if (lower === "tab") return "\t";
      if (lower === "newline") return "\n";
      if (lower === "amp") return "&";
      return match;
    });
  }
  return text;
};

/** @param {string} value @returns {boolean} */
const hasUnsafeControl = value => /[\u0000-\u001f\u007f]/.test(value);

/** @param {string} value @returns {string | null} */
const schemeOf = value => {
  const colon = value.indexOf(":");
  if (colon < 0) return null;
  const slash = value.search(/[/?#]/);
  if (slash >= 0 && slash < colon) return null;
  const candidate = value.slice(0, colon);
  if (!/^[A-Za-z][A-Za-z0-9+.-]*$/.test(candidate)) return "";
  return candidate.toLowerCase() + ":";
};

/** @param {string} value @returns {boolean} */
const isProtocolRelative = value => value.startsWith("//") || value.startsWith("/\\") || value.startsWith("\\\\");

/** @param {string} value @returns {boolean} */
const isSafeDataImage = value => /^data:image\/(?:png|jpe?g|gif|webp|avif);base64,[a-z0-9+/=\s]+$/i.test(value);

/** @param {UrlOptions} options @returns {Set<string>} */
const allowedProtocolsOf = options => new Set(
  (Array.isArray(options.allowedProtocols) ? options.allowedProtocols : ["http:", "https:", "mailto:", "tel:"])
    .map(item => String(item).toLowerCase())
    .map(item => (item.endsWith(":") ? item : `${item}:`)),
);

/**
 * Validate and normalize a URL before it is placed in an href/src/action
 * attribute. Returns an empty string for values that are not safe.
 * @param {DynamicValue} input
 * @param {UrlOptions} [options]
 * @returns {string}
 */
export const safeUrl = (input, options = {}) => {
  if (input === null || input === undefined) return "";
  let value = decodeSchemeEntities(String(input)).trim();
  if (!value || hasUnsafeControl(value) || value.includes("\\")) return "";
  if (isProtocolRelative(value)) {
    if (!options.allowProtocolRelative) return "";
    const base = options.base || (typeof location !== "undefined" ? location.href : undefined);
    if (!base) return "";
    try {
      const resolved = new URL(value, base);
      if (!["http:", "https:"].includes(resolved.protocol)) return "";
      const origins = options.allowedOrigins;
      if (Array.isArray(origins) && origins.length && !origins.includes(resolved.origin)) return "";
      return value;
    } catch { return ""; }
  }
  const scheme = schemeOf(value);
  if (scheme === "") return "";
  if (scheme) {
    const protocols = allowedProtocolsOf(options);
    if (scheme === "data:") {
      if (options.allowData) return value;
      if (options.allowDataImages && isSafeDataImage(value)) return value;
      return "";
    }
    if (!protocols.has(scheme)) return "";
    if (scheme === "http:" || scheme === "https:") {
      const origins = options.allowedOrigins;
      if (Array.isArray(origins) && origins.length) {
        const base = options.base || (typeof location !== "undefined" ? location.href : undefined);
        try {
          const resolved = new URL(value, base);
          const allowed = new Set(origins.map(origin => String(origin).toLowerCase()));
          if (base) {
            try { allowed.add(new URL(base).origin.toLowerCase()); } catch { /* ignore invalid base */ }
          }
          if (!allowed.has(resolved.origin.toLowerCase())) return "";
        } catch { return ""; }
      }
    }
    return value;
  }
  if (options.allowRelative === false) return "";
  return value;
};

/**
 * Validate a redirect target. Relative same-origin paths and explicitly
 * allowed origins are accepted; everything else falls back safely.
 * @param {DynamicValue} input
 * @param {RedirectOptions} [options]
 * @returns {string}
 */
export const safeRedirect = (input, options = {}) => {
  const fallback = typeof options.fallback === "string" ? options.fallback : "/";
  if (input === null || input === undefined) return fallback;
  const value = decodeSchemeEntities(String(input)).trim();
  if (!value || hasUnsafeControl(value) || value.includes("\\")) return fallback;
  if (Array.isArray(options.allowedDestinations) && options.allowedDestinations.includes(value)) return value;
  if (isProtocolRelative(value)) return fallback;
  const scheme = schemeOf(value);
  if (scheme === "") return fallback;
  if (!scheme) {
    if (value.startsWith("/") || !value.includes(":")) return value;
    return fallback;
  }
  if (scheme !== "http:" && scheme !== "https:") return fallback;
  const base = options.base || (typeof location !== "undefined" ? location.href : undefined);
  try {
    const resolved = new URL(value, base);
    if (!["http:", "https:"].includes(resolved.protocol)) return fallback;
    let sameOrigin = false;
    if (base) {
      try { sameOrigin = resolved.origin === new URL(base).origin; } catch { sameOrigin = false; }
    }
    if (sameOrigin) return resolved.pathname + resolved.search + resolved.hash;
    const origins = new Set((options.allowedOrigins || []).map(origin => String(origin).toLowerCase()));
    if (origins.has(resolved.origin.toLowerCase())) return resolved.href;
    return fallback;
  } catch { return fallback; }
};

/**
 * Mark developer-reviewed HTML as trusted. A non-empty reason is mandatory and
 * is retained for audits. This never makes untrusted input safe.
 * @param {DynamicValue} html
 * @param {string} reason
 * @returns {TrustedHtml}
 */
export const trusted = (html, reason) => {
  if (typeof reason !== "string" || !reason.trim()) {
    throw new TypeError("trusted() requires a non-empty reason explaining why the HTML is safe");
  }
  const value = new String(String(html ?? ""));
  Object.defineProperty(value, TRUSTED_HTML, { value: true, enumerable: false });
  Object.defineProperty(value, "reason", { value: reason.trim(), enumerable: false });
  return /** @type {TrustedHtml} */ (/** @type {unknown} */ (value));
};

/**
 * Return whether a value was created by trusted().
 * @param {DynamicValue} value
 * @returns {boolean}
 */
export const isTrustedHtml = value => Boolean(value && typeof value === "object" && /** @type {DynamicRecord} */ (value)[TRUSTED_HTML]);

/** @param {DynamicRecord} node @param {string} token */
const addRelToken = (node, token) => {
  const current = String(node.getAttribute("rel") || "").split(/\s+/).filter(Boolean);
  if (!current.some(item => item.toLowerCase() === token)) current.push(token);
  node.setAttribute("rel", current.join(" "));
};

/** @param {DynamicRecord} node @param {string} name */
const removeAttribute = (node, name) => {
  if (typeof node.removeAttribute === "function") node.removeAttribute(name);
};

/**
 * @param {Element} node
 * @param {string} tag
 * @param {Set<string>} allowedAttributes
 * @param {SanitizeOptions} options
 */
const cleanAttributes = (node, tag, allowedAttributes, options) => {
  const record = /** @type {DynamicRecord} */ (node);
  for (const attribute of Array.from(node.attributes)) {
    const name = attribute.name.toLowerCase();
    if (name.startsWith("on") || name === "srcdoc" || name === "formaction") {
      removeAttribute(record, attribute.name);
      continue;
    }
    const allowed = allowedAttributes.has(name) || name.startsWith("aria-") || name.startsWith("data-")
      || (name === "style" && Boolean(options.allowStyle));
    if (!allowed) {
      removeAttribute(record, attribute.name);
      continue;
    }
    if (name === "style") {
      const css = attribute.value;
      if (!options.allowStyle || /(?:url\s*\(|expression\s*\(|@import|javascript:|vbscript:|behavior\s*:)/i.test(css)) {
        removeAttribute(record, attribute.name);
      }
      continue;
    }
    if (name === "target") {
      const target = attribute.value.trim().toLowerCase();
      if (!["_self", "_blank", "_parent", "_top"].includes(target)) {
        removeAttribute(record, attribute.name);
        continue;
      }
      if (target === "_blank") {
        addRelToken(record, "noopener");
        addRelToken(record, "noreferrer");
      }
      continue;
    }
    if (name === "srcset") {
      const candidates = attribute.value.split(",").map(item => item.trim()).filter(Boolean);
      const safe = candidates.length > 0 && candidates.every(candidate => {
        const url = candidate.split(/\s+/)[0];
        const checked = safeUrl(url, { allowDataImages: Boolean(options.allowDataImages), allowProtocolRelative: false });
        return checked !== "";
      });
      if (!safe) removeAttribute(record, attribute.name);
      continue;
    }
    if (URL_ATTRIBUTES.has(name)) {
      const allowDataImages = tag === "img" && Boolean(options.allowDataImages);
      const checked = safeUrl(attribute.value, { allowDataImages, allowProtocolRelative: false });
      if (checked === "" && String(attribute.value).trim() !== "") {
        removeAttribute(record, attribute.name);
      } else if (checked === "") {
        removeAttribute(record, attribute.name);
      }
    }
  }
};

/**
 * Sanitize untrusted HTML with a conservative element and attribute allowlist.
 * @param {DynamicValue} input
 * @param {SanitizeOptions} [options]
 * @returns {string}
 */
export const sanitize = (input, options = {}) => {
  const source = String(input ?? "");
  if (!source) return "";
  if (typeof document === "undefined") return escapeHtml(source);
  const allowedTags = new Set(Array.isArray(options.allowedTags) ? options.allowedTags.map(String) : DEFAULT_ALLOWED_TAGS);
  const allowedAttributes = new Set(Array.isArray(options.allowedAttributes) ? options.allowedAttributes.map(String) : DEFAULT_ALLOWED_ATTRIBUTES);
  const template = document.createElement("template");
  template.innerHTML = source;

  /** @param {Node} parent */
  const clean = parent => {
    for (const child of Array.from(parent.childNodes)) {
      if (child.nodeType === 8) { child.remove(); continue; }
      if (child.nodeType !== 1) continue;
      const element = /** @type {Element} */ (child);
      const tag = element.tagName.toLowerCase();
      if (DANGEROUS_TAGS.has(tag)) { element.remove(); continue; }
      if (!allowedTags.has(tag)) {
        clean(element);
        element.replaceWith(...Array.from(element.childNodes));
        continue;
      }
      clean(element);
      cleanAttributes(element, tag, allowedAttributes, options);
    }
  };
  clean(template.content);
  return template.innerHTML;
};

/** @param {DynamicValue} path @returns {string[]} */
const pathParts = path => (Array.isArray(path) ? path.map(String) : String(path ?? "").split(".").filter(Boolean));

/** @param {string} key @returns {boolean} */
const unsafeKey = key => !key || BLOCKED_KEYS.has(String(key));

/**
 * Read an own property along a dotted path without traversing prototypes.
 * @param {DynamicValue} target
 * @param {DynamicValue} path
 * @param {DynamicValue} [fallback]
 * @returns {DynamicValue}
 */
export const safeGet = (target, path, fallback = undefined) => {
  let current = target;
  for (const key of pathParts(path)) {
    if (unsafeKey(key) || current === null || current === undefined) return fallback;
    if ((typeof current !== "object" && typeof current !== "function") || !Object.prototype.hasOwnProperty.call(current, key)) return fallback;
    current = /** @type {DynamicRecord} */ (current)[key];
  }
  return current === undefined ? fallback : current;
};

/**
 * Write an own property along a dotted path. Dangerous keys are rejected.
 * @param {DynamicValue} target
 * @param {DynamicValue} path
 * @param {DynamicValue} value
 * @returns {boolean}
 */
export const safeSet = (target, path, value) => {
  if (!target || (typeof target !== "object" && typeof target !== "function")) return false;
  const parts = pathParts(path);
  if (!parts.length || parts.some(unsafeKey)) return false;
  try {
    let current = /** @type {DynamicRecord} */ (target);
    for (let index = 0; index < parts.length - 1; index += 1) {
      const key = parts[index];
      if (!Object.prototype.hasOwnProperty.call(current, key)) {
        Object.defineProperty(current, key, { value: {}, writable: true, enumerable: true, configurable: true });
      }
      const next = current[key];
      if (!next || (typeof next !== "object" && typeof next !== "function")) return false;
      current = /** @type {DynamicRecord} */ (next);
    }
    const last = parts[parts.length - 1];
    if (Array.isArray(current) && /^\d+$/.test(last)) {
      current[Number(last)] = value;
      return true;
    }
    Object.defineProperty(current, last, { value, writable: true, enumerable: true, configurable: true });
    return true;
  } catch { return false; }
};

/** @param {DynamicValue} origin @returns {string} */
const requireOrigin = origin => {
  if (typeof origin !== "string" || !origin.trim() || origin === "*" || origin === "null") {
    throw new TypeError("An explicit target origin is required (wildcards are not allowed)");
  }
  return origin.trim();
};

/**
 * Post a message with an explicit target origin. Wildcard targets are rejected.
 * @param {DynamicValue} target
 * @param {DynamicValue} message
 * @param {{targetOrigin?: string, transfer?: Transferable[]}} options
 * @returns {boolean}
 */
export const postMessage = (target, message, options = {}) => {
  const targetOrigin = requireOrigin(options.targetOrigin);
  if (!target || typeof target.postMessage !== "function") {
    throw new TypeError("postMessage target must provide postMessage()");
  }
  const transfer = Array.isArray(options.transfer) ? options.transfer : undefined;
  if (transfer) target.postMessage(message, targetOrigin, transfer);
  else target.postMessage(message, targetOrigin);
  return true;
};

/**
 * Listen for messages from explicitly allowed origins.
 * @param {DynamicValue} target
 * @param {(event: MessageEvent) => void} handler
 * @param {{allowedOrigins?: string[], source?: DynamicValue}} options
 * @returns {() => void}
 */
export const onMessage = (target, handler, options = {}) => {
  if (!target || typeof target.addEventListener !== "function") {
    throw new TypeError("onMessage target must provide addEventListener()");
  }
  if (typeof handler !== "function") throw new TypeError("onMessage requires a handler function");
  const allowed = Array.isArray(options.allowedOrigins) ? options.allowedOrigins.map(requireOrigin) : [];
  if (!allowed.length) throw new TypeError("onMessage requires an explicit allowedOrigins list");
  const origins = new Set(allowed);
  /** @param {MessageEvent} event */
  const listener = event => {
    if (!origins.has(event.origin)) return;
    if (options.source && event.source !== options.source) return;
    handler(event);
  };
  target.addEventListener("message", listener);
  return () => target.removeEventListener("message", listener);
};

/** @type {Map<string, string>} */
const tokenMap = new Map();

/**
 * In-memory credential storage. Tokens are lost on reload and are still
 * reachable by same-page scripts, so this reduces persistence risk but does
 * not make XSS harmless. Prefer an HttpOnly, Secure, SameSite session cookie.
 */
export const tokenStore = Object.freeze({
  /** @param {string} name @param {string} token @returns {boolean} */
  set(name, token) {
    if (typeof name !== "string" || !name.trim()) throw new TypeError("tokenStore.set requires a name");
    if (typeof token !== "string" || !token) throw new TypeError("tokenStore.set requires a non-empty string token");
    tokenMap.set(name, token);
    return true;
  },
  /** @param {string} name @returns {string | null} */
  get(name) {
    return tokenMap.has(name) ? /** @type {string} */ (tokenMap.get(name)) : null;
  },
  /** @param {string} name @returns {boolean} */
  has(name) {
    return tokenMap.has(name);
  },
  /** @param {string} name @returns {boolean} */
  remove(name) {
    return tokenMap.delete(name);
  },
  clear() {
    tokenMap.clear();
  },
  /** @returns {number} */
  get size() {
    return tokenMap.size;
  },
});
