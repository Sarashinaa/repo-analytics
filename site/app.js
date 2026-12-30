// Zero-CDN interactive Liquid Glass dashboard for lifetime GitHub traffic archive.
// All dynamic values are rendered strictly via DOM API + textContent (zero innerHTML).

const SVG_NS = "http://www.w3.org/2000/svg";
const HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;

const state = {
  manifest: null,
  doc: null,
  slug: null,
  range: "all", // "14" | "30" | "90" | "all"
  metric: "views", // "views" | "clones" | "downloads" | "stars"
  mode: "daily", // "daily" | "cumulative"
  refView: "latest", // "latest" | "archive"
  pathView: "latest", // "latest" | "archive"
};

const els = {
  siteTitle: document.getElementById("site-title"),
  repoSubtitle: document.getElementById("repo-subtitle"),
  repoSelect: document.getElementById("repo-select"),
  themeToggle: document.getElementById("theme-toggle"),
  emptyState: document.getElementById("empty-state"),
  emptyTitle: document.getElementById("empty-title"),
  emptyDesc: document.getElementById("empty-desc"),
  dashboard: document.getElementById("dashboard-content"),
  kpiViews: document.getElementById("kpi-views"),
  kpiViewsMeta: document.getElementById("kpi-views-meta"),
  kpiUniques: document.getElementById("kpi-uniques"),
  kpiUniquesMeta: document.getElementById("kpi-uniques-meta"),
  kpiClones: document.getElementById("kpi-clones"),
  kpiClonesMeta: document.getElementById("kpi-clones-meta"),
  kpiDownloads: document.getElementById("kpi-downloads"),
  kpiDownloadsMeta: document.getElementById("kpi-downloads-meta"),
  kpiStars: document.getElementById("kpi-stars"),
  kpiStarsMeta: document.getElementById("kpi-stars-meta"),
  modeGroup: document.getElementById("mode-group"),
  chartStage: document.getElementById("chart-stage"),
  legendPrimary: document.getElementById("legend-primary"),
  chartRangeLabel: document.getElementById("chart-range-label"),
  tooltip: document.getElementById("chart-tooltip"),
  refHead: document.getElementById("referrers-head"),
  refBody: document.getElementById("referrers-body"),
  pathHead: document.getElementById("paths-head"),
  pathBody: document.getElementById("paths-body"),
  releasesBody: document.getElementById("releases-body"),
  repoLink: document.getElementById("repo-link"),
  footerUpdated: document.getElementById("footer-updated"),
};

// --- Color-scheme toggle (two-state spec preserving OS-follow on undo) ---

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

// --- Formatting & security helpers ---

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

function safeGithubUrl(rawUrl) {
  if (typeof rawUrl !== "string") return null;
  if (rawUrl.startsWith("https://github.com/")) return rawUrl;
  return null;
}

function sanitizeAccent(raw) {
  return typeof raw === "string" && HEX_COLOR_RE.test(raw.trim()) ? raw.trim() : "#0A84FF";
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

// --- Series builders ---

function buildSeries(doc) {
  const viewsDaily = doc.views_daily || {};
  const clonesDaily = doc.clones_daily || {};
  const snapshots = doc.snapshots || {};

  const isFlow = state.metric === "views" || state.metric === "clones";
  const source =
    state.metric === "views"
      ? viewsDaily
      : state.metric === "clones"
        ? clonesDaily
        : snapshots;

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
    let val = 0;
    let uniques = 0;

    if (isFlow) {
      val = entry ? Math.max(0, Number(entry.count) || 0) : 0;
      uniques = entry ? Math.max(0, Number(entry.uniques) || 0) : 0;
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
  const releases = doc.releases || {};
  for (const [tag, rel] of Object.entries(releases)) {
    const pub = String(rel.published_at || "").slice(0, 10);
    if (!pub) continue;
    if (!map.has(pub)) map.set(pub, []);
    map.get(pub).push(tag);
  }
  return map;
}

// --- Rendering ---

function renderKpis(doc) {
  const s = doc.summary || {};
  els.kpiViews.textContent = formatInt(s.lifetime_views);
  els.kpiViewsMeta.textContent = `+${formatInt(s.last_14d_views)} (last 14d)`;

  els.kpiUniques.textContent = formatInt(s.lifetime_views_daily_uniques);
  els.kpiUniquesMeta.textContent = `${formatInt(s.latest_14d_api_views_uniques)} (14d exact)`;

  els.kpiClones.textContent = formatInt(s.lifetime_clones);
  els.kpiClonesMeta.textContent = `+${formatInt(s.last_14d_clones)} (last 14d)`;

  els.kpiDownloads.textContent = formatInt(s.lifetime_release_downloads);
  els.kpiDownloadsMeta.textContent = s.latest_release_tag
    ? `Latest: ${s.latest_release_tag}`
    : "No releases yet";

  els.kpiStars.textContent = formatInt(s.stars);
  els.kpiStarsMeta.textContent = `${formatInt(s.forks)} forks`;
}

function hideTooltip() {
  els.tooltip.hidden = true;
}

function showTooltip(ev, point, releaseTags) {
  els.tooltip.replaceChildren();
  els.tooltip.appendChild(el("div", "tooltip-date", point.date));

  const metricLabel =
    state.metric === "views"
      ? state.mode === "cumulative"
        ? "Cumulative views"
        : "Views"
      : state.metric === "clones"
        ? state.mode === "cumulative"
          ? "Cumulative clones"
          : "Clones"
        : state.metric === "downloads"
          ? "Total release downloads"
          : "Stars";

  els.tooltip.appendChild(
    el("div", "tooltip-row", `${metricLabel}: ${formatInt(point.value)}`)
  );
  if ((state.metric === "views" || state.metric === "clones") && state.mode === "cumulative") {
    els.tooltip.appendChild(
      el("div", "tooltip-row", `That day: +${formatInt(point.rawDaily)}`)
    );
  }
  if (state.metric === "views" || state.metric === "clones") {
    els.tooltip.appendChild(
      el("div", "tooltip-row", `Unique that day: ${formatInt(point.uniques)}`)
    );
  }
  if (releaseTags && releaseTags.length) {
    els.tooltip.appendChild(
      el("div", "tooltip-release", `Release: ${releaseTags.join(", ")}`)
    );
  }

  els.tooltip.hidden = false;
  const pad = 14;
  const rect = els.tooltip.getBoundingClientRect();
  let left = ev.clientX + pad;
  let top = ev.clientY - rect.height - 10;
  if (left + rect.width > window.innerWidth - 12) {
    left = ev.clientX - rect.width - pad;
  }
  if (top < 12) {
    top = ev.clientY + pad;
  }
  els.tooltip.style.left = `${Math.max(8, left)}px`;
  els.tooltip.style.top = `${Math.max(8, top)}px`;
}

function renderChart(doc) {
  const isFlow = state.metric === "views" || state.metric === "clones";
  els.modeGroup.hidden = !isFlow;

  const labelMap = {
    views: state.mode === "cumulative" ? "Cumulative lifetime views" : "Daily views",
    clones: state.mode === "cumulative" ? "Cumulative lifetime clones" : "Daily clones",
    downloads: "Cumulative release downloads",
    stars: "Repository stars",
  };
  els.legendPrimary.textContent = labelMap[state.metric];

  const series = buildSeries(doc);
  els.chartStage.replaceChildren();
  hideTooltip();

  if (!series.length) {
    els.chartStage.appendChild(
      el("div", "chart-empty", "No data points recorded for this metric yet.")
    );
    els.chartRangeLabel.textContent = "";
    return;
  }

  els.chartRangeLabel.textContent = `${series[0].date} → ${series[series.length - 1].date} (${series.length}d)`;

  const W = 960;
  const H = 260;
  const padL = 52;
  const padR = 20;
  const padT = 26;
  const padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const accent = sanitizeAccent(doc.accent);
  const maxVal = niceUpperBound(Math.max(...series.map((p) => p.value), 0));

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `${labelMap[state.metric]} chart from ${series[0].date} to ${series[series.length - 1].date}`,
  });

  const defs = svgEl("defs");
  const areaGrad = svgEl("linearGradient", { id: "dash-area", x1: "0", y1: "0", x2: "0", y2: "1" });
  areaGrad.appendChild(svgEl("stop", { offset: "0%", "stop-color": accent, "stop-opacity": "0.32" }));
  areaGrad.appendChild(svgEl("stop", { offset: "100%", "stop-color": accent, "stop-opacity": "0.02" }));

  const lineGrad = svgEl("linearGradient", { id: "dash-line", x1: "0", y1: "0", x2: "1", y2: "0" });
  lineGrad.appendChild(svgEl("stop", { offset: "0%", "stop-color": accent }));
  lineGrad.appendChild(svgEl("stop", { offset: "100%", "stop-color": "var(--accent-2)" }));

  defs.appendChild(areaGrad);
  defs.appendChild(lineGrad);
  svg.appendChild(defs);

  // Horizontal grid lines + Y labels
  for (let i = 0; i <= 4; i++) {
    const frac = i / 4;
    const y = padT + plotH - frac * plotH;
    svg.appendChild(
      svgEl("line", {
        x1: padL,
        y1: y.toFixed(1),
        x2: W - padR,
        y2: y.toFixed(1),
        stroke: "var(--grid)",
        "stroke-width": 1,
      })
    );
    const lbl = svgEl("text", {
      x: padL - 10,
      y: (y + 4).toFixed(1),
      "text-anchor": "end",
      fill: "var(--text-muted)",
      "font-size": 11,
    });
    lbl.textContent = formatCompact(Math.round(maxVal * frac));
    svg.appendChild(lbl);
  }

  const xFor = (idx) =>
    series.length === 1 ? padL + plotW / 2 : padL + (idx / (series.length - 1)) * plotW;
  const yFor = (val) => padT + plotH - (val / maxVal) * plotH;

  // Release markers inside current window
  const releaseByDate = getReleaseMarkersByDate(doc);
  let lastMarkerX = -Infinity;
  series.forEach((pt, idx) => {
    const tags = releaseByDate.get(pt.date);
    if (!tags || !tags.length) return;
    const mx = xFor(idx);
    svg.appendChild(
      svgEl("line", {
        x1: mx.toFixed(1),
        y1: padT,
        x2: mx.toFixed(1),
        y2: padT + plotH,
        stroke: "var(--marker)",
        "stroke-width": 1.2,
        "stroke-dasharray": "4 3",
        "stroke-opacity": 0.72,
      })
    );
    if (mx - lastMarkerX >= 58) {
      const mLabel = svgEl("text", {
        x: mx.toFixed(1),
        y: padT - 8,
        "text-anchor": "middle",
        fill: "var(--marker)",
        "font-size": 10.5,
        "font-weight": 700,
      });
      const text = tags[0];
      mLabel.textContent = text.length > 11 ? `${text.slice(0, 10)}…` : text;
      svg.appendChild(mLabel);
      lastMarkerX = mx;
    }
  });

  // Area + Line
  const coords = series.map((pt, idx) => [xFor(idx), yFor(pt.value)]);
  if (coords.length > 1) {
    const linePath = "M " + coords.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join(" L ");
    const areaPath = `${linePath} L ${coords[coords.length - 1][0].toFixed(1)} ${(padT + plotH).toFixed(1)} L ${coords[0][0].toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
    svg.appendChild(svgEl("path", { d: areaPath, fill: "url(#dash-area)" }));
    svg.appendChild(
      svgEl("path", {
        d: linePath,
        fill: "none",
        stroke: "url(#dash-line)",
        "stroke-width": 2.6,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      })
    );
  } else {
    const [cx, cy] = coords[0];
    svg.appendChild(svgEl("circle", { cx, cy, r: 9, fill: accent, "fill-opacity": "0.24" }));
    svg.appendChild(svgEl("circle", { cx, cy, r: 4.5, fill: accent }));
  }

  // X-axis date ticks (up to 6 evenly spaced)
  const tickCount = Math.min(6, series.length);
  for (let i = 0; i < tickCount; i++) {
    const idx = tickCount === 1 ? 0 : Math.round((i / (tickCount - 1)) * (series.length - 1));
    const anchor = i === 0 ? "start" : i === tickCount - 1 ? "end" : "middle";
    const tLabel = svgEl("text", {
      x: xFor(idx).toFixed(1),
      y: H - 10,
      "text-anchor": anchor,
      fill: "var(--text-muted)",
      "font-size": 11,
    });
    tLabel.textContent = series[idx].date;
    svg.appendChild(tLabel);
  }

  // Hover crosshair + highlight dot
  const hoverLine = svgEl("line", {
    x1: padL,
    y1: padT,
    x2: padL,
    y2: padT + plotH,
    stroke: "var(--text-muted)",
    "stroke-width": 1,
    "stroke-dasharray": "3 3",
    visibility: "hidden",
  });
  const hoverDot = svgEl("circle", {
    cx: padL,
    cy: padT,
    r: 5,
    fill: accent,
    stroke: "var(--surface-strong)",
    "stroke-width": 2,
    visibility: "hidden",
  });
  svg.appendChild(hoverLine);
  svg.appendChild(hoverDot);

  // Transparent interaction overlay
  const overlay = svgEl("rect", {
    x: padL,
    y: padT,
    width: plotW,
    height: plotH,
    fill: "transparent",
    style: "cursor: crosshair;",
  });

  function handlePointer(ev) {
    const rect = svg.getBoundingClientRect();
    const scaleX = W / rect.width;
    const svgX = (ev.clientX - rect.left) * scaleX;
    const ratio = Math.max(0, Math.min(1, (svgX - padL) / plotW));
    const idx = series.length === 1 ? 0 : Math.round(ratio * (series.length - 1));
    const pt = series[idx];
    const px = xFor(idx);
    const py = yFor(pt.value);
    hoverLine.setAttribute("x1", px.toFixed(1));
    hoverLine.setAttribute("x2", px.toFixed(1));
    hoverLine.setAttribute("visibility", "visible");
    hoverDot.setAttribute("cx", px.toFixed(1));
    hoverDot.setAttribute("cy", py.toFixed(1));
    hoverDot.setAttribute("visibility", "visible");
    showTooltip(ev, pt, releaseByDate.get(pt.date));
  }

  overlay.addEventListener("pointermove", handlePointer);
  overlay.addEventListener("pointerdown", handlePointer);
  overlay.addEventListener("pointerleave", () => {
    hoverLine.setAttribute("visibility", "hidden");
    hoverDot.setAttribute("visibility", "hidden");
    hideTooltip();
  });

  svg.appendChild(overlay);
  els.chartStage.appendChild(svg);
}

function makeBarCell(primaryText, subText, value, maxValue, labelAttr) {
  const td = document.createElement("td");
  if (labelAttr) td.dataset.label = labelAttr;
  td.appendChild(el("span", "cell-primary", primaryText));
  if (subText) td.appendChild(el("span", "cell-sub", subText));
  const barWrap = el("div", "bar-wrap");
  const fill = el("div", "bar-fill");
  const pct = maxValue > 0 ? Math.max(2, Math.min(100, (value / maxValue) * 100)) : 0;
  fill.style.width = `${pct.toFixed(1)}%`;
  barWrap.appendChild(fill);
  td.appendChild(barWrap);
  return td;
}

function renderBreakdownTable(headRow, bodyEl, rows, mode, primaryLabel) {
  headRow.replaceChildren();
  bodyEl.replaceChildren();

  const headers =
    mode === "latest"
      ? [primaryLabel, "14D Views", "14D Uniques"]
      : [primaryLabel, "Peak 14D", "Days Seen"];
  headers.forEach((h, i) => {
    const th = el("th", i === 0 ? "" : "num", h);
    th.scope = "col";
    headRow.appendChild(th);
  });

  if (!rows.length) {
    const tr = document.createElement("tr");
    const td = el("td", "empty-row", "No entries recorded yet.");
    td.colSpan = 3;
    tr.appendChild(td);
    bodyEl.appendChild(tr);
    return;
  }

  const maxVal = Math.max(...rows.map((r) => r.metric), 1);
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.appendChild(makeBarCell(row.name, row.sub, row.metric, maxVal, primaryLabel));

    const td2 = el("td", "num", formatInt(row.metric));
    td2.dataset.label = headers[1];
    tr.appendChild(td2);

    const td3 = el("td", "num", formatInt(row.secondary));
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
      metric: Number(r.count) || 0,
      secondary: Number(r.uniques) || 0,
    }));
    renderBreakdownTable(els.refHead, els.refBody, rows, "latest", "Referrer");
  } else {
    const entries = Object.entries(doc.referrers_archive || {})
      .map(([name, info]) => ({
        name,
        sub: `${info.first_seen || "?"} → ${info.last_seen || "?"}`,
        metric: Number(info.peak_14d_count) || 0,
        secondary: Number(info.days_seen) || 0,
      }))
      .sort((a, b) => b.metric - a.metric || b.secondary - a.secondary || a.name.localeCompare(b.name));
    renderBreakdownTable(els.refHead, els.refBody, entries, "archive", "Referrer");
  }
}

function renderPaths(doc) {
  if (state.pathView === "latest") {
    const rows = (doc.latest_paths || []).map((p) => ({
      name: p.path,
      sub: p.title || "",
      metric: Number(p.count) || 0,
      secondary: Number(p.uniques) || 0,
    }));
    renderBreakdownTable(els.pathHead, els.pathBody, rows, "latest", "Path");
  } else {
    const entries = Object.entries(doc.paths_archive || {})
      .map(([path, info]) => ({
        name: path,
        sub: `${info.first_seen || "?"} → ${info.last_seen || "?"}`,
        metric: Number(info.peak_14d_count) || 0,
        secondary: Number(info.days_seen) || 0,
      }))
      .sort((a, b) => b.metric - a.metric || b.secondary - a.secondary || a.name.localeCompare(b.name));
    renderBreakdownTable(els.pathHead, els.pathBody, entries, "archive", "Path");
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
    const td = el("td", "empty-row", "No published releases found yet.");
    td.colSpan = 4;
    tr.appendChild(td);
    els.releasesBody.appendChild(tr);
    return;
  }

  const maxDl = Math.max(...entries.map(([, r]) => Number(r.total_downloads) || 0), 1);
  for (const [tag, rel] of entries) {
    const tr = document.createElement("tr");

    const tdVer = document.createElement("td");
    tdVer.dataset.label = "Version";
    const safeUrl = safeGithubUrl(rel.html_url);
    if (safeUrl) {
      const a = el("a", "tag-link", tag);
      a.href = safeUrl;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      tdVer.appendChild(a);
    } else {
      tdVer.appendChild(el("span", "cell-primary", tag));
    }
    if (rel.prerelease) {
      tdVer.appendChild(el("span", "badge-pre", "pre"));
    }
    const barWrap = el("div", "bar-wrap");
    const fill = el("div", "bar-fill");
    const dl = Number(rel.total_downloads) || 0;
    fill.style.width = `${Math.max(dl > 0 ? 2 : 0, (dl / maxDl) * 100).toFixed(1)}%`;
    barWrap.appendChild(fill);
    tdVer.appendChild(barWrap);
    tr.appendChild(tdVer);

    const tdPub = el("td", "", String(rel.published_at || "—").slice(0, 10));
    tdPub.dataset.label = "Published";
    tr.appendChild(tdPub);

    const tdAssets = document.createElement("td");
    tdAssets.dataset.label = "Assets";
    const assetWrap = el("div", "asset-list");
    const assetEntries = Object.entries(rel.assets || {});
    if (!assetEntries.length) {
      assetWrap.appendChild(el("span", "cell-sub", "No binary assets"));
    } else {
      for (const [assetName, count] of assetEntries) {
        assetWrap.appendChild(el("span", "asset-chip", `${assetName}: ${formatInt(count)}`));
      }
    }
    tdAssets.appendChild(assetWrap);
    tr.appendChild(tdAssets);

    const tdDl = el("td", "num cell-primary", formatInt(dl));
    tdDl.dataset.label = "Downloads";
    tr.appendChild(tdDl);

    els.releasesBody.appendChild(tr);
  }
}

function renderAll() {
  const doc = state.doc;
  if (!doc) return;

  document.documentElement.style.setProperty("--accent", sanitizeAccent(doc.accent));
  els.repoSubtitle.textContent = `${doc.repo} · tracking since ${doc.summary?.tracking_since || "—"}`;
  document.title = `${doc.display_name || doc.slug} · Repo Analytics`;

  const repoHref = safeGithubUrl(`https://github.com/${doc.repo}`);
  if (repoHref) {
    els.repoLink.href = repoHref;
    els.repoLink.textContent = `${doc.repo} ↗`;
  }
  els.footerUpdated.textContent = doc.updated_at_utc
    ? `Updated ${doc.updated_at_utc.replace("T", " ").replace("Z", " UTC")}`
    : "Waiting for snapshot";

  renderKpis(doc);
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

function bindSegmentedGroup(selector, dataKey, onChange) {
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

  bindSegmentedGroup("[data-range]", "range", (val) => {
    state.range = val;
    if (state.doc) renderChart(state.doc);
  });
  bindSegmentedGroup("[data-metric]", "metric", (val) => {
    state.metric = val;
    if (state.doc) renderChart(state.doc);
  });
  bindSegmentedGroup("[data-mode]", "mode", (val) => {
    state.mode = val;
    if (state.doc) renderChart(state.doc);
  });
  bindSegmentedGroup("[data-ref-view]", "refView", (val) => {
    state.refView = val;
    if (state.doc) renderReferrers(state.doc);
  });
  bindSegmentedGroup("[data-path-view]", "pathView", (val) => {
    state.pathView = val;
    if (state.doc) renderPaths(state.doc);
  });

  els.repoSelect.addEventListener("change", () => {
    loadRepo(els.repoSelect.value).catch((err) => {
      els.emptyTitle.textContent = "Failed to load repository data";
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

    if (manifest.site_title) {
      els.siteTitle.textContent = String(manifest.site_title);
    }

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
    els.repoSelect.hidden = repos.length <= 1;

    const requested = new URL(window.location.href).searchParams.get("repo");
    const target = repos.find((r) => r.slug === requested) || repos[0];
    els.repoSelect.value = target.slug;
    await loadRepo(target.slug);
  } catch (err) {
    els.emptyTitle.textContent = "Waiting for initial traffic snapshot";
    els.emptyDesc.textContent =
      "Run the GitHub Actions collector workflow once to generate manifest.json and start archiving lifetime traffic.";
    els.dashboard.hidden = true;
    els.emptyState.hidden = false;
  }
}

init();
