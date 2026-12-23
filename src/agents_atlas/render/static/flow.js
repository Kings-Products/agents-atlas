/* Agents Atlas: the drawings. Positions come with the page; this moves them when files are opened
   or nodes are filtered out, with the same arithmetic, and shows where a line was written. */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
  const TOP = 45, GAP = 8, BOTTOM = 24, MIDDLE = 17.15;
  const fold = (t) => String(t).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const press = (button, on) => button.setAttribute('aria-pressed', String(on));
  const graphs = $$('[data-graph]');
  if (!graphs.length) return;
  const body = document.body;
  const card = document.createElement('div');
  card.className = 'wire-card';
  card.hidden = true;
  card.setAttribute('role', 'dialog');
  card.setAttribute('aria-label', 'Where it is written');
  body.append(card);
  let picked = [], origin = null;

  function layout(graph) {
    const draw = $('[data-draw]', graph);
    if (!draw) return;
    const columns = $$('.fcol', draw).map((column) => {
      const nodes = $$('.fnode', column).filter((n) => !n.hidden);
      column.hidden = !nodes.length;
      return nodes.map((node) => {
        const open = $('details[open]', node);
        node.style.height = open ? 'auto' : `${node.dataset.h}px`;
        return { node, height: open ? node.offsetHeight || Number(node.dataset.h) : Number(node.dataset.h) };
      });
    }).filter((c) => c.length);
    const inner = Math.max(0, ...columns.map((c) => c.reduce((sum, n) => sum + n.height, 0) + GAP * (c.length - 1)));
    const tops = {};
    columns.forEach((nodes) => {
      const free = inner - nodes.reduce((sum, n) => sum + n.height, 0) - GAP * (nodes.length - 1);
      let y = TOP + free / (2 * nodes.length);
      nodes.forEach(({ node, height }) => {
        node.style.top = `${y}px`;
        tops[node.dataset.node] = y;
        y += height + GAP + free / nodes.length;
      });
    });
    const total = TOP + inner + BOTTOM;
    draw.style.height = `${total}px`;
    const svg = $('.wires', draw);
    svg.setAttribute('viewBox', `0 0 1070 ${total}`);
    $$('.wire', svg).forEach((wire) => {
      const a = tops[wire.dataset.a], b = tops[wire.dataset.b];
      wire.toggleAttribute('hidden', a === undefined || b === undefined);
      if (a === undefined || b === undefined) return;
      const [x1, c1, c2, x2, head] = wire.dataset.x.split(' ').map(Number);
      const [da, db] = wire.dataset.o.split(' ').map(Number);
      const y1 = a + MIDDLE + da, y2 = b + MIDDLE + db;
      $$('.hit, .ink', wire).forEach((p) => p.setAttribute('d', `M${x1} ${y1}C${c1} ${y1} ${c2} ${y2} ${x2} ${y2}`));
      const tip = $('.tip', wire);
      if (tip) tip.setAttribute('d', `M${x2 - 6 * head} ${y2 - 4}L${x2} ${y2}L${x2 - 6 * head} ${y2 + 4}`);
    });
  }

  /* the lines of the node under the pointer or the focus stand out, its mentions included */
  function heat(graph, node) {
    const near = new Set([node]);
    $$('.wire', graph).forEach((wire) => {
      const on = node !== null && (wire.dataset.a === node || wire.dataset.b === node);
      if (on) near.add(wire.dataset.a).add(wire.dataset.b);
      wire.classList.toggle('on', on || picked.includes(wire.dataset.w));
      wire.classList.toggle('off', !on && !picked.includes(wire.dataset.w) && (node !== null || picked.length > 0));
    });
    $$('.fnode', graph).forEach((n) => {
      n.classList.toggle('dim', node !== null && !near.has(n.dataset.node));
      n.classList.toggle('hot', n.dataset.node === node);
    });
  }
  const paint = () => graphs.forEach((graph) => heat(graph, null));

  function close(restore) {
    if (card.hidden) return;
    card.hidden = true;
    picked = [];
    paint();
    if (restore && origin) origin.focus();
  }
  function show(wires, from) {
    origin = from;
    picked = wires.map((w) => w.dataset.w);
    card.textContent = '';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn';
    button.textContent = 'Close';
    button.addEventListener('click', () => close(true));
    card.append(button);
    if (wires.length > 1) {
      const count = document.createElement('p');
      count.className = 'label';
      count.textContent = `${wires.length} lines here`;
      card.append(count);
    }
    picked.forEach((ident) => {
      const said = document.getElementById(ident);
      if (!said) return;
      const entry = said.cloneNode(true);
      entry.removeAttribute('id');
      card.append(entry);
    });
    card.hidden = false;
    card.scrollTop = 0;
    paint();
    button.focus();
  }

  graphs.forEach((graph) => {
    const svg = $('.wires', graph);
    let hot = null;
    const set = (node) => { if (node !== hot) { hot = node; heat(graph, node); } };
    graph.addEventListener('pointerover', (event) => {
      if (event.pointerType === 'touch') return;
      const node = event.target.closest('.fnode');
      set(node ? node.dataset.node : null);
    });
    graph.addEventListener('pointerleave', () => set(null));
    graph.addEventListener('focusin', (event) => {
      const node = event.target.closest('.fnode');
      if (node) set(node.dataset.node);
    });
    graph.addEventListener('focusout', () => set(null));
    $$('.fnode details', graph).forEach((d) => d.addEventListener('toggle', () => layout(graph)));
    if (!svg) return;
    svg.addEventListener('click', (event) => {
      const wire = event.target.closest('.wire');
      if (!wire) return;
      event.preventDefault();
      /* a click from the keyboard has no point: it means this line. One from the pointer shows
         every line that passes under it, so that none is covered by another. */
      const under = event.detail ? document.elementsFromPoint(event.clientX, event.clientY) : [];
      const found = under.map((e) => e.closest('.wire')).filter((w) => w && svg.contains(w));
      show([...new Set([wire, ...found])], wire);
    });
    svg.addEventListener('keydown', (event) => {
      const wire = event.target.closest('g.wire');
      if (!wire || (event.key !== 'Enter' && event.key !== ' ')) return;
      event.preventDefault();
      show([wire], wire);
    });
  });

  /* tools of the page */
  const state = { q: '', plugin: '' };
  const empty = $('[data-flow-empty]');
  function filter() {
    const query = fold(state.q.trim());
    const mentions = body.classList.contains('flow-mentions');
    let any = false;
    graphs.forEach((graph) => {
      const name = graph.dataset.graph;
      const named = !query || fold(name).includes(query);
      const all = $$('.fnode', graph), rows = $$('.lrow', graph);
      /* a node of another plugin that is only mentioned is there while mentions are */
      const nodes = all.filter((n) => mentions || !('aside' in n.dataset));
      const hit = new Set(nodes.filter((n) => named || fold(n.dataset.text).includes(query)).map((n) => n.dataset.node));
      const keep = new Set(hit);
      $$('.wire:not(.mentions)', graph).forEach((w) => {
        if (hit.has(w.dataset.a)) keep.add(w.dataset.b);
        if (hit.has(w.dataset.b)) keep.add(w.dataset.a);
      });
      all.forEach((n) => { n.hidden = !keep.has(n.dataset.node) || !nodes.includes(n); });
      rows.forEach((r) => { r.hidden = !named && !fold(r.dataset.text).includes(query); });
      const drawing = $('.fscroll', graph);
      const left = drawing && getComputedStyle(drawing).display !== 'none'
        ? keep.size > 0 : rows.some((r) => !r.hidden);
      graph.hidden = Boolean(state.plugin && state.plugin !== name) || (!left && Boolean(query));
      any = any || !graph.hidden;
      if (!graph.hidden) layout(graph);
    });
    if (empty) empty.hidden = any;
    const said = $('[data-flow-said]');
    if (said) said.textContent = any ? '' : 'Nothing in the drawing matches.';
  }
  document.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (button && button.dataset.view) {
      body.classList.toggle('flow-as-list', button.dataset.view === 'list');
      $$('[data-view]').forEach((v) => press(v, v.dataset.view === button.dataset.view));
      filter();
      close(false);
    } else if (button && 'mentions' in button.dataset) {
      const on = body.classList.toggle('flow-mentions');
      $$('[data-mentions]').forEach((b) => press(b, on));
      filter();
      close(false);
    } else if (button && 'files' in button.dataset) {
      const open = button.getAttribute('aria-pressed') !== 'true';
      press(button, open);
      button.textContent = open ? 'Close all files' : 'Open all files';
      $$('.node-files').forEach((d) => { d.open = open; });
      graphs.forEach(layout);
    } else if (button && 'flowPlugin' in button.dataset) {
      state.plugin = button.dataset.flowPlugin;
      $$('[data-flow-plugin]').forEach((b) => press(b, b === button));
      filter();
    } else if (button && 'flowClear' in button.dataset) {
      state.q = state.plugin = '';
      $('[data-flow-q]').value = '';
      $$('[data-flow-plugin]').forEach((b) => press(b, b.dataset.flowPlugin === ''));
      if ($('[data-flow-select]')) $('[data-flow-select]').value = '';
      filter();
      $('[data-flow-q]').focus();
    } else if (!card.hidden && !card.contains(event.target) && !event.target.closest('.wire')) close(false);
  });
  matchMedia('(max-width: 1100px)').addEventListener('change', filter);
  const search = $('[data-flow-q]');
  if (search) search.addEventListener('input', () => { state.q = search.value; filter(); });
  const select = $('[data-flow-select]');
  if (select) select.addEventListener('change', () => { state.plugin = select.value; filter(); });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') close(true); });
})();
