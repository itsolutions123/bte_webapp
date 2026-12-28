/* Shared date range picker (from the Hiring overview). Use: rangePicker(fromInput, toInput) */
(function () {
    const css = `
.rp{position:relative;display:inline-block}
.rp button{border:1px solid #d9d5c8;background:#fff;border-radius:8px;min-width:32px;min-height:32px;color:#171717;font-weight:700}
.rp .rp-toggle{display:inline-flex;align-items:center;gap:8px;padding:0 12px;min-height:2.75rem}
.rp-panel{position:absolute;right:0;top:42px;z-index:20;width:270px;background:#fff;color:#171717;border:1px solid #d9d5c8;border-radius:14px;padding:12px;box-shadow:0 10px 28px rgba(60,48,10,.16);display:flex;flex-direction:column;gap:10px}
.rp-panel[hidden]{display:none}
.rp-row{display:flex;justify-content:space-between;align-items:center;gap:10px}
.rp-days{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;text-align:center;font-size:12px}
.rp .rp-days button{border:0;min-width:0;font-weight:400}
.rp .rp-days button.in{background:#f8efd0}
.rp .rp-days button.end{background:#e8c65a;font-weight:800}
.rp-muted{color:#6b6b6b;font-size:13px}`;
    document.head.appendChild(Object.assign(document.createElement('style'), { textContent: css }));

    const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || '', textContent: text || '' });
    const btn = (cls, text, aria) => {
        const b = el('button', cls, text);
        b.type = 'button';
        if (aria) b.setAttribute('aria-label', aria);
        return b;
    };
    const iso = (y, m, d) => y + '-' + String(m + 1).padStart(2, '0') + '-' + String(d).padStart(2, '0');

    window.rangePicker = function (from, to, opts) {
        const inline = !!(opts && opts.inline);
        const wrap = el('div', 'rp'), toggle = btn('rp-toggle'), panel = el('div', 'rp-panel');
        const head = el('div', 'rp-row'), days = el('div', 'rp-days'), foot = el('div', 'rp-row');
        const title = el('b'), prev = btn('', '‹', 'Previous month'), next = btn('', '›', 'Next month'), clear = btn('', 'Clear');
        head.append(prev, title, next);
        foot.append(el('span', 'rp-muted', 'Pick start, then end'), clear);
        panel.append(head, days, foot);
        panel.hidden = true;
        wrap.append(toggle, panel);
        to.after(wrap);
        from.type = to.type = 'hidden';
        let view = new Date();
        view.setDate(1);

        function label() {
            const a = from.value, b = to.value;
            toggle.innerHTML = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>';
            toggle.append((a && b ? a + ' to ' + b : a ? 'From ' + a : b ? 'Up to ' + b : 'All time') + ' ▾');
        }
        function draw() {
            const y = view.getFullYear(), m = view.getMonth();
            title.textContent = view.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
            const cells = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map(x => el('span', 'rp-muted', x));
            for (let i = 0; i < new Date(y, m, 1).getDay(); i++) cells.push(el('span'));
            for (let d = 1; d <= new Date(y, m + 1, 0).getDate(); d++) {
                const value = iso(y, m, d);
                const cls = value === from.value || value === to.value ? 'end'
                    : from.value && to.value && value > from.value && value < to.value ? 'in' : '';
                const b = btn(cls, String(d));
                b.addEventListener('click', () => pick(value));
                cells.push(b);
            }
            days.replaceChildren(...cells);
        }
        function send(input) {
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
        }
        function pick(value) {
            let changed = from;
            if (!from.value || to.value) { from.value = value; to.value = ''; }
            else if (value < from.value) { to.value = from.value; from.value = value; }
            else { to.value = value; changed = to; }
            send(changed);
            label();
            draw();
            if (to.value) show(false);
        }
        function show(open) {
            if (inline) open = true;
            panel.hidden = !open;
            toggle.setAttribute('aria-expanded', String(open));
            if (open) draw();
        }
        function move(step) { view.setMonth(view.getMonth() + step); draw(); }
        toggle.addEventListener('click', () => show(panel.hidden));
        prev.addEventListener('click', () => move(-1));
        next.addEventListener('click', () => move(1));
        clear.addEventListener('click', () => {
            from.value = to.value = '';
            send(from);
            send(to);
            label();
            draw();
        });
        document.addEventListener('click', e => { if (!e.composedPath().includes(wrap)) show(false); });
        document.addEventListener('keydown', e => { if (e.key === 'Escape') show(false); });
        if (inline) {
            wrap.style.display = 'block';
            toggle.style.display = 'none';
            panel.style.cssText = 'position:static;box-shadow:none;width:250px;margin-bottom:8px';
            panel.addEventListener('click', e => e.stopPropagation());
        }
        show(false);
        label();
        return { refresh: label };
    };
})();
