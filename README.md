# veitur-api

Python client and command-line tool for the [Veitur](https://www.veitur.is) meter data API
(`https://api.veitur.is`, [Swagger](https://api.veitur.is/swagger/index.html)).

It lists your meters, fetches reading history (álestrasaga), and exports both to Excel or CSV.
The kennitala (`customerSSN`) is always removed from output.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
Copy-Item .env.example .env
notepad .env        # add your API key(s)
```

Create API keys in Veitur's self-service portal. Paste only the key itself; the program adds the `bearer ` prefix.

### Several entities

Each Veitur key belongs to one entity (kennitala). If your buildings are owned by different entities, create a key for each and add one pair of lines per entity to `.env`:

```
VEITUR_KEY_HEIMAR=xxxxxxxx
VEITUR_NAME_HEIMAR=Heimar hf.
VEITUR_KEY_FELAG2=yyyyyyyy
VEITUR_NAME_FELAG2=Fasteignafélag 2 ehf.
```

- The part after `VEITUR_KEY_` is an id. It can contain only letters A–Z, digits and `_`.
- `VEITUR_NAME_<id>` is optional. It sets the display name, which may contain Icelandic letters.
- A plain `VEITUR_KEY=` line also works, and is shown as "Default".
- Run `uv run veitur accounts` to list the configured keys.

## Dashboard

Double-click **`Run Dashboard.cmd`**, or run:

```powershell
uv run veitur dashboard
```

The dashboard opens at http://localhost:8501 and runs only on your computer.

- In the sidebar, choose the period (12 months, 2 or 3 years, or custom), then narrow down:
  - **Entity**: shown when you have several keys; pick one or all.
  - **Type**: electricity, hot water or cold water.
  - **Ended meters**: include meters that have been replaced or closed.
  - **Building** and **Meter**.

  Buildings come from the address at the start of each meter's placement remark, e.g. `Borgartún 12-14 1.H austur` → `Borgartún 12-14`. Adding a key to `.env` takes effect when you reload the page.
- Units (kWh for electricity, m³ for water) are inferred from the meter type code (R/H/K). Veitur does not document this mapping.
- The figures at the top show usage in the period, the average per day compared with the same period a year earlier, the latest reading, and the number of readings and meter swaps.
- Tabs:
  - **Monthly**: estimated usage per calendar month.
  - **Year vs year**: the same months compared across years.
  - **Reading periods**: average per day for each reading period.
  - **Meter reading**: the counter value, with meter swaps marked.
  - **Table**: all readings, with an Excel download.
- Without an API key it shows made-up **demo data**, so you can try it straight away.

Monthly figures are estimates. Veitur reads meters at irregular intervals, so each reading's usage is spread evenly over the days it covers. Pale bars mark months where only part of the days have data.

## Usage

Every command works across all configured entities. Add `-a <id or name>` to use just one.

```powershell
uv run veitur accounts                                # configured entities
uv run veitur meters                                  # meters active in the last year, grouped per entity
uv run veitur meters -a heimar                        # only one entity
uv run veitur readings 183659 --from 2025-01-01       # reading history for one meter
uv run veitur export --from 2025-01-01 --to 2025-12-31            # -> output\veitur_....xlsx
uv run veitur export --format csv                     # CSV for Icelandic Excel (; and decimal comma)
uv run veitur export --format csv --standard-csv      # CSV with , and decimal point
uv run veitur usage 183659                            # time series (see known issues)
```

Dates are `yyyy-mm-dd`. The default period is the last 12 months.

Use it from Python like this:

```python
from veitur_api import VeiturClient

with VeiturClient() as c:            # reads VEITUR_KEY
    meters = c.meter_info("2025-01-01", "2025-12-31")
    history = c.reading_history(meters[0]["permanentNumber"], "2025-01-01", "2025-12-31")
```

## Reading the data

- `usage` is the consumption since the previous reading, over `readingDays` days. It is not a calendar month.
- `readingType = "E"` with value 0 means a new meter was installed, so the counter restarts.
- The meaning of the `readingOrigin` codes (L, U, B, T) is not documented.

## Known issues

- Some active meters (about 10 of 35 sampled, mostly electricity) have no readings in reading history for the last 2 years. They may be smart meters that only report through `usage-series`. This is not confirmed.
- `usage-series` has been failing at Veitur's end since 2026-11-05. It returns HTTP 500 after about 100 s. The client allows 150 s for this endpoint and does not retry. Use reading history instead.

## Development

```powershell
uv run pytest
```
