// A component returns chart options and text; the report supplies controls and exports.
({ years, rows, metric, country, options, color, change, pct }) => {
  const data = years.slice(1).map((year, i) => {
    const n = change(rows[i]?.[metric.index], rows[i + 1]?.[metric.index]);
    return { value: n, itemStyle: { color: color(n < 0 ? 2 : 0) } };
  });
  const peak = data.reduce(
    (best, point, i) =>
      point.value != null &&
      (best === null || Math.abs(point.value) > Math.abs(data[best].value))
        ? i
        : best,
    null,
  );
  Object.assign(options.xAxis, {
    type: "category",
    data: years.slice(1).map(String),
    splitLine: { show: false },
  });
  options.yAxis.type = "value";
  options.yAxis.axisLabel.formatter = (n) => `${n}%`;
  options.tooltip.trigger = "axis";
  options.tooltip.valueFormatter = pct;
  options.series = [{ name: metric.label, type: "bar", data, barMaxWidth: 45 }];
  return {
    title: `${country} · ${metric.label}`,
    subtitle: "Change from the previous year (%)",
    insight:
      peak === null
        ? "No consecutive observations with a positive baseline."
        : `Largest annual movement: ${pct(data[peak].value)} in ${years[peak + 1]}.`,
    options,
  };
};
