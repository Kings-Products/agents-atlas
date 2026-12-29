/* Agents Atlas: the drawings. Positions come with the page; this moves them when files are opened
   or nodes are filtered out, with the same arithmetic, shows where a line was written and keeps the
   filters in the address. */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
  const TOP = 45, GAP = 8, BOTTOM = 24, MIDDLE = 17.15, WIDTH = 1070, NARROWEST = 900;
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

  /* The horizontal positions of a line in a drawing narrower than the one the page was made for:
     the columns have moved, so each end goes to the side of its column it was on. */
  function across(draw, wire, x1, c1, c2, x2) {
    const unit = WIDTH / draw.clientWidth;
    const columns = [wire.dataset.a, wire.dataset.b]
      .map((id) => $(`.fnode[data-node="${id}"]`, draw).closest('.fcol'));
    const ends = [x1, x2].map((x, i) => {
      const column = columns[i];
      const from = parseFloat(column.style.getPropertyValue('--left')) * WIDTH / 100;
      const to = from + parseFloat(column.style.getPropertyValue('--width')) * WIDTH / 100;
      const right = Math.abs(x - to) < Math.abs(x - from);
      return { right, x: (column.offsetLeft + (right ? column.offsetWidth : 0)) * unit };
    });
    const [a, b] = ends;
    const end = b.x + (b.right ? 3 : -3);
    if (columns[0] !== columns[1]) {
      const half = (end - a.x) / 2;
      return [a.x, a.x + half, end - half, end];
    }
    /* a line inside a column leaves it, without leaving the drawing */
    const room = (a.right ? WIDTH - a.x : a.x) - 2;
    const out = Math.sign(c1 - x1) * Math.min(Math.abs(c1 - x1), room);
    return [a.x, a.x + out, end + out, end];
  }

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
      let [x1, c1, c2, x2, head] = wire.dataset.x.split(' ').map(Number);
      if (draw.clientWidth && draw.clientWidth < NARROWEST) [x1, c1, c2, x2] = across(draw, wire, x1, c1, c2, x2);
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
    /* only a script makes a line open something, so only then is it announced as a button */
    $$('.wire', svg).forEach((wire) => {
      wire.setAttribute('role', 'button');
      wire.setAttribute('aria-haspopup', 'dialog');
      if (!wire.hasAttribute('href')) wire.setAttribute('tabindex', '0');
    });
    svg.addEventListener('click', (event) => {
      const wire = event.target.closest('.wire');
      if (!wire) return;
      /* a modified click on a link stays the browser's: new tab, new window, download */
      const modified = event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
      if (modified && wire.hasAttribute('href')) return;
      event.preventDefault();
      /* a click from the keyboard has no point: it means this line. One from the pointer shows
         every line that passes under it, so that none is covered by another. */
      const under = event.detail ? document.elementsFromPoint(event.clientX, event.clientY) : [];
      const found = under.map((e) => e.closest('.wire')).filter((w) => w && svg.contains(w));
      show([...new Set([wire, ...found])], wire);
    });
    svg.addEventListener('keydown', (event) => {
      const wire = event.target.closest('.wire');
      /* Enter on a link already arrives as a click */
      if (!wire || (event.key !== ' ' && (event.key !== 'Enter' || wire.hasAttribute('href')))) return;
      event.preventDefault();
      show([wire], wire);
    });
  });

  /* tools of the page. Their state is in the address, so that going back or reloading keeps it;
     whatever is found there is only compared or shown as text. */
  /* the page says whether it starts with the mentions shown */
  const mentionsFirst = Boolean($('[data-mentions][aria-pressed="true"]'));
  const state = { q: '', plugin: '', list: false, mentions: mentionsFirst };
  const empty = $('[data-flow-empty]');
  const search = $('[data-flow-q]');
  const select = $('[data-flow-select]');
  /* the drawing of the hooks of a plugin is named apart, and belongs to the plugin */
  const owner = (graph) => graph.dataset.of || graph.dataset.graph;
  const names = graphs.map(owner);

  function showWhy(row, names) {
    const why = $('.why', row);
    if (!why) return;
    why.hidden = !names.length;
    why.textContent = names.length ? `Matches ${names.join(', ')}, which it only mentions` : '';
  }
  /* The state a fold of items with no link goes back to: how the page starts it, until the person
     opens or closes it. */
  $$('.lone details').forEach((details) => { details.dataset.rest = String(details.open); });
  let searched = '';
  /* A new filter opens the fold it finds an item in, and clearing the filter puts it back. Anything
     else that filters again leaves it alone. Says whether any of its items is left. */
  function filterUnlinked(graph, query, named, changed) {
    const lone = $('.lone', graph);
    if (!lone) return false;
    const details = $('details', lone), items = $$('li', lone);
    items.forEach((item) => { item.hidden = !named && !fold(item.dataset.text).includes(query); });
    const left = items.filter((item) => !item.hidden).length;
    lone.hidden = !left;
    $('[data-count]', lone).textContent = left;
    if (changed && !query) details.open = details.dataset.rest === 'true';
    else if (changed && left) details.open = true;
    return left > 0;
  }
  function filter() {
    const query = fold(state.q.trim());
    const changed = query !== searched;
    searched = query;
    let any = false;
    graphs.forEach((graph) => {
      const name = owner(graph);
      const named = !query || fold(name).includes(query);
      const all = $$('.fnode', graph), rows = $$('.lrow', graph);
      /* a node of another plugin that is only mentioned is there while mentions are */
      const nodes = all.filter((n) => state.mentions || !('aside' in n.dataset));
      const hit = new Set(nodes.filter((n) => named || fold(n.dataset.text).includes(query)).map((n) => n.dataset.node));
      const keep = new Set(hit);
      $$('.wire:not(.mentions)', graph).forEach((w) => {
        if (hit.has(w.dataset.a)) keep.add(w.dataset.b);
        if (hit.has(w.dataset.b)) keep.add(w.dataset.a);
      });
      all.forEach((n) => { n.hidden = !keep.has(n.dataset.node) || !nodes.includes(n); });
      rows.forEach((row) => {
        const own = named || fold(row.dataset.text).includes(query);
        const mentioned = own ? [] : [...new Set($$('.lm .said-target .ref', row)
          .map((target) => target.textContent.trim()).filter((t) => fold(t).includes(query)))];
        row.hidden = !own && !mentioned.length;
        showWhy(row, state.mentions ? [] : mentioned);
      });
      const unlinked = filterUnlinked(graph, query, named, changed);
      const drawing = $('.fscroll', graph);
      const drawn = drawing && getComputedStyle(drawing).display !== 'none';
      const left = drawn ? keep.size > 0 : unlinked || rows.some((row) => !row.hidden);
      graph.hidden = Boolean(state.plugin && state.plugin !== name) || (!left && Boolean(query));
      any = any || !graph.hidden;
      if (!graph.hidden) layout(graph);
    });
    if (empty) empty.hidden = any;
    const said = $('[data-flow-said]');
    if (said) said.textContent = any ? '' : 'Nothing in the drawing matches.';
  }

  /* make the page and its controls show the state */
  function apply() {
    body.classList.toggle('flow-as-list', state.list);
    body.classList.toggle('flow-mentions', state.mentions);
    $$('[data-view]').forEach((v) => press(v, (v.dataset.view === 'list') === state.list));
    $$('[data-mentions]').forEach((b) => press(b, state.mentions));
    $$('[data-flow-plugin]').forEach((b) => press(b, b.dataset.flowPlugin === state.plugin));
    if (search && search.value !== state.q) search.value = state.q;
    if (select) select.value = state.plugin;
    filter();
  }
  function read() {
    const found = new URLSearchParams(location.hash.slice(1));
    const plugin = found.get('plugin');
    state.q = search ? (found.get('q') || '').slice(0, 200) : '';
    state.plugin = names.includes(plugin) && (select || $('[data-flow-plugin]')) ? plugin : '';
    state.list = found.get('view') === 'list' && Boolean($('[data-view]'));
    const asked = found.get('mentions');
    const mentions = asked === '1' || (asked !== '0' && mentionsFirst);
    state.mentions = mentions && Boolean($('[data-mentions]'));
    apply();
  }
  /* a change made with the controls */
  function change(values) {
    Object.assign(state, values);
    close(false);
    apply();
    const query = new URLSearchParams();
    if (state.q) query.set('q', state.q);
    if (state.plugin) query.set('plugin', state.plugin);
    if (state.list) query.set('view', 'list');
    if (state.mentions !== mentionsFirst) query.set('mentions', state.mentions ? '1' : '0');
    /* an anchor of the page is not ours to remove */
    const hash = query.toString();
    if (!hash && !location.hash.includes('=')) return;
    try { history.replaceState(null, '', hash ? `#${hash}` : location.pathname + location.search); } catch (e) { /* file:// in some browsers */ }
  }

  document.addEventListener('click', (event) => {
    const summary = event.target.closest('.lone summary');
    /* the click comes before the fold moves */
    if (summary) summary.parentElement.dataset.rest = String(!summary.parentElement.open);
    const button = event.target.closest('button');
    if (button && button.dataset.view) {
      change({ list: button.dataset.view === 'list' });
    } else if (button && 'mentions' in button.dataset) {
      change({ mentions: !state.mentions });
    } else if (button && 'files' in button.dataset) {
      const open = button.getAttribute('aria-pressed') !== 'true';
      press(button, open);
      button.textContent = open ? 'Close all files' : 'Open all files';
      $$('.node-files').forEach((d) => { d.open = open; });
      graphs.forEach(layout);
    } else if (button && 'flowPlugin' in button.dataset) {
      change({ plugin: button.dataset.flowPlugin });
    } else if (button && 'flowClear' in button.dataset) {
      change({ q: '', plugin: '' });
      if (search) search.focus();
    } else if (!card.hidden && !card.contains(event.target) && !event.target.closest('.wire')) close(false);
  });
  if (search) search.addEventListener('input', () => change({ q: search.value }));
  if (select) select.addEventListener('change', () => change({ plugin: select.value }));
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') close(true); });
  addEventListener('hashchange', () => { if (!location.hash || location.hash.includes('=')) read(); });

  /* the boxes are placed again when the room changes: names and files wrap differently */
  const main = $('main');
  let width = main.clientWidth;
  new ResizeObserver(() => {
    if (main.clientWidth === width) return;
    width = main.clientWidth;
    setTimeout(filter);
  }).observe(main);
  read();
})();
