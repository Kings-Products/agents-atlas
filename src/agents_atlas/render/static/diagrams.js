/* Draws the Mermaid blocks of guides. Loaded by site.js, only on a page that has one. A block stays
   as code until its drawing is ready, and for good when it cannot be drawn. */
(function () {
  'use strict';
  const html = document.documentElement;
  const assets = `${html.dataset.root}assets/`;
  const blocks = [...document.querySelectorAll('[data-diagram]')];
  if (!blocks.length) return;

  /* The text of a diagram may come from someone else. Whatever it asks for, the browser now refuses
     to load anything that is not a file of this site. */
  const policy = document.createElement('meta');
  policy.httpEquiv = 'Content-Security-Policy';
  policy.content = "script-src 'self' file:; img-src 'self' data: blob: file:; font-src 'self' data: file:; "
    + "style-src 'self' 'unsafe-inline' file:; connect-src 'none'; media-src 'none'; "
    + "frame-src 'none'; object-src 'none'";
  document.head.append(policy);

  const MAX_TEXT = 50000;      /* Mermaid's own limit, past which it draws a warning instead */
  const MAX_MINDMAP = 200;     /* lines, one node each: the layout soon blocks the page for seconds */
  const READABLE = 0.8;        /* below this scale the text of a wide drawing is too small */
  const MAX_POINTS = 100000;   /* of the lines of one drawing, compared with its group titles */
  const FORMULA = /\$\$.*?\$\$/;  /* what Mermaid takes for a formula */
  const SIDEWAYS = /^([ \t]*(?:flowchart(?:-elk)?|graph)[ \t]+)(?:LR|RL)\b/m;
  const figures = [];
  let serial = 0;

  const token = (name) => getComputedStyle(html).getPropertyValue(name).trim();

  /* a colour as [r, g, b, a], whatever the notation of the sheet */
  const paint = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgb = (colour) => {
    paint.clearRect(0, 0, 1, 1);
    paint.fillStyle = colour;
    paint.fillRect(0, 0, 1, 1);
    return [...paint.getImageData(0, 0, 1, 1).data];
  };
  const hex = (name) => `#${rgb(token(name)).slice(0, 3).map((n) => n.toString(16).padStart(2, '0')).join('')}`;

  const look = () => `
    .node rect, .node circle, .node ellipse, .node polygon, .node path, rect.actor {
      fill: var(--bg); stroke: var(--strong); stroke-width: 1px; stroke-linejoin: round; }
    .node rect, rect.actor { rx: 6px; ry: 6px; }
    .node text, .node tspan, text.actor > tspan { fill: var(--text); }
    .node.dg-strong rect, .node.dg-strong circle, .node.dg-strong ellipse,
    .node.dg-strong polygon, .node.dg-strong path { fill: var(--accent); stroke: var(--accent); }
    .node.dg-strong text, .node.dg-strong tspan { fill: var(--on-accent); font-weight: 600; }
    .edgeLabel .dg-in-group { fill: var(--hover); }
    .flowchart-link, .transition, .relation { stroke: var(--wire); stroke-width: 1.4px; }
    .marker { fill: var(--wire); stroke: var(--wire); }
    .marker.dg-open-tip path { fill: none; }
    .edgeLabel, .edgeLabel tspan, .edgeLabel text { fill: var(--soft); font-size: 13px; }
    .edgeLabel rect { fill: var(--panel); opacity: 1; }
    .cluster rect { fill: var(--hover); stroke: var(--line); stroke-width: 1px; rx: 6px; ry: 6px; }
    .cluster-label text, .cluster-label tspan { fill: var(--muted); font-size: 13px; font-weight: 600; }
    path[class*="section-edge"] { stroke: var(--wire); stroke-width: 1.4px; }
    .mindmap-node rect, .mindmap-node circle, .mindmap-node polygon, .mindmap-node path {
      fill: var(--bg) !important; stroke: var(--strong); stroke-width: 1px; }
    .mindmap-node line { stroke-width: 0; }
    .mindmap-node text, .mindmap-node tspan { fill: var(--text); }
    .mindmap-node.section-root rect, .mindmap-node.section-root circle,
    .mindmap-node.section-root polygon, .mindmap-node.section-root path {
      fill: var(--accent) !important; stroke: var(--accent); }
    .mindmap-node.section-root text, .mindmap-node.section-root tspan { fill: var(--on-accent); font-weight: 600; }
    .architecture-service svg > g > rect:first-child, .architecture-groups svg > g > rect:first-child {
      fill: var(--muted) !important; }
    .architecture-service svg [style*="stroke: #fff"], .architecture-groups svg [style*="stroke: #fff"] {
      stroke: var(--bg) !important; }
    .architecture-service svg [style*="fill: #fff"], .architecture-groups svg [style*="fill: #fff"],
    .architecture-service svg text, .architecture-groups svg text { fill: var(--bg) !important; }
    .architecture-groups .node-bkg { stroke-dasharray: 6 4; }
    /* a line that passes under a name stops around it */
    .architecture-service text, .architecture-groups text { stroke: var(--panel); stroke-width: 6px; paint-order: stroke; }
    .architecture-service svg text, .architecture-groups svg text { stroke: none; }
    .architecture-groups text { fill: var(--muted); font-weight: 600; }
    foreignObject div, foreignObject span { color: var(--text); font-weight: 400; }
    .dg-strong foreignObject div, .dg-strong foreignObject span { color: var(--on-accent); }
    /* also the class of the source: a label is measured before it becomes strong */
    .node.highlight foreignObject div, .node.highlight foreignObject span,
    .dg-strong foreignObject div, .dg-strong foreignObject span { font-weight: 600; }
    .section-root foreignObject div, .section-root foreignObject span { color: var(--on-accent); font-weight: 600; }
    .edgeLabel foreignObject div, .edgeLabel foreignObject span { color: var(--soft); background: var(--panel); font-size: 13px; }
    .cluster-label foreignObject div, .cluster-label foreignObject span { color: var(--muted); font-size: 13px; font-weight: 600; }`;

  /* diagrams that tell parts apart by colour take the colours of the site's kinds */
  function palette() {
    const hues = ['--agent', '--skill', '--command', '--plugin', '--script'].map(hex);
    const [hover, text, strong, onAccent] = ['--hover', '--text', '--strong', '--on-accent'].map(hex);
    const found = {};
    for (let i = 0; i < 12; i += 1) {
      Object.assign(found, {
        [`cScale${i}`]: hover, [`cScaleLabel${i}`]: text, [`cScaleInv${i}`]: strong, [`cScalePeer${i}`]: strong,
        [`pie${i + 1}`]: hues[i % hues.length], [`git${i}`]: hues[i % hues.length], [`gitBranchLabel${i}`]: onAccent,
      });
    }
    return { ...found, pieSectionTextColor: onAccent, pieTitleTextColor: text, pieStrokeColor: hover, pieOuterStrokeColor: strong };
  }

  /* a formula is only drawn in a label of HTML */
  function initialize(source = '') {
    const formula = FORMULA.test(source);
    /* a label of HTML or an icon loses what it never needs before it enters the page; elsewhere a
       tag in a label is text, and stays */
    const markup = formula || /^\s*architecture/m.test(source);
    const [bg, panel, hover, line, strong, wire, text, soft, muted] = [
      '--bg', '--panel', '--hover', '--line', '--strong', '--wire', '--text', '--soft', '--muted'].map(hex);
    /* every setting is closed to the source of a diagram: neither a directive nor front matter
       changes how it is drawn or what it may do */
    const secure = [...new Set([...Object.keys(window.mermaid.mermaidAPI.defaultConfig),
      'secure', 'securityLevel', 'startOnLoad', 'maxTextSize', 'maxEdges', 'suppressErrorRendering',
      'htmlLabels', 'theme', 'themeVariables', 'themeCSS', 'fontFamily', 'altFontFamily',
      'dompurifyConfig', 'flowchart', 'layout', 'look'])];
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: 'strict',
      secure,
      htmlLabels: formula,
      dompurifyConfig: {
        /* the site's own script acts on `data-` attributes */
        ALLOW_DATA_ATTR: false,
        FORBID_TAGS: ['style', ...(markup ? ['img', 'image', 'video', 'audio', 'source', 'track', 'picture', 'input', 'form', 'button', 'iframe', 'object', 'embed', 'link', 'meta', 'base', 'use', 'feimage', 'a'] : [])],
        FORBID_ATTR: markup ? ['src', 'srcset', 'poster', 'background', 'href', 'xlink:href'] : [],
      },
      suppressErrorRendering: true,
      logLevel: 'fatal',
      deterministicIds: true,
      look: 'classic',
      layout: 'dagre',
      theme: 'base',
      fontFamily: token('--font'),
      themeCSS: look(),
      themeVariables: {
        ...palette(),
        darkMode: html.dataset.theme === 'dark',
        fontFamily: token('--font'),
        fontSize: '14.5px',
        background: panel,
        archEdgeColor: wire, archEdgeArrowColor: wire, archGroupBorderColor: strong,
        archEdgeWidth: '1.4px', archGroupBorderWidth: '1px',
        primaryColor: bg, primaryTextColor: text, primaryBorderColor: strong,
        secondaryColor: hover, secondaryTextColor: text, secondaryBorderColor: line,
        tertiaryColor: hover, tertiaryTextColor: muted, tertiaryBorderColor: line,
        lineColor: wire, textColor: text, mainBkg: bg, nodeBorder: strong,
        clusterBkg: hover, clusterBorder: line, titleColor: muted, edgeLabelBackground: panel,
        actorBkg: bg, actorBorder: strong, actorTextColor: text, actorLineColor: line,
        signalColor: wire, signalTextColor: soft, noteBkgColor: hover, noteBorderColor: line,
        noteTextColor: text, labelBoxBkgColor: bg, labelBoxBorderColor: strong, labelTextColor: text,
        loopTextColor: soft, activationBkgColor: hover, activationBorderColor: strong,
      },
      flowchart: {
        curve: 'rounded', nodeSpacing: 22, rankSpacing: 22, padding: 8, diagramPadding: 1, wrappingWidth: 88, minNodeWidth: 0, subGraphTitleMargin: { top: 4, bottom: 16 },
      },
      state: { minNodeWidth: 0 },
      mindmap: { layout: 'cose-bilkent' },
      architecture: { iconSize: 56, fontSize: 14, padding: 28 },
      sequence: { diagramMarginX: 1, diagramMarginY: 1, mirrorActors: false },
    });
  }

  /* The drawing as an element with nothing that runs, loads or leads outside the site's link rules. */
  function clean(markup) {
    const holder = document.createElement('template');
    holder.innerHTML = markup;
    const svg = holder.content.querySelector('svg');
    svg.querySelectorAll('script, iframe, object, embed, img, image, audio, video, set, animate, form, input, button, textarea, select').forEach((e) => e.remove());
    const ids = new Set();
    for (const element of [svg, ...svg.querySelectorAll('*')]) {
      /* an id stays on the first element that has it */
      if (ids.has(element.id)) element.removeAttribute('id');
      else if (element.id) ids.add(element.id);
      for (const { name, value } of [...element.attributes]) {
        const linked = name === 'href' || name === 'xlink:href';
        const safe = element.localName === 'a' ? /^(https?:\/\/|mailto:)/i : /^#/;
        if (name.startsWith('on') || (linked && !safe.test(value))) element.removeAttribute(name);
        else if (name === 'style') element.setAttribute(name, local(value));
      }
      /* nothing of a label leaves its box, `!important` or not */
      element.style?.removeProperty('position');
      if (element.localName === 'a') element.setAttribute('rel', 'noopener noreferrer');
      if (element.localName === 'style') element.textContent = local(element.textContent);
    }
    return svg;
  }
  const local = (css) => css.replace(/@import[^;]*;?/gi, '').replace(/url\(\s*(?!["']?#)[^)]*\)/gi, 'none');

  /* `width` is what a diagram that fills its place, such as a Gantt chart, is drawn for */
  async function draw(source, width) {
    serial += 1;
    const holder = document.createElement('div');
    holder.style.cssText = 'position:absolute;left:-99999px;top:0;visibility:hidden';
    holder.style.width = `${Math.max(width, 320)}px`;
    document.body.append(holder);
    initialize(source);
    try {
      const { svg } = await window.mermaid.render(`dg-${serial}`, source, holder);
      return clean(svg);
    } finally {
      holder.remove();
    }
  }

  /* keeps the drawing from being stretched past its own size, which it returns */
  function size(svg) {
    const natural = Math.ceil(svg.viewBox.baseVal.width);
    svg.style.cssText = `max-width:${natural}px`;
    return natural;
  }

  /* what only the finished drawing tells */
  function finish(svg) {
    svg.removeAttribute('height');
    svg.removeAttribute('width');
    size(svg);
    /* a class named highlight is the strong box of the site, whatever colours it was given */
    svg.querySelectorAll('.node.highlight').forEach((node) => {
      node.classList.replace('highlight', 'dg-strong');
      node.querySelectorAll('[style]').forEach((e) => {
        /* the rest of the style of a label of HTML is its layout */
        if (e.closest('foreignObject') && e.localName !== 'foreignObject') e.style.removeProperty('color');
        else e.removeAttribute('style');
      });
    });
    openTips(svg);
    liftFormulas(svg);
    clearTitles(svg);
    shadeLabels(svg);
    thinTicks(svg);
    readable(svg);
    return widen(svg);
  }

  /* a formula of a message ends on its arrow, which would cross it */
  function liftFormulas(svg) {
    svg.querySelectorAll('.messageLine0, .messageLine1').forEach((line) => {
      const formula = line.previousElementSibling;
      if (formula?.localName === 'foreignObject') formula.setAttribute('y', formula.y.baseVal.value - 5);
    });
  }

  /* an open tip of 6 by 8, as the lines of the site's own drawings */
  function openTips(svg) {
    for (const [kind, d, at] of [['pointEnd', 'M2 1L8 5L2 9', 4], ['pointStart', 'M8 1L2 5L8 9', 6]]) {
      svg.querySelectorAll(`marker[id$="${kind}"]`).forEach((marker) => {
        const tip = marker.querySelector('path');
        if (!tip) return;
        marker.classList.add('dg-open-tip');
        for (const [name, value] of Object.entries({ viewBox: '0 0 10 10', markerWidth: 10, markerHeight: 10, refX: at, refY: 5 })) {
          marker.setAttribute(name, value);
        }
        tip.setAttribute('d', d);
        tip.setAttribute('style', 'stroke-width: 1.4px');
      });
    }
  }

  /* the box of an element of the drawing, in the coordinates of another */
  const boxIn = (element, space) => {
    const box = element.getBoundingClientRect();
    const back = space.getScreenCTM().inverse();
    const [a, b] = [[box.left, box.top], [box.right, box.bottom]]
      .map(([x, y]) => new DOMPoint(x, y).matrixTransform(back));
    return { left: a.x, top: a.y, right: b.x, bottom: b.y };
  };

  const meets = (a, b) => a.left <= b.right && a.right >= b.left && a.top <= b.bottom && a.bottom >= b.top;

  /* points of a line, 4 apart, in the coordinates of the drawing */
  const trace = (path, svg) => {
    const into = svg.getScreenCTM().inverse().multiply(path.getScreenCTM());
    const length = path.getTotalLength();
    return Array.from({ length: Math.floor(length / 4) + 1 },
      (_, i) => path.getPointAtLength(i * 4).matrixTransform(into));
  };

  /* Titles go to the left of their groups. A line that enters a group from above would run through
     one: that group grows to both sides until the title ends before the line. Everything is measured
     before anything grows, or the browser lays the drawing out again for every group. */
  function clearTitles(svg) {
    const groups = [...svg.querySelectorAll('.cluster')]
      .map((cluster) => [cluster.querySelector(':scope > rect'), cluster.querySelector(':scope > .cluster-label')])
      .filter(([rect, label]) => rect && label);
    groups.forEach(([rect, label]) => {
      const at = label.transform.baseVal.consolidate();
      const inner = label.getBBox();
      label.setAttribute('transform', `translate(${rect.x.baseVal.value + 14 - inner.x}, ${at ? at.matrix.f + 6 : 0})`);
    });
    const lines = [...svg.querySelectorAll('.flowchart-link')].map((path) => ({ path, box: boxIn(path, svg) }));
    let budget = MAX_POINTS;
    const growth = groups.map(([rect, label]) => {
      const title = boxIn(label, svg);
      const area = { left: title.left - 6, right: title.right + 8, top: title.top, bottom: title.bottom };
      let crossing = Infinity;
      for (const line of lines) {
        if (budget <= 0 && !line.points) continue;
        if (!meets(line.box, area)) continue;
        if (!line.points) {
          line.points = trace(line.path, svg);
          budget -= line.points.length;
        }
        for (const { x, y } of line.points) {
          if (y > area.top && y < area.bottom && x > area.left && x < area.right) crossing = Math.min(crossing, x);
        }
      }
      /* growing to both sides frees twice as much at the end of a title, which moves along */
      const tight = (area.right - boxIn(rect, svg).right) / 2;
      return Math.max(0, tight, crossing === Infinity ? 0 : area.right - crossing);
    });
    groups.forEach(([rect, label], i) => {
      if (!growth[i]) return;
      rect.setAttribute('x', rect.x.baseVal.value - growth[i]);
      rect.setAttribute('width', rect.width.baseVal.value + 2 * growth[i]);
      const moved = label.transform.baseVal.consolidate().matrix;
      label.setAttribute('transform', `translate(${moved.e - growth[i]}, ${moved.f})`);
    });
  }

  /* A label across the top edge of a group moves out above it; the backing of one inside a
     group has the colour of the group. */
  function shadeLabels(svg) {
    const groups = [...svg.querySelectorAll('.cluster > rect')]
      .map((rect) => ({ ...boxIn(rect, svg), fill: rect.style.fill }));
    const labels = [...svg.querySelectorAll('.edgeLabel rect')].map((back) => ({ back, box: boxIn(back, svg) }));
    for (const { back, box } of labels) {
      const x = (box.left + box.right) / 2;
      const over = groups.filter((g) => x > g.left && x < g.right);
      const across = over.find((g) => box.top < g.top && box.bottom > g.top);
      const label = back.closest('.edgeLabel');
      const moved = label.transform.baseVal.consolidate();
      if (across && moved) {
        label.setAttribute('transform', `translate(${moved.matrix.e}, ${moved.matrix.f - (box.bottom - across.top + 1)})`);
        continue;
      }
      /* the innermost of nested groups comes last */
      const inside = over.filter((g) => box.top >= g.top && box.bottom <= g.bottom).at(-1);
      if (!inside) continue;
      back.classList.add('dg-in-group');
      if (inside.fill) back.style.setProperty('fill', inside.fill, 'important');
    }
  }

  /* a date of a chart that would be written over the one before it is left out */
  function thinTicks(svg) {
    let end = -Infinity;
    svg.querySelectorAll('.grid .tick text').forEach((text) => {
      const box = text.getBoundingClientRect();
      if (box.left < end + 6) text.remove();
      else end = box.right;
    });
  }

  /* takes in a group that grew past the edges; returns the width of the drawing */
  function widen(svg) {
    const box = svg.viewBox.baseVal;
    let [left, right] = [box.x, box.x + box.width];
    svg.querySelectorAll('.cluster > rect').forEach((rect) => {
      const found = boxIn(rect, svg);
      left = Math.min(left, found.left - 1);
      right = Math.max(right, found.right + 1);
    });
    svg.setAttribute('viewBox', `${left} ${box.y} ${right - left} ${box.height}`);
    return size(svg);
  }

  /* A colour the author gave a box, a group or a part of a sequence stays; a text that it would
     hide turns black or white. A colour that lets through what is under it is judged with it. */
  function readable(svg) {
    const light = (colour) => colour.slice(0, 3).map((v) => v / 255)
      .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
      .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
    const ratio = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const blend = (element, under) => {
      const style = getComputedStyle(element);
      if (style.fill === 'none') return under;
      const [r, g, b, a] = rgb(style.fill);
      const alpha = (a / 255) * Number(style.fillOpacity);
      return [r, g, b].map((v, i) => v * alpha + under[i] * (1 - alpha));
    };
    const panel = rgb(token('--panel'));
    /* groups, and the parts and boxes of a sequence, in the order they are painted */
    const grounds = [...svg.querySelectorAll('.cluster rect, rect.rect')]
      .map((rect) => ({ rect, box: boxIn(rect, svg) }));
    const ground = (element) => {
      const { left, top, right, bottom } = boxIn(element, svg);
      const [x, y] = [(left + right) / 2, (top + bottom) / 2];
      return grounds.filter(({ box }) => x > box.left && x < box.right && y > box.top && y < box.bottom)
        .reduce((under, { rect }) => blend(rect, under), panel);
    };
    const found = [];
    const judge = (words, back) => {
      for (const word of words) {
        /* the words of a label of HTML */
        const key = word instanceof SVGElement ? 'fill' : 'color';
        if (ratio(light(back), light(rgb(getComputedStyle(word)[key]))) >= 4.5) continue;
        found.push([word, key, ratio(light(back), 0) > ratio(light(back), 1) ? '#000' : '#fff']);
      }
    };
    svg.querySelectorAll('.node').forEach((node) => {
      const shape = node.querySelector('rect, polygon, circle, ellipse, path');
      if (shape) judge(node.querySelectorAll('text, tspan, foreignObject span'), blend(shape, ground(shape)));
    });
    svg.querySelectorAll('.edgeLabel').forEach((label) => {
      const back = label.querySelector('rect');
      if (back) judge(label.querySelectorAll('text, tspan'), blend(back, ground(back)));
    });
    const words = (text) => [text, ...text.querySelectorAll('tspan')];
    svg.querySelectorAll('.cluster-label foreignObject span').forEach((span) => judge([span], ground(span)));
    svg.querySelectorAll('.cluster-label text').forEach((text) => judge(words(text), ground(text)));
    /* what a sequence writes straight on a part it coloured; every other text has a backing of
       its own, or the colours of the site under it */
    const parts = grounds.filter(({ rect }) => rect.matches('rect.rect'));
    if (parts.length) {
      /* `.text` is the title of a box of participants */
      svg.querySelectorAll('.messageText, .loopText, .sectionTitle, text.text').forEach((text) => {
        const at = boxIn(text, svg);
        if (parts.some(({ box }) => meets(at, box))) judge(words(text), ground(text));
      });
    }
    found.forEach(([word, key, colour]) => word.style.setProperty(key, colour, 'important'));
  }

  /* the name a screen reader says; the text itself is under "View as text" */
  function name(svg) {
    const title = svg.querySelector(':scope > title');
    const kind = /^\s*(flowchart|graph)\b/m.test(svg.dataset.source) ? 'Flowchart' : 'Diagram';
    const linked = svg.querySelector('a[*|href], a[href]');
    svg.setAttribute('role', linked ? 'group' : 'img');
    svg.setAttribute('aria-label', title ? title.textContent : `${kind}. Its text is under View as text.`);
    svg.removeAttribute('aria-roledescription');
    svg.removeAttribute('aria-labelledby');
  }

  /* Puts a fresh drawing of one source into its figure and returns its width. */
  async function place(figure, source, way) {
    const paper = figure.querySelector('.dg-draw');
    const svg = await draw(source, paper.clientWidth - 24);
    paper.querySelector(`:scope > .${way}`)?.remove();
    svg.classList.add(way);
    svg.dataset.source = source;
    paper.append(svg);
    const natural = finish(svg);
    name(svg);
    figure.style.setProperty(way === 'lr' ? '--natural' : '--natural-td', `${natural}px`);
    return natural;
  }

  /* wide, or laid out down where wide would be too small to read */
  async function fit(entry) {
    const { figure, source } = entry;
    const paper = figure.querySelector('.dg-draw');
    const wide = paper.querySelector(':scope > .lr');
    if (!wide) return;  /* it is in the dialog, which asks again when it closes */
    const natural = wide.viewBox.baseVal.width;
    const room = paper.clientWidth - 24;
    if (room <= 0) return;
    const down = SIDEWAYS.test(source) && room < natural * READABLE;
    if (down && !paper.querySelector(':scope > .td')) await place(figure, source.replace(SIDEWAYS, '$1TB'), 'td');
    const tall = paper.querySelector(':scope > .td');
    wide.style.display = down ? 'none' : '';
    if (tall) tall.style.display = down ? '' : 'none';
    figure.querySelector('.dg-open').hidden = down ? true : room >= natural && room <= 680;
  }

  /* Mermaid keeps global state: one drawing at a time */
  let queue = Promise.resolve();
  const later = (job) => { queue = queue.then(job).catch(() => { /* the code stays */ }); };

  const resized = new ResizeObserver((entries) => {
    for (const { target } of entries) {
      const entry = figures.find((f) => f.figure === target);
      if (entry && entry.width !== target.clientWidth) {
        entry.width = target.clientWidth;
        later(() => fit(entry));
      }
    }
  });

  async function show(block) {
    const source = block.querySelector('code').textContent;
    if (source.length > MAX_TEXT || (FORMULA.test(source) && !window.MathMLElement)) return;
    const found = await window.mermaid.parse(source, { suppressErrors: true });
    if (!found || (found.diagramType === 'mindmap' && source.split('\n').length > MAX_MINDMAP)) return;
    const figure = document.createElement('figure');
    figure.className = 'diagram';
    figure.innerHTML = '<div class="dg-draw"></div><div class="dg-foot"><details><summary>View as text</summary></details>'
      + '<button type="button" class="link dg-open">View full size</button></div>';
    block.before(figure);
    try {
      await place(figure, source, 'lr');
    } catch (error) {
      figure.remove();
      return;
    }
    figure.querySelector('details').append(block);
    const entry = { figure, source, width: figure.clientWidth };
    figures.push(entry);
    figure.querySelector('.dg-open').addEventListener('click', () => open(entry));
    await fit(entry);
    resized.observe(figure);
  }

  function open(entry) {
    const { figure } = entry;
    const button = figure.querySelector('.dg-open');
    const paper = figure.querySelector('.dg-draw');
    const svg = paper.querySelector(':scope > .lr');
    const dialog = document.createElement('dialog');
    dialog.className = 'dg-full';
    dialog.style.cssText = figure.style.cssText;
    dialog.setAttribute('aria-label', 'Diagram, full size');
    dialog.innerHTML = '<div class="dg-bar"><button type="button" class="btn">Close</button></div>'
      + '<div class="dg-view" tabindex="0"></div>';
    /* moved, not copied: the ids its own styles use stay unique */
    const height = paper.offsetHeight;
    paper.style.minHeight = `${height}px`;
    const before = svg.style.cssText;
    svg.style.cssText = '';
    dialog.lastElementChild.append(svg);
    dialog.addEventListener('click', (event) => { if (event.target === dialog || event.target.closest('.btn')) dialog.close(); });
    dialog.addEventListener('close', () => {
      svg.style.cssText = before;
      /* unless a change of theme has drawn a new one meanwhile */
      if (!paper.querySelector(':scope > .lr')) paper.prepend(svg);
      paper.style.minHeight = '';
      dialog.remove();
      button.focus();
      /* the window may have been resized or turned while the drawing was away */
      later(async () => {
        await fit(entry);
        /* laid out down, a diagram has no full size to open */
        if (button.hidden && [button, document.body].includes(document.activeElement)) {
          figure.querySelector('summary').focus();
        }
      });
    }, { once: true });
    document.body.append(dialog);
    dialog.showModal();
  }

  const script = document.createElement('script');
  script.src = `${assets}mermaid.min.js`;
  script.addEventListener('load', () => {
    later(async () => {
      await Promise.all(['14.5px', '600 14.5px'].map((size) => document.fonts.load(`${size} ${token('--font')}`))).catch(() => {});
      initialize();
    });
    blocks.forEach((block) => later(() => show(block)));
    new MutationObserver(() => {
      for (const entry of figures) {
        later(async () => {
          entry.figure.querySelector('.td')?.remove();
          await place(entry.figure, entry.source, 'lr');
          await fit(entry);
        });
      }
    }).observe(html, { attributes: true, attributeFilter: ['data-theme'] });
  });
  document.head.append(script);
})();
