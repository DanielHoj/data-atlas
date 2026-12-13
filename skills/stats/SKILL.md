---
name: stats
description: Explore public statistics with Data Atlas, OWID and statistical agencies. Use for city, regional and country comparisons, housing prices, time series, file imports, the DuckDB warehouse, interactive charts, and reports.
---

## Start with Data Atlas

- Use `atlas` from any directory. Prefer one existing command to web research. `atlas cache` lists local data, `atlas providers` lists connectors, `atlas search 'housing' --offline` searches the registry and local names. For a registered series use `atlas compare` directly; this also fetches and caches it. Only use web search if the required data or methodology is missing.
- **Copenhagen and Melbourne housing:** run `atlas compare copenhagen-housing melbourne-housing --years 20 --offline` for the cached 20-year question. Adjust the window to the request. Omit `--offline` to check for updates, `--refresh` for explicitly latest figures. See `references/housing.md` for definitions. The existing report is `city-housing`. Lead with why a market ranking is invalid, then give separate local findings with citations.
- For cities, regions, monthly or quarterly data, use `atlas compare 'provider:ID@Place#Metric' ... --start 2006Q2 --end 2026Q2`. Omit `@Place` for one-place datasets, `#Metric` for all indicators. For example `atlas compare ons-uk:D7G7 --years 5`. Add `--report unique-name --title 'Title'` for an interactive visualisation. Use `atlas get provider:ID` to see columns, units and sources.
- For files use `atlas import file.xlsx --sheet Sheet1 --name rents` to keep the table, or append `--period Quarter --place City --value Rent --unit DKK --measure rent --statistic median --geography city` for comparisons. Adapt columns to the data. Use `atlas import --help` for CSV/JSON options. Preserve external data for reuse when available; record original URLs and methodology via `--url` and `--note`. Use `atlas history` and `atlas replay ID` for prior results. SQL queries and comparisons are retained automatically.

## Before comparing series

- Identify the requested places, dates and measure. For annual country data start with OWID. If the registry lacks the requested geography, try the relevant statistical agency instead of repeatedly rephrasing searches.
- Check the provider's methodology before ranking. Match boundaries, population/property type, statistic (index, median, mean or estimate), units, inflation basis, frequency and observation dates. Follow explicit provider restrictions. A common starting year, percentage change or rebasing to 100 does **not** make unlike measures comparable.
- If measures conflict, look for a compatible pair over a shorter common period. If none is available, lead with the limitation, describe each local series separately, and do not rank them, calculate a gap or overlay them on a shared chart. A caveat after a ranking is not enough.
- Stop searching once the question is supported or the key limitation is established. Skip tangential snapshots and price conversions unless requested. Cite the source table and relevant methodology, and state dates and units. For external data retain table/series IDs, filters and calculation in the answer or a saved query so follow-ups can reuse them.

## OWID and the local warehouse

Use the local Python tool from any directory. Give it short search terms, then run the analysis and answer in plain language.

```sh
atlas cache
atlas search 'life expectancy' --provider owid
atlas get owid:life-expectancy
atlas sql - <<'SQL'
SELECT Entity, Year, "Life expectancy"
FROM owid."life-expectancy"
WHERE Code = 'GBR' AND "Life expectancy" IS NOT NULL
ORDER BY Year DESC LIMIT 5;
SQL
```

1. For open-ended exploration, search a few topics and offer specific answerable questions with links, or calculate a surprising comparison if asked. OWID search returns standalone charts; try alternate terms or `--page 1` if needed. Avoid bulk downloads. For offline exploration use `--offline` and local SQL.
2. Use one `atlas get` with space-separated `owid:slug` arguments to see columns, units, definitions and sources. Rechecks after 24 hours on use. If a refresh fails, disclose the last successful check when using cached data. Don't run other warehouse commands concurrently with a write.
3. Use DuckDB `sql` for local analysis. Quote chart slugs and columns exactly. Check actual non-null coverage for requested places and years, units, duplicate keys and missingness. Join annual country series by non-null Code and Year after checking granularity. Separate regions and aggregates from countries. Compare like periods, use the latest common year by default and distinguish observed data from projections. Never treat missing values as zeros.
4. Report the finding first. Cite OWID chart links and underlying providers when used. Distinguish percentage changes from percentage points. For unusual movements, check metadata for breaks or definition changes before offering explanations. Don't infer causation from a correlation.
5. DuckDB views are `owid."slug"` and `sources."provider:ID"`. Normalised external series have Place, Period, Metric and Value. `catalog` shows current snapshots; `snapshots` includes older versions. `metadata.json` is beside each Parquet file. History begins at first download.

## Interactive visualisations

When asked for a chart, visualisation or interactive report, build the actual artifact. For a simple factual question, answer directly.

Use `atlas` from any directory. The CLI writes the recipe, assembles components, runs the SQL and builds standalone HTML.

1. Run `atlas list` to find existing reports. Use `atlas metrics` and `atlas components` for available building blocks.
2. For OWID annual country reports: `atlas new longevity gdp life-expectancy --country GBR --start 2000 --question "How have income and life expectancy changed?"`. Choose 1–3 annual country metrics; the first is X in scatter plots. For other sources or time intervals use `atlas compare ... --report name` above.
3. Default components work automatically. To customise, append e.g. `--components cards annual trend compare data rankings insight`. The first tab opens initially. Use `scatter` only with 2+ metrics. `--offline` uses cached data read-only; `--refresh` checks now. Verify units and coverage. If a selection fails, use the CLI's suggestions.
4. Resolve the project root with `dirname "$(readlink -f "$(command -v atlas)")"`. To change an existing report edit `analyses/<name>.json` there and run `atlas build <name>`. Never edit generated HTML. Only for a missing chart type, see "Add a reusable chart once" in `README.md` and follow `visualisations/components/annual.js` and `annual.json`. Test a new component in a browser; reuse it by name thereafter.
5. To share locally, run `atlas serve <name>` in the background (omit name for the library). This reuses the server if running. Verify and link `http://127.0.0.1:8765/<name>.html` or the displayed URL. The offline file is `reports/<name>.html` under the project root. Export → Interactive HTML saves the current selection.
