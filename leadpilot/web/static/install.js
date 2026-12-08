/* The install scene: an installer carries panels up a ladder one at a time, then the battery charges and the house lights up.
   Strict CSP: only WAAPI, CSSOM and SVG attributes, no inline styles. */
(() => {
  const root = document.querySelector('[data-install]');
  if (!root) return;
  const svg = root.querySelector('svg');
  const man = svg.querySelector('[data-man]');
  const face = svg.querySelector('[data-face]');
  const carry = svg.querySelector('[data-carry]');
  const slots = [...svg.querySelectorAll('[data-slot]')];
  const stack = [...svg.querySelectorAll('[data-stk]')];
  const bars = [...svg.querySelectorAll('[data-bar]')];
  const kw = svg.querySelector('[data-kw]');
  const step = root.querySelector('[data-step]');
  const sparks = svg.querySelector('[data-sparks]');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const START = [170, 280], FOOT = [362, 280], TOP = [392, 172];
  const NS = 'http://www.w3.org/2000/svg';
  let token = 0, at = START, speed = 1;

  class Stop extends Error {}
  const alive = (t) => { if (t !== token) throw new Stop(); };
  const wait = (ms, t) => new Promise((ok) => setTimeout(() => { try { alive(t); ok(); } catch (e) { /* replaced by a newer run */ } }, ms / speed));
  const say = (text) => { step.textContent = text; };
  const put = (x, y) => { at = [x, y]; man.style.setProperty('transform', `translate(${x}px, ${y}px)`); };

  async function go(x, y, ms, t, walking = true) {
    alive(t);
    const [fx, fy] = at;
    man.classList.toggle('walk', walking);
    face.setAttribute('transform', x < fx ? 'scale(-1 1)' : 'scale(1 1)');
    const a = man.animate([{ transform: `translate(${fx}px, ${fy}px)` }, { transform: `translate(${x}px, ${y}px)` }],
      { duration: ms / speed, easing: 'ease-in-out', fill: 'forwards' });
    await a.finished.catch(() => { throw new Stop(); });
    a.commitStyles?.();
    a.cancel();
    put(x, y);
    man.classList.remove('walk');
    alive(t);
  }

  function spark(x, y) {
    for (let i = 0; i < 9; i += 1) {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', 2 + Math.random() * 2);
      c.setAttribute('class', 'spk');
      sparks.appendChild(c);
      const ang = (i / 9) * Math.PI * 2, d = 18 + Math.random() * 18;
      c.animate([{ transform: 'translate(0,0) scale(1)', opacity: 1 }, { transform: `translate(${Math.cos(ang) * d}px, ${Math.sin(ang) * d}px) scale(.2)`, opacity: 0 }],
        { duration: 600, easing: 'ease-out' }).onfinish = () => c.remove();
    }
  }

  function drop(slot, from) {
    slot.classList.add('on');
    const cx = Number(slot.dataset.cx), cy = Number(slot.dataset.cy);
    slot.animate([
      { transform: `translate(${from[0] - cx}px, ${from[1] - cy}px) scale(.8)`, offset: 0 },
      { transform: 'translate(0, -8px) scale(1.04)', offset: .7 },
      { transform: 'translate(0, 0) scale(1)', offset: 1 }], { duration: 560 / speed, easing: 'cubic-bezier(.3,1.3,.5,1)' });
    spark(cx, cy);
  }

  const reset = () => {
    token += 1; speed = 1;
    root.classList.remove('sunny', 'wired-a', 'wired-b', 'lit', 'done');
    slots.forEach((s) => s.classList.remove('on'));
    stack.forEach((s) => s.classList.remove('gone'));
    bars.forEach((b) => b.classList.remove('on'));
    carry.classList.remove('show');
    man.classList.remove('walk', 'cheer');
    face.setAttribute('transform', 'scale(1 1)');
    kw.textContent = '0.0 kW';
    put(...START);
  };

  const power = (to, ms) => new Promise((ok) => {
    const t0 = performance.now();
    const tick = (now) => {
      const k = Math.min(1, (now - t0) / ms);
      kw.textContent = `${(to * k).toFixed(1)} kW`;
      if (k < 1) requestAnimationFrame(tick); else ok();
    };
    requestAnimationFrame(tick);
  });

  function finish() {
    slots.forEach((s) => s.classList.add('on'));
    stack.forEach((s) => s.classList.add('gone'));
    bars.forEach((b) => b.classList.add('on'));
    root.classList.add('sunny', 'wired-a', 'wired-b', 'lit', 'done');
    kw.textContent = '3.3 kW';
    put(330, 280);
    say('Panels connected to the battery. Power flows to your home.');
  }

  async function play() {
    reset();
    const t = token;
    root.classList.add('ready');
    if (reduce) { finish(); return; }
    try {
      for (let i = 0; i < slots.length; i += 1) {
        speed = i < 3 ? 1 : 2.4;
        const slot = slots[i], cx = Number(slot.dataset.cx), cy = Number(slot.dataset.cy);
        say(`Installer carries panel ${i + 1} of ${slots.length}`);
        put(...START);
        await wait(250, t);
        stack[stack.length - 1 - i].classList.add('gone');
        carry.classList.add('show');
        await go(FOOT[0], FOOT[1], 1300, t);
        await go(TOP[0], TOP[1], 1000, t);
        await go(cx, TOP[1], 300 + Math.abs(cx - TOP[0]) * 4, t);
        man.classList.add('lift');
        await wait(260, t);
        carry.classList.remove('show');
        drop(slot, [at[0] + 20, at[1] - 50]);
        await wait(600, t);
        man.classList.remove('lift');
        if (i < slots.length - 1) {
          await go(TOP[0], TOP[1], 300 + Math.abs(cx - TOP[0]) * 3, t);
          await go(FOOT[0], FOOT[1], 800, t);
          await go(START[0], START[1], 900, t);
        }
      }
      speed = 1;
      say('All panels are up. Connecting them to the battery.');
      await go(330, 280, 1600, t);
      man.classList.add('cheer');
      root.classList.add('sunny', 'wired-a');
      await wait(1100, t);
      say('Battery is charging.');
      for (const b of bars) { b.classList.add('on'); await wait(260, t); }
      root.classList.add('wired-b');
      await wait(800, t);
      root.classList.add('lit', 'done');
      say('Power flows to your home. Lights on.');
      await power(3.3, 1600);
    } catch (e) { if (!(e instanceof Stop)) throw e; }
  }

  root.querySelector('[data-replay]').addEventListener('click', play);
  put(...START);
  let started = false;
  const begin = () => { if (!started) { started = true; play(); } };
  if ('IntersectionObserver' in window) {
    new IntersectionObserver((e, o) => { if (e.some((x) => x.isIntersecting)) { o.disconnect(); begin(); } }, { threshold: 0.45 }).observe(root);
  } else begin();
  root.classList.add('ready');
  finish();
})();

/* sign-in pages: button ripple and the score ring on a lead */
(() => {
  document.addEventListener('click', (e) => {
    const b = e.target.closest('.btn');
    if (!b || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const r = b.getBoundingClientRect(), s = Math.max(r.width, r.height);
    const d = document.createElement('span');
    d.className = 'ripple';
    d.style.setProperty('width', `${s}px`); d.style.setProperty('height', `${s}px`);
    d.style.setProperty('left', `${e.clientX - r.left - s / 2}px`); d.style.setProperty('top', `${e.clientY - r.top - s / 2}px`);
    b.appendChild(d);
    d.animate([{ transform: 'scale(0)', opacity: 1 }, { transform: 'scale(2.2)', opacity: 0 }], { duration: 550, easing: 'ease-out' }).onfinish = () => d.remove();
  });
  document.querySelectorAll('[data-ring]').forEach((el) => {
    const v = Math.max(0, Math.min(100, Number(el.dataset.ring) || 0)), c = 2 * Math.PI * 28;
    const bar = el.querySelector('.rv');
    bar.setAttribute('stroke-dasharray', c.toFixed(1)); bar.setAttribute('stroke-dashoffset', c.toFixed(1));
    requestAnimationFrame(() => requestAnimationFrame(() => bar.setAttribute('stroke-dashoffset', (c * (1 - v / 100)).toFixed(1))));
  });
})();
