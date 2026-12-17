"""The language switch (custom component v2), in the footer beside the data credits: a pill
with a small globe and the two languages, each named in itself (English, Español; no flags,
since a language isn't a country). A light thumb slides under the chosen one, and carries its
own dark copy of the labels, so the letters it covers turn dark exactly where it covers them.
The choice is applied before the page reruns, so the whole page comes back in the new language.
"""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st
from touchmap import _relay

from aire.theme import HAIRLINE, MUTED, NIGHT, RAISED, SKY, TEXT

GLOBE = ('<svg class="globe" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/>'
         '<path d="M3 12h18M12 3c2.6 2.5 3.9 5.5 3.9 9s-1.3 6.5-3.9 9c-2.6-2.5-3.9-5.5-3.9-9S9.4 5.5 12 3z"/>'
         '</svg>')

CSS = f"""
:host {{ display: block; }}
/* --w is one option's width, --h its height */
.switch {{ --w: 74px; --h: 30px; position: relative; display: inline-flex; align-items: center;
  padding: 3px; border-radius: 999px; border: 1px solid {HAIRLINE}; background: {RAISED};
  font: 500 13.5px/1 Archivo, -apple-system, BlinkMacSystemFont, sans-serif;
  -webkit-tap-highlight-color: transparent; }}
.globe {{ width: 15px; height: 15px; margin: 0 7px 0 10px; fill: none; stroke: {MUTED};
  stroke-width: 1.5; flex: 0 0 auto; }}
.opts {{ position: relative; display: flex; }}
.thumb {{ position: absolute; z-index: 2; top: 0; left: 0; width: var(--w); height: var(--h);
  overflow: hidden; border-radius: 999px; pointer-events: none; background: {TEXT};
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.28); }}
.thumb, .ink {{ transition: transform 380ms cubic-bezier(0.34, 1.3, 0.5, 1); }}
.thumb {{ transform: translateX(calc(var(--i, 0) * var(--w))); }}
.ink {{ position: absolute; top: 0; left: 0; display: flex;
  transform: translateX(calc(var(--i, 0) * -1 * var(--w))); }}
.ink > span, button {{ box-sizing: border-box; width: var(--w); height: var(--h); display: grid;
  place-items: center; }}
.ink > span {{ color: {NIGHT}; }}
.ink > span > span, button > span {{ transform: translateY(1px); }}  /* optical centre */
.still .thumb, .still .ink {{ transition: none; }}
button {{ all: unset; position: relative; z-index: 1; box-sizing: border-box; width: var(--w);
  height: var(--h); display: grid; place-items: center; border-radius: 999px; cursor: pointer;
  color: {MUTED}; transition: color 160ms; }}
button:hover {{ color: {TEXT}; }}
button[aria-checked="true"] {{ cursor: default; }}
.switch:has(button:focus-visible) {{ outline: 2px solid {SKY}; outline-offset: 2px; }}
@media (prefers-reduced-motion: reduce) {{ .thumb, .ink {{ transition: none; }} }}
"""

JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  if (!data) return;
  // the page says which language it is in: screen readers pronounce it right, and the
  // browser doesn't offer to translate the Spanish page "from English"
  document.documentElement.setAttribute('lang', data.selected);
  const S = parentElement.__lang || (parentElement.__lang = {});
  const codes = data.options.map(o => o.code);

  function show(code) {
    const i = Math.max(codes.indexOf(code), 0);
    S.current = codes[i];
    S.root.style.setProperty('--i', i);
    S.buttons.forEach((b, k) => {
      b.setAttribute('aria-checked', k === i);
      b.tabIndex = k === i ? 0 : -1;
    });
  }

  if (!S.root) {
    const root = S.root = document.createElement('div');
    root.className = 'switch still';
    root.setAttribute('role', 'radiogroup');
    root.setAttribute('aria-label', data.label);
    root.innerHTML = data.globe;
    const opts = root.appendChild(Object.assign(document.createElement('div'), { className: 'opts' }));
    const label = o => `<span>${o.name}</span>`;
    const thumb = opts.appendChild(Object.assign(document.createElement('span'), { className: 'thumb' }));
    const ink = thumb.appendChild(Object.assign(document.createElement('span'), { className: 'ink' }));
    ink.setAttribute('aria-hidden', 'true');
    data.options.forEach(o => {
      ink.appendChild(Object.assign(document.createElement('span'), { innerHTML: label(o) }));
    });
    const pick = code => {
      if (code === S.current) return;
      show(code);  // the thumb slides now; the page follows when it has rerun
      setTriggerValue('picked', code);
    };
    S.buttons = data.options.map(o => {
      const b = document.createElement('button');
      b.type = 'button';
      b.innerHTML = label(o);
      b.lang = o.code;
      b.setAttribute('role', 'radio');
      b.setAttribute('aria-label', o.name);
      b.addEventListener('click', () => pick(o.code));
      opts.appendChild(b);
      return b;
    });
    root.addEventListener('keydown', e => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const next = codes[(codes.indexOf(S.current) + step + codes.length) % codes.length];
      pick(next);
      S.buttons[codes.indexOf(next)].focus();
    });
    parentElement.appendChild(root);
    show(data.selected);
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('still')));
    return;
  }
  if (data.selected !== S.current) show(data.selected);
}
"""

_SWITCH = st.components.v2.component("aire_language", css=CSS, js=JS)


def language_switch(selected: str, options: dict[str, str], label: str, *,
                    key: str = "lang_switch", on_pick: Callable[[str], None] | None = None) -> None:
    """options: code -> the language's own name, e.g. {"en": "English", "es": "Español"}."""
    payload = {"selected": selected, "label": label, "globe": GLOBE,
               "options": [{"code": c, "name": n} for c, n in options.items()]}
    _SWITCH(data=payload, key=key, on_picked_change=_relay(key, on_pick))
