import json
from datetime import date

import httpx
import pytest

from veitur_api.client import VeiturAPIError, VeiturAuthError, VeiturClient, format_date
from veitur_api.export import meter_rows, reading_rows, write_csv

HISTORY = {
    "firstReadingDate": "2025-01-01T00:00:00",
    "lastReadingDate": "2025-12-01T00:00:00",
    "totalUsage": 123.5,
    "customerSSN": "0101012345",
    "meterPlacementRemarks": "Kjallari",
    "globalNumber": "G1",
    "permanentNumber": "183659",
    "meterReading": [
        {"readingDate": "2025-06-01T00:00:00", "readingValue": 100.25, "readingDays": 150,
         "readingType": "A", "usage": 50.5, "meterNumber": "M1"},
        {"readingDate": "2025-07-01T00:00:00", "readingValue": 0, "readingDays": 30,
         "readingType": "E", "usage": 0, "meterNumber": "M2"},
    ],
}


def make_client(handler):
    return VeiturClient("secret-key", transport=httpx.MockTransport(handler))


def test_auth_header_is_lowercase_bearer_with_one_space():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json=[])

    with make_client(handler) as c:
        c.meter_info(date(2026, 1, 1), date(2026, 2, 1))

    assert seen["auth"] == "bearer secret-key"
    assert seen["params"] == {"DateFrom": "2026-01-01", "DateTo": "2026-02-01"}


def test_key_pasted_with_prefix_is_normalised():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        return httpx.Response(200, json=[])

    c = VeiturClient("Bearer  abc", transport=httpx.MockTransport(handler))
    c.meter_info("2026-01-01", "2026-01-02")
    assert seen["auth"] == "bearer abc"


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("VEITUR_KEY", raising=False)
    with pytest.raises(ValueError):
        VeiturClient()


def test_401_raises_auth_error_without_leaking_key():
    with make_client(lambda r: httpx.Response(401)) as c:
        with pytest.raises(VeiturAuthError) as exc:
            c.meter_info("2026-01-01", "2026-01-02")
    assert "secret-key" not in str(exc.value)


def test_500_raises_api_error():
    with make_client(lambda r: httpx.Response(500)) as c:
        with pytest.raises(VeiturAPIError) as exc:
            c.usage_series(1, "2026-01-01", "2026-01-02")
    assert exc.value.status_code == 500


def test_format_date():
    assert format_date(date(2026, 3, 4)) == "2026-03-04"


def test_exports_strip_ssn(tmp_path):
    rows = reading_rows(HISTORY)
    assert len(rows) == 2
    assert all("customerSSN" not in r for r in rows)
    assert rows[0]["permanentNumber"] == "183659"
    assert meter_rows([{"customerSSN": "x", "permanentNumber": "1"}]) == [{"permanentNumber": "1"}]

    path = tmp_path / "r.csv"
    write_csv(path, rows, ["permanentNumber", "readingValue"])
    text = path.read_text(encoding="utf-8-sig")
    assert "0101012345" not in text
    assert "100,25" in text  # Icelandic decimal comma
    assert text.splitlines()[0].startswith("permanentNumber;readingValue")


def test_cli_export_writes_xlsx(tmp_path, monkeypatch):
    from veitur_api import cli

    def handler(request):
        if request.url.path == "/api/meter/info":
            return httpx.Response(200, json=[{"permanentNumber": "183659", "customerSSN": "x"}])
        return httpx.Response(200, content=json.dumps(HISTORY))

    real_init = VeiturClient.__init__

    def fake_init(self, *a, **kw):
        real_init(self, "k", transport=httpx.MockTransport(handler))

    monkeypatch.setattr(VeiturClient, "__init__", fake_init)
    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("VEITUR_KEY", raising=False)
    monkeypatch.setenv("VEITUR_KEY_ONE", "k1")
    monkeypatch.setenv("VEITUR_KEY_TWO", "k2")
    monkeypatch.setenv("VEITUR_NAME_TWO", "Félag Tvö")
    rc = cli.main(["export", "--from", "2025-01-01", "--to", "2025-12-31",
                   "--out", str(tmp_path), "--format", "both"])
    assert rc == 0
    assert (tmp_path / "veitur_2025-01-01_2025-12-31.xlsx").exists()
    text = (tmp_path / "veitur_2025-01-01_2025-12-31_readings.csv").read_text(encoding="utf-8-sig")
    assert text.splitlines()[0].startswith("account;")
    assert "Félag Tvö;183659" in text and "One;183659" in text
    assert "0101012345" not in text

    # --account limits to one entity
    rc = cli.main(["export", "-a", "two", "--from", "2025-01-01", "--to", "2025-12-31",
                   "--out", str(tmp_path / "b"), "--format", "csv"])
    text = (tmp_path / "b" / "veitur_2025-01-01_2025-12-31_readings.csv").read_text(encoding="utf-8-sig")
    assert rc == 0 and "One;" not in text
