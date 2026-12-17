"""The language switch at the top right (custom component v2): a small pill, EN and ES, with
a light thumb that slides under the chosen one. Each language is named in itself (English,
Español) for screen readers and on hover; no flags, since a language isn't a country. The
choice is applied before the page reruns, so the whole page comes back in the new language.
"""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st
from touchmap import _relay

from aire.theme import HAIRLINE, MUTED, NIGHT, SKY, TEXT

W = 36  # width of one option, px

CSS = f"""
:host {{ display: block; }}
.switch {{ position: relative; display: inline-flex; padding: 2px; border-radius: 999px;
  border: 1px solid {HAIRLINE}; background: rgba(237, 241, 244, 0.03);
  font: 650 11.5px/1 Archivo, -apple-system, BlinkMacSystemFont, sans-serif;
  letter-spacing: 0.07em; -webkit-tap-highlight-color: transparent; }}
/* The thumb carries its own dark copy of the labels, shifted the other way as it slides, so
   the letters under it turn dark exactly where it covers them, never all at once. */
.thumb {{ position: absolute; z-index: 2; top: 2px; left: 2px; width: {W}px; height: 24px;
  overflow: hidden; border-radius: 999px; pointer-events: none;
  background: linear-gradient(180deg, #FFFFFF, {TEXT});
  box-shadow: 0 1px 6px rgba(0, 0, 0, 0.35), 0 0 12px rgba(237, 241, 244, 0.12); }}
.thumb, .ink {{ transition: transform 380ms cubic-bezier(0.34, 1.36, 0.5, 1); }}
.thumb {{ transform: translateX(calc(var(--i, 0) * {W}px)); }}
.ink {{ position: absolute; top: 0; left: 0; display: flex;
  transform: translateX(calc(var(--i, 0) * -{W}px)); }}
.ink span, button {{ box-sizing: border-box; width: {W}px; height: 24px; display: grid;
  place-items: center; }}
.ink span {{ color: {NIGHT}; }}
.still .thumb, .still .ink {{ transition: none; }}
button {{ all: unset; position: relative; z-index: 1; box-sizing: border-box; width: {W}px;
  height: 24px; display: grid; place-items: center; border-radius: 999px; cursor: pointer;
  color: {MUTED}; transition: color 200ms; }}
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
    const thumb = root.appendChild(Object.assign(document.createElement('span'), { className: 'thumb' }));
    const ink = thumb.appendChild(Object.assign(document.createElement('span'), { className: 'ink' }));
    data.options.forEach(o => {
      ink.appendChild(Object.assign(document.createElement('span'), { textContent: o.code.toUpperCase() }));
    });
    ink.setAttribute('aria-hidden', 'true');
    const pick = code => {
      if (code === S.current) return;
      show(code);  // the thumb slides now; the page follows when it has rerun
      setTriggerValue('picked', code);
    };
    S.buttons = data.options.map(o => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = o.code.toUpperCase();
      b.title = o.name;
      b.lang = o.code;
      b.setAttribute('role', 'radio');
      b.setAttribute('aria-label', o.name);
      b.addEventListener('click', () => pick(o.code));
      root.appendChild(b);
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
    payload = {"selected": selected, "label": label,
               "options": [{"code": c, "name": n} for c, n in options.items()]}
    _SWITCH(data=payload, key=key, on_picked_change=_relay(key, on_pick))
