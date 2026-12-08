/* LeadPilot UI. No inline code; all server text goes in through textContent. */
document.documentElement.classList.add('js');

document.addEventListener('DOMContentLoaded', () => {
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* theme + navigation + confirm */
  $$('[data-theme-toggle]').forEach((btn) => btn.addEventListener('click', () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('lp-theme', root.dataset.theme); } catch (err) { /* storage blocked */ }
  }));
  const menu = $('[data-menu]');
  const side = $('#sidebar');
  if (menu && side) {
    menu.addEventListener('click', (e) => {
      e.stopPropagation();
      menu.setAttribute('aria-expanded', String(side.classList.toggle('open')));
    });
    document.addEventListener('click', (e) => { if (!side.contains(e.target)) side.classList.remove('open'); });
  }
  $$('form[data-confirm]').forEach((f) => f.addEventListener('submit', (e) => {
    if (!window.confirm(f.dataset.confirm)) e.preventDefault();
  }));

  /* counters and scroll reveal */
  if (!calm) {
    $$('[data-count]').forEach((el) => {
      const end = Number(el.dataset.count) || 0;
      const start = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - start) / 700);
        el.textContent = Math.round(end * t);
        if (t < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }
  const seen = new IntersectionObserver((entries) => entries.forEach((en) => {
    if (en.isIntersecting) { en.target.classList.add('in'); seen.unobserve(en.target); }
  }));
  $$('.reveal').forEach((el) => seen.observe(el));

  /* order wizard: without JavaScript every step is simply visible */
  const wizard = $('[data-wizard]');
  if (wizard) {
    const steps = $$('[data-step]', wizard);
    const bars = $$('.progress span', wizard);
    const back = $('[data-back]', wizard);
    const next = $('[data-next]', wizard);
    const send = $('[data-send]', wizard);
    let at = 0;
    const show = () => {
      steps.forEach((s, i) => { s.hidden = i !== at; });
      bars.forEach((b, i) => b.classList.toggle('on', i <= at));
      back.hidden = at === 0;
      next.hidden = at === steps.length - 1;
      send.hidden = at !== steps.length - 1;
    };
    const valid = () => $$('input, textarea, select', steps[at]).every((f) => f.reportValidity());
    next.addEventListener('click', () => { if (valid()) { at += 1; show(); } });
    back.addEventListener('click', () => { at -= 1; show(); });
    wizard.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.tagName === 'INPUT' && at < steps.length - 1) { e.preventDefault(); next.click(); }
    });
    wizard.addEventListener('submit', () => { setTimeout(() => { send.disabled = true; send.textContent = 'Sending…'; }, 10); });
    const bill = $('[data-bill]', wizard);
    const estimate = $('[data-estimate]', wizard);
    const update = () => {
      const kw = bill.selectedOptions[0].dataset.kw;
      estimate.hidden = !kw;
      if (kw) $('b', estimate).textContent = kw;
    };
    bill.addEventListener('change', update);
    update();
    show();
  }

  /* pipeline drag and drop: a drop presses the card's own (CSRF-protected) button */
  let dragged = null;
  $$('.lead-card[draggable="true"]').forEach((card) => {
    card.addEventListener('dragstart', (e) => {
      dragged = card;
      card.classList.add('dragging');
      e.dataTransfer.setData('text/plain', 'lead');
      $$('.col').forEach((c) => c.classList.toggle('nodrop', !card.dataset.moves.split(' ').includes(c.dataset.col)));
    });
    card.addEventListener('dragend', () => {
      card.classList.remove('dragging');
      $$('.col').forEach((c) => c.classList.remove('nodrop', 'drop'));
      dragged = null;
    });
  });
  $$('.col').forEach((col) => {
    const allowed = () => dragged && dragged.dataset.moves.split(' ').includes(col.dataset.col);
    col.addEventListener('dragover', (e) => { if (allowed()) { e.preventDefault(); col.classList.add('drop'); } });
    col.addEventListener('dragleave', () => col.classList.remove('drop'));
    col.addEventListener('drop', (e) => {
      if (!allowed()) return;
      e.preventDefault();
      $(`button[data-to="${col.dataset.col}"]`, dragged).click();
    });
  });

  /* assistant: floating panel */
  const panel = $('#bot-panel');
  const fab = $('[data-bot-open]');
  if (panel && fab) {
    const toggle = (open) => {
      panel.hidden = !open;
      fab.setAttribute('aria-expanded', String(open));
      if (open) { $('[data-chat-input]', panel).focus(); window.Noor && window.Noor.hello(); } else fab.focus();
    };
    fab.addEventListener('click', () => toggle(panel.hidden));
    $('[data-bot-close]', panel).addEventListener('click', () => toggle(false));
    panel.addEventListener('keydown', (e) => { if (e.key === 'Escape') toggle(false); });
  }

  /* assistant: conversation */
  const form = $('[data-chat-form]');
  const log = $('#chat-log');
  if (!form || !log) return;
  const input = $('[data-chat-input]', form);
  const submit = $('[data-chat-submit]', form);
  const status = $('#chat-status');
  const faces = $$('.bot-avatar, .fab');
  const csrf = $('meta[name="csrf"]').content;
  let inFlight = false;

  const make = (tag, className, text) => {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = text;
    return el;
  };
  const bottom = () => { log.scrollTop = log.scrollHeight; };

  function message(role, text) {
    const empty = $('.chat-empty', log);
    if (empty) empty.remove();
    const row = make('div', `msg-row ${role}`);
    const bubble = make('div', 'bubble', text);
    bubble.dir = 'auto';
    row.appendChild(bubble);
    log.appendChild(row);
    bottom();
    return row;
  }

  function leadLink(item) {
    const a = make('a', '', item.name);
    a.href = `/leads/${encodeURIComponent(item.public_id)}`;
    return a;
  }

  function line(left, sub, right) {
    const li = make('li');
    const span = make('span');
    span.appendChild(left);
    if (sub) span.appendChild(make('small', '', sub));
    li.appendChild(span);
    if (right) li.appendChild(right);
    return li;
  }

  function meter(label, value, max) {
    const li = make('li');
    li.appendChild(make('span', '', `${label}: ${value}`));
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'meter');
    [['', 100], ['fill', max ? (value / max) * 100 : 0]].forEach(([cls, width]) => {
      const rect = document.createElementNS(ns, 'rect');
      rect.setAttribute('class', cls);
      rect.setAttribute('width', `${width}%`);
      rect.setAttribute('height', '8');
      rect.setAttribute('rx', '4');
      svg.appendChild(rect);
    });
    li.appendChild(svg);
    return li;
  }

  function card(data) {
    const box = make('div', 'chat-card');
    const list = make('ul', 'list');
    if (data.type === 'leads') {
      data.items.forEach((i) => list.appendChild(line(leadLink(i), `${i.city || '-'} · ${i.status}`,
        i.label ? make('span', `badge ${i.label}`, `${i.label} ${i.score}`) : null)));
    } else if (data.type === 'stats') {
      Object.entries(data.by_label).forEach(([k, v]) => list.appendChild(meter(k, v, data.total)));
      Object.entries(data.by_status).forEach(([k, v]) => list.appendChild(meter(k, v, data.total)));
    } else if (data.type === 'lead') {
      const d = data.lead;
      const owner = d.owner ? (d.owner.name || d.owner.email) : 'Open pool';
      list.appendChild(line(leadLink(d), `${d.city || '-'} · ${d.status}`,
        d.label ? make('span', `badge ${d.label}`, `${d.label} ${d.score}`) : null));
      [`Phone: ${d.phone}`, `Installer: ${owner}`, `Message: ${d.message}`].forEach((t) => list.appendChild(make('li', '', t)));
      ((d.score_detail && d.score_detail.factors) || []).forEach((f) => list.appendChild(make('li', '', f)));
    } else if (data.type === 'timeline') {
      data.items.forEach((a) => list.appendChild(line(make('span', '', a.text), new Date(a.at).toLocaleString())));
    } else if (data.type === 'status') {
      const d = data.data;
      list.appendChild(make('li', '', `Pending analysis: ${d.pending_analysis}`));
      Object.entries(d.jobs).forEach(([k, v]) => list.appendChild(make('li', '', `Jobs ${k}: ${v}`)));
      Object.entries(d.outbox || {}).forEach(([k, v]) => list.appendChild(make('li', '', `Events ${k}: ${v}`)));
    }
    box.appendChild(list);
    return box;
  }

  const setPending = (pending) => {
    inFlight = pending;
    submit.disabled = pending;
    input.readOnly = pending;
    faces.forEach((f) => f.classList.toggle('thinking', pending));
    if (window.Noor) window.Noor.think(pending);
  };

  async function ask(question) {
    const mine = message('user', question);
    input.value = '';
    status.textContent = '';
    const typing = message('assistant', '');
    const dots = make('span', 'dots');
    for (let i = 0; i < 3; i += 1) dots.appendChild(make('i'));
    $('.bubble', typing).appendChild(dots);
    setPending(true);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 45000);
    try {
      const response = await fetch(form.dataset.endpoint, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ question }),
        signal: controller.signal,
      });
      if (response.status === 429) throw new Error('Bohat zyada sawal. Aik minute baad koshish karein.');
      if (response.status === 401) throw new Error('Session khatam ho gaya. Page refresh karke sign in karein.');
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || 'Assistant jawab nahi de saka.');
      typing.remove();
      const row = message('assistant', data.text);
      data.cards.forEach((c) => row.appendChild(card(c)));
      status.textContent = data.note || (data.mode === 'ai' ? 'AI mode' : 'Offline mode');
      if (window.Noor) window.Noor.reply(data.text || '', question, data);
    } catch (error) {
      typing.remove();
      mine.remove();
      input.value = question;
      if (window.Noor) window.Noor.sad();
      status.textContent = error.name === 'AbortError' ? 'Jawab mein bohat der lag gayi.' : error.message;
    } finally {
      clearTimeout(timer);
      setPending(false);
      bottom();
      input.focus();
    }
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (question && !inFlight) ask(question);
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  $$('[data-ask]').forEach((chip) => chip.addEventListener('click', () => { if (!inFlight) ask(chip.textContent); }));
  bottom();
});
