/* Motion layer. Styles are set through the CSSOM and SVG attributes only, so the strict CSP holds. */
document.addEventListener('DOMContentLoaded', () => {
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* the living sky: one day on a roof */
  const day = $('[data-day]');
  if (day) {
    const range = $('[data-hour]', day);
    const clock = $('[data-clock]', day);
    const power = $('[data-power]', day);
    const sun = $('[data-sun]', day);
    const disc = $('[data-disc]', day);
    const stars = $('[data-stars]', day);
    const wire = $('[data-wire]', day);
    const needle = $('[data-needle]', day);
    const top = $('[data-sky="top"]', day);
    const low = $('[data-sky="low"]', day);
    /* hour, sky top, sky horizon */
    const SKY = [[5, '#0b1736', '#33345f'], [6.5, '#3b4a86', '#f6a96b'], [9, '#3b8fd0', '#c4e4f5'], [13, '#2f87cf', '#d6eefa'],
      [17, '#3f73b5', '#f4cf8c'], [18.6, '#4b3f7c', '#ee7a4a'], [19.8, '#121c44', '#3a3566'], [21, '#070f28', '#16213f']];
    const mix = (a, b, t) => `#${[1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t)
      .toString(16).padStart(2, '0')).join('')}`;
    let light = 1;
    const paint = (hour) => {
      const i = Math.max(0, SKY.findIndex((k) => hour <= k[0]) - 1);
      const [a, b] = [SKY[i], SKY[i + 1]];
      const t = Math.min(1, Math.max(0, (hour - a[0]) / (b[0] - a[0])));
      top.setAttribute('stop-color', mix(a[1], b[1], t));
      low.setAttribute('stop-color', mix(a[2], b[2], t));
      const arc = (hour - 6) / 13;
      light = Math.max(0, Math.sin(Math.PI * arc));
      const wide = window.innerWidth > 700;
      const x = wide ? 120 + arc * 1000 : 680 + arc * 280;
      sun.setAttribute('transform', `translate(${x} ${500 - light * (wide ? 390 : 260)})`);
      disc.setAttribute('fill', mix('#ff7a3c', '#ffd23f', Math.min(1, light * 1.6)));
      stars.setAttribute('opacity', String(Math.max(0, 1 - light * 4)));
      day.classList.toggle('dark-out', light < 0.12);
      wire.setAttribute('opacity', light > 0.02 ? '1' : '0.15');
      const h = Math.floor(hour);
      clock.textContent = `${String(h).padStart(2, '0')}:${String(Math.floor((hour - h) * 60)).padStart(2, '0')}`;
      power.textContent = light < 0.02 ? 'Night: the panels rest and the house uses the grid.'
        : `Panels at about ${Math.round(light * 100)}% of their midday output (illustration).`;
    };
    let auto = null;
    const set = (hour) => { range.value = hour; paint(Number(range.value)); };
    const stop = () => { cancelAnimationFrame(auto); auto = null; };
    range.addEventListener('input', () => { stop(); paint(Number(range.value)); });
    const svg = $('.day-svg', day);
    /* narrow screens frame the house instead of the whole valley */
    if (window.innerWidth <= 700) svg.setAttribute('viewBox', '580 0 480 640');
    const drag = (e) => {
      if (e.type === 'pointermove' && !e.buttons) return;
      stop();
      const box = svg.getBoundingClientRect();
      set(5 + ((e.clientX - box.left) / box.width) * 16);
    };
    svg.addEventListener('pointerdown', drag);
    svg.addEventListener('pointermove', drag);
    if (calm) paint(12);
    else {
      /* one orchestrated opening: sunrise to midday */
      const begin = performance.now();
      const rise = (now) => {
        const t = Math.min(1, (now - begin) / 3600);
        set(5.6 + (1 - (1 - t) ** 3) * 6.4);
        if (t < 1) auto = requestAnimationFrame(rise);
      };
      auto = requestAnimationFrame(rise);
      let offset = 0;
      let spin = 0;
      let last = performance.now();
      const flow = (now) => {
        const dt = Math.min(0.1, (now - last) / 1000);
        last = now;
        offset = (offset - dt * light * 90) % 230;
        spin = (spin - dt * light * 220) % 360;
        wire.setAttribute('stroke-dashoffset', offset.toFixed(1));
        needle.setAttribute('transform', `rotate(${spin.toFixed(1)})`);
        requestAnimationFrame(flow);
      };
      requestAnimationFrame(flow);
    }
    const title = $('h1', day);
    if (!calm) {
      const words = title.textContent.trim().split(/\s+/);
      title.textContent = '';
      words.forEach((w, i) => {
        const span = document.createElement('span');
        span.textContent = w;
        span.style.animationDelay = `${i * 90}ms`;
        title.append(span, ' ');
      });
    }
  }

  /* panels dropping onto a roof (landing slider and the order form) */
  const fill = (svg, count) => $$('.r-panel', svg).forEach((p, i) => {
    p.style.transitionDelay = calm ? '0ms' : `${(i % 12) * 35}ms`;
    p.classList.toggle('on', i < count);
  });
  const BANDS = [['under 10,000', '1–3', 4], ['10,000 to 20,000', '3–5', 7], ['20,000 to 40,000', '5–10', 14],
    ['40,000 to 80,000', '10–15', 23], ['over 80,000', '15+', 29]];
  const play = $('[data-play]');
  if (play) {
    const slider = $('[data-bill-range]', play);
    const show = () => {
      const [bill, kw, panels] = BANDS[Number(slider.value)];
      $('[data-bill-text]', play).textContent = bill;
      $('[data-kw-text]', play).textContent = kw;
      $('[data-panels-text]', play).textContent = panels;
      slider.setAttribute('aria-valuetext', `PKR ${bill}`);
      fill(play, panels);
    };
    slider.addEventListener('input', show);
    new IntersectionObserver((entries, seen) => {
      if (entries[0].isIntersecting) { show(); seen.disconnect(); }
    }, { threshold: 0.3 }).observe(play);
  }
  const bill = $('[data-bill]');
  const roof = bill && $('[data-roof]', bill.form);
  if (roof) {
    const update = () => {
      const index = bill.selectedIndex - 1;
      fill(roof, index < 0 ? 0 : BANDS[index][2]);
    };
    bill.addEventListener('change', update);
    update();
  }

  const journey = $('[data-journey]');
  if (journey) {
    new IntersectionObserver((entries, seen) => {
      if (entries[0].isIntersecting) { journey.classList.add('go'); seen.disconnect(); }
    }, { threshold: 0.25 }).observe(journey);
  }

  if (calm) return;

  /* order sent: a burst from the tick */
  const tick = $('.success .tick');
  if (tick) {
    const box = tick.getBoundingClientRect();
    for (let i = 0; i < 70; i += 1) {
      const bit = document.createElement('i');
      bit.className = 'spark';
      bit.style.left = `${box.left + box.width / 2}px`;
      bit.style.top = `${box.top + box.height / 2}px`;
      document.body.appendChild(bit);
      const angle = Math.random() * Math.PI * 2;
      const far = 90 + Math.random() * 220;
      bit.animate([{ transform: 'translate(0, 0) rotate(0)', opacity: 1 },
        { transform: `translate(${Math.cos(angle) * far}px, ${Math.sin(angle) * far + 180}px) rotate(${Math.random() * 720}deg)`, opacity: 0 }],
      { duration: 1100 + Math.random() * 700, delay: 350, easing: 'cubic-bezier(.15,.7,.4,1)', fill: 'both' }).onfinish = () => bit.remove();
    }
  }

  /* lists and boards arrive one after another */
  $$('.content tbody tr, .content .col .lead-card, .content .list li').slice(0, 24).forEach((el, i) => {
    el.animate([{ opacity: 0, transform: 'translateX(-18px)' }, { opacity: 1, transform: 'none' }],
      { duration: 420, delay: 80 + i * 45, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' });
  });

  /* Sunny watches the pointer */
  const eyes = $$('.bot-eyes');
  if (eyes.length) {
    document.addEventListener('pointermove', (e) => eyes.forEach((g) => {
      const box = g.ownerSVGElement.getBoundingClientRect();
      if (!box.width) return;
      const dx = e.clientX - (box.left + box.width / 2);
      const dy = e.clientY - (box.top + box.height / 2);
      const len = Math.hypot(dx, dy) || 1;
      $$('circle', g).forEach((c) => { c.style.translate = `${(dx / len) * 1.6}px ${(dy / len) * 1.6}px`; });
    }), { passive: true });
  }
});
