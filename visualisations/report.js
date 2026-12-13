(() => {
  const $ = (id) => document.getElementById(id);
  const original = "<!doctype html>\n" + document.documentElement.outerHTML;
  const report = JSON.parse($("payload").textContent);
  const { metrics, countries, components } = report;
  const tabs = Object.keys(components).filter(
    (name) => components[name].slot === "tab",
  );
  const codes = Object.keys(countries).sort((a, b) =>
    countries[a].name.localeCompare(countries[b].name, "en"),
  );
  const years = (code) =>
    Object.keys(countries[code].rows)
      .map(Number)
      .sort((a, b) => a - b);
  const last = (code) => years(code).at(-1);
  const defaults = {
    code: report.country,
    start: report.start,
    end: last(report.country),
    year: last(report.country),
    tab: tabs[0],
    mode: metrics.length === 1 ? "value" : "index",
    metric: 0,
    rank: 0,
    descending: true,
    log: false,
    others: [],
    hidden: [],
    dark: matchMedia("(prefers-color-scheme: dark)").matches,
  };
  const saved = JSON.parse($("initial").textContent);
  try {
    const theme = localStorage.getItem("atlas-theme");
    if (theme) defaults.dark = theme === "dark";
  } catch {}
  let state = saved || structuredClone(defaults);
  const country = () => countries[state.code];
  const value = (code, year, m) => countries[code].rows[year]?.[m] ?? null;
  const span = () =>
    Array.from(
      { length: state.end - state.start + 1 },
      (_, i) => state.start + i,
    );
  const change = (a, b) => (a > 0 && b != null ? (b / a - 1) * 100 : null);
  const format = (n, d = 1) =>
    n == null
      ? "—"
      : n.toLocaleString("en-GB", {
          minimumFractionDigits: d,
          maximumFractionDigits: d,
        });
  const pct = (n) => (n == null ? "—" : (n > 0 ? "+" : "") + format(n) + "%");
  const actual = (n, m) => format(n, metrics[m].decimals);
  const compact = (n) =>
    n.toLocaleString("en-GB", {
      notation: "compact",
      maximumFractionDigits: 2,
    });
  const colors = ["--a", "--b", "--c", "--d"];
  const css = (name) =>
    getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const color = (i) => css(colors[i]);
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const options = (id, items, current) => {
    $(id).replaceChildren(...items.map(([v, label]) => new Option(label, v)));
    $(id).value = current;
  };
  const icons = {
    reset: "M3 11a9 9 0 1 1 2.5 7M3 4v7h7",
    moon: "M20 15.5A9 9 0 0 1 8.5 4 9 9 0 1 0 20 15.5Z",
    sun: "M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0",
    download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    trend: "M3 3v17h18M6 15l5-6 4 3 6-7",
    compare: "M5 20V9m7 11V4m7 16v-7",
    dots: "M5 16h.1M7 10h.1M11 13h.1M14 6h.1M17 10h.1M20 4h.1",
    grid: "M3 4h18v16H3zM3 10h18M3 15h18M10 4v16",
    expand: "M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6",
    sort: "M8 3v18m-4-4 4 4 4-4M16 21V3m-4 4 4-4 4 4",
  };
  function icon(node, key) {
    node.innerHTML = `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${key === "dots" ? 3.5 : 1.8}" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[key]}"/></svg>`;
  }
  for (const name of tabs) {
    const spec = components[name];
    const button = el("button");
    button.dataset.tab = name;
    const symbol = el("span");
    symbol.dataset.icon = spec.icon || "trend";
    button.append(symbol, spec.label);
    $("tabs").append(button);
  }
  $("metrics").hidden = !components.cards;
  $("insight").hidden = !components.insight;
  document.querySelector("aside").hidden = !components.rankings;
  document
    .querySelector(".workspace")
    .classList.toggle("wide", !components.rankings);
  document
    .querySelectorAll("[data-icon]")
    .forEach((n) => icon(n, n.dataset.icon));
  if (saved) document.querySelector(".back").hidden = true;
  $("question").textContent = report.question;
  $("topic").textContent =
    report.topic + "   /   " + codes.length + " countries & territories";
  $("note").textContent = report.note;
  $("credit").textContent =
    "Our World in Data  ·  Built " + report.generated.slice(0, 10);
  $("query").textContent =
    report.sql + "\n\nGenerated: " + report.generated + "\n";
  for (const [slug, info] of Object.entries(report.sources)) {
    const link = el("a", info.title);
    link.href = "https://ourworldindata.org/grapher/" + slug;
    link.target = "_blank";
    link.rel = "noopener";
    const line = el("p");
    line.append(link, " · " + info.citation);
    $("sources").append(line);
    $("query").textContent +=
      `\n${slug} · checked ${info.checked}\n${info.version}\n`;
  }
  options(
    "country",
    codes.map((c) => [c, countries[c].name]),
    state.code,
  );
  const metricOptions = metrics.map((m, i) => [i, m.label]);
  options("rankMetric", metricOptions, state.rank);
  const chart = echarts.init($("chart"), null, { renderer: "svg" });
  new ResizeObserver(() => {
    if (!$("chart").hidden) chart.resize();
  }).observe($("chart"));
  chart.on("click", (p) => {
    if (state.tab === "scatter" && p.data?.code) choose(p.data.code);
  });

  function cards() {
    $("metrics").replaceChildren();
    metrics.forEach((m, i) => {
      const card = el("article", null, "metric");
      card.style.setProperty("--color", color(i));
      const header = el("header");
      header.append(el("span", null, "dot"), m.label);
      const a = value(state.code, state.start, i),
        b = value(state.code, state.end, i);
      card.append(
        header,
        el("strong", pct(change(a, b))),
        el("p", `${actual(a, i)} → ${actual(b, i)} ${m.unit}`),
      );
      const points = span().map((y) => value(state.code, y, i));
      const valid = points.filter((v) => v != null);
      const lo = Math.min(...valid),
        range = Math.max(...valid) - lo;
      const path = points
        .map((v, j) =>
          v == null
            ? ""
            : `${points[j - 1] == null ? "M" : "L"}${(100 * j) / (points.length - 1)} ${range ? 36 - ((v - lo) * 32) / range : 20}`,
        )
        .join(" ");
      card.insertAdjacentHTML(
        "beforeend",
        `<svg aria-hidden="true" viewBox="0 0 100 40" preserveAspectRatio="none"><path d="${path}" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`,
      );
      $("metrics").append(card);
    });
  }

  function rankings() {
    if (!components.rankings) return;
    const { rank: m, descending, code } = state;
    const y = state.tab === "scatter" ? state.year : state.end;
    const sorted = codes
      .filter((c) => value(c, y, m) != null)
      .sort(
        (a, b) => (value(b, y, m) - value(a, y, m)) * (descending ? 1 : -1),
      );
    const max = Math.max(...sorted.map((c) => Math.abs(value(c, y, m))));
    const term = $("filter").value.trim().toLowerCase();
    $("rankYear").textContent = y;
    $("rankUnit").textContent =
      metrics[m].unit + " · " + (descending ? "Highest first" : "Lowest first");
    $("rankNote").textContent =
      `${sorted.length} places · Select a row to explore`;
    $("ranks").replaceChildren();
    $("selected").replaceChildren();
    const tested = new Map();
    sorted.forEach((c, j) => {
      const n = value(c, y, m);
      if (!tested.has(n)) tested.set(n, j + 1);
      if (
        c !== code &&
        !(countries[c].name + " " + c).toLowerCase().includes(term)
      )
        return;
      const row = el("button", null, "rank");
      row.style.setProperty("--bar", `${max ? (100 * Math.abs(n)) / max : 0}%`);
      row.style.setProperty("--color", color(m));
      row.append(
        el("span", tested.get(n)),
        el("span", countries[c].name),
        el("b", actual(n, m)),
      );
      row.onclick = () => choose(c);
      $(c === code ? "selected" : "ranks").append(row);
    });
    if (!$("ranks").childElementCount)
      $("ranks").append(el("p", "No other matches.", "rank"));
  }

  function caption(title, description) {
    $("chartTitle").textContent = title;
    $("description").textContent = description;
    $("chart").setAttribute(
      "aria-label",
      `${title}. ${description}.` +
        (components.data ? " Use Data for exact observations." : ""),
    );
  }
  function note() {
    const { code, start, end } = state;
    const phrases = metrics.map((m, i) => {
      const n = change(value(code, start, i), value(code, end, i));
      return (
        m.label +
        (n == null
          ? " had no positive baseline"
          : n === 0
            ? " was unchanged"
            : ` ${n > 0 ? "rose" : "fell"} by ${format(Math.abs(n))}%`)
      );
    });
    $("insight").textContent =
      `${country().name}, ${start}–${end} · ${phrases.join("; ")}.`;
  }
  function common() {
    const axis = {
      axisLabel: { color: css("--muted"), fontSize: 11, hideOverlap: true },
      axisTick: { show: false },
      axisLine: { show: false },
      nameTextStyle: { color: css("--muted") },
      splitLine: { show: true, lineStyle: { color: css("--grid") } },
    };
    return {
      animation: false,
      backgroundColor: css("--card"),
      color: colors.map(css),
      textStyle: { fontFamily: "Inter, sans-serif", color: css("--ink") },
      grid: { left: 12, right: 25, top: 26, bottom: 15, containLabel: true },
      tooltip: {
        renderMode: "richText",
        confine: true,
        backgroundColor: css("--card"),
        borderColor: css("--rule"),
        textStyle: { color: css("--ink"), fontSize: 12 },
      },
      xAxis: structuredClone(axis),
      yAxis: structuredClone(axis),
    };
  }
  function lineChart() {
    const { mode, metric, code, start, end, others, hidden } = state;
    const compare = state.tab === "compare";
    const unit =
      mode === "value"
        ? metrics[metric].unit
        : mode === "change"
          ? `Change since ${start} (%)`
          : `Index · ${start} = 100`;
    caption(
      compare ? metrics[metric].label : `${country().name} · ${start}–${end}`,
      unit,
    );
    const lines = compare
      ? [code, ...others].map((c, i) => ({
          c,
          m: metric,
          name: countries[c].name,
          i,
        }))
      : metrics
          .map((m, i) => ({ c: code, m: i, name: m.label, i }))
          .filter((l) => mode !== "value" || l.m === metric);
    const opts = common();
    opts.xAxis = {
      ...opts.xAxis,
      type: "category",
      boundaryGap: false,
      data: span().map(String),
      splitLine: { show: false },
    };
    opts.xAxis.axisLabel.showMaxLabel = true;
    opts.yAxis.type = "value";
    opts.yAxis.scale = true;
    opts.yAxis.axisLabel.formatter = (n) =>
      compact(n) + (mode === "change" ? "%" : "");
    opts.tooltip.trigger = "axis";
    opts.tooltip.valueFormatter = (v) =>
      v == null
        ? "—"
        : mode === "value"
          ? actual(v, metric)
          : mode === "change"
            ? pct(v)
            : format(v);
    opts.series = [];
    for (const { c, m, name, i } of lines) {
      const removable = compare && i > 0;
      const toggle = !compare && mode !== "value" && metrics.length > 1;
      const tag = el(removable || toggle ? "button" : "span");
      tag.style.setProperty("--color", color(i));
      tag.append(el("span", null, "dot"), name + (removable ? " ×" : ""));
      $("legend").append(tag);
      if (removable) {
        tag.title = "Remove " + name;
        tag.onclick = () => {
          state.others = others.filter((o) => o !== c);
          draw();
        };
      }
      if (toggle) {
        tag.setAttribute("aria-pressed", !hidden.includes(i));
        tag.onclick = () => {
          state.hidden = hidden.includes(i)
            ? hidden.filter((x) => x !== i)
            : hidden.length < metrics.length - 1
              ? [...hidden, i]
              : [];
          draw();
        };
        if (hidden.includes(i)) continue;
      }
      const base = value(c, start, m);
      const data = span().map((y) => {
        const n = value(c, y, m);
        if (mode === "value") return n;
        if (n == null || !(base > 0)) return null;
        return mode === "index" ? (100 * n) / base : change(base, n);
      });
      opts.series.push({
        name,
        data,
        type: "line",
        showSymbol: false,
        symbol: "circle",
        symbolSize: 8,
        lineStyle: { width: 2.8 },
        itemStyle: { color: color(i) },
        emphasis: { focus: "series" },
      });
    }
    if (compare && others.length < 3) {
      const pick = el("select");
      pick.setAttribute("aria-label", "Add comparison country");
      pick.add(new Option("+ Add country", ""));
      codes
        .filter((c) => c !== code && !others.includes(c) && eligible(c))
        .forEach((c) => pick.add(new Option(countries[c].name, c)));
      pick.onchange = () => {
        if (pick.value) {
          state.others.push(pick.value);
          draw();
        }
      };
      $("legend").append(pick);
    }
    if (compare) {
      const summary = lines.map(
        (l) =>
          `${l.name}: ${pct(change(value(l.c, start, metric), value(l.c, end, metric)))}`,
      );
      $("insight").textContent =
        `Change, ${start}–${end} · ${summary.join("  ·  ")}. Only places with both endpoints can be added.`;
    }
    if (!opts.series.some((s) => s.data.some((v) => v != null))) {
      $("insight").textContent =
        "No positive baseline. Switch to actual values or select another start year.";
    }
    chart.setOption(opts, true);
  }
  // Keep the frame of reference fixed while the observation year changes.
  function scatterExtent(index, log) {
    let min = Infinity,
      max = -Infinity;
    for (const c of codes) {
      for (let year = state.start; year <= state.end; year++) {
        const n = value(c, year, index);
        if (n == null || (log && n <= 0)) continue;
        min = Math.min(min, n);
        max = Math.max(max, n);
      }
    }
    if (!Number.isFinite(min) || min === max) return {};
    if (log) return { min: min / 1.1, max: max * 1.1 };
    const step = 10 ** Math.floor(Math.log10((max - min) / 3));
    return {
      min: Math.floor(min / step) * step,
      max: Math.ceil(max / step) * step,
    };
  }
  function scatter() {
    const { code, year, metric: m, log } = state;
    const points = codes.filter(
      (c) => value(c, year, m) != null && (!log || value(c, year, 0) > 0),
    );
    caption(
      `${metrics[m].label} · ${year}`,
      `${metrics[m].unit} against ${metrics[0].label} · ${points.length} places`,
    );
    $("time").min = state.start;
    $("time").max = state.end;
    $("time").value = year;
    $("year").textContent = year;
    $("log").checked = log;
    const opts = common();
    opts.grid.bottom = 40;
    opts.grid.right = 38;
    opts.xAxis.type = log ? "log" : "value";
    Object.assign(opts.xAxis, scatterExtent(0, log));
    Object.assign(opts.yAxis, scatterExtent(m, false));
    opts.xAxis.name = metrics[0].label + " (" + metrics[0].unit + ")";
    opts.xAxis.nameLocation = "middle";
    opts.xAxis.nameGap = 28;
    for (const axis of [opts.xAxis, opts.yAxis]) {
      axis.scale = true;
      axis.axisLabel.formatter = compact;
    }
    opts.tooltip.formatter = ({ data }) =>
      `${data.name} · ${year}\n${metrics[0].label}: ${actual(data.value[0], 0)}\n${metrics[m].label}: ${actual(data.value[1], m)}`;
    opts.series = [false, true].map((focus) => ({
      type: "scatter",
      symbolSize: focus ? 14 : 9,
      itemStyle: {
        color: focus ? color(2) : color(0),
        opacity: focus ? 1 : 0.6,
      },
      label: {
        show: focus,
        formatter: "{b}",
        position: "top",
        color: css("--ink"),
      },
      data: points
        .filter((c) => (c === code) === focus)
        .map((c) => ({
          name: countries[c].name,
          code: c,
          value: [value(c, year, 0), value(c, year, m)],
        })),
    }));
    chart.setOption(opts, true);
    $("insight").textContent = points.includes(code)
      ? `${country().name} in ${year} · ${actual(value(code, year, 0), 0)} ${metrics[0].unit} and ${actual(value(code, year, m), m)} ${metrics[m].unit}. Select a dot to follow another country.`
      : `${country().name} has no plottable observation for ${year}.`;
  }

  function records() {
    return [
      [
        "Country",
        "Code",
        "Year",
        ...metrics.map((m) => `${m.label} (${m.unit})`),
      ],
      ...span().map((y) => [
        country().name,
        state.code,
        y,
        ...(country().rows[y] || metrics.map(() => null)),
      ]),
    ];
  }
  function table() {
    caption(
      country().name,
      `Annual observations · ${state.start}–${state.end}`,
    );
    const grid = el("table");
    records().forEach((row, i) => {
      const tr = el("tr");
      row
        .slice(2)
        .forEach((v, j) =>
          tr.append(el(i ? "td" : "th", i && j ? actual(v, j - 1) : v)),
        );
      grid.append(tr);
    });
    $("table").replaceChildren(grid);
  }
  function drawPlugin(renderView) {
    const { metric, code } = state;
    const years = span();
    const view = renderView({
      country: country().name,
      code,
      years,
      rows: years.map((y) => country().rows[y] ?? null),
      metric: { ...metrics[metric], index: metric },
      metrics,
      countries,
      options: common(),
      color,
      change,
      pct,
      format,
      actual,
    });
    caption(view.title, view.subtitle);
    if (view.insight) $("insight").textContent = view.insight;
    chart.setOption(view.options, true);
  }
  function draw() {
    $("legend").replaceChildren();
    note();
    if (components[state.tab].plugin)
      return drawPlugin(atlasPlugins[state.tab]);
    if (state.tab === "data") return table();
    if (state.tab === "scatter") return scatter();
    lineChart();
  }
  const eligible = (code) =>
    countryAtEndpoints(code) &&
    (state.mode === "value" || value(code, state.start, state.metric) > 0);
  const countryAtEndpoints = (c) =>
    countries[c].rows[state.start] && countries[c].rows[state.end];
  function render() {
    const { code, start, end, tab, mode, dark } = state;
    const scatterView = tab === "scatter",
      dataView = tab === "data";
    document.documentElement.classList.toggle("dark", dark);
    icon($("theme"), dark ? "sun" : "moon");
    $("country").value = code;
    const available = years(code);
    options(
      "start",
      available.filter((y) => y < end).map((y) => [y, y]),
      start,
    );
    options(
      "end",
      available.filter((y) => y > start).map((y) => [y, y]),
      end,
    );
    $("mode").value = mode;
    $("rankMetric").value = state.rank;
    $("mode").hidden = !["trend", "compare"].includes(tab);
    $("measure").hidden =
      dataView || metrics.length === 1 || (tab === "trend" && mode !== "value");
    $("logLabel").hidden = $("player").hidden = !scatterView;
    $("chart").hidden = dataView;
    $("table").hidden = !dataView;
    $("savePng").hidden = $("saveSvg").hidden = dataView;
    $("saveData").textContent =
      tab === "compare" || scatterView
        ? "View data · CSV"
        : "Country data · CSV";
    if (scatterView && state.metric === 0) state.metric = 1;
    options("measure", metricOptions.slice(scatterView ? 1 : 0), state.metric);
    document.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
      btn.setAttribute("aria-pressed", btn.dataset.tab === tab);
    });
    state.others = state.others.filter((c) => c !== code && eligible(c));
    if (components.cards) cards();
    rankings();
    if (!dataView) chart.resize();
    draw();
  }
  let timer;
  function stop() {
    clearInterval(timer);
    timer = null;
    $("play").textContent = "Play";
  }
  function choose(code) {
    stop();
    const valid = years(code);
    state.code = code;
    if (!valid.includes(state.end)) state.end = last(code);
    if (!valid.includes(state.start) || state.start >= state.end)
      state.start = valid[0];
    state.year = Math.min(state.end, Math.max(state.year, state.start));
    $("filter").value = "";
    render();
  }
  $("country").onchange = (e) => choose(e.target.value);
  for (const id of ["start", "end"]) {
    $(id).onchange = (e) => {
      stop();
      state[id] = +e.target.value;
      state.year = state.end;
      render();
    };
  }
  $("tabs").onclick = (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    stop();
    state.tab = btn.dataset.tab;
    selectComparison();
    render();
  };
  function selectComparison() {
    if (state.tab === "compare" && !state.others.length) {
      const first = ["USA", "GBR", "IND", ...codes].find(
        (c) => countries[c] && c !== state.code && eligible(c),
      );
      if (first) state.others = [first];
    }
  }
  $("measure").onchange = (e) => {
    state.metric = +e.target.value;
    render();
  };
  $("mode").onchange = (e) => {
    state.mode = e.target.value;
    render();
  };
  $("rankMetric").onchange = (e) => {
    state.rank = +e.target.value;
    rankings();
  };
  $("filter").oninput = rankings;
  $("sort").onclick = () => {
    state.descending = !state.descending;
    rankings();
  };
  $("log").onchange = (e) => {
    state.log = e.target.checked;
    scatter();
  };
  $("time").oninput = (e) => {
    stop();
    state.year = +e.target.value;
    scatter();
    rankings();
  };
  $("play").onclick = () => {
    if (timer) return stop();
    const advance = () => {
      state.year = state.year === state.end ? state.start : state.year + 1;
      scatter();
      rankings();
      if (state.year === state.end) stop();
    };
    $("play").textContent = "Pause";
    timer = setInterval(advance, 850);
    advance();
  };
  $("theme").onclick = () => {
    state.dark = !state.dark;
    try {
      localStorage.setItem("atlas-theme", state.dark ? "dark" : "light");
    } catch {}
    render();
  };
  $("expand").onclick = () =>
    document.fullscreenElement
      ? document.exitFullscreen()
      : $("panel").requestFullscreen();
  $("reset").onclick = () => {
    stop();
    state = structuredClone(defaults);
    selectComparison();
    $("filter").value = "";
    render();
  };
  document.onclick = (e) => {
    if (!e.target.closest("#export summary")) $("export").open = false;
  };
  document.onkeydown = (e) => {
    if (e.key === "Escape") $("export").open = false;
  };
  function save(blob, ext) {
    const link = el("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${report.id}-${state.code}-${state.start}-${state.end}.${ext}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }
  $("savePage").onclick = () => {
    const page = original.replace(
      /(<script id="initial" type="application\/json">)[^<]*/,
      (_, prefix) => prefix + JSON.stringify(state).replaceAll("<", "\\u003c"),
    );
    save(new Blob([page], { type: "text/html;charset=utf-8" }), "html");
  };
  $("saveData").onclick = () => {
    const rows = [records()[0]];
    const selected =
      state.tab === "scatter"
        ? codes
        : state.tab === "compare"
          ? [state.code, ...state.others]
          : [state.code];
    for (const c of selected) {
      for (const y of state.tab === "scatter" ? [state.year] : span()) {
        if (
          !countries[c].rows[y] ||
          (state.tab === "scatter" && state.log && value(c, y, 0) <= 0)
        )
          continue;
        rows.push([countries[c].name, c, y, ...countries[c].rows[y]]);
      }
    }
    const csv = rows
      .map((row) =>
        row.map((v) => '"' + String(v).replaceAll('"', '""') + '"').join(","),
      )
      .join("\r\n");
    save(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }), "csv");
  };
  function image(png) {
    stop();
    const title = $("chartTitle").textContent;
    const subtitle = $("description").textContent;
    const container = el("div");
    const exportChart = echarts.init(container, null, {
      renderer: "svg",
      width: 1200,
      height: 670,
    });
    const opts = chart.getOption();
    opts.grid = [
      { left: 50, right: 55, top: 140, bottom: 105, containLabel: true },
    ];
    opts.title = [
      {
        text: title,
        subtext: subtitle,
        left: 42,
        top: 20,
        textStyle: { color: css("--ink"), fontSize: 24 },
        subtextStyle: { color: css("--muted"), fontSize: 14 },
      },
      {
        text: "Data Atlas  /  Our World in Data  ·  " + report.title,
        left: 42,
        bottom: 18,
        textStyle: { color: css("--muted"), fontSize: 13, fontWeight: 400 },
      },
    ];
    if (state.tab !== "scatter")
      opts.legend = {
        show: true,
        left: 42,
        top: 90,
        textStyle: { color: css("--ink"), fontSize: 14 },
      };
    exportChart.setOption(opts);
    const svg = exportChart.renderToSVGString();
    exportChart.dispose();
    const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
    if (!png) return save(blob, "svg");
    const img = new Image();
    img.onload = () => {
      const canvas = el("canvas");
      canvas.width = 2400;
      canvas.height = 1340;
      canvas.getContext("2d").drawImage(img, 0, 0, 2400, 1340);
      URL.revokeObjectURL(img.src);
      canvas.toBlob((file) => save(file, "png"));
    };
    img.src = URL.createObjectURL(blob);
  }
  $("savePng").onclick = () => image(true);
  $("saveSvg").onclick = () => image(false);
  if (!saved) selectComparison();
  render();
})();
