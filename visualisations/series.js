(() => {
  const $ = (id) => document.getElementById(id);
  const original = "<!doctype html>\n" + document.documentElement.outerHTML;
  const report = JSON.parse($("payload").textContent);
  const { series, shared, reasons } = report;
  const saved = JSON.parse($("initial").textContent);
  const state = saved || {
    dark: matchMedia("(prefers-color-scheme: dark)").matches,
    ranges: series.map((s) => [s.start, s.end]),
  };
  if (saved) document.querySelector(".back").hidden = true;
  const css = (key) =>
    getComputedStyle(document.documentElement)
      .getPropertyValue("--" + key)
      .trim();
  const fmt = (n) =>
    n == null ? "—" : n.toLocaleString("en-GB", { maximumFractionDigits: 4 });
  const add = (parent, tag, text = "", cls = "") => {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = cls;
    parent.append(node);
    return node;
  };
  const views = [];
  $("question").textContent = report.question;
  $("topic").textContent =
    [...new Set(series.map((s) => s.meta.frequency))].join(" / ") +
    "  ·  Time series";
  $("credit").textContent = "Built " + report.generated.slice(0, 10);
  $("headline").textContent = reasons.length
    ? "Read each series independently"
    : "Shared definitions and units";
  $("notice").textContent = reasons.length
    ? reasons[0] + " Each chart uses its own scale."
    : "These series match on the recorded fields. Check the source notes before interpreting differences.";
  $("policy").hidden = series.length === 1;
  $("checks").hidden = !reasons.length;
  for (const reason of reasons.slice(1)) add($("reasons"), "li", reason);
  if (reasons.length <= 1) $("checks").hidden = true;
  const versions = {};
  for (const item of series) {
    if (versions[item.key]) continue;
    versions[item.key] = item.version;
    const { meta } = item;
    const line = add(
      $("sources"),
      "p",
      `${meta.provider} · ${item.key} · ${meta.title} `,
    );
    for (const [label, url] of [
      ["Source", meta.url],
      ["Methodology", meta.methodology],
      ["Original file", meta.file],
    ]) {
      if (!url || !/^https?:\/\//i.test(url)) continue;
      const link = add(line, "a", label);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      line.append(" · ");
    }
    if (meta.note) add($("sources"), "p", meta.note);
  }
  $("recipe").textContent = JSON.stringify(
    { recipe: report.recipe, versions },
    null,
    2,
  );
  function range(parent, index, options) {
    const pair = state.ranges[index];
    const controls = ["From", "To"].map((label) =>
      add(add(parent, "label", label), "select"),
    );
    function sync() {
      controls.forEach((select, i) => {
        const valid = options.filter((d) => (i ? d > pair[0] : d < pair[1]));
        select.replaceChildren(...valid.map((d) => new Option(d, d)));
        select.value = pair[i];
        select.onchange = () => {
          pair[i] = select.value;
          sync();
          render();
        };
      });
    }
    sync();
  }
  const common = shared.length >= 2;
  if (common) range($("range"), 0, shared);
  const groups = new Map();
  for (const [i, s] of series.entries()) {
    const key = reasons.length ? s.key + "@" + s.place : "combined";
    if (!groups.has(key)) {
      const section = add($("groups"), "section", "", "seriesGroup");
      add(
        section,
        "div",
        reasons.length ? s.meta.provider : "Combined view",
        "eyebrow",
      );
      add(section, "h2", reasons.length ? s.place : s.name);
      add(
        section,
        "p",
        reasons.length ? s.meta.note || s.meta.title : s.meta.unit,
      );
      groups.set(key, add(section, "div", "", "seriesGrid"));
    }
    if (!reasons.length && i) continue;
    const panel = add(groups.get(key), "section", "", "panel plot");
    const row = add(panel, "div", "", "row");
    const heading = add(row, "div");
    add(
      heading,
      "h3",
      reasons.length ? s.name : "Observations in " + s.meta.unit,
    );
    const values = add(heading, "p");
    const change = add(row, "strong");
    if (!common)
      range(
        add(panel, "div", "", "filters"),
        i,
        s.dates.filter((d, j) => s.values[j] != null),
      );
    const node = add(panel, "div", "", "canvas");
    node.setAttribute("role", "img");
    const chart = echarts.init(node, null, { renderer: "svg" });
    new ResizeObserver(() => chart.resize()).observe(node);
    const detail = add(panel, "details");
    const summary = add(detail, "summary");
    const table = add(add(detail, "div", "", "observations"), "table");
    views.push({
      chart,
      node,
      values,
      change,
      summary,
      table,
      index: i,
      items: reasons.length ? [s] : series,
    });
  }
  let csvRows;
  function render() {
    document.documentElement.classList.toggle("dark", state.dark);
    $("theme").textContent = state.dark ? "Light" : "Dark";
    csvRows = [
      ["Dataset", "Place", "Metric", "Period", "Value", "Unit", "Snapshot"],
    ];
    for (const view of views) {
      const { items, chart, table, index } = view;
      const [start, end] = state.ranges[common ? 0 : index];
      const s = items[0],
        a = s.dates.indexOf(start),
        b = s.dates.indexOf(end);
      const dates = s.dates.slice(a, b + 1);
      const unit = s.meta.unit || "";
      const first = s.values[a],
        last = s.values[b];
      const delta =
        unit === "%"
          ? last - first
          : first > 0
            ? (last / first - 1) * 100
            : null;
      view.values.textContent =
        items.length > 1
          ? `${start} – ${end}`
          : `${fmt(first)} → ${fmt(last)} ${unit} · ${start} – ${end}`;
      view.change.textContent =
        items.length > 1 || delta == null
          ? ""
          : (delta > 0 ? "+" : "") +
            delta.toFixed(1) +
            (unit === "%" ? " pp" : "%");
      view.node.setAttribute(
        "aria-label",
        `${s.name}. ${view.values.textContent}`,
      );
      const lines = items.map((item, k) => {
        const data = item.values.slice(a, b + 1);
        dates.forEach((date, j) =>
          csvRows.push([
            item.key,
            item.place,
            item.name,
            date,
            data[j] ?? "",
            item.meta.unit || "",
            item.version,
          ]),
        );
        return {
          name: items.length > 1 ? item.place + " · " + item.key : item.name,
          type: "line",
          data,
          lineStyle: { width: 2.5 },
          itemStyle: { color: ["a", "b", "c", "d"].map(css)[k % 4] },
          showSymbol: dates.length < 15,
        };
      });
      view.summary.textContent = `View data · ${dates.length} periods`;
      table.replaceChildren();
      const header = add(table, "tr");
      add(header, "th", "Period");
      lines.forEach((l) => add(header, "th", l.name));
      dates.forEach((d, j) => {
        const tr = add(table, "tr");
        add(tr, "td", d);
        lines.forEach((l) => add(tr, "td", fmt(l.data[j])));
      });
      const axis = {
        axisLabel: { color: css("muted"), fontSize: 11, hideOverlap: true },
        axisTick: { show: false },
        axisLine: { show: false },
      };
      chart.setOption(
        {
          animation: false,
          backgroundColor: css("card"),
          grid: {
            left: 4,
            right: 26,
            bottom: 13,
            top: items.length > 1 ? 49 : 25,
            containLabel: true,
          },
          tooltip: {
            trigger: "axis",
            renderMode: "richText",
            confine: true,
            valueFormatter: fmt,
          },
          legend: {
            show: items.length > 1,
            type: "scroll",
            textStyle: { color: css("ink") },
          },
          xAxis: {
            ...axis,
            type: "category",
            data: dates,
            boundaryGap: false,
            axisLabel: { ...axis.axisLabel, showMaxLabel: true },
          },
          yAxis: {
            ...axis,
            type: "value",
            scale: true,
            splitLine: { lineStyle: { color: css("grid") } },
          },
          series: lines,
        },
        true,
      );
    }
  }
  function download(text, ext, type) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], { type }));
    link.download = report.id + "." + ext;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }
  $("html").onclick = () =>
    download(
      original.replace(
        /(<script id="initial" type="application\/json">)[^<]*/,
        (_, prefix) => prefix + JSON.stringify(state),
      ),
      "html",
      "text/html;charset=utf-8",
    );
  $("csv").onclick = () =>
    download(
      csvRows
        .map((row) =>
          row.map((v) => '"' + String(v).replaceAll('"', '""') + '"').join(","),
        )
        .join("\r\n"),
      "csv",
      "text/csv;charset=utf-8",
    );
  $("theme").onclick = () => {
    state.dark = !state.dark;
    render();
  };
  render();
})();
