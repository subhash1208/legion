"""Fixed page script for `solis browser check`. The steps file never adds code: its text only arrives as JSON arguments."""

# One function, chosen by op. Returns a plain object: { missing: true } when the element is not there yet,
# { retry: why } while it is hidden, covered, disabled or moving, { error: why } when the step cannot be done.
ACT_BODY = r"""function (op, arg, extra) {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const label = (e) => norm(e.innerText || e.value || e.getAttribute('aria-label') || e.textContent).slice(0, 60);
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const CLICKABLE = 'button, a, label, input, select, textarea, summary, [role=button], [role=link], [role=tab], [role=checkbox], [role=menuitem]';
  const NON_TEXT = ['checkbox', 'radio', 'file', 'button', 'submit', 'reset', 'image'];
  const TEXT_SKIP = ['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'CANVAS', 'VIDEO', 'AUDIO', 'IFRAME', 'OBJECT', 'TEXTAREA'];
  const memo = new Map();
  const box = (e) => {  // no room for it, by itself or an ancestor; each element is looked at once per call
    if (!e || e.nodeType !== 1) return false;
    if (memo.has(e)) return memo.get(e);
    const s = getComputedStyle(e);
    const par = e.parentElement;
    const inClosed = !!par && par.tagName === 'DETAILS' && !par.open && e.tagName !== 'SUMMARY';  // only the summary of a closed details shows
    const v = s.display === 'none' || Number(s.opacity) === 0 || inClosed || e.getAttribute('hidden') === 'until-found'
      || (s.display !== 'contents' && typeof e.checkVisibility === 'function' && !e.checkVisibility())
      || box(par);
    memo.set(e, v);
    return v;
  };
  const hid = (e) => {  // visibility is inherited by the computed style, so only the element's own value is read here
    if (!e || e.nodeType !== 1) return false;
    const vis = getComputedStyle(e).visibility;
    return vis === 'hidden' || vis === 'collapse' || box(e);
  };
  const blockMemo = new Map();
  const blockOf = (e) => {  // the nearest element that starts a new line; inline neighbours share one
    if (!e) return null;
    if (blockMemo.has(e)) return blockMemo.get(e);
    const v = ['inline', 'inline-block', 'inline-flex', 'inline-grid', 'inline-table', 'contents'].includes(getComputedStyle(e).display)
      ? blockOf(e.parentElement) : e;
    blockMemo.set(e, v);
    return v;
  };
  const shown = () => {  // the text a person can read: no hidden parts, a space only where a line or cell changes
    const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    const parts = [];
    let prev = undefined;
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n.nodeType === 1) {
        if (n.tagName === 'BR') { parts.push(' '); prev = null; }
        continue;
      }
      const p = n.parentElement;
      if (!p || TEXT_SKIP.includes(p.tagName) || (p.tagName === 'DETAILS' && !p.open)) continue;
      if (p.tagName === 'OPTION') {
        if (!p.selected || !p.parentElement || hid(p.parentElement)) continue;
      } else if (hid(p)) {
        continue;
      }
      const block = blockOf(p);
      if (prev && block !== prev) parts.push(' ');
      parts.push(n.nodeValue);
      prev = block;
    }
    return norm(parts.join(''));
  };
  const field = (e) => (e.tagName === 'LABEL' && e.control ? e.control : e);  // a label's field takes the action
  const rank = (e) => (['BUTTON', 'A'].includes(e.tagName) || ['button', 'link'].includes(e.getAttribute('role')) ? 0 : 1);
  const find = (sel) => {
    if (!sel.startsWith('text=')) { const e = document.querySelector(sel); return e ? { el: e } : { missing: true }; }
    const want = norm(sel.slice(5)).toLowerCase();
    const all = [...document.querySelectorAll(CLICKABLE)];
    const exact = all.filter((e) => label(e).toLowerCase() === want).sort((a, b) => rank(a) - rank(b));
    if (exact.length) return { el: field(exact.find((e) => seen(e) && !hid(e)) || exact.find(seen) || exact[0]) };
    const near0 = all.filter((e) => label(e).toLowerCase().includes(want) && seen(e) && !hid(e));
    const near = near0.filter((e) => !near0.some((o) => o !== e && e.contains(o)));  // a link around a button counts as one: the inner one
    if (near.length === 0) return { missing: true };
    if (near.length > 1) return { ambiguous: near.slice(0, 5).map((e) => label(e)) };
    return { el: field(near[0]) };
  };
  const fire = (el) => {
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  };
  try {
    if (op === 'text') {
      return { title: document.title, text: shown(),
               media: [...document.querySelectorAll('img, svg, canvas, video')].filter(seen).length };
    }
    if (op === 'audit') {
      const root = document.documentElement;
      const sideways = root.scrollWidth > root.clientWidth + 1;
      const cut = [...document.querySelectorAll('button, a[href], input[type=button], input[type=submit], [role=button]')]
        .filter((e) => { const r = e.getBoundingClientRect();  // parked fully right of a page that does not scroll: a closed menu
                         return seen(e) && !hid(e) && r.right > 0 && (r.left < -0.5 || r.right > root.clientWidth + 0.5)
                           && !(!sideways && r.left >= root.clientWidth); })
        .map((e) => label(e) || e.tagName.toLowerCase());
      return { sideways, cut: cut.slice(0, 20), width: root.clientWidth };
    }
    if (op === 'storage') { localStorage.setItem(arg, extra); return { ok: true }; }
    if (op === 'storage_dump') { return { data: __STORE_HASH__ }; }  // length and hash of all saved data: no values leave the page
    const found = find(arg);
    if (found.missing) return { missing: true };
    if (found.ambiguous) return { error: 'more than one match; write the exact text, such as: ' + found.ambiguous.map((s) => JSON.stringify(s)).join(', ') };
    const el = found.el;
    if (op === 'mark') {
      el.setAttribute('data-solis-outline', el.style.outline);
      el.style.outline = '3px solid #d93025';
      return { ok: true };
    }
    if (op === 'unmark') {
      el.style.outline = el.getAttribute('data-solis-outline') || '';
      el.removeAttribute('data-solis-outline');
      return { ok: true };
    }
    if (op === 'value') {
      if (el.type === 'checkbox' || el.type === 'radio') return { value: el.checked ? 'checked' : 'unchecked' };
      return { value: el.value === undefined ? '' : String(el.value) };
    }
    if (el.matches(':disabled')) return { retry: 'it is disabled' };
    if (op === 'locate') {
      let target = el;  // a box hidden under its own label is clicked through the label
      if (el.matches('input[type=checkbox], input[type=radio]') && (hid(el) || el.getBoundingClientRect().width === 0)
          && el.labels && el.labels.length) target = el.labels[0];
      target.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
      const r = target.getBoundingClientRect();
      if (r.width === 0 || r.height === 0 || hid(target)) return { retry: 'it is hidden' };
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      const top = document.elementFromPoint(x, y);
      const own = top && (top === target || target.contains(top) || el.contains(top) || (top.closest('label') || {}).control === el);
      if (!own) return { retry: 'another element covers it' };
      return { x, y };
    }
    if (op === 'fill') {
      if (el.tagName === 'BUTTON' || (el.tagName === 'INPUT' && NON_TEXT.includes(el.type))) return { error: 'use click for this' };
      if (!['INPUT', 'TEXTAREA'].includes(el.tagName)) return { error: 'it is not a text field' };
      if (el.readOnly) return { error: 'it is read-only' };
      el.focus();
      const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, extra);
      fire(el);
      if (extra && el.value === '') return { error: 'the field did not take this value (dates are written 2026-12-31)' };
      return { ok: true };
    }
    if (op === 'choose') {
      if (el.tagName !== 'SELECT') return { error: 'it is not a drop-down list' };
      const opt = [...el.options].find((o) => o.value === extra || norm(o.text) === extra);
      if (!opt) return { error: 'no option has that value or label' };
      el.value = opt.value;
      fire(el);
      return { ok: true };
    }
    return { error: 'unknown page step' };
  } catch (err) {
    return { error: 'the page script failed' };
  }
}"""

# The saved data as "<origin> <length>:<hash>": a djb2 hash of every key and value, keys sorted, so two processes agree.
# The page and the start-of-document script share it.
STORE_HASH_JS = r"""(() => {
  const keys = [];
  for (let i = 0; i < localStorage.length; i++) keys.push(localStorage.key(i));
  keys.sort();
  let s = '';
  for (const k of keys) s += k + '\u0000' + localStorage.getItem(k) + '\u0001';
  let x = 5381;
  for (let i = 0; i < s.length; i++) x = (Math.imul(x, 33) ^ s.charCodeAt(i)) >>> 0;
  return location.origin + ' ' + s.length + ':' + x.toString(16);
})()"""
ACT_JS = ACT_BODY.replace('__STORE_HASH__', STORE_HASH_JS)
