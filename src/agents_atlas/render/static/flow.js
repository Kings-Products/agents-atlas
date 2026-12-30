/* Agents Atlas: the tools of the drawings and of their lists. The library draws the lines, places
   the boxes and shows where a line was written; this says which are left out and keeps the filters in
   the address. */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
  const fold = (t) => String(t).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const press = (button, on) => button.setAttribute('aria-pressed', String(on));
  const graphs = $$('[data-graph]');
  if (!graphs.length) return;
  const body = document.body;
  /* ask the drawings of an element to place their boxes again, or to close what a line opened */
  const tell = (event, r) => $$('.yf-map', r).forEach((map) => map.dispatchEvent(new CustomEvent(event)));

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
      const all = $$('.yf-node', graph), rows = $$('.lrow', graph);
      /* a node of another plugin that is only mentioned is there while mentions are */
      const nodes = all.filter((n) => state.mentions || !('aside' in n.dataset));
      const hit = new Set(nodes.filter((n) => named || fold(n.dataset.text).includes(query)).map((n) => n.dataset.node));
      const keep = new Set(hit);
      $$('.yf-wire:not(.yf-weak)', graph).forEach((w) => {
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
      const drawing = $('.yf-map-scroll', graph);
      const drawn = drawing && getComputedStyle(drawing).display !== 'none';
      const left = drawn ? keep.size > 0 : unlinked || rows.some((row) => !row.hidden);
      graph.hidden = Boolean(state.plugin && state.plugin !== name) || (!left && Boolean(query));
      any = any || !graph.hidden;
      if (!graph.hidden) tell('yf:layout', graph);
    });
    if (empty) empty.hidden = any;
    const said = $('[data-flow-said]');
    if (said) said.textContent = any ? '' : 'Nothing in the drawing matches.';
  }

  /* make the page and its controls show the state */
  function apply() {
    body.classList.toggle('flow-as-list', state.list);
    body.classList.toggle('flow-mentions', state.mentions);
    $$('.yf-map').forEach((map) => map.classList.toggle('yf-weak-shown', state.mentions));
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
    tell('yf:close');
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
    if (!button) return;
    if (button.dataset.view) {
      change({ list: button.dataset.view === 'list' });
    } else if ('mentions' in button.dataset) {
      change({ mentions: !state.mentions });
    } else if ('files' in button.dataset) {
      const open = button.getAttribute('aria-pressed') !== 'true';
      press(button, open);
      button.textContent = open ? 'Close all files' : 'Open all files';
      $$('.yf-files, .node-files').forEach((d) => { d.open = open; });
      graphs.forEach((graph) => tell('yf:layout', graph));
    } else if ('flowPlugin' in button.dataset) {
      change({ plugin: button.dataset.flowPlugin });
    } else if ('flowClear' in button.dataset) {
      change({ q: '', plugin: '' });
      if (search) search.focus();
    }
  });
  if (search) search.addEventListener('input', () => change({ q: search.value }));
  if (select) select.addEventListener('change', () => change({ plugin: select.value }));
  addEventListener('hashchange', () => { if (!location.hash || location.hash.includes('=')) read(); });

  /* which boxes and rows a filter keeps depends on whether the drawing has the room */
  const main = $('main');
  let width = main.clientWidth;
  new ResizeObserver(() => {
    if (main.clientWidth === width) return;
    width = main.clientWidth;
    setTimeout(filter);
  }).observe(main);
  read();
})();
