"""The customer late-payment simulator answers exactly what the delivered models answer, and reads nothing from SQL Server."""
import io
import zipfile

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split

from app.ml import custmodels as c
from app.ml import features, registry

KEY = "late_or_not"
KEYS = ("late_or_not", "days_late", "delay_level")


@pytest.fixture(scope="module")
def delivery():
    z = zipfile.ZipFile(c.DIR / "livraison.zip")
    read = lambda name: pd.read_csv(io.BytesIO(z.read(name)))
    return z, read("parapharmacie_paiements_2_dd.csv"), read("examples/exemples_entree.csv")


def test_files_are_the_delivered_ones(delivery):
    z = delivery[0]
    for name in c.FILE.values():
        assert (c.DIR / name).read_bytes() == z.read("models/" + name.replace("xgb_", "xgb_"))


def test_card_is_on_the_customers_page():
    cards = registry.catalogue("customers")
    assert tuple(m["key"] for m in cards[:3]) == KEYS and all(m["status"] == "ready" for m in cards[:3]) and [m["status"] for m in cards[3:]] == ["reserved"]
    assert len({m["title"]["en"] for m in cards[:3]}) == 3 and [m["task"] for m in cards[:3]] == ["classification", "regression", "classification"]
    for k in KEYS:
        assert len(registry.SPECS[k]["features"]) == 17 and "prev_late_rate" not in registry.SPECS[k]["features"]


def test_same_answers_as_the_delivered_examples(delivery):
    ex, done = delivery[2], 0
    for _, r in ex.iterrows():
        v = {k: r[k] for k in registry.SPECS[KEY]["features"]}
        if any(pd.isna(x) for x in v.values()):
            continue                      # the simulator asks for every value; a row with an empty cell is not typed
        d = features.run(KEY, c.RECORD, v)["details"]
        assert round(d["days_late_raw"], 1) == pytest.approx(r.prediction_jours_retard, abs=0.051)
        assert int(d["late"]) == r.prediction_en_retard and d["late_probability"] == pytest.approx(r.probabilite_en_retard, abs=0.0006)
        assert ["a_temps", "petit_retard", "grand_retard"][d["level"]] == r.prediction_classe
        assert d["days_late"] >= 0
        # each card shows the answer of its own model, the same as above
        assert features.run("days_late", c.RECORD, v)["prediction"] == d["days_late"]
        assert features.run("late_or_not", c.RECORD, v)["prediction_label"] == c.LATE[int(d["late"])]
        assert features.run("delay_level", c.RECORD, v)["prediction_label"] == c.LEVEL[d["level"]]
        done += 1
    assert done >= 6


def test_scores_and_ranges_written_in_the_code_are_those_of_the_delivery(delivery):
    df = delivery[1]
    nums, texts = c.columns()
    X = df[nums + texts]
    assert np.isclose((df.prev_late_count / df.prev_invoices_count.replace(0, np.nan)).fillna(0).round(3), df.prev_late_rate, atol=0.0011).all()
    for f, (lo, hi) in c.SEEN.items():
        assert df[f].min() == pytest.approx(lo) and df[f].max() == pytest.approx(hi)
    _, Xt, _, yt = train_test_split(X, df.days_late, test_size=0.2, random_state=42)
    p = c.pipe("days").predict(Xt)
    assert round(r2_score(yt, p), 3) == c.METRICS["days_late"]["r2"] and round(mean_absolute_error(yt, p), 3) == c.METRICS["days_late"]["mae"]
    assert len(Xt) == c.N_TEST and len(X) - len(Xt) == c.N_TRAIN
    _, Xt, _, yt = train_test_split(X, df.is_late, test_size=0.2, random_state=42, stratify=df.is_late)
    p = c.pipe("late").predict(Xt)
    assert round(accuracy_score(yt, p), 3) == c.METRICS["late_or_not"]["accuracy"] and round(f1_score(yt, p), 3) == c.METRICS["late_or_not"]["f1"]
    y = np.select([df.days_late == 0, df.days_late <= c.SMALL_UNTIL], [0, 1], default=2)
    _, Xt, _, yt = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    p = c.pipe("level").predict(Xt)
    assert round(accuracy_score(yt, p), 3) == c.METRICS["delay_level"]["accuracy"] and round(f1_score(yt, p, average="macro"), 3) == c.METRICS["delay_level"]["f1_macro"]


def test_nothing_is_guessed():
    got = features.features(KEY, c.RECORD)
    assert all(f["source"] == "missing" and f["value"] is None for f in got["features"])
    with pytest.raises(registry.ModelError) as e:
        features.run(KEY, c.RECORD, {"invoice_amount": 500})
    assert "customer_type" in e.value.fields
    full = {f["name"]: f["suggestion"]["value"] for f in got["features"]}
    res = features.run(KEY, c.RECORD, full)
    assert res["simulation"] is True and res["fact"] is None and set(res["sources"].values()) == {"user"}
    with pytest.raises(registry.ModelError):
        features.run(KEY, c.RECORD, dict(full, customer_type="Hopital"))
    with pytest.raises(registry.ModelError):
        features.run(KEY, c.RECORD, dict(full, prev_late_count=99))
    far = features.run(KEY, c.RECORD, dict(full, invoice_amount=50000))
    assert far["notes"]
