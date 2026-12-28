/* Agents Atlas: theme, menu, tree, copy, search, long lists, and the filters and views of Home. */
(function () {
  'use strict';
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
  const html = document.documentElement;
  const root = html.dataset.root;
  const atlas = window.ATLAS || { find: [] };
  const escape = (t) => String(t).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const icon = (k) => `<svg class="i i-${k}" aria-hidden="true"><use href="#i-${k}"/></svg>`;
  const fold = (t) => String(t).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const address = (f) => escape(f.k === 'script' ? f.u : root + encodeURI(f.u));
  const store = (key, value) => { try { localStorage.setItem(key, value); } catch (e) { /* private window */ } };
  const expanded = (button, on) => button.setAttribute('aria-expanded', String(on));

  /* what the filters of Home and of a long list share: every word typed is somewhere in the text */
  const words = (query) => fold(query).split(/\s+/).filter(Boolean);
  const matches = (text, wanted) => wanted.every((w) => text.includes(w));
  const searched = (f) => fold(`${f.n} ${f.s} ${f.t}`);
  const clear = '<button type="button" class="link" data-clear>Clear</button>';
  const shownOf = (count, total) => `${count} of ${total} shown. ${clear}`;

  /* A list of more than MANY rows starts with its FIRST ones: ten rows of a table are about one
     screen of a computer. A shorter list stays whole, because a button that hides only a few rows
     costs a click and saves no scrolling; the gap between the two numbers makes every button hide
     more rows than it leaves. */
  const MANY = 20, FIRST = 10;
  let shortened = 0;

  /* The button that shows the rest of a list, or only its start again; null for a short list.
     Rows are left out with the class `over`, so that `hidden` stays the filters' own. `keep` names
     a row that is never left out. `whole(true)` shows every row and no button, for a filter.
     `kind` ends the spoken name of a button that has no heading to tell it from its neighbours. */
  function shorten(list, rows, keep = () => false, kind = '') {
    if (rows.length <= MANY) return null;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn';
    list.id = `long${++shortened}`;
    button.setAttribute('aria-controls', list.id);
    let all = false, filtered = false;
    const draw = () => {
      rows.forEach((row, n) => row.classList.toggle('over', !all && !filtered && n >= FIRST && !keep(row)));
      button.hidden = filtered;
      button.textContent = all ? `Show first ${FIRST}` : `Show all ${rows.length}`;
      if (kind) button.setAttribute('aria-label', `${button.textContent} ${kind}`);
      expanded(button, all);
    };
    button.addEventListener('click', () => {
      const added = rows.find((row) => row.classList.contains('over'));
      all = !all;
      draw();
      /* the focus goes on where the reading does: the first row that appeared, or the button,
         which has moved up with the end of the list */
      if (all) $('a', added).focus({ preventScroll: true });
      else button.scrollIntoView({ block: 'nearest' });
    });
    draw();
    return { button, whole: (on) => { filtered = on; draw(); } };
  }
  const inItem = (button) => {
    const item = document.createElement('li');
    item.className = 'more';
    item.append(button);
    return item;
  };

  /* theme */
  const themeName = () => { $('[data-theme-label]').textContent = html.dataset.theme === 'dark' ? 'Light' : 'Dark'; };
  $('[data-theme-btn]').addEventListener('click', () => {
    html.dataset.theme = html.dataset.theme === 'dark' ? 'light' : 'dark';
    store('agents-atlas-theme', html.dataset.theme);
    themeName();
  });
  themeName();

  /* menu on small screens */
  const burger = $('[data-menu]');
  const menu = $('#menu');
  function setMenu(open) {
    menu.classList.toggle('open', open);
    expanded(burger, open);
    $('span', burger).textContent = open ? 'Close' : 'Menu';
  }
  burger.addEventListener('click', () => {
    setMenu(!menu.classList.contains('open'));
    reveal();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !menu.classList.contains('open') || event.target.matches('[data-search]')) return;
    setMenu(false);
    burger.focus();
  });

  /* side tree: a page carries the items of its own plugin, the others are filled when opened */
  function fill(list, plugin) {
    let out = '';
    for (const kind of ['command', 'skill', 'agent']) {
      const found = atlas.find.filter((f) => f.g === plugin && f.k === kind);
      if (!found.length) continue;
      out += `<li class="tree-label">${{ command: 'Commands', skill: 'Skills', agent: 'Agents' }[kind]} <span class="count">${found.length}</span></li>`;
      out += found.map((f) => `<li><a class="ref ${kind}" href="${address(f)}">${icon(kind)}<span>${escape(f.n)}</span></a></li>`).join('');
    }
    /* hooks have no name to list: one line leads to their section */
    const held = atlas.find.find((f) => f.h && f.u === plugin);
    if (held) out += `<li class="tree-label tree-hooks"><a class="ref hook" href="${address(held)}#hooks">${icon('hook')}<span>Hooks <span class="count">${held.h}</span></span></a></li>`;
    list.innerHTML = out;
    shortTree(list);
  }
  /* each kind of a plugin in the sidebar is a list of its own */
  function shortTree(list) {
    $$('.tree-label', list).forEach((label) => {
      const rows = [];
      for (let row = label.nextElementSibling; row && !row.matches('.tree-label'); row = row.nextElementSibling) rows.push(row);
      /* a list of its own for the button to control, only where there is one */
      const group = document.createElement('ul');
      const kind = label.firstChild.textContent.trim().toLowerCase();
      const more = shorten(group, rows, (row) => Boolean($('[aria-current]', row)), kind);
      if (!more) return;
      const item = document.createElement('li');
      item.append(group);
      label.after(item);
      group.append(...rows);
      item.after(inItem(more.button));
    });
  }
  $$('.tree-plugin > ul').forEach(shortTree);
  $$('[data-tree]').forEach((button) => button.addEventListener('click', () => {
    const list = button.closest('.tree-plugin').lastElementChild;
    if (!list.firstElementChild) fill(list, button.dataset.tree);
    list.hidden = !list.hidden;
    expanded(button, !list.hidden);
  }));
  const side = $('.side nav:last-child');
  const here = $('.tree [aria-current]');
  /* brings the current page into view; in a closed menu there is nothing to scroll yet */
  function reveal() {
    if (!side || !here || side.scrollHeight <= side.clientHeight) return;
    side.scrollTop += here.getBoundingClientRect().top - side.getBoundingClientRect().top - side.clientHeight / 2;
  }
  reveal();

  /* diagrams: what draws them is loaded only once one is near the window */
  const near = new IntersectionObserver((seen) => {
    if (!seen.some((e) => e.isIntersecting)) return;
    near.disconnect();
    document.body.append(Object.assign(document.createElement('script'), { src: `${root}assets/diagrams.js` }));
  }, { rootMargin: '600px' });
  $$('[data-diagram]').forEach((block) => near.observe(block));

  /* copy */
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const field = document.createElement('textarea');
      field.value = text;
      field.style.cssText = 'position:fixed;opacity:0';
      document.body.append(field);
      field.select();
      const done = document.execCommand('copy');
      field.remove();
      return done;
    }
  }
  /* a button with its own label keeps it for screen readers, so what happened is said apart */
  const said = document.createElement('p');
  said.className = 'sr';
  said.setAttribute('role', 'status');
  /* inside the page: after the body it would add to the height of a short one */
  ($('main') || document.body).append(said);
  document.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-copy],[data-copy-code]');
    if (!button) return;
    const done = await copyText(button.dataset.copy ?? $('code', button.parentNode).textContent);
    const label = button.dataset.label ?? button.getAttribute('aria-label') ?? '';
    button.dataset.label = label;
    button.textContent = said.textContent = done ? 'Copied' : 'Select and copy';
    button.removeAttribute('aria-label');
    clearTimeout(button.timer);
    button.timer = setTimeout(() => {
      button.textContent = 'Copy';
      said.textContent = '';
      if (label) button.setAttribute('aria-label', label);
    }, 1600);
  });

  /* search everything */
  const input = $('[data-search]');
  const hits = $('#hits');
  const box = $('.search');
  const entries = atlas.find.map((f) => ({ ...f, fn: fold(f.n), ft: fold(`${f.s} ${f.t} ${f.p || ''}`) }));
  let at = -1;
  function results(query) {
    const wanted = words(query);
    return entries
      .filter((f) => wanted.every((w) => f.fn.includes(w) || f.ft.includes(w)))
      .map((f) => ({ f, rank: f.fn === wanted.join('-') ? 0 : f.fn.startsWith(wanted[0]) ? 1 : matches(f.fn, wanted) ? 2 : 3 }))
      .sort((a, b) => a.rank - b.rank)
      .slice(0, 50)
      .map((hit) => hit.f);
  }
  function mark(i) {
    const all = $$('[role=option]', hits);
    at = all.length ? (i + all.length) % all.length : -1;
    all.forEach((option, n) => option.setAttribute('aria-selected', String(n === at)));
    if (all[at]) {
      all[at].scrollIntoView({ block: 'nearest' });
      input.setAttribute('aria-activedescendant', all[at].id);
    } else input.removeAttribute('aria-activedescendant');
  }
  function close() {
    hits.hidden = true;
    expanded(input, false);
  }
  function show() {
    const query = input.value.trim();
    if (!query) { close(); return; }
    hits.hidden = false;
    expanded(input, true);
    const found = results(query);
    hits.innerHTML = found.length ? found.map((f, i) => (
      `<li role="presentation"><a role="option" id="hit${i}" tabindex="-1" href="${address(f)}"><span class="ref ${f.k}">${icon(f.k)}<span>${escape(f.n)}</span></span>` +
      `<span class="hit-where">${f.k === 'plugin' ? 'Plugin' : escape(f.p)}${f.k === 'script' ? icon('out') : ''}</span><span class="hit-say">${escape(f.s)}</span></a></li>`
    )).join('') : `<li class="hit-none">Nothing found for “${escape(query)}”.</li>`;
    hits.scrollTop = 0;
    mark(0);
  }
  input.addEventListener('input', show);
  input.addEventListener('focus', show);
  input.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      mark(at + (event.key === 'ArrowDown' ? 1 : -1));
    }
    if (event.key === 'Enter') {
      const option = $$('[role=option]', hits)[at];
      if (option && !hits.hidden) option.click();
    }
    if (event.key === 'Tab') close();
    if (event.key === 'Escape') { input.value = ''; close(); input.blur(); }
  });
  document.addEventListener('click', (event) => { if (!box.contains(event.target)) close(); });
  document.addEventListener('keydown', (event) => {
    if (event.key !== '/' || event.metaKey || event.ctrlKey || /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) return;
    event.preventDefault();
    if (getComputedStyle(burger).display !== 'none' && !input.offsetParent) setMenu(true);
    input.focus();
    input.select();
  });

  /* index of the page: marks the section being read */
  const toc = $$('.rail .toc a')
    .map((a) => ({ a, target: document.getElementById(decodeURIComponent(a.hash.slice(1))) }))
    .filter((t) => t.target);
  if (toc.length) {
    let busy = false;
    const spy = () => {
      busy = false;
      let current = toc[0];
      toc.forEach((t) => { if (t.target.getBoundingClientRect().top < 160) current = t; });
      toc.forEach((t) => t.a.toggleAttribute('aria-current', t === current));
      const rail = $('.rail');
      const link = current.a.getBoundingClientRect();
      const frame = rail.getBoundingClientRect();
      if (link.bottom > frame.bottom - 24 || link.top < frame.top + 24) rail.scrollTop += link.top - frame.top - frame.height / 2;
    };
    const watch = () => { if (!busy) { busy = true; requestAnimationFrame(spy); } };
    addEventListener('scroll', watch, { passive: true });
    document.addEventListener('toggle', watch, true);
    spy();
  }

  /* the long lists of a plugin or skill folder: every list starts short, and each table has a
     filter, which looks at all of its rows */
  const NOUNS = { commands: 'a command', skills: 'a skill', agents: 'an agent' };
  Object.entries(NOUNS).forEach(([id, noun]) => {
    const table = $(`section#${id} > .table-wrap`);
    if (!table) return;
    const rows = $$('tbody tr', table);
    const more = shorten($('tbody', table), rows);
    if (!more) return;
    table.insertAdjacentHTML('beforebegin', `<label class="field list-find">${icon('search')}<span class="sr">Find ${noun}</span><input type="search" placeholder="Find ${noun}" autocomplete="off"></label><p class="result" role="status"></p>`);
    table.after(more.button);
    more.button.classList.add('more');
    const found = table.previousElementSibling;
    const field = $('input', found.previousElementSibling);
    /* the row has the name and a short summary; the data of the search, the whole description */
    const texts = new Map(atlas.find.filter((f) => f.g).map((f) => [new URL(root + encodeURI(f.u), location.href).href, searched(f)]));
    const text = rows.map((row) => `${fold(row.cells[0].textContent)} ${texts.get($('a', row).href) || ''}`);
    field.addEventListener('input', () => {
      const wanted = words(field.value);
      let count = 0;
      rows.forEach((row, n) => {
        row.hidden = !matches(text[n], wanted);
        count += row.hidden ? 0 : 1;
      });
      more.whole(wanted.length > 0);
      table.hidden = !count;
      let said = '';
      if (wanted.length) said = count ? shownOf(count, rows.length) : `Nothing matches. ${clear}`;
      found.innerHTML = said;
    });
    found.addEventListener('click', (event) => {
      if (!event.target.closest('[data-clear]')) return;
      field.value = '';
      field.dispatchEvent(new Event('input'));
      field.focus();
    });
  });
  /* the list of the Map has no field of its own: the tables below it have one */
  $$('section#map .flist').forEach((list) => {
    const rows = $$(':scope > .lrow', list);
    const more = shorten(list, rows);
    if (more) rows[rows.length - 1].after(inItem(more.button));
  });

  /* a link to a folded section opens it */
  const unfold = (hash) => {
    let target = null;
    try { target = hash.length > 1 && document.getElementById(decodeURIComponent(hash.slice(1))); } catch (e) { /* not an id */ }
    if (!target) return;
    const own = $(':scope > details.fold', target);
    if (own) own.open = true;
    for (let d = target.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
    target.scrollIntoView();
  };
  /* only a Home with something listed has the finder */
  const find = $('[data-find]');
  if (!find) {
    document.addEventListener('click', (event) => {
      const link = event.target.closest('a[href^="#"]');
      if (link) setTimeout(() => unfold(link.hash));
    });
    addEventListener('hashchange', () => unfold(location.hash));
    unfold(location.hash);
    return;
  }

  /* Home: the picked view, List or Cards, is kept for the next visit */
  let saved = null;
  try { saved = localStorage.getItem('agents-atlas-view'); } catch (e) { /* private window */ }
  $$('.view input').forEach((view) => {
    view.checked = view.value === (saved === 'cards' ? 'cards' : 'list');
    view.addEventListener('change', () => store('agents-atlas-view', view.value));
  });

  /* Home: the filter panel */
  const toggle = $('[data-filter-toggle]');
  const panel = $('#filters');
  const showFilters = (on) => { expanded(toggle, on); panel.hidden = !on; };
  toggle.addEventListener('click', () => showFilters(panel.hidden));
  document.addEventListener('click', (event) => { if (!event.target.closest('.finder')) showFilters(false); });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !panel.hidden) { showFilters(false); toggle.focus(); }
  });

  /* Home: one plugin open at a time; a search or filter opens every plugin with a result.
     The choice stays in the address, so Back keeps it. */
  const text = Object.fromEntries(atlas.find.filter((f) => f.g).map((f) => [f.u, searched(f)]));
  const plugins = $$('[data-acc]');
  const rows = $$('[data-row]').map((row) => ({ row, access: JSON.parse(row.dataset.access) }));
  const state = { q: '', kind: '', access: '', open: '', ...Object.fromEntries(new URLSearchParams(location.hash.slice(1))) };
  let shut = [];
  /* an address kept from another version of the site may pick what no chip offers any more */
  ['kind', 'access'].forEach((key) => {
    if (!$$(`[data-pick=${key}]`).some((chip) => chip.dataset.value === state[key])) state[key] = '';
  });
  find.value = state.q;
  const filtering = () => Boolean(state.q || state.kind || state.access);
  const draw = () => {
    const wanted = words(state.q);
    const busy = filtering();
    let count = 0;
    rows.forEach(({ row, access }) => {
      const on = matches(text[row.dataset.row] || '', wanted)
        && (!state.kind || row.dataset.kind === state.kind)
        && (!state.access || access.includes(state.access));
      row.hidden = !on;
      count += on ? 1 : 0;
    });
    $$('[data-rows]').forEach((group) => {
      const left = $$('[data-row]:not([hidden])', group).length;
      group.hidden = !left;
      $('[data-count]', group).textContent = left;
    });
    plugins.forEach((plugin) => {
      const any = Boolean($('[data-row]:not([hidden])', plugin));
      const open = busy ? any && !shut.includes(plugin.dataset.acc) : state.open === plugin.dataset.acc;
      plugin.hidden = busy && !any;
      $('.acc-body', plugin).hidden = !open;
      expanded($('[data-acc-btn]', plugin), open);
    });
    $$('[data-pick]').forEach((c) => c.setAttribute('aria-pressed', String(state[c.dataset.pick] === c.dataset.value)));
    const picked = (state.kind ? 1 : 0) + (state.access ? 1 : 0);
    $('[data-filter-name]').textContent = picked ? `Filter, ${picked} on` : 'Filter';
    $('[data-empty]').hidden = !busy || count > 0;
    let found = '';
    if (busy) found = count ? shownOf(count, rows.length) : '<span class="sr">Nothing matches.</span>';
    $('[data-found]').innerHTML = found;
    const query = ['q', 'kind', 'access', 'open'].filter((k) => state[k]).map((k) => `${k}=${encodeURIComponent(state[k])}`).join('&');
    try { history.replaceState(null, '', query ? `#${query}` : location.pathname + location.search); } catch (e) { /* file:// in some browsers */ }
  };
  find.addEventListener('input', () => { state.q = find.value.trim(); shut = []; draw(); });
  document.addEventListener('click', (event) => {
    const pick = event.target.closest('[data-pick]');
    const button = event.target.closest('[data-acc-btn]');
    if (pick) { state[pick.dataset.pick] = pick.dataset.value; shut = []; draw(); }
    if (event.target.closest('[data-clear]')) {
      state.q = state.kind = state.access = find.value = '';
      draw();
      find.focus();
    }
    if (button) {
      const name = button.closest('[data-acc]').dataset.acc;
      if (filtering()) shut = shut.includes(name) ? shut.filter((s) => s !== name) : [...shut, name];
      else state.open = state.open === name ? '' : name;
      draw();
      if (button.getBoundingClientRect().top < 0) button.scrollIntoView();
    }
  });
  draw();
})();
