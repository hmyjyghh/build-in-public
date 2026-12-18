(() => {
  'use strict';
  if (window.__yuqueCopyHelper) return;
  window.__yuqueCopyHelper = true;

  let currentText = '';
  let host = null;
  let panel = null;
  let statusEl = null;

  function build() {
    host = document.createElement('div');
    host.id = 'yc-h';
    host.style.cssText = 'position:fixed;left:0;top:0;width:0;height:0;z-index:2147483647;';

    const sr = host.attachShadow({ mode: 'open' });

    const style = document.createElement('style');
    style.textContent = `
      .panel {
        position: fixed;
        display: none;
        align-items: center;
        gap: 8px;
        background: #fff;
        border: 1px solid #e5e6eb;
        border-radius: 8px;
        box-shadow: 0 8px 24px rgba(0, 0, 0, .18);
        padding: 6px 10px;
        font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
        user-select: none;
        white-space: nowrap;
      }
      .status { font-size: 12px; color: #86909c; }
      .status.ok { color: #00b42a; }
      .status.err { color: #f53f3f; }
      .btn {
        cursor: pointer;
        border: none;
        border-radius: 6px;
        background: #165dff;
        color: #fff;
        font-size: 13px;
        padding: 6px 14px;
        line-height: 1;
      }
      .btn:hover { background: #0e42d2; }
      .close {
        cursor: pointer;
        border: none;
        background: transparent;
        color: #86909c;
        font-size: 16px;
        line-height: 1;
        padding: 0 2px;
      }
      .close:hover { color: #4e5969; }
    `;
    sr.appendChild(style);

    panel = document.createElement('div');
    panel.className = 'panel';
    panel.innerHTML = `
      <span class="status"></span>
      <button class="btn" type="button">复制</button>
      <button class="close" type="button">×</button>
    `;
    sr.appendChild(panel);

    statusEl = panel.querySelector('.status');
    const btn = panel.querySelector('.btn');
    const close = panel.querySelector('.close');

    btn.addEventListener('mousedown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      copy();
    });
    close.addEventListener('mousedown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      hide();
    });

    document.documentElement.appendChild(host);
  }

  function setStatus(text, cls) {
    statusEl.textContent = text;
    statusEl.className = 'status' + (cls ? ' ' + cls : '');
  }

  async function copy() {
    if (!currentText) return;
    let ok = false;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(currentText);
        ok = true;
      } catch (e) {
        ok = fallbackCopy(currentText);
      }
    } else {
      ok = fallbackCopy(currentText);
    }

    if (ok) {
      setStatus('已复制', 'ok');
      setTimeout(hide, 1200);
    } else {
      setStatus('复制失败', 'err');
      setTimeout(hide, 1500);
    }
  }

  function fallbackCopy(text) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;';
    document.body.appendChild(ta);
    const prev = document.activeElement;
    ta.focus();
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand('copy');
    } catch (e) {
      ok = false;
    }
    document.body.removeChild(ta);
    if (prev && prev.focus) prev.focus();
    return ok;
  }

  function show(x, y) {
    panel.style.display = 'flex';
    setStatus(currentText.length + ' 字');
    const r = panel.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    let px = x + 10;
    let py = y + 10;
    if (px + r.width > vw - 8) px = vw - r.width - 8;
    if (py + r.height > vh - 8) py = y - r.height - 10;
    if (px < 8) px = 8;
    if (py < 8) py = 8;
    panel.style.left = px + 'px';
    panel.style.top = py + 'px';
  }

  function hide() {
    if (panel) panel.style.display = 'none';
    currentText = '';
  }

  function isEditable(el) {
    const tag = el && el.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable);
  }

  function onSelection(e) {
    setTimeout(() => {
      const sel = window.getSelection();
      const text = sel ? sel.toString().trim() : '';
      if (text) {
        currentText = text;
        let x = 0;
        let y = 0;
        if (e && typeof e.clientX === 'number') {
          x = e.clientX;
          y = e.clientY;
        } else if (sel && sel.rangeCount > 0) {
          const rect = sel.getRangeAt(0).getBoundingClientRect();
          x = rect.right;
          y = rect.bottom;
        }
        show(x, y);
      } else {
        setTimeout(() => {
          const s2 = window.getSelection();
          if (!s2 || !s2.toString().trim()) hide();
        }, 10);
      }
    }, 0);
  }

  document.addEventListener('mouseup', (e) => {
    if (isEditable(e.target)) return;
    onSelection(e);
  });

  document.addEventListener('keyup', (e) => {
    if (e.key === 'Escape') {
      hide();
      return;
    }
    if (isEditable(e.target)) return;
    onSelection(e);
  });

  document.addEventListener('scroll', hide, true);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', build);
  } else {
    build();
  }
})();
