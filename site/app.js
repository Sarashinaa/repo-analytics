// Zero-CDN editorial telemetry dashboard.
// All dynamic values are rendered strictly via DOM API + textContent.

const SVG_NS = "http://www.w3.org/2000/svg";
const HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const state = {
  manifest: null,
  doc: null,
  slug: null,
  range: "all", // "14" | "30" | "90" | "all"
  metric: "views", // "views" | "clones" | "downloads" | "stars"
  mode: "daily", // "daily" | "cumulative"
  refView: "latest", // "latest" | "archive"
  pathView: "latest", // "latest" | "archive"
  chartSeries: [],
  chartIndex: -1,
};

const els = {
  islandRepoName: document.getElementById("island-repo-name"),
  repoSelect: document.getElementById("repo-select"),
  themeToggle: document.getElementById("theme-toggle"),
  emptyState: document.getElementById("empty-state"),
  emptyTitle: document.getElementById("empty-title"),
  emptyDesc: document.getElementById("empty-desc"),
  dashboard: document.getElementById("dashboard-content"),
  repoOwner: document.getElementById("repo-owner"),
  repoName: document.getElementById("repo-name"),
  heroRepoLink: document.getElementById("hero-repo-link"),
  heroLabel: document.getElementById("hero-label"),
  heroValue: document.getElementById("hero-value"),
  heroDelta: document.getElementById("hero-delta"),
  heroContext: document.getElementById("hero-context"),
  scrubReadout: document.getElementById("scrub-readout"),
  stripViews: document.getElementById("strip-views"),
  stripClones: document.getElementById("strip-clones"),
  stripDownloads: document.getElementById("strip-downloads"),
  stripStars: document.getElementById("strip-stars"),
  chartTitle: document.getElementById("chart-title"),
  modeGroup: document.getElementById("mode-group"),
  chartStage: document.getElementById("chart-stage"),
  tooltip: document.getElementById("chart-tooltip"),
  refHead: document.getElementById("referrers-head"),
  refBody: document.getElementById("referrers-body"),
  pathHead: document.getElementById("paths-head"),
  pathBody: document.getElementById("paths-body"),
  releasesBody: document.getElementById("releases-body"),
  repoLink: document.getElementById("repo-link"),
  footerUpdated: document.getElementById("footer-updated"),
};

// --- Color-scheme toggle (two-state preserving OS follow on undo) ---

function getSystemScheme() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function getColorSchemeMeta() {
  return document.querySelector('meta[name="color-scheme"]');
}

function getRenderedScheme() {
  const metaVal = getColorSchemeMeta()?.content;
  if (metaVal === "light" || metaVal === "dark") return metaVal;
  return getSystemScheme();
}

function applySchemeOverride(value) {
  const meta = getColorSchemeMeta();
  if (!meta) return;
  meta.content = value === "light" || value === "dark" ? value : "light dark";
}

function initThemeToggle() {
  els.themeToggle?.addEventListener("click", () => {
    const target = getRenderedScheme() === "dark" ? "light" : "dark";
    const system = getSystemScheme();
    try {
      if (target === system) {
        localStorage.removeItem("color-scheme");
        applySchemeOverride("light dark");
      } else {
        localStorage.setItem("color-scheme", target);
        applySchemeOverride(target);
      }
    } catch {
      applySchemeOverride(target === system ? "light dark" : target);
    }
  });

  window.addEventListener("storage", (ev) => {
    if (ev.key !== "color-scheme") return;
    if (ev.newValue === "light" || ev.newValue === "dark") {
      applySchemeOverride(ev.newValue);
    } else {
      applySchemeOverride("light dark");
    }
  });
}

// --- Formatting & DOM helpers ---

function formatInt(value) {
  const n = Number(value) || 0;
  return Math.trunc(n).toLocaleString("en-US");
}

function formatCompact(value) {
  const n = Math.abs(Number(value) || 0);
  const sign = Number(value) < 0 ? "-" : "";
  if (n < 1000) return `${sign}${Math.trunc(n)}`;
  if (n < 1_000_000) {
    const s = n / 1000;
    const text = s >= 100 ? s.toFixed(0) : s.toFixed(1).replace(/\.0$/, "");
    return `${sign}${text}K`;
  }
  const text = (n / 1_000_000).toFixed(2).replace(/\.?0+$/, "");
  return `${sign}${text}M`;
}

function formatShortUtcDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  if (!m) return String(iso || "");
  const monthIdx = Number(m[2]) - 1;
  const day = Number(m[3]);
  return `${MONTHS[monthIdx] || m[2]} ${day}`;
}

function formatFullUtcDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  if (!m) return "—";
  const monthIdx = Number(m[2]) - 1;
  const day = Number(m[3]);
  return `${MONTHS[monthIdx] || m[2]} ${day}, ${m[1]}`;
}

function safeGithubUrl(rawUrl) {
  if (typeof rawUrl !== "string") return null;
  if (rawUrl.startsWith("https://github.com/")) return rawUrl;
  return null;
}

function applyAccentOverride(raw) {
  const root = document.documentElement;
  if (typeof raw !== "string" || !HEX_COLOR_RE.test(raw.trim())) {
    root.style.removeProperty("--accent");
    return;
  }
  const upper = raw.trim().toUpperCase();
  // Use our contrast-tuned signal pair for the default blue accent
  if (upper === "#0A84FF" || upper === "#3B82F6" || upper === "#0066CC") {
    root.style.removeProperty("--accent");
    return;
  }
  root.style.setProperty("--accent", upper);
}

function parseIsoDay(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

function dayMsToIso(ms) {
  const d = new Date(ms);
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  return node;
}

function niceUpperBound(maxVal) {
  if (maxVal <= 1) return 1;
  const mag = 10 ** Math.floor(Math.log10(maxVal));
  for (const factor of [1, 2, 5, 10]) {
    if (factor * mag >= maxVal) return factor * mag;
  }
  return 10 * mag;
}

// Clamped monotone cubic interpolation (Fritsch-Carlson) so curves never overshoot
function buildMonotonePath(coords, minY, maxY) {
  const n = coords.length;
  if (n === 0) return "";
  if (n === 1) return `M ${coords[0][0].toFixed(1)} ${coords[0][1].toFixed(1)}`;
  if (n === 2) {
    return `M ${coords[0][0].toFixed(1)} ${coords[0][1].toFixed(1)} L ${coords[1][0].toFixed(1)} ${coords[1][1].toFixed(1)}`;
  }

  const dx = [];
  const slopes = [];
  for (let i = 0; i < n - 1; i++) {
    const h = coords[i + 1][0] - coords[i][0];
    dx.push(h);
    slopes.push(h === 0 ? 0 : (coords[i + 1][1] - coords[i][1]) / h);
  }

  const tangents = new Array(n).fill(0);
  tangents[0] = slopes[0];
  tangents[n - 1] = slopes[n - 2];

  for (let i = 1; i < n - 1; i++) {
    if (slopes[i - 1] * slopes[i] <= 0) {
      tangents[i] = 0;
    } else {
      const m0 = slopes[i - 1];
      const m1 = slopes[i];
      tangents[i] = (m0 + m1) / 2;
      const limit = 3 * Math.min(Math.abs(m0), Math.abs(m1));
      if (Math.abs(tangents[i]) > limit) {
        tangents[i] = Math.sign(tangents[i]) * limit;
      }
    }
  }

  let d = `M ${coords[0][0].toFixed(1)} ${coords[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i];
    const [x0, y0] = coords[i];
    const [x1, y1] = coords[i + 1];
    const cx1 = x0 + h / 3;
    const cy1 = Math.max(minY, Math.min(maxY, y0 + (tangents[i] * h) / 3));
    const cx2 = x1 - h / 3;
    const cy2 = Math.max(minY, Math.min(maxY, y1 - (tangents[i + 1] * h) / 3));
    d += ` C ${cx1.toFixed(1)} ${cy1.toFixed(1)}, ${cx2.toFixed(1)} ${cy2.toFixed(1)}, ${x1.toFixed(1)} ${y1.toFixed(1)}`;
  }
  return d;
}

// --- Series builders ---

function buildSeries(doc) {
  const isFlow = state.metric === "views" || state.metric === "clones";
  const source =
    state.metric === "views"
      ? doc.views_daily || {}
      : state.metric === "clones"
        ? doc.clones_daily || {}
        : doc.snapshots || {};

  const keys = Object.keys(source).sort();
  if (!keys.length) return [];

  const firstMs = parseIsoDay(keys[0]);
  const lastMs = parseIsoDay(keys[keys.length - 1]);
  if (firstMs === null || lastMs === null || lastMs < firstMs) return [];

  const dayStep = 86_400_000;
  let running = 0;
  let lastKnown = 0;
  const full = [];

  for (let ms = firstMs; ms <= lastMs; ms += dayStep) {
    const day = dayMsToIso(ms);
    const entry = source[day];
    if (isFlow) {
      const val = entry ? Math.max(0, Number(entry.count) || 0) : 0;
      const uniques = entry ? Math.max(0, Number(entry.uniques) || 0) : 0;
      running += val;
      full.push({
        date: day,
        value: state.mode === "cumulative" ? running : val,
        rawDaily: val,
        uniques,
      });
    } else {
      const field = state.metric === "downloads" ? "total_release_downloads" : "stars";
      if (entry && entry[field] !== undefined) {
        lastKnown = Math.max(0, Number(entry[field]) || 0);
      }
      full.push({
        date: day,
        value: lastKnown,
        rawDaily: lastKnown,
        uniques: 0,
      });
    }
  }

  if (state.range === "all") return full;
  const count = Number(state.range);
  if (!Number.isFinite(count) || count <= 0 || full.length <= count) return full;
  return full.slice(full.length - count);
}

function getReleaseMarkersByDate(doc) {
  const map = new Map();
  for (const [tag, rel] of Object.entries(doc.releases || {})) {
    const pub = String(rel.published_at || "").slice(0, 10);
    if (!pub) continue;
    if (!map.has(pub)) map.set(pub, []);
    map.get(pub).push(tag);
  }
  return map;
}

// --- Rendering ---

function renderHeroAndStrip(doc) {
  const s = doc.summary || {};
  els.stripViews.textContent = formatInt(s.lifetime_views);
  els.stripClones.textContent = formatInt(s.lifetime_clones);
  els.stripDownloads.textContent = formatInt(s.lifetime_release_downloads);
  els.stripStars.textContent = formatInt(s.stars);

  const meta = {
    views: {
      label: "Views",
      value: formatInt(s.lifetime_views),
      delta: `+${formatInt(s.last_14d_views)} (14d)`,
      context: `${formatInt(s.lifetime_views_daily_uniques)} daily uniques · ${formatInt(s.latest_14d_api_views_uniques)} unique in 14d`,
    },
    clones: {
      label: "Clones",
      value: formatInt(s.lifetime_clones),
      delta: `+${formatInt(s.last_14d_clones)} (14d)`,
      context: `${formatInt(s.lifetime_clones_daily_uniques)} daily uniques · ${formatInt(s.latest_14d_api_clones_uniques)} unique in 14d`,
    },
    downloads: {
      label: "Release downloads",
      value: formatInt(s.lifetime_release_downloads),
      delta: "",
      context: s.latest_release_tag ? `Latest release ${s.latest_release_tag}` : "No published releases",
    },
    stars: {
      label: "Stars",
      value: formatInt(s.stars),
      delta: "",
      context: `${formatInt(s.forks)} forks`,
    },
  }[state.metric];

  els.heroLabel.textContent = meta.label;
  els.heroValue.textContent = meta.value;
  els.heroDelta.textContent = meta.delta;
  els.heroDelta.hidden = !meta.delta;
  els.heroContext.textContent = meta.context;
}

function hideScrub() {
  els.tooltip.hidden = true;
  els.scrubReadout.hidden = true;
  state.chartIndex = -1;
}

function updateScrubUi(point, releaseTags, clientX, clientY) {
  const unit =
    state.metric === "views"
      ? "views"
      : state.metric === "clones"
        ? "clones"
        : state.metric === "downloads"
          ? "downloads"
          : "stars";

  const shortDate = formatShortUtcDate(point.date);
  let inlineText = `${shortDate} · ${formatInt(point.value)} ${unit}`;
  if ((state.metric === "views" || state.metric === "clones") && point.uniques >= 0) {
    inlineText += ` · ${formatInt(point.uniques)} uniques`;
  }
  if (releaseTags && releaseTags.length) {
    inlineText += ` · ${releaseTags[0]}`;
  }
  els.scrubReadout.textContent = inlineText;
  els.scrubReadout.hidden = false;

  els.tooltip.replaceChildren();
  els.tooltip.appendChild(el("div", "tooltip-date", formatFullUtcDate(point.date)));
  const rowLabel =
    (state.metric === "views" || state.metric === "clones") && state.mode === "cumulative"
      ? `Total ${unit}`
      : state.metric === "downloads"
        ? "Downloads"
        : unit.charAt(0).toUpperCase() + unit.slice(1);
  els.tooltip.appendChild(el("div", "tooltip-row", `${rowLabel}: ${formatInt(point.value)}`));

  if ((state.metric === "views" || state.metric === "clones") && state.mode === "cumulative") {
    els.tooltip.appendChild(el("div", "tooltip-row", `That day: +${formatInt(point.rawDaily)}`));
  }
  if (state.metric === "views" || state.metric === "clones") {
    els.tooltip.appendChild(el("div", "tooltip-row", `Uniques: ${formatInt(point.uniques)}`));
  }
  if (releaseTags && releaseTags.length) {
    els.tooltip.appendChild(el("div", "tooltip-release", releaseTags.join(", ")));
  }

  if (typeof clientX === "number" && typeof clientY === "number") {
    els.tooltip.hidden = false;
    const pad = 14;
    const rect = els.tooltip.getBoundingClientRect();
    let left = clientX + pad;
    let top = clientY - rect.height - 12;
    if (left + rect.width > window.innerWidth - 12) {
      left = clientX - rect.width - pad;
    }
    if (top < 12) {
      top = clientY + pad;
    }
    els.tooltip.style.left = `${Math.max(8, left)}px`;
    els.tooltip.style.top = `${Math.max(8, top)}px`;
  } else {
    els.tooltip.hidden = true;
  }
}

function renderChart(doc) {
  const isFlow = state.metric === "views" || state.metric === "clones";
  els.modeGroup.hidden = !isFlow;

  const titleMap = {
    views: state.mode === "cumulative" ? "Cumulative views" : "Daily views",
    clones: state.mode === "cumulative" ? "Cumulative clones" : "Daily clones",
    downloads: "Total downloads",
    stars: "Stars",
  };
  els.chartTitle.textContent = titleMap[state.metric];

  const series = buildSeries(doc);
  state.chartSeries = series;
  els.chartStage.replaceChildren();
  hideScrub();

  if (!series.length) {
    els.chartStage.appendChild(el("div", "chart-empty", "No data points yet"));
    return;
  }

  const W = 1020;
  const H = 264;
  const padL = 42;
  const padR = 14;
  const padT = 34; // dedicated release marker band sits strictly above y=34
  const padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const maxVal = niceUpperBound(Math.max(...series.map((p) => p.value), 0));

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `${titleMap[state.metric]} from ${series[0].date} to ${series[series.length - 1].date}`,
  });

  const defs = svgEl("defs");
  const areaGrad = svgEl("linearGradient", { id: "telemetry-area", x1: "0", y1: "0", x2: "0", y2: "1" });
  areaGrad.appendChild(svgEl("stop", { offset: "0%", "stop-color": "var(--accent)", "stop-opacity": "0.14" }));
  areaGrad.appendChild(svgEl("stop", { offset: "100%", "stop-color": "var(--accent)", "stop-opacity": "0" }));
  defs.appendChild(areaGrad);
  svg.appendChild(defs);

  // Subtle horizontal hairlines + Y labels (0, mid, max)
  for (const frac of [0, 0.5, 1]) {
    const y = padT + plotH - frac * plotH;
    svg.appendChild(
      svgEl("line", {
        x1: padL,
        y1: y.toFixed(1),
        x2: W - padR,
        y2: y.toFixed(1),
        stroke: "var(--hairline)",
        "stroke-width": 1,
      })
    );
    const lbl = svgEl("text", {
      x: padL - 10,
      y: (y + 3.5).toFixed(1),
      "text-anchor": "end",
      fill: "var(--ink-3)",
      "font-size": 10.5,
      "font-family": "var(--font-mono)",
    });
    lbl.textContent = formatCompact(Math.round(maxVal * frac));
    svg.appendChild(lbl);
  }

  const xFor = (idx) =>
    series.length === 1 ? padL + plotW / 2 : padL + (idx / (series.length - 1)) * plotW;
  const yFor = (val) => padT + plotH - (val / maxVal) * plotH;

  // Release markers strictly in top header band (y=14), spaced >= 68px apart
  const releaseByDate = getReleaseMarkersByDate(doc);
  let lastMarkerX = -Infinity;
  series.forEach((pt, idx) => {
    const tags = releaseByDate.get(pt.date);
    if (!tags || !tags.length) return;
    const mx = xFor(idx);
    svg.appendChild(
      svgEl("line", {
        x1: mx.toFixed(1),
        y1: padT - 4,
        x2: mx.toFixed(1),
        y2: padT + plotH,
        stroke: "var(--hairline-strong)",
        "stroke-width": 1,
        "stroke-dasharray": "3 3",
      })
    );
    if (mx - lastMarkerX >= 68) {
      const anchor = mx > W - padR - 36 ? "end" : mx < padL + 36 ? "start" : "middle";
      const mLabel = svgEl("text", {
        x: mx.toFixed(1),
        y: 16,
        "text-anchor": anchor,
        fill: "var(--marker)",
        "font-size": 10.5,
        "font-weight": 600,
        "font-family": "var(--font-mono)",
      });
      const text = tags[0];
      mLabel.textContent = text.length > 12 ? `${text.slice(0, 11)}…` : text;
      svg.appendChild(mLabel);
      lastMarkerX = mx;
    }
  });

  // Clamped monotone cubic area + solid single-accent line
  const coords = series.map((pt, idx) => [xFor(idx), yFor(pt.value)]);
  if (coords.length > 1) {
    const linePath = buildMonotonePath(coords, padT, padT + plotH);
    const areaPath = `${linePath} L ${coords[coords.length - 1][0].toFixed(1)} ${(padT + plotH).toFixed(1)} L ${coords[0][0].toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
    svg.appendChild(svgEl("path", { d: areaPath, fill: "url(#telemetry-area)" }));
    svg.appendChild(
      svgEl("path", {
        d: linePath,
        fill: "none",
        stroke: "var(--accent)",
        "stroke-width": 2,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      })
    );
    const [ex, ey] = coords[coords.length - 1];
    svg.appendChild(
      svgEl("circle", {
        cx: ex.toFixed(1),
        cy: ey.toFixed(1),
        r: 4,
        fill: "var(--bg)",
        stroke: "var(--accent)",
        "stroke-width": 2,
      })
    );
  } else {
    const [cx, cy] = coords[0];
    svg.appendChild(
      svgEl("circle", {
        cx: cx.toFixed(1),
        cy: cy.toFixed(1),
        r: 5,
        fill: "var(--bg)",
        stroke: "var(--accent)",
        "stroke-width": 2.2,
      })
    );
  }

  // Human-readable X-axis dates
  const tickCount = Math.min(6, series.length);
  for (let i = 0; i < tickCount; i++) {
    const idx = tickCount === 1 ? 0 : Math.round((i / (tickCount - 1)) * (series.length - 1));
    const anchor = i === 0 ? "start" : i === tickCount - 1 ? "end" : "middle";
    const tLabel = svgEl("text", {
      x: xFor(idx).toFixed(1),
      y: H - 10,
      "text-anchor": anchor,
      fill: "var(--ink-3)",
      "font-size": 10.5,
      "font-family": "var(--font-mono)",
    });
    tLabel.textContent = formatShortUtcDate(series[idx].date);
    svg.appendChild(tLabel);
  }

  // Hover/keyboard crosshair
  const hoverLine = svgEl("line", {
    x1: padL,
    y1: padT,
    x2: padL,
    y2: padT + plotH,
    stroke: "var(--hairline-strong)",
    "stroke-width": 1,
    visibility: "hidden",
  });
  const hoverDot = svgEl("circle", {
    cx: padL,
    cy: padT,
    r: 4.5,
    fill: "var(--bg)",
    stroke: "var(--accent)",
    "stroke-width": 2.2,
    visibility: "hidden",
  });
  svg.appendChild(hoverLine);
  svg.appendChild(hoverDot);

  function showAtIndex(idx, clientX, clientY) {
    const clamped = Math.max(0, Math.min(series.length - 1, idx));
    state.chartIndex = clamped;
    const pt = series[clamped];
    const px = xFor(clamped);
    const py = yFor(pt.value);
    hoverLine.setAttribute("x1", px.toFixed(1));
    hoverLine.setAttribute("x2", px.toFixed(1));
    hoverLine.setAttribute("visibility", "visible");
    hoverDot.setAttribute("cx", px.toFixed(1));
    hoverDot.setAttribute("cy", py.toFixed(1));
    hoverDot.setAttribute("visibility", "visible");
    updateScrubUi(pt, releaseByDate.get(pt.date), clientX, clientY);
  }

  const overlay = svgEl("rect", {
    x: padL,
    y: padT,
    width: plotW,
    height: plotH,
    fill: "transparent",
    style: "cursor: crosshair;",
  });

  const handlePointer = (ev) => {
    const rect = svg.getBoundingClientRect();
    if (!rect.width) return;
    const svgX = ((ev.clientX - rect.left) / rect.width) * W;
    const ratio = Math.max(0, Math.min(1, (svgX - padL) / plotW));
    const idx = series.length === 1 ? 0 : Math.round(ratio * (series.length - 1));
    showAtIndex(idx, ev.clientX, ev.clientY);
  };

  overlay.addEventListener("pointermove", handlePointer);
  overlay.addEventListener("pointerdown", handlePointer);
  overlay.addEventListener("pointerleave", () => {
    hoverLine.setAttribute("visibility", "hidden");
    hoverDot.setAttribute("visibility", "hidden");
    hideScrub();
  });

  svg.appendChild(overlay);
  els.chartStage.appendChild(svg);

  els.chartStage.onkeydown = (ev) => {
    if (!series.length) return;
    if (ev.key === "ArrowLeft") {
      ev.preventDefault();
      const next = state.chartIndex < 0 ? series.length - 1 : state.chartIndex - 1;
      showAtIndex(next);
    } else if (ev.key === "ArrowRight") {
      ev.preventDefault();
      const next = state.chartIndex < 0 ? 0 : state.chartIndex + 1;
      showAtIndex(next);
    } else if (ev.key === "Home") {
      ev.preventDefault();
      showAtIndex(0);
    } else if (ev.key === "End") {
      ev.preventDefault();
      showAtIndex(series.length - 1);
    } else if (ev.key === "Escape") {
      hoverLine.setAttribute("visibility", "hidden");
      hoverDot.setAttribute("visibility", "hidden");
      hideScrub();
    }
  };
  els.chartStage.onblur = () => {
    hoverLine.setAttribute("visibility", "hidden");
    hoverDot.setAttribute("visibility", "hidden");
    hideScrub();
  };
}

function stripRepoPrefix(rawPath, repoFullName) {
  const prefix = `/${repoFullName}`;
  if (rawPath === prefix || rawPath === `${prefix}/`) return "/";
  if (rawPath.startsWith(`${prefix}/`)) return rawPath.slice(prefix.length);
  return rawPath;
}

function makeBarCell(text, subText, fullTitle, value, maxValue, isMono, labelAttr) {
  const td = el("td", "bar-cell");
  if (labelAttr) td.dataset.label = labelAttr;

  const pct = maxValue > 0 ? Math.max(2, Math.min(100, (value / maxValue) * 100)) : 0;
  const wash = el("span", "bar-wash");
  wash.style.width = `${pct.toFixed(1)}%`;
  wash.setAttribute("aria-hidden", "true");
  td.appendChild(wash);

  const inner = el("div", "bar-inner");
  const primary = el("span", isMono ? "cell-primary mono" : "cell-primary", text);
  if (fullTitle) primary.title = fullTitle;
  inner.appendChild(primary);
  if (subText) inner.appendChild(el("span", "cell-sub", subText));
  td.appendChild(inner);
  return td;
}

function renderBreakdownTable(headRow, bodyEl, rows, mode, primaryLabel, isMono) {
  headRow.replaceChildren();
  bodyEl.replaceChildren();

  const headers =
    mode === "latest"
      ? [primaryLabel, "Views", "Uniques"]
      : [primaryLabel, "Peak", "Days"];

  headers.forEach((h, i) => {
    const th = el("th", i === 0 ? "" : "num", h);
    th.scope = "col";
    headRow.appendChild(th);
  });

  if (!rows.length) {
    const tr = document.createElement("tr");
    const td = el("td", "empty-row", "No entries yet.");
    td.colSpan = 3;
    tr.appendChild(td);
    bodyEl.appendChild(tr);
    return;
  }

  const maxVal = Math.max(...rows.map((r) => r.metric), 1);
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.appendChild(makeBarCell(row.name, row.sub, row.title, row.metric, maxVal, isMono, primaryLabel));

    const td2 = el("td", "num", formatInt(row.metric));
    td2.dataset.label = headers[1];
    tr.appendChild(td2);

    const td3 = el("td", "num secondary", formatInt(row.secondary));
    td3.dataset.label = headers[2];
    tr.appendChild(td3);
    bodyEl.appendChild(tr);
  }
}

function renderReferrers(doc) {
  if (state.refView === "latest") {
    const rows = (doc.latest_referrers || []).map((r) => ({
      name: r.referrer,
      sub: "",
      title: r.referrer,
      metric: Number(r.count) || 0,
      secondary: Number(r.uniques) || 0,
    }));
    renderBreakdownTable(els.refHead, els.refBody, rows, "latest", "Source", false);
  } else {
    const entries = Object.entries(doc.referrers_archive || {})
      .map(([name, info]) => ({
        name,
        sub: "",
        title: `${name} (${info.first_seen || "?"} → ${info.last_seen || "?"})`,
        metric: Number(info.peak_14d_count) || 0,
        secondary: Number(info.days_seen) || 0,
      }))
      .sort((a, b) => b.metric - a.metric || b.secondary - a.secondary || a.name.localeCompare(b.name));
    renderBreakdownTable(els.refHead, els.refBody, entries, "archive", "Source", false);
  }
}

function renderPaths(doc) {
  const repoFull = String(doc.repo || "");
  if (state.pathView === "latest") {
    const rows = (doc.latest_paths || []).map((p) => {
      const displayPath = stripRepoPrefix(String(p.path || ""), repoFull);
      return {
        name: displayPath,
        sub: displayPath === "/" && p.title ? "" : "",
        title: p.path,
        metric: Number(p.count) || 0,
        secondary: Number(p.uniques) || 0,
      };
    });
    renderBreakdownTable(els.pathHead, els.pathBody, rows, "latest", "Path", true);
  } else {
    const entries = Object.entries(doc.paths_archive || {})
      .map(([path, info]) => ({
        name: stripRepoPrefix(path, repoFull),
        sub: "",
        title: path,
        metric: Number(info.peak_14d_count) || 0,
        secondary: Number(info.days_seen) || 0,
      }))
      .sort((a, b) => b.metric - a.metric || b.secondary - a.secondary || a.name.localeCompare(b.name));
    renderBreakdownTable(els.pathHead, els.pathBody, entries, "archive", "Path", true);
  }
}

function renderReleases(doc) {
  els.releasesBody.replaceChildren();
  const entries = Object.entries(doc.releases || {}).sort((a, b) => {
    const pa = String(a[1].published_at || "");
    const pb = String(b[1].published_at || "");
    return pb.localeCompare(pa) || b[0].localeCompare(a[0]);
  });

  if (!entries.length) {
    const tr = document.createElement("tr");
    const td = el("td", "empty-row", "No published releases yet.");
    td.colSpan = 4;
    tr.appendChild(td);
    els.releasesBody.appendChild(tr);
    return;
  }

  const maxDl = Math.max(...entries.map(([, r]) => Number(r.total_downloads) || 0), 1);
  for (const [tag, rel] of entries) {
    const tr = document.createElement("tr");

    const tdVer = el("td");
    tdVer.dataset.label = "Version";
    const safeUrl = safeGithubUrl(rel.html_url);
    if (safeUrl) {
      const a = el("a", "tag-link", `${tag} ↗`);
      a.href = safeUrl;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      tdVer.appendChild(a);
    } else {
      tdVer.appendChild(el("span", "cell-primary mono", tag));
    }
    if (rel.prerelease) {
      tdVer.appendChild(el("span", "badge-pre", "pre"));
    }
    tr.appendChild(tdVer);

    const tdPub = el("td", "date-cell", formatFullUtcDate(rel.published_at));
    tdPub.dataset.label = "Published";
    tr.appendChild(tdPub);

    const assetEntries = Object.entries(rel.assets || {});
    const tdAssets = el("td", "assets-cell");
    tdAssets.dataset.label = "Assets";
    if (!assetEntries.length) {
      tdAssets.textContent = "—";
    } else {
      const list = el("div", "asset-list");
      for (const [name, count] of assetEntries) {
        const line = el("div", "asset-line");
        line.appendChild(el("span", "", name));
        line.appendChild(el("span", "asset-count", formatInt(count)));
        list.appendChild(line);
      }
      tdAssets.appendChild(list);
    }
    tr.appendChild(tdAssets);

    const dl = Number(rel.total_downloads) || 0;
    const tdDl = el("td", "num dl-cell");
    tdDl.dataset.label = "Downloads";
    tdDl.appendChild(el("span", "", formatInt(dl)));
    const track = el("span", "dl-track");
    track.setAttribute("aria-hidden", "true");
    const fill = el("span", "dl-fill");
    const pct = maxDl > 0 ? Math.max(dl > 0 ? 3 : 0, (dl / maxDl) * 100) : 0;
    fill.style.width = `${pct.toFixed(1)}%`;
    track.appendChild(fill);
    tdDl.appendChild(track);
    tr.appendChild(tdDl);

    els.releasesBody.appendChild(tr);
  }
}

function renderAll() {
  const doc = state.doc;
  if (!doc) return;

  applyAccentOverride(doc.accent);
  const fullRepo = String(doc.repo || doc.slug || "");
  const parts = fullRepo.split("/");
  if (parts.length === 2) {
    els.repoOwner.textContent = `${parts[0]} /`;
    els.repoName.textContent = parts[1];
    els.islandRepoName.textContent = doc.display_name || parts[1];
  } else {
    els.repoOwner.textContent = "";
    els.repoName.textContent = doc.display_name || fullRepo;
    els.islandRepoName.textContent = doc.display_name || fullRepo;
  }

  document.title = `${doc.display_name || doc.slug} · Analytics`;

  const repoHref = safeGithubUrl(`https://github.com/${doc.repo}`);
  if (repoHref) {
    els.heroRepoLink.href = repoHref;
    els.repoLink.href = repoHref;
    els.repoLink.textContent = `${doc.repo} ↗`;
  }
  els.footerUpdated.textContent = doc.updated_at_utc
    ? formatFullUtcDate(doc.updated_at_utc)
    : "—";

  renderHeroAndStrip(doc);
  renderChart(doc);
  renderReferrers(doc);
  renderPaths(doc);
  renderReleases(doc);
}

// --- Data loading ---

async function loadRepo(slug) {
  const resp = await fetch(`./data/${encodeURIComponent(slug)}.json`, { cache: "no-store" });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${slug}.json`);
  const doc = await resp.json();
  state.slug = slug;
  state.doc = doc;
  els.emptyState.hidden = true;
  els.dashboard.hidden = false;

  const url = new URL(window.location.href);
  url.searchParams.set("repo", slug);
  window.history.replaceState({}, "", url);

  renderAll();
}

function bindGroup(selector, dataKey, onChange) {
  const buttons = Array.from(document.querySelectorAll(selector));
  for (const btn of buttons) {
    btn.addEventListener("click", () => {
      const value = btn.dataset[dataKey];
      for (const other of buttons) {
        other.setAttribute("aria-pressed", String(other === btn));
      }
      onChange(value);
    });
  }
}

async function init() {
  initThemeToggle();

  bindGroup("[data-range]", "range", (val) => {
    state.range = val;
    if (state.doc) renderChart(state.doc);
  });
  bindGroup("[data-metric]", "metric", (val) => {
    state.metric = val;
    if (state.doc) {
      renderHeroAndStrip(state.doc);
      renderChart(state.doc);
    }
  });
  bindGroup("[data-mode]", "mode", (val) => {
    state.mode = val;
    if (state.doc) renderChart(state.doc);
  });
  bindGroup("[data-ref-view]", "refView", (val) => {
    state.refView = val;
    if (state.doc) renderReferrers(state.doc);
  });
  bindGroup("[data-path-view]", "pathView", (val) => {
    state.pathView = val;
    if (state.doc) renderPaths(state.doc);
  });

  els.repoSelect.addEventListener("change", () => {
    loadRepo(els.repoSelect.value).catch((err) => {
      els.emptyTitle.textContent = "Unable to load repository data";
      els.emptyDesc.textContent = String(err.message || err);
      els.dashboard.hidden = true;
      els.emptyState.hidden = false;
    });
  });

  try {
    const resp = await fetch("./data/manifest.json", { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const manifest = await resp.json();
    state.manifest = manifest;

    const repos = Array.isArray(manifest.repos) ? manifest.repos : [];
    if (!repos.length) {
      els.dashboard.hidden = true;
      els.emptyState.hidden = false;
      return;
    }

    els.repoSelect.replaceChildren();
    for (const r of repos) {
      const opt = document.createElement("option");
      opt.value = r.slug;
      opt.textContent = r.display_name || r.slug;
      els.repoSelect.appendChild(opt);
    }
    const multiRepo = repos.length > 1;
    els.repoSelect.hidden = !multiRepo;
    els.islandRepoName.hidden = multiRepo;

    const requested = new URL(window.location.href).searchParams.get("repo");
    const target = repos.find((r) => r.slug === requested) || repos[0];
    els.repoSelect.value = target.slug;
    await loadRepo(target.slug);
  } catch {
    els.emptyTitle.textContent = "No traffic data yet";
    els.emptyDesc.textContent = "Waiting for the first snapshot.";
    els.dashboard.hidden = true;
    els.emptyState.hidden = false;
  }
}

init();
