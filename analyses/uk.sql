-- UK, 2000 to the latest shared year. GDP in 2021 international dollars;
-- fossil fuel and industrial CO2 in tonnes per person, excluding land use.
WITH annual AS (
    SELECT Year, "GDP per capita" AS gdp,
           "CO₂ emissions per capita" AS domestic,
           "Per capita consumption-based CO₂ emissions" AS consumption
    FROM owid."gdp-per-capita-worldbank"
    JOIN owid."co-emissions-per-capita" USING (Code, Year)
    JOIN owid."consumption-co2-per-capita" USING (Code, Year)
    WHERE Code = 'GBR' AND Year >= 2000
      AND gdp IS NOT NULL AND domestic IS NOT NULL AND consumption IS NOT NULL
)
SELECT a.Year AS start_year, b.Year AS end_year,
       round(100 * (b.gdp / a.gdp - 1), 1) AS real_gdp_per_person_pct,
       round(100 * (b.domestic / a.domestic - 1), 1) AS domestic_co2_per_person_pct,
       round(100 * (b.consumption / a.consumption - 1), 1) AS consumption_co2_per_person_pct
FROM annual a CROSS JOIN annual b
WHERE a.Year = 2000 AND b.Year = (SELECT max(Year) FROM annual);
