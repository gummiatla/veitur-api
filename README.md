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
notepad .env        # paste your API key after VEITUR_KEY=
```

Create the API key in Veitur's self-service portal. Paste only the key itself; the program adds the `bearer ` prefix.

## Usage

```powershell
uv run veitur meters                                  # meters active in the last year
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

- `usage-series` has been failing at Veitur's end since 2026-11-05. It returns HTTP 500 after about 100 s. The client allows 150 s for this endpoint and does not retry. Use reading history instead.

## Development

```powershell
uv run pytest
```
