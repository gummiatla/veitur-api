import pytest

from veitur_api.accounts import load_accounts, select_accounts
from veitur_api.analysis import building_of, meter_catalogue


def test_load_accounts_single_and_named():
    env = {
        "VEITUR_KEY": "k0",
        "VEITUR_KEY_HEIMAR": "k1",
        "VEITUR_NAME_HEIMAR": "Heimar hf.",
        "VEITUR_KEY_FELAG_B": " k2 ",
        "VEITUR_KEY_EMPTY": "",
        "OTHER": "x",
    }
    accs = load_accounts(env)
    assert [(a.id, a.name, a.key) for a in accs] == [
        ("default", "Default", "k0"),
        ("felag_b", "Felag B", "k2"),
        ("heimar", "Heimar hf.", "k1"),
    ]
    assert "k1" not in repr(accs)


def test_select_accounts():
    accs = load_accounts({"VEITUR_KEY_A": "1", "VEITUR_KEY_B": "2", "VEITUR_NAME_B": "Félag B"})
    assert select_accounts(accs, None) == accs
    assert [a.id for a in select_accounts(accs, "félag b")] == ["b"]
    assert [a.id for a in select_accounts(accs, "A")] == ["a"]
    with pytest.raises(ValueError):
        select_accounts(accs, "nope")


@pytest.mark.parametrize("remark, building", [
    ("Borgartún 12-14 1.H austur götuh", "Borgartún 12-14"),
    ("Hlíðasmári 6,  Rými T - 06-01", "Hlíðasmári 6"),
    ("Fellsmúli 26 4.hæð", "Fellsmúli 26"),
    ("Hafnarstræti 18 T02", "Hafnarstræti 18"),
    ("Laugavegur 18a, bakhús", "Laugavegur 18a"),
    ("Skúlagata 21", "Skúlagata 21"),
    ("Eyrartröð 2A", "Eyrartröð 2A"),
    ("Reykjavíkurvegur 74. Snjóbræðsla", "Reykjavíkurvegur 74"),
    ("Skútuvogur 2. 1-2-hæð+turn", "Skútuvogur 2"),
    ("Ögurhvarf 6.2 hæð", "Ögurhvarf 6"),
    ("Tæknirými", "Tæknirými"),
    ("", "(no address)"),
    (None, "(no address)"),
])
def test_building_of(remark, building):
    assert building_of(remark) == building


def test_meter_catalogue_merges_repeated_meters():
    rows = [
        {"account": "A", "permanentNumber": 1, "meterType": "R", "meterPlacementRemarks": "Gata 1 old",
         "startOfUsage": "2020-01-01", "endOfUsage": "2022-01-01"},
        {"account": "A", "permanentNumber": 1, "meterType": "R", "meterPlacementRemarks": "Gata 1 new",
         "startOfUsage": "2022-01-02", "endOfUsage": None},
        {"account": "A", "permanentNumber": 2, "meterType": "H", "meterPlacementRemarks": "Gata 3",
         "startOfUsage": "2020-01-01", "endOfUsage": "2021-01-01"},
        {"account": "B", "permanentNumber": 1, "meterType": "K", "meterPlacementRemarks": "Vegur 9",
         "startOfUsage": "2020-01-01", "endOfUsage": None},
    ]
    cat = meter_catalogue(rows)
    assert len(cat) == 3
    a1 = cat[(cat.account == "A") & (cat.permanentNumber == "1")].iloc[0]
    assert a1.meterPlacementRemarks == "Gata 1 new" and a1.active and a1.unit == "kWh"
    assert a1.startOfUsage == "2020-01-01"
    a2 = cat[(cat.account == "A") & (cat.permanentNumber == "2")].iloc[0]
    assert not a2.active and a2.endOfUsage == "2021-01-01" and a2.type_name == "Hot water"
    assert set(cat.building) == {"Gata 1", "Gata 3", "Vegur 9"}
