/* A graph of cards: edges drawn from the measured cards, zoom, highlight, expand and the values
   an edge passes. It only reads the markup of templates/partials/cardgraph.html. */
(function () {
  'use strict';
  const SVG = 'http://www.w3.org/2000/svg';
  const CORNER = 6, MARKER_GAP = 2, MARKER_AT = [0.5, 0.35, 0.65, 0.2, 0.8, 0.12, 0.88];
  const state = new WeakMap(); // graph -> { scale, values, pinned, shown }

  const curve = (x1, y1, x2, y2) => {
    const mid = (x2 - x1) / 2;
    return `M${x1} ${y1} C${x1 + mid} ${y1} ${x2 - mid} ${y2} ${x2} ${y2}`;
  };

  /* leaves a card to the right, runs along `lane` above the cards, enters the target on its left */
  const detour = (from, to, start, end, lane) => {
    const r = CORNER;
    return `M${from.x} ${from.y} H${start - r} Q${start} ${from.y} ${start} ${from.y - r} V${lane + r} `
      + `Q${start} ${lane} ${start + r} ${lane} H${end - r} Q${end} ${lane} ${end} ${lane + r} `
      + `V${to.y - r} Q${end} ${to.y} ${end + r} ${to.y} H${to.x}`;
  };

  const spotOn = (path, size, placed) => {
    const length = path.getTotalLength();
    const spots = MARKER_AT.map((fraction) => {
      const point = path.getPointAtLength(length * fraction);
      const room = Math.min(Infinity, ...placed.map((o) => Math.hypot(point.x - o.x, point.y - o.y) - size));
      return { x: point.x, y: point.y, room };
    });
    return spots.find((s) => s.room >= MARKER_GAP) || spots.reduce((best, s) => (s.room > best.room ? s : best));
  };

  const icon = (graph, name) =>
    `<svg class="cg-icon" aria-hidden="true"><use href="#${graph.closest('[data-cg]').dataset.cg}-i-${name}"/></svg>`;
  const titleOf = (graph, number) => graph.querySelector(`.cg-card[data-card="${number}"] .cg-name`).textContent;

  const highlight = (graph, card) => {
    const on = card !== null && card !== undefined;
    state.get(graph).shown = card;
    graph.classList.toggle('has-hl', on);
    const touches = (el) => on && (el.dataset.from === card || el.dataset.to === card);
    graph.querySelectorAll('.cg-edges path, .cg-mark').forEach((el) => el.classList.toggle('hl', touches(el)));
    graph.querySelectorAll('.cg-card').forEach((el) => el.classList.toggle('is-hl', on && el.dataset.card === card));
  };

  const hint = (figure) => {
    const view = figure.querySelector('.cg-view');
    const over = view.scrollWidth > view.clientWidth + 2;
    figure.classList.toggle('can-right', over && view.scrollLeft + view.clientWidth < view.scrollWidth - 2);
    figure.classList.toggle('can-left', over && view.scrollLeft > 2);
    figure.querySelector('.cg-more').hidden = !over;
  };

  const applyZoom = (graph) => {
    const { scale } = state.get(graph);
    const figure = graph.closest('.cg-figure');
    const wrapper = graph.parentElement;
    const stacked = getComputedStyle(graph).display === 'block';
    graph.style.transform = stacked ? '' : `scale(${scale})`;
    wrapper.style.width = stacked ? '' : `${graph.offsetWidth * scale}px`;
    wrapper.style.height = stacked ? '' : `${graph.offsetHeight * scale}px`;
    figure.querySelector('.cg-pct').textContent = `${Math.round(scale * 100)}%`;
    hint(figure);
  };

  const draw = (graph) => {
    const svg = graph.querySelector('.cg-edges');
    svg.replaceChildren();
    /* a redraw must not take the focus from a marker */
    const focused = document.activeElement && document.activeElement.closest('.cg-mark');
    const held = focused && graph.contains(focused) ? `[data-from="${focused.dataset.from}"][data-to="${focused.dataset.to}"]` : null;
    graph.querySelectorAll('.cg-mark').forEach((mark) => mark.remove());
    if (getComputedStyle(graph).display === 'block') { applyZoom(graph); return; }
    const data = state.get(graph);
    const edges = [];
    graph.querySelectorAll('.cg-card').forEach((card) => {
      card.dataset.needs.split(' ').filter(Boolean).forEach((n) => edges.push({ from: n, to: card.dataset.card }));
    });
    const column = (number) => Number(graph.querySelector(`.cg-card[data-card="${number}"]`).dataset.col);
    edges.forEach((e) => { e.a = column(e.from); e.b = column(e.to); });
    /* edges that skip a column run above the cards; two share a lane when their columns do not overlap */
    const lanes = [];
    edges.filter((e) => e.b - e.a > 1).sort((x, y) => (x.b - x.a) - (y.b - y.a) || x.a - y.a).forEach((e) => {
      let at = lanes.findIndex((taken) => taken.every((o) => e.b <= o.a || e.a >= o.b));
      if (at < 0) at = lanes.push([]) - 1;
      lanes[at].push(e);
      e.lane = at;
    });
    const size = (name) => parseFloat(getComputedStyle(graph).getPropertyValue(name)) || 0;
    graph.style.setProperty('--cg-pad', `${12 + lanes.length * size('--cg-lane')}px`);
    const box = graph.getBoundingClientRect();
    const cards = {};
    graph.querySelectorAll('.cg-card').forEach((card) => {
      const r = card.getBoundingClientRect();
      cards[card.dataset.card] = {
        l: (r.left - box.left) / data.scale, r: (r.right - box.left) / data.scale,
        y: (r.top - box.top) / data.scale + 20,
      };
    });
    const style = getComputedStyle(graph);
    const top = parseFloat(style.paddingTop) || 0;
    const gap = parseFloat(style.columnGap) || 0;
    const add = (tag, attrs) => {
      const el = document.createElementNS(SVG, tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
      svg.appendChild(el);
      return el;
    };
    /* how many lines go up or down in each gap between columns, so that they all fit in it */
    const crowd = [];
    edges.filter((e) => e.lane !== undefined).forEach((e) => {
      crowd[e.a] = (crowd[e.a] || 0) + 1;
      crowd[e.b - 1] = (crowd[e.b - 1] || 0) + 1;
    });
    const used = [];
    /* the offset, from the left side of a gap, of its next line */
    const slot = (at) => {
      used[at] = (used[at] || 0) + 1;
      return 6 + used[at] * Math.min(8, (gap - 12) / crowd[at]);
    };
    const placed = [];
    edges.forEach((edge) => {
      const from = cards[edge.from], to = cards[edge.to];
      let d;
      if (edge.lane === undefined) d = curve(from.r, from.y, to.l, to.y);
      else {
        const lane = top - size('--cg-lane-first') - edge.lane * size('--cg-lane');
        d = detour({ x: from.r, y: from.y }, { x: to.l, y: to.y },
          from.r + slot(edge.a), to.l - gap + slot(edge.b - 1), lane);
      }
      const path = add('path', { d, 'data-from': edge.from, 'data-to': edge.to });
      add('circle', { cx: from.r, cy: from.y, r: 3 });
      add('circle', { cx: to.l, cy: to.y, r: 3 });
      const passed = data.values.find((v) => String(v.from) === edge.from && String(v.to) === edge.to);
      if (!passed) return;
      const spot = spotOn(path, size('--cg-marker'), placed);
      placed.push(spot);
      const mark = document.createElement('button');
      mark.type = 'button';
      mark.className = 'cg-mark';
      mark.innerHTML = icon(graph, 'value');
      mark.style.left = `${spot.x}px`;
      mark.style.top = `${spot.y}px`;
      mark.dataset.from = edge.from;
      mark.dataset.to = edge.to;
      mark.setAttribute('aria-haspopup', 'dialog');
      mark.setAttribute('aria-expanded', 'false');
      mark.setAttribute('aria-label', `${titleOf(graph, edge.from)} passes to ${titleOf(graph, edge.to)}: ${passed.values.join(', ')}`);
      graph.appendChild(mark);
    });
    svg.setAttribute('width', graph.scrollWidth);
    svg.setAttribute('height', graph.scrollHeight);
    applyZoom(graph);
    highlight(graph, data.shown);
    if (held) graph.querySelector(`.cg-mark${held}`)?.focus({ preventScroll: true });
    /* an open popover now belongs to the new marker of the same edge */
    if (trigger && !trigger.isConnected) {
      const again = graph.querySelector(`.cg-mark[data-from="${trigger.dataset.from}"][data-to="${trigger.dataset.to}"]`);
      if (again) { trigger = again; again.setAttribute('aria-expanded', 'true'); }
    }
  };

  const setScale = (graph, scale) => {
    state.get(graph).scale = Math.max(0.4, Math.min(1.6, Math.round(scale * 100) / 100));
    close(false);
    applyZoom(graph);
  };

  const zoom = (control) => {
    const figure = control.closest('.cg-figure');
    const graph = figure.querySelector('.cg-graph');
    const { scale } = state.get(graph);
    if (control.dataset.cgZoom === 'in') return setScale(graph, scale + 0.1);
    if (control.dataset.cgZoom === 'out') return setScale(graph, scale - 0.1);
    const view = figure.querySelector('.cg-view');
    const style = getComputedStyle(view);
    const room = view.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    return setScale(graph, Math.min(1, room / graph.offsetWidth));
  };

  let trigger = null;
  let openedAt = 0; // where the graph was scrolled to when the popover opened
  function close(focus) {
    document.querySelectorAll('.cg-pop').forEach((pop) => { pop.hidden = true; pop.replaceChildren(); });
    if (trigger) {
      trigger.setAttribute('aria-expanded', 'false');
      if (focus) trigger.focus({ preventScroll: true });
    }
    trigger = null;
  }

  /* built node by node: the values are text of the repository */
  const open = (mark) => {
    const graph = mark.closest('.cg-graph');
    const figure = mark.closest('.cg-figure');
    const pop = figure.querySelector('.cg-pop');
    const passed = state.get(graph).values.find((v) => String(v.from) === mark.dataset.from && String(v.to) === mark.dataset.to);
    close(false);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn cg-close';
    button.setAttribute('aria-label', 'Close');
    button.innerHTML = icon(graph, 'close');
    button.addEventListener('click', () => close(true));
    const heading = document.createElement('h3');
    heading.id = `${pop.id}-title`;
    heading.textContent = `${titleOf(graph, mark.dataset.from)} passes to ${titleOf(graph, mark.dataset.to)}`;
    const list = document.createElement('ul');
    passed.values.forEach((value) => {
      const row = document.createElement('li');
      row.textContent = value;
      list.append(row);
    });
    pop.append(button, heading, list);
    pop.setAttribute('aria-labelledby', heading.id);
    pop.hidden = false;
    const frame = figure.getBoundingClientRect();
    const at = mark.getBoundingClientRect();
    const left = at.left - frame.left + at.width / 2 - pop.offsetWidth / 2;
    pop.style.left = `${Math.max(8, Math.min(left, frame.width - pop.offsetWidth - 8))}px`;
    pop.style.top = `${at.bottom - frame.top + 8}px`;
    trigger = mark;
    openedAt = graph.closest('.cg-view').scrollLeft;
    mark.setAttribute('aria-expanded', 'true');
    button.focus();
  };

  const setOpen = (head, on) => {
    head.setAttribute('aria-expanded', String(on));
    head.closest('.cg-card').classList.toggle('is-open', on);
    head.closest('.cg-card').querySelector('.cg-steps').hidden = !on;
  };

  document.querySelectorAll('[data-cg]').forEach((root) => {
    const graph = root.querySelector('.cg-graph');
    let values = [];
    try { values = JSON.parse(root.querySelector('.cg-data').textContent); } catch (e) { /* no values */ }
    state.set(graph, { scale: 1, values, pinned: null, shown: null });
    const heads = [...graph.querySelectorAll('button.cg-head')];
    const all = root.querySelector('[data-cg-all]');
    const sync = () => {
      if (all) all.textContent = heads.every((h) => h.getAttribute('aria-expanded') === 'true') ? 'Collapse all' : 'Expand all';
    };
    if (all) all.hidden = false;
    /* from here on the lines say what the cards otherwise say in words */
    root.classList.add('is-drawn');
    root.querySelectorAll('.cg-zoom-tools, .cg-legend .cg-drawn').forEach((el) => { el.hidden = false; });
    root.addEventListener('click', (event) => {
      const head = event.target.closest('.cg-head');
      const control = event.target.closest('[data-cg-zoom]');
      const mark = event.target.closest('button.cg-mark');
      if (control) zoom(control);
      else if (mark) { if (trigger === mark) close(true); else open(mark); }
      else if (all && event.target.closest('[data-cg-all]')) {
        const on = all.textContent === 'Expand all';
        heads.forEach((h) => setOpen(h, on));
        sync();
      } else if (head) {
        if (head.hasAttribute('aria-controls')) setOpen(head, head.getAttribute('aria-expanded') !== 'true');
        const card = head.closest('.cg-card').dataset.card;
        const data = state.get(graph);
        data.pinned = data.pinned === card ? null : card;
        highlight(graph, data.pinned);
        sync();
      }
    });
    graph.addEventListener('mouseover', (e) => { const card = e.target.closest('.cg-card'); if (card) highlight(graph, card.dataset.card); });
    graph.addEventListener('mouseleave', () => highlight(graph, state.get(graph).pinned));
    graph.addEventListener('focusin', (e) => { const card = e.target.closest('.cg-card'); if (card) highlight(graph, card.dataset.card); });
    graph.addEventListener('focusout', (e) => {
      if (!graph.contains(e.relatedTarget)) highlight(graph, state.get(graph).pinned);
    });
    const view = root.querySelector('.cg-view');
    view.addEventListener('scroll', () => {
      hint(graph.closest('.cg-figure'));
      if (trigger && graph.contains(trigger) && view.scrollLeft !== openedAt) {
        close(root.querySelector('.cg-pop').contains(document.activeElement));
      }
    }, { passive: true });
    draw(graph);
    const observer = new ResizeObserver(() => draw(graph));
    observer.observe(graph);
    observer.observe(graph.closest('.cg-view'));
    document.fonts.ready.then(() => draw(graph));
  });

  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && trigger) close(true); });
  document.addEventListener('click', (event) => {
    if (trigger && !event.target.closest('.cg-pop, button.cg-mark')) close(false);
  });
})();
