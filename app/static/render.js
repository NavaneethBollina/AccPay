// A very small page engine. screens.html holds the markup; {{ name }} is filled in from the values the app works out.
//   <template data-if="x"> shows its content when x is true.   <template data-for="list" data-as="row"> repeats it.
// Every change draws the page again and then updates only what is different, so typing and focus are never lost.
const HOLE = /\{\{\s*([\w.$]+)\s*\}\}/g;
const WHOLE = /^\{\{\s*([\w.$]+)\s*\}\}$/;
const plans = new WeakMap();

function look(path, scope) {
  let v = scope;
  for (const key of path) { if (v === undefined || v === null) return undefined; v = v[key]; }
  return v;
}
const paths = new Map();
const value = (name, scope) => { if (!paths.has(name)) paths.set(name, name.split('.')); return look(paths.get(name), scope); };
const text = (v) => (v === undefined || v === null || v === false ? '' : String(v));
const fill = (t, scope) => t.replace(HOLE, (_, name) => text(value(name, scope)));

function planOf(node) {
  if (plans.has(node)) return plans.get(node);
  const plan = { fixed: [], live: [] };
  for (const a of node.attributes) {
    const whole = a.value.match(WHOLE);
    if (whole) plan.live.push([a.name, whole[1]]);
    else if (a.value.includes('{{')) plan.live.push([a.name, null, a.value]);
    else plan.fixed.push([a.name, a.value]);
  }
  plans.set(node, plan);
  return plan;
}

function build(node, scope, out) {
  if (node.nodeType === Node.TEXT_NODE) {
    out.push(document.createTextNode(node.data.includes('{{') ? fill(node.data, scope) : node.data));
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return;
  if (node.localName === 'template') {
    const { if: when, for: list, as } = node.dataset;
    if (list) for (const item of value(list, scope) || []) { const inner = Object.create(scope); inner[as] = item; node.content.childNodes.forEach((n) => build(n, inner, out)); }
    else if (value(when, scope)) node.content.childNodes.forEach((n) => build(n, scope, out));
    return;
  }
  const el = document.createElementNS(node.namespaceURI, node.localName), plan = planOf(node);
  for (const [name, v] of plan.fixed) el.setAttribute(name, v);
  for (const [name, path, mixed] of plan.live) {
    const v = path ? value(path, scope) : fill(mixed, scope);
    if (name.startsWith('on')) { if (v) (el.handlers ||= {})[name === 'onchange' && el.localName === 'input' && el.type !== 'file' ? 'oninput' : name] = v; }
    else if (name === 'value') el.wanted = text(v);
    else if (v !== undefined && v !== null) el.setAttribute(name, String(v));
  }
  const kids = [];
  node.childNodes.forEach((n) => build(n, scope, kids));
  el.append(...kids);
  out.push(el);
}

function settle(el) {
  if (el.handlers) Object.assign(el, el.handlers);
  if (el.wanted !== undefined && el.value !== el.wanted) el.value = el.wanted;
}
function finish(el) { if (el.nodeType !== Node.ELEMENT_NODE) return; el.childNodes.forEach(finish); settle(el); }

function update(old, now) {
  if (old.nodeType !== now.nodeType || old.nodeName !== now.nodeName || old.type !== now.type) { finish(now); old.replaceWith(now); return; }
  if (old.nodeType === Node.TEXT_NODE) { if (old.data !== now.data) old.data = now.data; return; }
  if (old.nodeType !== Node.ELEMENT_NODE) return;
  for (const a of now.attributes) if (old.getAttribute(a.name) !== a.value) old.setAttribute(a.name, a.value);
  for (const a of [...old.attributes]) if (!now.hasAttribute(a.name)) old.removeAttribute(a.name);
  for (const name of Object.keys(old.handlers || {})) if (!now.handlers || !(name in now.handlers)) old[name] = null;
  old.handlers = now.handlers; old.wanted = now.wanted;
  children(old, now); settle(old);
}
function children(old, now) {
  const a = [...old.childNodes], b = [...now.childNodes];
  b.forEach((n, k) => { if (a[k]) update(a[k], n); else { finish(n); old.append(n); } });
  a.slice(b.length).forEach((n) => n.remove());
}

export function render(root, screen, values) {
  const kids = [], box = document.createElement('div');
  screen.content.childNodes.forEach((n) => build(n, values, kids));
  box.append(...kids);
  children(root, box);
}
