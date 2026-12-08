/* The install scene: a jointed installer walks, climbs the ladder rung by rung and fits panels one at a time,
   then the battery charges and the house lights up. Strict CSP: SVG attributes and classes only. */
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
  const NS = 'http://www.w3.org/2000/svg';
  const START = [182, 281], FOOT = [366, 281], TOP = [394, 174];
  const joints = {};
  man.querySelectorAll('[data-j]').forEach((g) => { joints[g.dataset.j] = g; });
  const now = {};

  let token = 0, speed = 1, visible = true;
  let x = START[0], y = START[1], dir = 1, mode = 'idle', carrying = false, phase = 0, move = null, last = 0, clock = 0;

  /* one pose = target angle for every joint (positive = clockwise; a limb at 0 hangs straight down) */
  function pose() {
    const s = Math.sin(phase), c = Math.cos(phase), t = clock;
    const p = { hipF: 0, hipB: 0, kneeF: 2, kneeB: 2, armF: 6, armB: -6, elbowF: -8, elbowB: -8, neck: 0, lean: 0, bob: Math.sin(t * 3) * 0.6 };
    if (mode === 'walk') {
      Object.assign(p, { hipF: -32 * s, hipB: 32 * s, kneeF: 4 + 55 * Math.max(0, c), kneeB: 4 + 55 * Math.max(0, -c),
        armF: 34 * s, armB: -34 * s, elbowF: -22 - 12 * s, elbowB: -22 + 12 * s, lean: 5, bob: -2.6 * Math.abs(c) + 1, neck: -2 });
    } else if (mode === 'climb') {
      Object.assign(p, { hipF: -42 - 34 * s, kneeF: 62 + 40 * s, hipB: -42 + 34 * s, kneeB: 62 - 40 * s,
        armF: -128 - 34 * c, elbowF: -30 + 24 * c, armB: -128 + 34 * c, elbowB: -30 - 24 * c, lean: 15, bob: -1.5 * Math.abs(c), neck: -8 });
    } else if (mode === 'place') {
      Object.assign(p, { armF: -150, elbowF: -22, armB: -165, elbowB: -12, hipF: -10, kneeF: 14, hipB: 12, kneeB: 4, neck: -14, bob: -3, lean: -3 });
    } else if (mode === 'cheer') {
      const hop = Math.abs(Math.sin(t * 5.5));
      Object.assign(p, { armF: -150 + 22 * Math.sin(t * 11), elbowF: -25, armB: 155 - 18 * Math.sin(t * 11), elbowB: 20,
        hipF: -14 * (1 - hop), kneeF: 28 * (1 - hop), hipB: 10 * (1 - hop), kneeB: 24 * (1 - hop), bob: -11 * hop, neck: -8 });
    }
    if (carrying && mode !== 'place') Object.assign(p, { armB: -168, elbowB: -14 }, mode === 'climb' ? {} : { armF: -158, elbowF: -24 });
    return p;
  }

  function paint(dt) {
    const target = pose(), k = dt ? Math.min(1, dt * 22) : 1;
    Object.keys(target).forEach((j) => { now[j] = now[j] === undefined ? target[j] : now[j] + (target[j] - now[j]) * k; });
    Object.keys(joints).forEach((j) => {
      if (j !== 'body') joints[j].setAttribute('transform', `rotate(${(now[j] || 0).toFixed(2)})`);
    });
    joints.body.setAttribute('transform', `translate(0 ${now.bob.toFixed(2)}) rotate(${now.lean.toFixed(2)} 0 -20)`);
    face.setAttribute('transform', `scale(${dir * 1.18} 1.18)`);
    man.setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)})`);
    man.classList.toggle('climbing', mode === 'climb');
  }

  function frame(time) {
    const dt = Math.min(0.05, (time - (last || time)) / 1000) * speed;
    last = time;
    clock += dt;
    if (move) {
      move.k = Math.min(1, move.k + (dt * 1000) / move.ms);
      let k = move.k;
      if (move.rungs) k -= (Math.sin(2 * Math.PI * move.rungs * k) / (2 * Math.PI * move.rungs)) * 0.7; /* a pause on every rung */
      const nx = move.from[0] + (move.to[0] - move.from[0]) * k, ny = move.from[1] + (move.to[1] - move.from[1]) * k;
      /* the legs advance with the distance covered, so the feet never slide */
      phase += (Math.hypot(nx - x, ny - y) / (move.rungs ? 17 : 12)) * (ny > y && move.rungs ? -1 : 1);
      x = nx; y = ny;
      if (move.k >= 1) { const done = move.done; move = null; mode = 'idle'; done(); }
    }
    paint(dt);
    if (visible && !reduce) requestAnimationFrame(frame); else last = 0;
  }

  class Stop extends Error {}
  const alive = (t) => { if (t !== token) throw new Stop(); };
  /* waits and moves run on the animation clock, so they freeze together when the scene is off screen */
  const wait = (ms, t) => new Promise((ok) => {
    const end = clock + ms / 1000;
    const look = () => { if (t !== token) return; if (clock >= end) ok(); else requestAnimationFrame(look); };
    look();
  });
  const say = (text) => { step.textContent = text; };

  function go(to, pxPerSec, t, how = 'walk') {
    alive(t);
    const dist = Math.hypot(to[0] - x, to[1] - y);
    if (dist < 1) return Promise.resolve();
    mode = how;
    dir = how === 'climb' || to[0] >= x ? 1 : -1;
    return new Promise((done) => {
      move = { from: [x, y], to, ms: (dist / pxPerSec) * 1000, k: 0, done, rungs: how === 'climb' ? Math.round(dist / 18) : 0 };
    }).then(() => alive(t));
  }

  function burst(cx, cy, n, cls) {
    for (let i = 0; i < n; i += 1) {
      const dot = document.createElementNS(NS, 'circle');
      dot.setAttribute('cx', cx); dot.setAttribute('cy', cy); dot.setAttribute('r', 1.5 + Math.random() * 2);
      dot.setAttribute('class', cls);
      sparks.appendChild(dot);
      const a = cls === 'dust' ? Math.PI + Math.random() * Math.PI : (i / n) * Math.PI * 2, d = 10 + Math.random() * (cls === 'dust' ? 12 : 30);
      dot.animate([{ transform: 'translate(0,0)', opacity: 1 }, { transform: `translate(${Math.cos(a) * d}px, ${Math.sin(a) * d}px)`, opacity: 0 }],
        { duration: 650, easing: 'ease-out' }).onfinish = () => dot.remove();
    }
  }

  function drop(slot) {
    slot.classList.add('on');
    const cx = Number(slot.dataset.cx), cy = Number(slot.dataset.cy);
    slot.animate([
      { transform: `translate(${x - cx}px, ${y - 100 - cy}px) scale(.9) rotate(-6deg)`, offset: 0 },
      { transform: 'translate(0, -9px) scale(1.07) rotate(2deg)', offset: .68 },
      { transform: 'translate(0, 3px) scale(.97)', offset: .85 },
      { transform: 'translate(0, 0) scale(1)', offset: 1 }], { duration: 620 / speed, easing: 'cubic-bezier(.35,.1,.3,1)' });
    setTimeout(() => burst(cx, cy, 12, 'spk'), 420 / speed);
  }

  const reset = () => {
    token += 1; speed = 1; move = null;
    root.classList.remove('sunny', 'wired-a', 'wired-b', 'lit', 'done');
    slots.forEach((s) => s.classList.remove('on'));
    stack.forEach((s) => s.classList.remove('gone'));
    bars.forEach((b) => b.classList.remove('on'));
    carry.classList.remove('show');
    carrying = false; mode = 'idle'; dir = 1; [x, y] = START;
    kw.textContent = '0.0 kW';
  };

  const power = (to, t) => new Promise((ok) => {
    const t0 = clock;
    const tick = () => {
      if (t !== token) return;
      const k = Math.min(1, (clock - t0) / 1.6);
      kw.textContent = `${(to * k).toFixed(1)} kW`;
      if (k < 1) requestAnimationFrame(tick); else ok();
    };
    tick();
  });

  function finish() {
    slots.forEach((s) => s.classList.add('on'));
    stack.forEach((s) => s.classList.add('gone'));
    bars.forEach((b) => b.classList.add('on'));
    root.classList.add('sunny', 'wired-a', 'wired-b', 'lit', 'done');
    kw.textContent = '3.3 kW';
    [x, y] = [330, 281];
    paint(0);
    say('Panels connected to the battery. Power flows to your home.');
  }

  const hold = (on) => { carrying = on; carry.classList.toggle('show', on); };

  async function play() {
    reset();
    const t = token;
    root.classList.add('ready');
    if (reduce) { finish(); return; }
    try {
      for (let i = 0; i < slots.length; i += 1) {
        speed = i < 3 ? 1 : 2;
        const slot = slots[i], cx = Number(slot.dataset.cx);
        say(`Installer carries panel ${i + 1} of ${slots.length}`);
        await go(START, 170, t);
        dir = 1; mode = 'place';
        await wait(320, t);
        stack[stack.length - 1 - i].classList.add('gone');
        hold(true); mode = 'idle';
        await wait(280, t);
        await go(FOOT, 105, t);
        say(`Climbing the ladder with panel ${i + 1}`);
        await go(TOP, 62, t, 'climb');
        await go([cx, TOP[1]], 70, t);
        say(`Fitting panel ${i + 1}`);
        dir = 1; mode = 'place';
        await wait(350, t);
        hold(false);
        drop(slot);
        await wait(750, t);
        mode = 'idle';
        if (i < slots.length - 1) {
          await go(TOP, 95, t);
          await go(FOOT, 80, t, 'climb');
          burst(FOOT[0], FOOT[1], 6, 'dust');
        }
      }
      speed = 1;
      say('All panels are up. Connecting them to the battery.');
      await go(TOP, 80, t);
      await go(FOOT, 70, t, 'climb');
      burst(FOOT[0], FOOT[1], 8, 'dust');
      await go([330, 281], 80, t);
      mode = 'cheer';
      root.classList.add('sunny', 'wired-a');
      await wait(1200, t);
      say('Battery is charging.');
      for (const b of bars) { b.classList.add('on'); await wait(260, t); }
      root.classList.add('wired-b');
      await wait(800, t);
      root.classList.add('lit', 'done');
      say('Power flows to your home. Lights on.');
      await power(3.3, t);
    } catch (e) { if (!(e instanceof Stop)) throw e; }
  }

  root.querySelector('[data-replay]').addEventListener('click', play);
  root.classList.add('ready');
  finish();
  if (!reduce) {
    let started = false;
    visible = false;
    new IntersectionObserver((entries) => {
      const seen = entries[entries.length - 1].isIntersecting;
      if (seen && !visible) { visible = true; requestAnimationFrame(frame); }
      visible = seen;
      if (seen && !started && entries[entries.length - 1].intersectionRatio >= 0.35) { started = true; play(); }
    }, { threshold: [0, 0.35] }).observe(root);
  }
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
