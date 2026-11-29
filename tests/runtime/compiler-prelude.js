/* Generated from teloce.compiler.generator.SAFE_EXPRESSION_RUNTIME and SHARED_DOM_RUNTIME.
   Regenerate with tests/runtime/test_compiler_prelude.py. Do not edit by hand. */

const __tokenize = source => {
  const tokens = []; let index = 0; const text = String(source || "");
  const operators = ["===", "!==", ">=", "<=", "&&", "||", "??", "==", "!=", "=>", "?."];
  while (index < text.length) {
    const current = text[index];
    if (/\s/.test(current)) { index += 1; continue; }
    if (current === "'" || current === '"') {
      const quote = current; index += 1; let value = "";
      while (index < text.length && text[index] !== quote) {
        if (text[index] === "\\" && index + 1 < text.length) { const next = text[index + 1]; value += ({ n: "\n", r: "\r", t: "\t" }[next] ?? next); index += 2; }
        else { value += text[index]; index += 1; }
      }
      index += 1; tokens.push({ type: "literal", value }); continue;
    }
    const number = text.slice(index).match(/^(?:\d+(?:\.\d*)?|\.\d+)/);
    if (number) { tokens.push({ type: "literal", value: Number(number[0]) }); index += number[0].length; continue; }
    const identifier = text.slice(index).match(/^[A-Za-z_$][\w$]*/);
    if (identifier) { tokens.push({ type: "identifier", value: identifier[0] }); index += identifier[0].length; continue; }
    const operator = operators.find(value => text.startsWith(value, index));
    if (operator) { tokens.push({ type: "operator", value: operator }); index += operator.length; continue; }
    tokens.push({ type: "operator", value: current }); index += 1;
  }
  tokens.push({ type: "eof", value: "" }); return tokens;
};
const __safeEvaluate = (expression, scope) => {
  const tokens = __tokenize(expression); let cursor = 0;
  const blocked = new Set(["__proto__", "prototype", "constructor", "caller", "callee", "arguments"]);
  const safeProperty = property => property != null && !blocked.has(String(property));
  const peek = () => tokens[cursor]; const take = value => { if (!value || peek().value === value) return tokens[cursor++]; return null; };
  const lookup = name => {
    if (name === "true") return true; if (name === "false") return false; if (name === "null") return null; if (name === "undefined") return undefined;
    // Null prototype: a plain object would answer `constructor`, `toString`
    // and friends from Object.prototype, exposing the constructor chain.
    const builtins = Object.assign(Object.create(null), { Math, Number, String, Boolean, Array, Object, JSON, Date, parseInt, parseFloat, isNaN });
    if (Object.prototype.hasOwnProperty.call(scope || {}, name)) return scope[name];
    return builtins[name];
  };
  const precedence = { "||": 1, "??": 1, "&&": 2, "==": 3, "!=": 3, "===": 3, "!==": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6 };
  const primary = () => {
    const token = take();
    if (token.type === "literal") return token.value;
    if (token.type === "identifier") return lookup(token.value);
    if (token.value === "(") { const value = expressionParser(0); take(")"); return value; }
    if (token.value === "[") { const values = []; while (peek().value !== "]" && peek().type !== "eof") { values.push(expressionParser(0)); if (!take(",")) break; } take("]"); return values; }
    if (token.value === "{") { const result = {}; while (peek().value !== "}" && peek().type !== "eof") { const key = take(); const name = key.value; if (take(":")) result[name] = expressionParser(0); else result[name] = lookup(name); if (!take(",")) break; } take("}"); return result; }
    return undefined;
  };
  const postfix = () => {
    let value = primary(); let owner = null;
    while (true) {
      if (take(".") || take("?.")) { owner = value; const property = take(); value = value == null || !safeProperty(property?.value) ? undefined : value[property.value]; continue; }
      if (take("[")) { owner = value; const property = expressionParser(0); take("]"); value = value == null || !safeProperty(property) ? undefined : value[property]; continue; }
      if (take("(")) { const args = []; while (peek().value !== ")" && peek().type !== "eof") { args.push(expressionParser(0)); if (!take(",")) break; } take(")"); if (typeof value === "function") value = value.apply(owner || scope, args); owner = null; continue; }
      break;
    }
    return value;
  };
  const unary = () => { if (take("!")) return !unary(); if (take("-")) return -unary(); if (take("+")) return +unary(); if (peek().value === "typeof") { take(); return typeof unary(); } return postfix(); };
  const apply = (operator, left, right) => { if (operator === "||") return left || right; if (operator === "&&") return left && right; if (operator === "??") return left ?? right; if (operator === "===") return left === right; if (operator === "!==") return left !== right; if (operator === "==") return left == right; if (operator === "!=") return left != right; if (operator === "<") return left < right; if (operator === ">") return left > right; if (operator === "<=") return left <= right; if (operator === ">=") return left >= right; if (operator === "+") return left + right; if (operator === "-") return left - right; if (operator === "*") return left * right; if (operator === "/") return left / right; if (operator === "%") return left % right; return left; };
  const expressionParser = minimum => { let left = unary(); while (precedence[peek().value] >= minimum) { const operator = take().value; const right = expressionParser(precedence[operator] + 1); left = apply(operator, left, right); } if (minimum === 0 && take("?")) { const yes = expressionParser(0); take(":"); const no = expressionParser(0); left = left ? yes : no; } return left; };
  return expressionParser(0);
};
const __splitEventStatements = source => { const result = []; let start = 0; let depth = 0; let quote = ""; let escaped = false; const text = String(source).trim(); for (let index = 0; index < text.length; index += 1) { const character = text[index]; if (quote) { if (escaped) escaped = false; else if (character === "\\") escaped = true; else if (character === quote) quote = ""; continue; } if (character === "\"" || character === "'") { quote = character; continue; } if ("([{".includes(character)) depth += 1; else if (")]}".includes(character)) depth -= 1; else if ((character === "," || character === ";") && depth === 0) { result.push(text.slice(start, index).trim()); start = index + 1; } } result.push(text.slice(start).replace(/^\(|\)$/g, "").trim()); return result.filter(Boolean); };
const __setSafePath = (expression, value, scope) => { const path = String(expression).trim().split(".").filter(Boolean); const blocked = new Set(["__proto__", "prototype", "constructor", "caller", "callee", "arguments"]); if (!path.length || path.some(part => blocked.has(part))) return undefined; if (path.length === 1) scope[path[0]] = value; else { let target = scope[path[0]]; for (const part of path.slice(1, -1)) target = target?.[part]; if (target != null) target[path[path.length - 1]] = value; } return value; };
const __runEventExpression = (expression, scope) => { let result; for (const statement of __splitEventStatements(expression)) { const update = statement.match(/^(.+?)\s*(\+\+|--)$/); if (update) { const current = __safeEvaluate(update[1], scope); result = __setSafePath(update[1], Number(current || 0) + (update[2] === "++" ? 1 : -1), scope); continue; } const assignment = statement.match(/^(.+?)\s*(\+=|-=|\*=|\/=|=)\s*(.+)$/); if (assignment) { const current = __safeEvaluate(assignment[1], scope); const next = __safeEvaluate(assignment[3], scope); const value = assignment[2] === "=" ? next : assignment[2] === "+=" ? current + next : assignment[2] === "-=" ? current - next : assignment[2] === "*=" ? current * next : current / next; result = __setSafePath(assignment[1], value, scope); continue; } result = __safeEvaluate(statement, scope); } return result; };


export const __createReactive = (initial, notify) => {
  const cache = new WeakMap();
  const canObserve = value => {
    if (!value || typeof value !== "object") return false;
    if (Array.isArray(value)) return true;
    const prototype = Object.getPrototypeOf(value);
    return prototype === Object.prototype || prototype === null;
  };
  const wrap = (value, rootKey = null) => {
    // Browser host objects (WebSocket, URL, EventTarget, File, etc.) and
    // class instances require their real receiver. Proxying them causes
    // native getters and methods to throw "Illegal invocation".
    if (!canObserve(value)) return value;
    if (cache.has(value)) return cache.get(value);
    const proxy = new Proxy(value, {
      get(object, key, receiver) {
        const result = Reflect.get(object, key, receiver);
        return result && typeof result === "object" ? wrap(result, rootKey ?? String(key)) : result;
      },
      set(object, key, next, receiver) {
        const changed = !Object.is(object[key], next);
        const result = Reflect.set(object, key, next, receiver);
        if (changed) notify(rootKey ?? String(key));
        return result;
      },
      deleteProperty(object, key) {
        const existed = Object.prototype.hasOwnProperty.call(object, key);
        const result = Reflect.deleteProperty(object, key);
        if (existed) notify(rootKey ?? String(key));
        return result;
      },
    });
    cache.set(value, proxy);
    cache.set(proxy, proxy); // Reordered arrays already contain observable rows.
    return proxy;
  };
  return wrap(initial);
};

const __lis = values => {
  const tails = [], previous = new Int32Array(values.length).fill(-1);
  for (let i = 0; i < values.length; i++) {
    if (values[i] < 0) continue;
    let low = 0, high = tails.length;
    while (low < high) { const middle = (low + high) >>> 1; if (values[tails[middle]] < values[i]) low = middle + 1; else high = middle; }
    if (low) previous[i] = tails[low - 1];
    tails[low] = i;
  }
  const stable = new Set();
  for (let i = tails.length ? tails[tails.length - 1] : -1; i >= 0; i = previous[i]) stable.add(i);
  return stable;
};
export const __patch = (target, html, options = {}) => {
  const focused = target.contains?.(document.activeElement) ? document.activeElement : null;
  const selection = focused && typeof focused.selectionStart === "number"
    ? [focused.selectionStart, focused.selectionEnd, focused.selectionDirection] : null;
  const template = options.nodes ? { content: { childNodes: options.nodes } } : document.createElement("template");
  if (!options.nodes) template.innerHTML = html;
  const playEnter = typeof options.playEnter === "function" ? options.playEnter : () => {};
  const playExit = typeof options.playExit === "function" ? options.playExit : () => {};
  const onDispose = typeof options.onDispose === "function" ? options.onDispose : () => {};
  const markManaged = node => {
    if (!node) return node;
    node.__teloceManaged = true;
    if (node.nodeType === 1) {
      node.__teloceManagedAttributes = new Set(Array.from(node.attributes).map(attribute => attribute.name));
      for (const child of Array.from(node.childNodes)) markManaged(child);
    }
    return node;
  };
  const cloneManaged = node => {
    const clone = markManaged(node.cloneNode(true));
    playEnter(clone);
    return clone;
  };
  const disposeNode = node => {
    if (!node) return;
    onDispose(node);
    playExit(node);
    node.__teloceInstance?.unmount?.();
    if (node.__teloceHandlers) for (const record of node.__teloceHandlers.values()) node.removeEventListener(record.actualEvent, record.listener, record.options);
    if (node.__teloceModelListener) node.removeEventListener(node.__teloceModelListener.eventName, node.__teloceModelListener.listener);
    for (const child of Array.from(node.childNodes || [])) disposeNode(child);
  };
  const patchNode = (oldNode, newNode) => {
    if (oldNode === newNode) return oldNode;
    if (!oldNode || oldNode.nodeType !== newNode.nodeType || (oldNode.nodeType === 1 && oldNode.tagName !== newNode.tagName)) return cloneManaged(newNode);
    if (oldNode.nodeType === 3 || oldNode.nodeType === 8) {
      if (oldNode.nodeValue !== newNode.nodeValue) oldNode.nodeValue = newNode.nodeValue;
      return oldNode;
    }
            if (oldNode.hasAttribute("data-teloce-memo") && newNode.hasAttribute("data-teloce-memo") && oldNode.getAttribute("data-teloce-memo") === newNode.getAttribute("data-teloce-memo")) return oldNode;
    const ssrBoundary = oldNode.hasAttribute("data-teloce-ssr-boundary");
    const managedAttributes = oldNode.__teloceManagedAttributes || new Set();
    for (const attr of Array.from(oldNode.attributes)) if (managedAttributes.has(attr.name) && !newNode.hasAttribute(attr.name) && !newNode.hasAttribute("data-teloce-resolved-" + attr.name)) oldNode.removeAttribute(attr.name);
    for (const attr of Array.from(newNode.attributes)) if (oldNode.getAttribute(attr.name) !== attr.value) oldNode.setAttribute(attr.name, attr.value);
    oldNode.__teloceManagedAttributes = new Set(Array.from(newNode.attributes).map(attribute => attribute.name));
    if (oldNode.__teloceInstance || ssrBoundary) {
      // A mounted component owns its rendered subtree. Preserve that subtree
      // and retain the new declarative host as the next props/slots source.
      if (ssrBoundary) oldNode.setAttribute("data-teloce-ssr-boundary", "1");
      oldNode.__telocePendingPropsSource = newNode.cloneNode(true);
      return oldNode;
    }
    if (oldNode.hasAttribute("data-teloce-data-table")) {
      // The table helper owns the host's generated table/controls. Its
      // reactive configuration is refreshed by the directive binder below.
      return oldNode;
    }
    if (oldNode.hasAttribute("data-teloce-preserve")) {
      // Imperative integrations such as Monaco, CodeMirror, maps, and canvas
      // widgets own their child DOM. Reconciliation must update the host
      // attributes but never replace the integration's internal nodes.
      return oldNode;
    }
    patchChildren(oldNode, newNode);
    return oldNode;
  };
  const patchChildren = (parent, templateParent, region = false) => {
    const children = Array.from(parent.childNodes);
    const old = region && options.start && options.end
      ? children.slice(children.indexOf(options.start) + 1, children.indexOf(options.end))
      : children;
    // Mark server-rendered/pre-existing nodes on first hydration so they are
    // reconciled and disposed exactly like client-created nodes. Without
    // this, an SSR host containing HTML before mount would receive a second
    // copy of the component tree.
    for (const node of old) if (!node.__teloceManaged) markManaged(node);
    const next = Array.from(templateParent.childNodes);
    const managed = old.filter(node => node.__teloceManaged);
    const keyed = new Map();
    const unkeyed = [];
    const positions = new Map(managed.map((node, index) => [node, index]));
    for (const node of managed) {
      const key = node.nodeType === 1 ? node.getAttribute('data-teloce-key') : null;
      if (key != null) {
        if (keyed.has(key)) throw new Error(`Duplicate keyed loop value: ${key}`);
        keyed.set(key, node);
      } else unkeyed.push(node);
    }
    const used = new Set(), nextKeys = new Set(), nodes = [], indices = [];
    let cursor = 0;
    for (const newNode of next) {
      const key = newNode.nodeType === 1 ? newNode.getAttribute('data-teloce-key') : null;
      if (key != null && nextKeys.has(key)) throw new Error(`Duplicate keyed loop value: ${key}`);
      if (key != null) nextKeys.add(key);
      const oldNode = key != null ? keyed.get(key) : unkeyed[cursor++];
      if (oldNode) used.add(oldNode);
      const result = oldNode ? patchNode(oldNode, newNode) : cloneManaged(newNode);
      if (oldNode && result !== oldNode) { disposeNode(oldNode); oldNode.remove(); }
      nodes.push(result);
      indices.push(result === oldNode ? positions.get(oldNode) : -1);
    }
    for (const oldNode of managed) if (!used.has(oldNode) && oldNode.parentNode === parent) { disposeNode(oldNode); oldNode.remove(); }
    const stable = __lis(indices);
    let anchor = region ? options.end : null;
    for (let i = nodes.length - 1; i >= 0; i--) {
      if (indices[i] < 0 || !stable.has(i)) parent.insertBefore(nodes[i], anchor);
      anchor = nodes[i];
    }
    if (region && options.onNodes) options.onNodes(nodes);
  };
  patchChildren(target, template.content, Boolean(options.start && options.end));
  if (focused?.isConnected && document.activeElement !== focused) {
    focused.focus({ preventScroll: true });
    if (selection) focused.setSelectionRange(...selection);
  }
};
