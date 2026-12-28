/* The inspector. A classic script, not a module, so exported pages also work from file://. */
(() => {
  "use strict";

  const SVG = "http://www.w3.org/2000/svg";
  const SMALL = matchMedia("(max-width: 860px)");
  const percent = (value) => `${(value * 100).toFixed(1)}%`;
  const plural = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;

  const redraw = new Set();  // What to draw again when the page changes size without telling anyone.

  /** Build an element. Props starting with "on" are listeners; strings become text nodes. */
  function h(tag, props = {}, ...children) {
    const node = tag.startsWith("svg:") ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (value === null || value === undefined || value === false) continue;
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "color") node.style.setProperty("--c", value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
    return node;
  }

  const area = (polygon) => Math.abs(polygon.reduce((sum, [x, y], i) => {
    const [nx, ny] = polygon[(i + 1) % polygon.length];
    return sum + x * ny - nx * y;
  }, 0)) / 2;

  function contains(polygon, x, y) {
    let inside = false;
    for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
      const [xi, yi] = polygon[i], [xj, yj] = polygon[j];
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }

  const overlap = (a, b) =>
    Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) *
    Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

  /* Same idea as place_label() in renderer.py: the spot that covers the least wins. */
  function placeCaption(anchor, w, hgt, taken, bounds, beside) {
    const { x, y, w: aw, h: ah } = anchor;
    const middle = y + (ah - hgt) / 2;
    const spots = beside ? [[x + aw, middle], [x - w, middle]] : [
      [x, y - hgt], [x + aw - w, y - hgt], [x, y], [x + aw - w, y],
      [x, y + ah - hgt], [x + aw - w, y + ah - hgt], [x, y + ah], [x + aw - w, y + ah],
    ];
    let best = null, bestCost = Infinity;
    for (const [sx, sy] of spots) {
      const box = {
        x: Math.min(Math.max(sx, bounds.x), Math.max(bounds.x + bounds.w - w, bounds.x)),
        y: Math.min(Math.max(sy, bounds.y), Math.max(bounds.y + bounds.h - hgt, bounds.y)), w, h: hgt,
      };
      const cost = taken.reduce((sum, other) => sum + overlap(box, other), 0);
      if (cost < bestCost) [best, bestCost] = [box, cost];
      if (cost === 0) break;
    }
    return best;
  }

  /** The image with its marks. Geometry is projected on every draw, so lines and text stay crisp at any zoom. */
  class Stage {
    constructor(view, { onhover = () => {}, onpick = () => {}, onmove = () => {} } = {}) {
      this.items = [];
      this.zoom = 1;
      this.pan = [0, 0];
      this.style = () => ({});
      this.onhover = onhover;
      this.onpick = onpick;
      this.onmove = onmove;
      this.svg = h("svg:svg", { "aria-hidden": "true" });
      this.captions = h("div", { class: "captions", "aria-hidden": "true" });
      this.img = h("img", { alt: view.description || view.title, draggable: "false" });
      const zoomBy = (factor) => () => this.zoomAt(factor, this.el.clientWidth / 2, this.el.clientHeight / 2);
      this.el = h("div", { class: "stage", tabindex: 0, role: "group", "aria-label": `${view.title}. Plus and minus zoom, arrow keys pan.` }, this.img, this.svg, this.captions,
        h("div", { class: "zoom" },
          h("button", { type: "button", "aria-label": "Zoom out", onclick: zoomBy(1 / 1.5) }, "−"),
          h("button", { type: "button", onclick: () => this.moveTo(1, [0, 0]) }, "Fit"),
          h("button", { type: "button", "aria-label": "Zoom in", onclick: zoomBy(1.5) }, "+")));
      this.img.addEventListener("load", () => this.draw());
      this.img.src = view.src;
      new ResizeObserver(() => this.moveTo(this.zoom, this.pan, { quiet: true })).observe(this.el);
      redraw.add(() => this.draw());
      this.listen();
    }

    setItems(items) {
      this.svg.replaceChildren();
      this.captions.replaceChildren();
      this.items = items.map((item) => {
        const halo = h("svg:polygon", { class: "halo" }), shape = h("svg:polygon");
        const dots = (item.points || []).map(() => h("svg:circle", { r: 3.5 }));
        const group = h("svg:g", {}, halo, shape, dots);
        const caption = item.caption ? h("span", {}, item.caption) : null;
        this.svg.append(group);
        if (caption) {
          caption.addEventListener("pointerenter", () => this.onhover(item.id));
          caption.addEventListener("click", (event) => { event.stopPropagation(); this.onpick(item.id); });
          this.captions.append(caption);
        }
        return { ...item, halo, shape, dots, group, node: caption, size: area(item.polygon) };
      });
      this.draw();
    }

    frame() {
      const { clientWidth: w, clientHeight: hgt } = this.el;
      const { naturalWidth: iw, naturalHeight: ih } = this.img;
      if (!w || !iw) return null;
      const margin = w < 600 ? 0 : 24;
      const scale = Math.min((w - 2 * margin) / iw, (hgt - 2 * margin) / ih) * this.zoom;
      return { x: (w - iw * scale) / 2 + this.pan[0], y: (hgt - ih * scale) / 2 + this.pan[1], w: iw * scale, h: ih * scale, scale };
    }

    draw() {
      const f = this.frame();
      if (!f) return;
      this.el.classList.toggle("zoomed", this.zoom > 1);
      this.img.style.transform = `translate(${f.x}px, ${f.y}px) scale(${f.scale})`;
      const project = ([x, y]) => [f.x + x * f.w, f.y + y * f.h];
      const labelled = [];
      for (const item of this.items) {
        const { shown = true, on = false, dim = false, color = item.color, captioned = true } = this.style(item);
        item.shown = shown;
        item.group.style.display = shown ? "" : "none";
        if (item.node) item.node.style.display = shown && captioned ? "" : "none";
        if (!shown) continue;
        const points = item.polygon.map(project);
        const path = points.map((p) => p.map((v) => v.toFixed(1)).join()).join(" ");
        item.halo.setAttribute("points", path);
        item.shape.setAttribute("points", path);
        item.dots.forEach((dot, i) => {
          const [cx, cy] = project(item.points[i]);
          dot.setAttribute("cx", cx);
          dot.setAttribute("cy", cy);
        });
        const state = `${item.kind}${on ? " on" : ""}${dim ? " dim" : ""}`;
        item.group.setAttribute("class", state);
        item.group.style.setProperty("--c", color);
        if (!item.node || !captioned) continue;
        item.node.className = state;
        item.node.style.setProperty("--c", color);
        const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
        const x = Math.min(...xs), y = Math.min(...ys);
        labelled.push({ item, on, anchor: { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y } });
      }
      const width = this.el.clientWidth, height = this.el.clientHeight, narrow = SMALL.matches;
      const bounds = { x: Math.max(0, f.x), y: Math.max(0, f.y), w: Math.min(width, f.w), h: Math.min(height, f.h) };
      const taken = labelled.filter(({ item }) => item.kind === "field").map(({ anchor }) => anchor);
      for (const { item, anchor } of labelled) {
        // Off-screen when zoomed in: a clamped caption would point at nothing.
        const visible = anchor.x < width && anchor.x + anchor.w > 0 && anchor.y < height && anchor.y + anchor.h > 0;
        item.node.style.visibility = visible ? "" : "hidden";
        if (!visible) continue;
        // Size depends on the stylesheet's breakpoint, so measure again when that changes.
        if (item.measuredFor !== narrow) [item.width, item.height, item.measuredFor] = [item.node.offsetWidth, item.node.offsetHeight, narrow];
        const box = placeCaption(anchor, item.width, item.height, taken, bounds, item.kind === "field");
        taken.push(box);
        item.node.style.transform = `translate(${Math.round(box.x)}px, ${Math.round(box.y)}px)`;
      }
    }

    /** The smallest visible mark under the pointer, so a cell wins over its table. */
    hit(event) {
      const f = this.frame();
      if (!f) return null;
      const rect = this.el.getBoundingClientRect();
      const x = (event.clientX - rect.left - f.x) / f.w, y = (event.clientY - rect.top - f.y) / f.h;
      const under = this.items.filter((item) => item.shown && contains(item.polygon, x, y));
      return under.sort((a, b) => a.size - b.size)[0]?.id ?? null;
    }

    /** Every zoom and pan ends here: stop at the image's edges, draw, and tell whoever follows along. */
    moveTo(zoom, pan, { quiet = false } = {}) {
      this.zoom = zoom;
      this.pan = pan;
      const f = this.frame();
      if (!f) return;
      const { clientWidth: w, clientHeight: hgt } = this.el;
      const clamp = (value, size, room) => {
        const slack = Math.max(0, (size - room) / 2);
        return Math.min(Math.max(value, -slack), slack);
      };
      this.pan = [clamp(pan[0], f.w, w), clamp(pan[1], f.h, hgt)];
      this.draw();
      if (!quiet) this.onmove(this);
    }

    /** Show the same place as another stage, whatever the size of either image. */
    follow(other) {
      const f = other.frame();
      this.zoom = other.zoom;
      const mine = this.frame();
      if (f && mine) this.moveTo(other.zoom, [(other.pan[0] / f.w) * mine.w, (other.pan[1] / f.h) * mine.h], { quiet: true });
    }

    /** Zoom in on some marks, with their surroundings. */
    goTo(ids) {
      const corners = this.items.filter((item) => ids.includes(item.id)).flatMap((item) => item.polygon);
      if (!corners.length || !this.frame()) return;
      const [xs, ys] = [corners.map((c) => c[0]), corners.map((c) => c[1])];
      const middle = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
      this.zoom = Math.min(3, 0.5 / Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 0.01));
      this.zoom = Math.max(1, this.zoom);
      const f = this.frame();
      this.moveTo(this.zoom, [(0.5 - middle[0]) * f.w, (0.5 - middle[1]) * f.h], { quiet: true });
    }

    zoomAt(factor, x, y) {
      const before = this.frame();
      if (!before) return;
      const next = Math.min(Math.max(this.zoom * factor, 1), 12);
      const ratio = next / this.zoom;
      const { clientWidth: w, clientHeight: hgt } = this.el;
      // Keep the point under the cursor where it is.
      this.moveTo(next, [
        x - (x - before.x) * ratio - (w - before.w * ratio) / 2,
        y - (y - before.y) * ratio - (hgt - before.h * ratio) / 2,
      ]);
    }

    listen() {
      let drag = null;
      const fingers = new Map();
      const pinch = () => {
        const [a, b] = [...fingers.values()], rect = this.el.getBoundingClientRect();
        return { gap: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2 - rect.left, y: (a.y + b.y) / 2 - rect.top };
      };
      const lift = (event) => { fingers.delete(event.pointerId); drag = null; };
      this.el.addEventListener("wheel", (event) => {
        // On small screens the page itself scrolls, and the wheel belongs to it.
        if (SMALL.matches && !event.ctrlKey) return;
        event.preventDefault();
        const rect = this.el.getBoundingClientRect();
        this.zoomAt(Math.exp(-event.deltaY * 0.0016), event.clientX - rect.left, event.clientY - rect.top);
      }, { passive: false });
      this.el.addEventListener("pointerdown", (event) => {
        if (event.target.closest("button, .captions span")) return;
        fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
        drag = { x: event.clientX, y: event.clientY, pan: this.pan, moved: fingers.size > 1 };
        if (this.zoom > 1) this.el.setPointerCapture(event.pointerId);
      });
      this.el.addEventListener("pointermove", (event) => {
        if (fingers.size === 2 && fingers.has(event.pointerId)) {
          const before = pinch();
          fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
          const after = pinch();
          this.zoomAt(after.gap / before.gap, after.x, after.y);
        } else if (drag && this.zoom > 1) {
          const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
          drag.moved ||= Math.hypot(dx, dy) > 3;
          if (drag.moved) this.moveTo(this.zoom, [drag.pan[0] + dx, drag.pan[1] + dy]);
        } else if (event.pointerType !== "touch" && !event.target.closest(".captions span, button")) {
          this.onhover(this.hit(event));
        }
      });
      this.el.addEventListener("pointerup", (event) => {
        if (drag && !drag.moved) this.onpick(this.hit(event));
        lift(event);
      });
      this.el.addEventListener("pointercancel", lift);
      this.el.addEventListener("pointerleave", () => this.onhover(null));
      this.el.addEventListener("keydown", (event) => {
        const pan = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[event.key];
        const zoom = { "+": 1.5, "=": 1.5, "-": 1 / 1.5 }[event.key];
        if (pan && this.zoom > 1) this.moveTo(this.zoom, [this.pan[0] + pan[0], this.pan[1] + pan[1]]);
        else if (zoom) this.zoomAt(zoom, this.el.clientWidth / 2, this.el.clientHeight / 2);
        else if (event.key === "0") this.moveTo(1, [0, 0]);
        else return;
        event.preventDefault();
      });
    }
  }

  /** Who took the photo and under which licence. */
  function credit(photo) {
    return photo && h("p", { class: "credit" }, "Photo: ", h("a", { href: photo.url }, photo.author), ", ",
      photo.license_url ? h("a", { href: photo.license_url }, photo.license) : photo.license,
      photo.changes ? `, ${photo.changes}` : "", ".");
  }

  function provenance({ kind, source }, elapsed) {
    return h("p", {}, kind === "recorded" ? `Recorded response. ${source}.` : `${source}. Took ${elapsed.toFixed(2)} s.`);
  }

  const VERDICT = { right: "var(--right)", wrong: "var(--wrong)" };

  /** One image, its readout, and the threshold that filters both. */
  class Inspector {
    constructor(root, view) {
      this.view = view;
      this.hovered = null;
      this.pinned = null;
      this.judging = Boolean(view.truth) && location.hash === "#truth";
      this.marks = view.marks;
      const scores = this.marks.map((mark) => mark.confidence);
      this.floor = Math.min(0.9, Math.floor(Math.min(...scores, 1) * 10) / 10);
      this.threshold = this.floor;
      this.links = [];
      // The last mark of a check holds the stated amount, which is what a failed check disputes.
      this.disputed = new Set(view.checks.filter((check) => !check.ok).map((check) => check.stated_mark));

      const missed = (view.truth?.objects || []).map((object) => ({
        ...object, kind: "missed", color: "#fff", caption: `Missed: ${object.label}`,
      }));
      this.missed = missed;
      this.stage = new Stage(view, { onhover: (id) => this.hover(id && [id]), onpick: (id) => this.pin(id && [id]) });
      this.stage.style = (item) => this.styleOf(item);
      this.panel = h("aside", { class: "panel", "aria-label": "Results" });
      root.replaceChildren(h("div", { class: "inspect" }, this.stage.el, this.panel));
      root.onkeydown = (event) => { if (event.key === "Escape") this.pin(null); };
      this.build();
      this.stage.setItems([...missed, ...this.marks]);
      this.update();
    }

    passes(mark) { return mark.confidence >= this.threshold; }

    isMissed(object) {
      const finder = this.marks.find((mark) => mark.id === object.found_by);
      return !finder || !this.passes(finder);
    }

    colorOf(mark) {
      if (this.judging) return VERDICT[mark.verdict] || "#9a9a9a";
      return this.disputed.has(mark.id) ? VERDICT.wrong : mark.color;
    }

    styleOf(item) {
      const active = this.active;
      const on = active.includes(item.id);
      const state = { on, dim: active.length > 0 && !on };
      // Missed objects cluster where the model struggled, so their captions wait for the pointer.
      if (item.kind === "missed") return { ...state, shown: this.judging && this.isMissed(item), captioned: state.on };
      // Ground truth covers detection only, so judging hides everything else.
      const shown = this.passes(item) && (!this.judging || item.kind === "object");
      // A phone has no room for captions next to every field of a form.
      const captioned = item.kind !== "field" || !SMALL.matches || on || this.disputed.has(item.id);
      return { ...state, shown, captioned, color: this.colorOf(item) };
    }

    /** The marks to point out: what is under the pointer, or else what was clicked. */
    get active() { return this.hovered ?? this.pinned ?? []; }

    hover(ids) {
      if (String(ids) === String(this.hovered)) return;
      this.hovered = ids;
      // Hovering must not scroll the list: the controls would slide away from a pointer on its way there.
      this.highlight(false);
    }

    pin(ids) {
      this.pinned = String(this.pinned) === String(ids) ? null : ids;
      this.highlight(this.pinned !== null);
    }

    highlight(reveal) {
      const active = this.active;
      const same = (ids) => ids.length > 0 && ids.length === active.length && ids.every((id) => active.includes(id));
      for (const { ids, node } of this.links) node.classList.toggle("on", same(ids));
      if (reveal) this.links.find(({ ids }) => same(ids))?.node.scrollIntoView({ block: "nearest" });
      this.stage.draw();
      if (this.plot) this.drawPlot();
    }

    /** Tie a panel element to its marks: hover, focus and click all act on the image. */
    link(ids, node) {
      this.links.push({ ids, node });
      node.addEventListener("pointerenter", (event) => { if (event.pointerType !== "touch") this.hover(ids); });
      node.addEventListener("pointerleave", () => this.hover(null));
      node.addEventListener("focus", () => { if (node.matches(":focus-visible")) this.hover(ids); });
      node.addEventListener("blur", () => this.hover(null));
      node.addEventListener("click", () => this.pin(ids));
      if (node.tagName !== "BUTTON") {
        node.tabIndex = 0;
        node.addEventListener("keydown", (event) => { if (event.key === "Enter") this.pin(ids); });
      }
      return node;
    }

    row(mark, { title = mark.label, note = mark.detail, value = percent(mark.confidence) } = {}) {
      const small = h("small", {}, note);
      const button = this.link([mark.id], h("button", { type: "button", color: this.colorOf(mark) },
        h("i"), h("span", { class: "value" }, h("b", {}, title), note ? small : null), h("span", {}, value)));
      return h("li", {}, button);
    }

    build() {
      const { view } = this;
      const byKind = (kind) => this.marks.filter((mark) => mark.kind === kind);
      const objects = byKind("object").sort((a, b) => b.confidence - a.confidence);
      const add = (...children) => this.panel.append(...children.filter(Boolean));

      add(h("section", { class: "about" },
        h("h1", {}, view.title), view.description ? h("p", {}, view.description) : null,
        provenance(view.provenance, view.elapsed), credit(view.credit)));

      if (view.errors.length) add(h("section", {}, h("h2", {}, "OCI reported errors"), h("ul", { class: "flags" }, view.errors.map((e) => h("li", {}, e)))));
      if (view.notices.length) add(h("section", {}, view.notices.map((notice) => h("p", {}, notice))));
      if (this.marks.length) add(this.buildThreshold());
      if (view.review.length) {
        this.review = h("section", {}, h("h2", {}, "Worth a second look"), h("ul", { class: "rows" }, view.review.map(({ text, marks }) =>
          h("li", {}, this.link(marks, h("button", { type: "button", class: "flag", color: VERDICT.wrong }, h("i"), text))))));
        add(this.review);
      }
      if (view.checks.length) add(this.buildChecks());
      if (objects.length) add(this.buildObjects(objects));
      if (byKind("face").length) add(this.section("Faces", byKind("face").length, byKind("face").map((mark) => this.row(mark)), "inline"));
      if (byKind("field").length) {
        add(this.section("Fields", byKind("field").length, byKind("field").map((mark) => this.row(mark, {
          title: mark.detail, note: mark.key.replace(/[^A-Za-z]/g, "").toLowerCase() === mark.label.replace(/[^A-Za-z]/g, "").toLowerCase() ? mark.label : `${mark.label} (${mark.key})`,
        }))));
      }
      (view.report.document?.tables || []).forEach((table, index) => add(this.buildTable(table, index)));
      if (byKind("line").length) add(this.section("Text", plural(byKind("line").length, "line"), byKind("line").map((mark) => this.row(mark))));
      if (view.labels.length) add(this.buildLabels());
      if (!this.marks.length && !view.labels.length) add(h("section", {}, h("p", {}, "OCI Vision found nothing in this image.")));
      add(this.buildActions());
    }

    section(title, count, rows, layout = "") {
      return h("section", {}, h("h2", {}, title, h("span", {}, String(count))), h("ul", { class: `rows ${layout}` }, rows));
    }

    buildThreshold() {
      const section = h("section", { class: "controls" });
      if (this.view.truth) {
        const option = (label, judging) => h("label", {},
          h("input", { type: "radio", name: "mode", checked: this.judging === judging, onchange: () => {
            this.judging = judging;
            history.replaceState(null, "", judging ? "#truth" : location.pathname + location.search);
            this.pinned = null;
            this.update();
          } }), label);
        section.append(h("div", { class: "switch", role: "radiogroup", "aria-label": "View" },
          option("Response", false), option("Against ground truth", true)));
        this.scoreboard = h("div");
        section.append(this.scoreboard);
      }
      this.count = h("span");
      this.plot = h("svg:svg");
      this.slider = h("input", {
        type: "range", min: this.floor * 100, max: 100, step: 0.1, value: this.floor * 100, "aria-label": "Minimum confidence",
        oninput: () => { this.threshold = Number(this.slider.value) / 100; this.update(); },
      });
      section.append(h("h2", {}, "Confidence", this.count), h("div", { class: "plot" }, this.plot, this.slider));
      new ResizeObserver(() => {
        this.drawPlot();
        // Rows scrolled into view must stop below the controls, not under them.
        this.panel.style.scrollPaddingTop = `${section.offsetHeight}px`;
      }).observe(section);
      redraw.add(() => this.drawPlot());
      return section;
    }

    /** Tables and cells are left out: their many near-certain scores would bury the rest. */
    get plotted() {
      const rest = this.marks.filter((mark) => mark.kind !== "table" && mark.kind !== "cell");
      return rest.length ? rest : this.marks;
    }

    drawPlot() {
      const width = this.plot.clientWidth;
      if (!width) return;
      const marks = this.plotted;
      const at = (score) => ((score - this.floor) / (1 - this.floor)) * width;
      const step = 11, columns = new Map();
      const placed = marks.map((mark) => {
        const column = Math.round(at(mark.confidence) / step);
        const level = columns.get(column) || 0;
        columns.set(column, level + 1);
        return { mark, x: Math.min(Math.max(column * step, 0), width), level };
      });
      // Many results share a score; squeeze tall columns instead of growing the panel.
      const tallest = Math.max(1, ...columns.values());
      const rise = Math.min(step, 66 / tallest);
      const top = Math.max(30, tallest * rise + 8), base = top + 6;
      this.plot.setAttribute("height", base + 34);
      this.plot.replaceChildren(
        h("svg:line", { class: "axis", x1: 0, x2: width, y1: base + 5, y2: base + 5 }),
        ...[this.floor, (this.floor + 1) / 2, 1].map((score, i) =>
          h("svg:text", { x: at(score), y: base + 32, "text-anchor": ["start", "middle", "end"][i] }, `${Math.round(score * 1000) / 10}%`)),
        ...placed.map(({ mark, x, level }) => h("svg:circle", {
          cx: x, cy: base - 6 - level * rise, r: 4.5, color: this.colorOf(mark),
          class: `${this.passes(mark) ? "" : "off"}${this.active.includes(mark.id) ? " on" : ""}`,
        })),
        h("svg:line", { class: "cut", x1: at(this.threshold), x2: at(this.threshold), y1: 0, y2: base + 5 }));
    }

    buildObjects(objects) {
      const list = (rows) => h("ul", { class: "rows inline" }, rows);
      this.objectRows = objects.map((mark) => ({ mark, node: this.row(mark) }));
      this.missedRows = this.missed.map((object) => ({
        object, node: this.row(object, { note: "Not found", value: "" }),
      }));
      this.missedRows.forEach(({ node }) => node.classList.add("missed"));
      this.objectCount = h("span");
      this.truthNote = h("p", { class: "note" }, this.view.truth?.note || "");
      return h("section", {}, h("h2", {}, "Objects", this.objectCount),
        list([...this.objectRows, ...this.missedRows].map((r) => r.node)), this.truthNote);
    }

    buildTable(table, index) {
            const rows = [];
      table.cells.forEach((cell) => {
        const numeric = /^[^A-Za-z]*\d[\d.,]*[^A-Za-z]*$/.test(table.cells.find((c) => c.column === cell.column && c.row > 0)?.text || "");
        const node = h(cell.row === 0 && table.header_rows.length ? "th" : "td", { class: numeric ? "num" : null }, cell.text);
        const mark = this.marks.find((m) => m.cell && String(m.cell) === String([index, cell.row, cell.column]));
        if (mark) this.link([mark.id], node);
        (rows[cell.row] ||= []).push(node);
      });
      return h("section", {}, h("h2", {}, "Table", h("span", {}, `${table.row_count} × ${table.column_count}`)),
        h("div", { class: "sheet" }, h("table", {}, rows.map((row) => h("tr", {}, row)))));
    }

    buildChecks() {
      const { checks } = this.view;
      const failed = checks.filter((check) => !check.ok).length;
      const row = (check) => h("li", {}, this.link(check.marks, h("button", { type: "button", class: "check" },
        h("span", {}, check.check),
        check.ok ? h("span", { class: "ok" }, check.stated)
          : h("span", { class: "bad" }, `Comes to ${check.computed}. The page says ${check.stated}.`),
        check.note ? h("small", {}, check.note) : null)));
      return h("section", {},
        h("h2", {}, "Arithmetic", h("span", {}, failed ? `${failed} of ${checks.length} wrong` : "Adds up")),
        h("ul", { class: "rows" }, [...checks].sort((a, b) => a.ok - b.ok).map(row)));
    }

    buildLabels() {
      const list = h("dl", { class: "labels" });
      const fill = (labels) => list.replaceChildren(...labels.map(([name, score]) =>
        h("div", {}, h("dt", {}, name), h("dd", {}, percent(score)))));
      fill(this.view.labels.slice(0, 8));
      const more = this.view.labels.length > 8 && h("button", {
        type: "button", class: "more", onclick: () => { fill(this.view.labels); more.remove(); },
      }, `Show all ${this.view.labels.length}`);
      return h("section", {}, h("h2", {}, "Image labels", h("span", {}, String(this.view.labels.length))), list, more);
    }

    buildActions() {
      const json = () => JSON.stringify(this.view.report, null, 2);
      const copy = (text) => async (event) => {
        const button = event.currentTarget, label = button.textContent;
        try {
          await navigator.clipboard.writeText(text());
          button.textContent = "Copied";
        } catch {
          button.textContent = "Copy blocked by browser";
        }
        setTimeout(() => { button.textContent = label; }, 1500);
      };
      const download = () => {
        const url = URL.createObjectURL(new Blob([json()], { type: "application/json" }));
        h("a", { href: url, download: `${this.view.name.replace(/\.[^.]+$/, "")}.json` }).click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };
      return h("section", { class: "actions" },
        h("code", { class: "command" }, this.view.command),
        h("button", { type: "button", onclick: copy(() => this.view.command) }, "Copy command"),
        h("button", { type: "button", onclick: copy(json) }, "Copy JSON"),
        h("button", { type: "button", onclick: download }, "Save JSON"));
    }

    update() {
      const shown = this.plotted.filter((mark) => this.passes(mark)).length;
      if (this.count) this.count.textContent = `${percent(this.threshold)} and up, ${shown} of ${this.plotted.length}`;
      if (this.review) this.review.hidden = this.judging;
      const hidden = new Set(this.marks.filter((mark) => !this.passes(mark)).map((mark) => mark.id));
      for (const { ids, node } of this.links) node.classList.toggle("off", ids.some((id) => hidden.has(id)));
      if (this.objectRows) this.updateObjects();
      if (this.scoreboard) this.updateScores();
      this.highlight(false);
    }

    updateObjects() {
      const objects = this.objectRows.map((r) => r.mark);
      this.objectCount.textContent = `${objects.filter((m) => this.passes(m)).length}`;
      for (const { mark, node } of this.objectRows) {
        const wrong = this.judging && mark.verdict === "wrong";
        node.className = wrong ? "wrong" : "";
        node.firstChild.style.setProperty("--c", this.colorOf(mark));
        node.querySelector("small").textContent = !this.judging ? mark.detail
          : mark.verdict === "right" ? "Correct"
          : wrong ? (mark.actual ? `Labelled ${mark.actual.toLowerCase()}` : "Nothing there") : "Not labelled, so not scored";
      }
      for (const { object, node } of this.missedRows) node.hidden = !this.judging || !this.isMissed(object);
      this.truthNote.hidden = !this.judging || !this.view.truth.note;
    }

    updateScores() {
      this.scoreboard.hidden = !this.judging;
      if (!this.judging) return;
      const scored = this.marks.filter((mark) => mark.verdict && this.passes(mark));
      const right = scored.filter((mark) => mark.verdict === "right").length;
      const wrong = scored.length - right, total = this.view.truth.objects.length;
      const precision = scored.length ? right / scored.length : null, recall = right / total;
      const f1 = right ? (2 * precision * recall) / (precision + recall) : 0;
      const cell = (name, value) => h("div", {}, h("dt", {}, name), h("dd", {}, value));
      this.scoreboard.replaceChildren(
        h("dl", { class: "scores" },
          cell("Precision", precision === null ? "n/a" : percent(precision)),
          cell("Recall", percent(recall)), cell("F1", f1.toFixed(2))),
        h("p", { class: "tally" }, `${right} right, ${wrong} wrong, ${total - right} missed of ${total} labelled objects`));
    }
  }

  /** Two images side by side, with only the differences marked. */
  function mountComparison(root, data) {
    let active = null;
    const stages = ["left", "right"].map((side) => {
      const changed = new Map(data.changes.flatMap((change, i) => change[`${side}_marks`].map((id) => [id, i])));
      const stage = new Stage(data[side], {
        onhover: (id) => focus(changed.get(id) ?? null),
        onmove: (moved) => stages.forEach((other) => { if (other.stage !== moved) other.stage.follow(moved); }),
      });
      stage.style = (item) => ({
        shown: changed.has(item.id), color: "#ffd23f",
        on: changed.get(item.id) === active, dim: active !== null && changed.get(item.id) !== active,
      });
      const pane = h("section", { class: "pane" },
        h("header", {}, h("h2", {}, data[side].title), provenance(data[side].provenance, data[side].elapsed), credit(data[side].credit)), stage.el);
      return { stage, pane, side, marks: data[side].marks };
    });
    const show = (change) => stages.forEach(({ stage, side }) => stage.goTo(change[`${side}_marks`]));
    const rows = data.changes.map((change, i) => h("tr", {
      onpointerenter: () => focus(i), onpointerleave: () => focus(null), onclick: () => show(change),
    }, h("td", {}, h("button", { type: "button", title: "Zoom both images to this difference", onfocus: () => focus(i), onblur: () => focus(null) }, change.what)),
    h("td", {}, String(change.left ?? "nothing")), h("td", {}, String(change.right ?? "nothing"))));
    function focus(index) {
      if (index === active) return;
      active = index;
      rows.forEach((row, i) => row.classList.toggle("on", i === active));
      stages.forEach(({ stage }) => stage.draw());
    }
    const similarity = data.ocr_similarity === null ? "" : ` Text is ${percent(data.ocr_similarity)} similar.`;
    root.replaceChildren(h("div", { class: "compare" },
      h("div", { class: "pair" }, stages.map(({ pane }) => pane)),
      h("section", { class: "changes", "aria-label": "Differences" },
        h("h2", {}, rows.length ? plural(rows.length, "difference")
          : data.shared.length ? "No differences in objects, fields or tables." : "Nothing to compare"),
        similarity ? h("p", {}, similarity.trim()) : null,
        data.shared.length ? null : h("p", {}, "No feature was recorded for both images."),
        rows.length ? h("table", {},
          h("thead", {}, h("tr", {}, ["What", data.left.title, data.right.title].map((text) => h("th", { scope: "col" }, text)))),
          h("tbody", {}, rows)) : null)));
    stages.forEach(({ stage, marks }) => stage.setItems(marks.map((mark) => ({ ...mark, caption: mark.kind === "object" ? mark.caption : "" }))));
  }

  /** Live mode: nothing is sent to OCI until someone chooses an image. */
  function mountUpload(root) {
    const form = document.getElementById("upload");
    if (!form) return;
    const status = document.getElementById("status");
    const chosen = () => [...form.querySelectorAll("[name=features]:checked")].map((box) => box.value);
    let objectUrl = null;

    async function run(name, request) {
      if (!chosen().length) { status.textContent = "Choose at least one feature."; return; }
      status.textContent = `Analysing ${name}…`;
      try {
        const response = await request();
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || `The server answered ${response.status}.`);
        new Inspector(root, { ...body.view, src: body.view.src || objectUrl });
        status.textContent = "";
      } catch (error) {
        status.textContent = error.message;
      }
    }

    const send = (file) => {
      if (!file) return;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = URL.createObjectURL(file);
      const body = new FormData();
      body.append("file", file);
      body.append("features", chosen().join(","));
      run(file.name, () => fetch("/api/analyze-upload", { method: "POST", body }));
    };
    const input = form.querySelector("[type=file]");
    input.addEventListener("change", () => { send(input.files[0]); input.value = ""; });
    document.addEventListener("dragover", (event) => event.preventDefault());
    document.addEventListener("drop", (event) => { event.preventDefault(); send(event.dataTransfer.files[0]); });
    document.querySelectorAll("[data-image]").forEach((link) => link.addEventListener("click", (event) => {
      event.preventDefault();
      run(link.textContent, () => fetch("/api/analyze", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image: link.dataset.image, features: chosen() }),
      }));
    }));
  }

  // Paper has another size, and marks are placed in pixels: lay out for it before the snapshot is taken.
  const printing = (on) => () => {
    document.documentElement.classList.toggle("print", on);
    redraw.forEach((draw) => draw());
  };
  addEventListener("beforeprint", printing(true));
  addEventListener("afterprint", printing(false));

  const root = document.getElementById("app");
  const data = document.getElementById("data");
  if (data) {
    const parsed = JSON.parse(data.textContent);
    if (document.body.dataset.mode === "compare") mountComparison(root, parsed);
    else new Inspector(root, parsed);
  }
  mountUpload(root);
})();
