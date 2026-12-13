# Data Atlas

Explore public statistics, keep versioned data locally and build interactive
reports with Python, DuckDB, Polars and Apache ECharts.

Ask OpenCode `@stats Which countries have seen the biggest gains in life expectancy since 2000?`
or `@stats Find three unusual things I could explore about food.` No separate API key is needed.

## Start with `atlas`

Install [uv](https://docs.astral.sh/uv/), then run:

```sh
git clone https://github.com/DanielHoj/data-atlas.git
cd data-atlas
uv sync --locked
export PATH="$PWD:$PATH"
atlas providers
atlas search housing --offline
atlas build city-housing
atlas compare copenhagen-housing melbourne-housing --years 20 --offline
atlas history
atlas serve city-housing --open
```

The first build downloads the source data. The warehouse, analysis history
and generated HTML stay local. For the optional OpenCode integration, copy
`skills/stats` into `~/.config/opencode/skills/` and keep `atlas` on your `PATH`.

`atlas` runs from any directory. The existing city report can be rebuilt with
`atlas build city-housing --offline`. Use `atlas compare ... --report new-name`
to save another one. `atlas new` is for the annual OWID country explorer.

## Providers and time series

`atlas search` searches the curated registry, local import names and OWID.
`--provider statbank-dk` limits results to the registered Danish datasets.
Outside OWID, the connectors currently cover the following specific series,
not the providers' entire catalogues. Add definitions to `providers.json`
and format adapters to `providers.py` when a new source is needed.

| Dataset | Contents |
|---|---|
| `statbank-dk:EJ56` or `copenhagen-housing` | Byen København quarterly house and apartment price indices |
| `abs-au:643202` or `melbourne-housing` | Melbourne quarterly established-house and attached-dwelling sale medians |
| `world-bank:SP.POP.TOTL` | Annual population estimates |
| `eurostat:tps00001` | Population on 1 January |
| `ons-uk:D7G7` | Monthly observations of UK CPI annual inflation |
| `fred:UNRATE` | Monthly US unemployment rate (uses curl when installed) |
| `owid:CHART-SLUG` | OWID Grapher charts |
| `local:NAME` | Imported files |

```sh
atlas cache
atlas get statbank-dk:EJ56 abs-au:643202
atlas sql 'SELECT * FROM sources."abs-au:643202" ORDER BY Period DESC LIMIT 8'
atlas compare 'abs-au:643202#Established houses' --start 2006Q2 --end 2026Q2
atlas compare 'world-bank:SP.POP.TOTL@Denmark' 'eurostat:tps00001@Denmark' --report population-dates
atlas compare ons-uk:D7G7 --years 5
```

Each selector is `provider:ID[@Place][#Metric]`. Use the source's exact place and
metric labels. OWID also accepts country codes. For multiple series, Data Atlas
uses shared observations, and requires exact endpoints for a requested interval.
The default window ends at the latest matching observation. If periods have no
overlap, omit explicit bounds to show independent windows. Missing interior
periods remain gaps. A rate with unit `%` changes by percentage points.

The comparison policy checks registered definitions, units, frequency, basis,
adjustment, geographical scope, and explicit source restrictions. Unknown core
fields or a mismatch keep charts on separate axes. A match means agreement on
recorded fields, not independent confirmation of comparability. Check notes for
boundary changes and revisions. The cross-provider report supports date filters,
hover, source notes, data tables, CSV and self-contained HTML export.

## Import a file

```sh
atlas import sales.xlsx --sheet Sheet1 --name sales
atlas import observations.json --records rows --name observations
atlas sql 'SELECT * FROM sources."local:sales" LIMIT 10'
atlas import rent.csv --name rents --period month --place city --value median \
  --measure rent --statistic median --geography city --frequency monthly \
  --unit DKK --currency DKK --basis nominal --quality unadjusted
atlas compare 'local:rents@Aarhus' 'local:rents@Copenhagen' --report rents
```

Paths are relative to the calling directory. CSV/TSV, XLSX (first row headers),
JSON arrays of records, JSONL and NDJSON are supported. `--delimiter ';'` selects a
CSV separator, `--records` selects a top-level JSON array key. Without field
mappings the table retains its original columns. To create a time series, pass
`--period` and `--value`. Use `--place COLUMN` or `--location NAME`, and optionally
`--metric COLUMN` for long-format files. Mapped imports store Place, Period, Metric
and Value instead of the original columns. Dates need `--frequency`; period labels
can be `2025`, `2025Q1` or `2025-01`. Multiple values for the same place, metric
and period are rejected. Use `--url` and `--note` for provenance. Re-import the
same name to version changes; local files are never refreshed over the network.

## Retention and evaluation

`atlas history` lists saved comparisons and SQL. `atlas replay ID` uses the
original local Parquet snapshots, even after newer imports. The history is
local to `warehouse/history/`; it records the recipe or SQL and snapshot paths,
not a copy of query results. External files, current-time functions and network
reads referenced directly by SQL are not frozen. Reports have their own JSON
recipes under `analyses/`; rebuilding a recipe uses current snapshots.

```sh
atlas benchmark
atlas benchmark --case growth-carbon
atlas benchmark --session SESSION_ID_1 --session SESSION_ID_2
```

Each benchmark prints a prompt and verifies a fixed local data vintage from
`benchmarks/`. The matching snapshots must already be in your warehouse; they
are not bundled with the repository. Use the same prompt in a new OpenCode session for each model, then
pass the session IDs to `--session`. The command reads completed sessions through
`opencode session export` and reports whole-session timing, tool calls, recorded
tokens, warehouse use and approximate answer cues. It neither launches models
nor saves transcripts. Check the printed rubric: finding all expected numbers
doesn't establish whether the model assigned them correctly. Run the independent
import, interval and replay tests with `uv run python -m unittest -v` from this folder.

## Original OWID utility

Run these commands from the repository root with [uv](https://docs.astral.sh/uv/):

```sh
uv run stats.py search 'CO2 emissions per capita'
uv run stats.py get gdp-per-capita-worldbank co-emissions-per-capita consumption-co2-per-capita
uv run stats.py sql - < analyses/uk.sql
uv run stats.py list
```

`search` uses the [OWID Search API](https://docs.owid.io/projects/etl/api/search-api/)
and lists standalone charts, excluding interactive multi-dimensional views. `get` fetches
a [Grapher ZIP](https://docs.owid.io/projects/etl/api/chart-api/) for each chosen chart.
Polars writes the entire series to Parquet, so follow-up questions about other years
and countries work offline. `get` checks for updates on use after 24 hours;
`get --refresh` checks now and `get --offline` only loads existing files.
`sql` and `list` read the local warehouse without refreshing. Nothing runs in the background.

## Revisit a result

DuckDB stores views and an index in `warehouse/stats.duckdb`. Each `owid."chart-slug"`
view reads the current Parquet file. The `catalog` view lists current versions; the
`snapshots` table records changes observed since the first fetch. A change to either
the CSV or metadata (excluding the download date) creates a new version.

```sh
uv run stats.py sql 'SELECT slug, saved_at, version, path FROM snapshots ORDER BY saved_at'
```

Use `read_parquet('/absolute/path/from/snapshots')` in place of a view to pin a query
to a saved version. Read the adjacent `metadata.json` for definitions, units and citations.
Keep `warehouse/` together at its original path; the views use absolute paths.

## Data Atlas · interactive reports

Try `@stats Make an interactive comparison of working hours and GDP per person.`
To make `atlas` available across shell sessions, put a symlink to the project's
`atlas` executable in a directory on `PATH`.

```sh
atlas serve --open                 # serve and open the library at http://127.0.0.1:8765/
atlas serve growth-carbon --open   # open a particular report
atlas list                         # saved reports
atlas metrics                      # named data series
atlas components                   # available views and panels
atlas build growth-carbon --offline
atlas build                        # rebuild all recipes
```

`serve` runs in the foreground until Ctrl+C, reusing an existing server on that
port if present. `--port 9000` chooses another port. Open `reports/index.html`
directly if you prefer. Rebuilding updates the library; reload the browser.

`build --refresh` checks the sources now. The server serves only generated HTML.
Each country report embeds observed values, SQL, citations, snapshot IDs and the chart
runtime. A report stays fixed until rebuilt. **Export → Interactive HTML** saves
a portable copy with your selections; **CSV** downloads the underlying values
for the selected countries and period (one year in Relationship). PNG and SVG
include chart titles, units and sources.

Use **Trends** to switch between indexed values, relative changes and actual
observations. Toggle series in the legend. **Compare** supports four countries
with shared endpoints. **Relationship** plots the first metric against another;
click a point, play through the years or switch to a log X axis. The side ranking
follows the observation year. **Data** shows the selected country's annual series.

### Compose a report

```sh
atlas new longevity gdp life-expectancy --offline
atlas new health-trends life-expectancy child-mortality --country JPN --start 2000 \
  --components cards trend annual compare data rankings insight
atlas search 'working hours'
atlas new work-life owid:annual-working-hours-per-worker life-expectancy
```

`new` validates the selections, saves `analyses/<name>.json` and builds the
interactive report. Choose 1–3 metrics. Without `--components` the builder
includes all compatible built-ins. An explicit list replaces these defaults;
include at least one tab. Tab order follows the list and the first tab opens
initially. Add `--title`, `--topic` or `--question` for editorial context.
Edit a saved recipe and run `atlas build <name>` to update it.

The smallest recipe is `{"metrics":["gdp","life-expectancy"]}`. Named metrics
live in `metrics.json` and are shared between reports. For new data use
`owid:CHART-SLUG` or `'owid:CHART-SLUG:Exact column name'` for a multi-series
chart. Verify inferred labels and units. To give a metric a permanent short name,
add an entry to `metrics.json` with `slug`, `column`, `label`, `unit` and `decimals`.
Inline metric objects still work. The builder joins complete observations on Code
and Year, checks uniqueness and keeps places with at least two observations.
Verify that three-letter codes are appropriate for the datasets. For derived
indicators, an optional `sql` string may supply a trusted SELECT returning Code,
Entity, Year and one numeric column per listed metric in order.

### Add a reusable chart once

Copy `visualisations/components/annual.json` and `annual.js` to a matching
pair named after the new chart. `atlas components` discovers these automatically.
The JSON supplies `label`, `description`, optional `minMetrics` (default 1) and
an optional icon. Use the component name in any recipe's `components` list.

The JS file is a single function expression receiving `{country, code, years,
rows, metric, metrics, countries, options, color, change, pct, format, actual}`.
`rows[i]` holds the values for `years[i]` or `null` for a missing year. Use
`metric.index` for the selected value. Set series and axes on the themed ECharts
`options` object. Return `{title, subtitle, options, insight}`. The shell handles
country, year, metric and theme changes, CSV of source observations and chart
exports. Only selected plugins are bundled. Test with `atlas build <name> --offline`.

`visualisations/report.html`, `report.js` and `style.css` provide the shared
template. Set `"template": "my-template"` for a custom HTML/JS pair that accepts
the same data. Preserve the `summary` script line for discovery by the library.
The bundled [Apache ECharts 5.6.0](https://www.npmjs.com/package/echarts/v/5.6.0)
distribution, licence and notice are in `visualisations/vendor/`.
