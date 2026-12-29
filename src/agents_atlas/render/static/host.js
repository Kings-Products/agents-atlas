/* Inside an existing site: keeps the scripts of the reference within its container, leaves the
   head, the address and the keys of the host alone, and takes its theme, fonts and colours. The
   scripts run wrapped in functions that receive the document and the history they may see. */
window.agentsAtlas = ((page) => {
  const root = page.querySelector('[data-atlas]');
  /* what the scripts ask of the frame of a site of its own, which these pages do not have */
  const FRAME = ['[data-theme-btn]', '[data-theme-label]', '[data-menu]', '#menu', '[data-search]', '#hits', '.search'];
  const absent = {};
  const find = (selector) => (selector === 'main' ? root : root.querySelector(selector)
    || (FRAME.includes(selector) ? (absent[selector] ||= page.createElement(selector === '[data-search]' ? 'input' : 'div')) : null));

  /** A `document` that holds only the container: queries and listeners never reach the host. */
  const document = {
    body: root,
    documentElement: root,
    fonts: page.fonts,
    /* a policy for the whole page would be the host's to set */
    head: { append: (node) => { if (node.localName !== 'meta') page.head.append(node); } },
    get activeElement() { return page.activeElement === page.body ? root : page.activeElement; },
    querySelector: find,
    querySelectorAll: (selector) => root.querySelectorAll(selector),
    getElementById: (id) => root.querySelector(`#${CSS.escape(id)}`),
    createElement: (tag) => page.createElement(tag),
    createElementNS: (space, tag) => page.createElementNS(space, tag),
    elementsFromPoint: (x, y) => page.elementsFromPoint(x, y),
    execCommand: (command) => page.execCommand(command),
    addEventListener: (type, listener, options) => {
      /* `/` belongs to the host where there is no search box of ours to take it to */
      const heard = type !== 'keydown' ? listener : (event) => {
        if (event.key !== '/' || root.querySelector('[data-search]')?.getClientRects().length) listener(event);
      };
      root.addEventListener(type, heard, options);
      /* a click elsewhere still closes a popover, without showing the host's element to the script */
      if (type === 'click') {
        page.addEventListener(type, (e) => {
          if (!root.contains(e.target)) listener({ target: page.createElement('div') });
        });
      }
    },
  };

  /* an anchor of the host page is not the scripts' to remove */
  const OURS = /^#(q|kind|access|open|plugin|view|mentions)=/;
  const history = {
    replaceState: (state, title, url) => {
      if (url.startsWith('#') || OURS.test(location.hash)) window.history.replaceState(window.history.state, title, url);
    },
  };

  /* Without a policy of its own, a diagram that could load something stays as code. The test is
     on the whole text: a brace inside a label does not tell where an `@{ }` ends, and CSS reads
     `u\rl(` as `url(`. The properties and details of a participant may name a picture, and
     Mermaid drops a `%%{ }%%` before it reads, which joins the word around it. A label may be
     HTML, where an entity can write any value, so only a complete bare tag passes: what is
     dropped before reading may hide where a tag ends. */
  root.querySelectorAll('[data-diagram]').forEach((block) => {
    const text = block.textContent;
    if (/(url|image-set)\s*\(|@import|<img/i.test(text.replace(/\\/g, '')) || /\\[0-9a-f]|\S%%\{/i.test(text)
      || /<[a-z](?![a-z0-9]*\s*\/?>)/i.test(text) || (text.includes('@{') && /img|\\/i.test(text))
      || (/sequenceDiagram/i.test(text) && /properties|details/i.test(text))) block.removeAttribute('data-diagram');
  });
  root.classList.add('js');

  /* The theme of the host, then its fonts and colours, in the properties the sheet falls back from. */
  const canvas = page.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = (color) => {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = color;
    canvas.fillRect(0, 0, 1, 1);
    return canvas.getImageData(0, 0, 1, 1).data;
  };
  const luminance = (color) => {
    const [r, g, b] = Array.from(rgba(color)).slice(0, 3).map((v) => {
      const c = v / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a, b) => {
    const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (high + 0.05) / (low + 0.05);
  };
  const background = () => {
    for (let node = root.parentElement; node; node = node.parentElement) {
      const color = getComputedStyle(node).backgroundColor;
      if (rgba(color)[3] === 255) return color;
    }
    return 'rgb(255, 255, 255)';
  };
  const probe = (tag, property) => {
    const node = page.createElement(tag);
    if (tag === 'a') node.href = '#agents-atlas-probe';
    /* beside the container, where only the host's rules reach it */
    root.parentElement.appendChild(node);
    const value = getComputedStyle(node)[property];
    node.remove();
    return value;
  };
  const marked = (mark) => [page.documentElement, page.body].some((node) => node.matches(mark));
  const isDark = () => {
    if (root.dataset.themeMode !== 'auto') return root.dataset.themeMode === 'dark';
    return marked(':is([data-theme="dark"], [data-md-color-scheme="slate"], .dark)')
      || (marked('[data-theme="auto"]') && matchMedia('(prefers-color-scheme: dark)').matches);
  };

  const TOKENS = ['font', 'mono', 'text', 'bg', 'panel', 'raised', 'hover', 'code', 'accent', 'accent-2', 'on-accent'];
  const adopt = () => {
    const theme = isDark() ? 'dark' : 'light';
    if (root.dataset.theme !== theme) root.dataset.theme = theme;
    const around = getComputedStyle(root.parentElement);
    const text = around.color;
    const paper = background();
    const accent = probe('a', 'color');
    const mix = (color, share) => `color-mix(in srgb, ${color} ${share}%, ${paper})`;
    /* a host that looks dark without saying so keeps the light theme on its own surface */
    const agrees = (luminance(paper) < 0.2) === (theme === 'dark');
    const values = {
      font: around.fontFamily,
      mono: probe('code', 'fontFamily'),
      ...(agrees && { text, bg: paper, raised: paper, panel: mix(text, 3), hover: mix(text, 7), code: mix(text, 7) }),
      ...(agrees && contrast(accent, paper) >= 3 && {
        accent,
        'accent-2': `color-mix(in srgb, ${accent} 80%, ${text})`,
        'on-accent': paper,
      }),
    };
    TOKENS.forEach((name) => root.style.removeProperty(`--aa-${name}`));
    Object.entries(values).forEach(([name, value]) => root.style.setProperty(`--aa-${name}`, value));
    if (agrees) root.style.removeProperty('--aa-surface');
    else root.style.setProperty('--aa-surface', 'var(--bg)');
  };

  adopt();
  /* hosts fade their colours when the theme changes: read them once they have settled */
  let timer;
  const later = () => { clearTimeout(timer); timer = setTimeout(adopt, 400); };
  const observer = new MutationObserver(later);
  [page.documentElement, page.body].forEach((node) => observer.observe(node, {
    attributes: true, attributeFilter: ['class', 'data-theme', 'data-md-color-scheme'],
  }));
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', later);
  window.addEventListener('load', adopt);
  return { document, history };
})(document);
