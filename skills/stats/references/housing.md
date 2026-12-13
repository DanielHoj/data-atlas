# Housing prices: choose the measure first

The datasets below are registered. Start with `atlas compare copenhagen-housing melbourne-housing --years 20 --offline`. Omit `--offline` on first use to fetch the datasets. For exact quarters use `--start 2006Q2 --end 2026Q2` instead of `--years`. Read the output before looking for extra sources. Do not rank the series. Use `atlas build city-housing --offline` to regenerate the separate charts.

For **price growth**, prefer two comparable quality-adjusted residential price indices. For **prices paid**, use matched dwelling types, geographies and sale statistics. For **affordability**, add an appropriate household income measure. Never equate a hypothetical dwelling priced per m² with the median value of all units.

## City sources

- **Copenhagen:** [Statistics Denmark EJ56](https://www.statbank.dk/EJ56) and [methodology](https://www.dst.dk/en/Statistik/dokumentation/documentationofstatistics/sales-of-real-property/comparability). [Table dimensions](https://api.statbank.dk/v1/tableinfo/EJ56?lang=en) and [quarterly CSV](https://api.statbank.dk/v1/data/EJ56/CSV?lang=en&OMR%C3%85DE=01&EJENDOMSKATE=0111,2103&TAL=100&Tid=*). Area 01 is the province Byen København, not just Copenhagen municipality. `0111` is one-family houses and `2103` owner-occupied flats. `TAL=100` gives quality-adjusted index levels, not kroner. Parse semicolon-delimited UTF-8 with BOM.
- **Melbourne:** [ABS Residential Property Price Indexes: Eight Capital Cities](https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/residential-property-price-indexes-eight-capital-cities/latest-release) ended in December 2021. Check the index definitions before using that shorter overlap. Do not splice a sale median onto it.
- [ABS Total Value of Dwellings](https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/total-value-dwellings/latest-release), Table 2 (`643202.xlsx`, sheet `Data1`) reports Melbourne **unstratified transfer medians** in thousands of AUD: `A83728549A` established houses and `A83728550K` attached dwellings (broader than apartments). The [ABS methodology](https://www.abs.gov.au/methodologies/total-value-dwellings-methodology/sep-quarter-2026) explicitly says not to compare these movements with price-index movements. Boundaries changed historically, the data source changed in March 2014, and recent quarters are revisable. Verify the current release and series headers.

## Checks

Identify the actual endpoint quarter for each series, require both endpoints, and calculate nominal change within a consistent series as `100 × (end / start − 1)`. To claim a biggest change, check all relevant periods. Present incompatible series as separate observations. Keep native period labels with `atlas compare`, not the annual country template.
