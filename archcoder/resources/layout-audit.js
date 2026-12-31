// Provided by ArchCoder. The language model that writes this project cannot see its screens,
// so this script measures the visible page and describes layout problems in words.
// Run it in the page on every screen. It returns a list of problems, empty when all is well.
function layoutAudit() {
  const problems = [];
  const width = window.innerWidth;
  const height = window.innerHeight;
  const name = (el) => {
    const text = (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 40);
    return `<${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}${el.classList.length ? '.' + el.classList[0] : ''}>${text ? ` "${text}"` : ''}`;
  };
  const visible = (el) => {
    const box = el.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  };
  // True when the element itself is what a person sees at its centre, not something on top of it.
  const onTop = (el) => {
    const box = el.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return !!hit && (el.contains(hit) || hit.contains(el));
  };
  // True when a person sees at least some of the element, for example not when a dialog lies over all of it.
  const partlySeen = (el) => {
    const box = el.getBoundingClientRect();
    const steps = [0.1, 0.3, 0.5, 0.7, 0.9];
    return steps.some((x) => steps.some((y) => {
      const hit = document.elementFromPoint(box.left + box.width * x, box.top + box.height * y);
      return !!hit && (el.contains(hit) || hit.contains(el));
    }));
  };
  const overlap = (a, b) => [Math.min(a.right, b.right) - Math.max(a.left, b.left), Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)];
  const all = [...document.body.querySelectorAll('*')].filter(visible);

  const buttons = all.filter((el) => el.matches('button, input[type=button], input[type=submit]'));
  for (const el of buttons) {
    const style = getComputedStyle(el);
    if (style.borderStyle.startsWith('outset') || style.backgroundColor === 'rgb(239, 239, 239)') {
      problems.push(`${name(el)} has no styling and looks like a default browser button.`);
    }
    const box = el.getBoundingClientRect();
    const scroller = el.closest('ul, ol, table') || el.parentElement.closest('[style*=overflow]');
    if (!scroller && (box.bottom > height + 1 || box.right > width + 1 || box.top < -1 || box.left < -1)) {
      problems.push(`${name(el)} is partly outside the window (${width} x ${height}).`);
    }
  }

  // Equal choices must look equal until the person has chosen.
  const groups = new Map();
  for (const el of buttons.filter((b) => !b.disabled && onTop(b))) {
    const key = el.className;
    if (!groups.has(el.parentElement)) groups.set(el.parentElement, new Map());
    const byClass = groups.get(el.parentElement);
    byClass.set(key, [...(byClass.get(key) || []), el]);
  }
  for (const byClass of groups.values()) {
    for (const equal of byClass.values()) {
      if (equal.length < 3) continue;
      const looks = equal.map((el) => {
        const s = getComputedStyle(el);
        return [s.backgroundColor, s.borderTopColor, s.outlineStyle === 'none' ? '' : s.outlineColor + s.outlineWidth, s.boxShadow].join('|');
      });
      const odd = equal.filter((_, i) => looks.filter((l) => l === looks[i]).length === 1);
      if (odd.length === 1 && !odd[0].matches(':hover')) problems.push(`${name(odd[0])} looks different from the choices next to it, as if it were already chosen. Focus the group or the question instead.`);
    }
  }

  // Text on top of other text, and pictures on top of the text beside them.
  const texts = all.filter((el) => onTop(el) && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()));
  const boxes = texts.map((el) => { const r = document.createRange(); r.selectNodeContents(el); return r.getBoundingClientRect(); });
  for (let i = 0; i < texts.length; i += 1) {
    for (let j = i + 1; j < texts.length; j += 1) {
      if (texts[i].contains(texts[j]) || texts[j].contains(texts[i])) continue;
      const [w, h] = overlap(boxes[i], boxes[j]);
      if (w > 6 && h > 6 && w * h > 0.2 * Math.min(boxes[i].width * boxes[i].height, boxes[j].width * boxes[j].height)) {
        problems.push(`${name(texts[i])} and ${name(texts[j])} overlap.`);
      }
    }
    const el = texts[i];
    if (el.scrollWidth > el.clientWidth + 2 && getComputedStyle(el).overflowX === 'hidden') problems.push(`The text of ${name(el)} is cut off.`);
  }
  // A picture behind a dialog is not a problem: only pictures that a person can see are compared.
  for (const picture of all.filter((el) => el.matches('svg, img, canvas') && !el.closest('button') && partlySeen(el))) {
    const box = picture.getBoundingClientRect();
    if (box.width * box.height > 0.25 * width * height) continue; // a background
    texts.forEach((el, i) => {
      if (picture.contains(el)) return;
      const [w, h] = overlap(box, boxes[i]);
      if (w > 10 && h > 10 && w * h > 0.05 * box.width * box.height) problems.push(`A picture (${name(picture)}) covers part of ${name(el)}.`);
    });
  }
  if (document.documentElement.scrollWidth > width + 1) problems.push('The page is wider than the window.');
  return [...new Set(problems)].slice(0, 20);
}
if (typeof module !== 'undefined') module.exports = { layoutAudit };
