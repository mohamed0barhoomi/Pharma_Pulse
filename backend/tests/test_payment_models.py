"""The four customer-payment models (zip "modeles_paiement"): used as delivered, with inputs rebuilt from SQL Server.

The notebooks were run on Payment.csv, which holds the same rows as dbo.payment between 30/09/2024 and 30/04/2025. The tests
that compare with the notebooks' printed numbers therefore keep to that window, so they stay true when new payments arrive.
"""
import hashlib
import zipfile

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, r2_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split

from app.ml import features, paymodels, registry
from app.store import store

FIRST, LAST = pd.Timestamp("2024-09-30"), pd.Timestamp("2025-05-01")


@pytest.fixture(scope="module")
def lab(model):
    """The labs' tables, rebuilt by the website's own code from the SQL Server rows of the training window."""
    raw = store.frames["pay_lines"]
    when = pd.to_datetime(raw.PaymentDate)
    return paymodels.build(raw[(when >= FIRST) & (when < LAST)])


def test_the_model_files_are_the_delivered_ones_untouched():
    with zipfile.ZipFile(paymodels.DIR / "livraison.zip") as z:
        for key, name in paymodels.FILE.items():
            delivered = z.read(f"modeles_paiement/modeles/{paymodels.FOLDER[key]}/pipeline_complet.joblib")
            assert hashlib.sha256(delivered).digest() == hashlib.sha256((paymodels.DIR / name).read_bytes()).digest(), key
    # saved with the scikit-learn version installed here: no conversion, no warning
    assert {registry.describe(k)["built"]["scikit-learn"] for k in paymodels.KEYS} == {__import__("sklearn").__version__}
    steps = {k: [type(s).__name__ for _, s in paymodels.pipe(k).steps] for k in paymodels.KEYS}
    assert steps == {"busy_slot": ["ColumnTransformer", "StandardScaler", "KNeighborsClassifier"], "payment_type": ["ColumnTransformer", "MinMaxScaler", "KMeans"],
                     "daily_collections": ["ColumnTransformer", "StandardScaler", "PolynomialFeatures", "Lasso"], "collection_level": ["StandardScaler", "LogisticRegression"]}


def test_sql_server_gives_back_the_tables_of_the_notebooks(lab):
    assert abs(paymodels.cap() - 183.036125) < 1e-6                              # lab: "Maximum = 183.04"
    assert len(lab["payments"]) == 10398 and len(lab["suppliers"]) == 501        # lab: 501 supplier payments removed, 10 398 kept
    assert len(lab["open_days"]) == 176 and len(lab["serie"]) == 1056            # lab 1: 176 days x 6 slots
    assert len(lab["parts"]) == 494 and len(lab["days"]) == 176                  # labs 2 and 3
    assert lab["parts"].Total.head(3).round(3).tolist() == [1478.626, 2595.736, 1941.571]       # lab 2, first rows
    assert lab["days"].Total.head(3).round(3).tolist() == [6120.083, 5313.627, 4722.260]        # lab 3, first rows
    assert lab["days"].Nb_paiements.head(3).tolist() == [94, 92, 63]
    assert lab["payments"].Type_piece.value_counts().to_dict() == {"Vente Comptoir": 10256, "Facture client": 60, "Autre": 55, "Avance": 27}
    assert lab["parts"].Total.quantile([1 / 3, 2 / 3]).round(0).tolist() == list(paymodels.LEVEL_LIMITS)     # lab 2: "Seuils : [842.0, 1497.0]"
    d = lab["days"]
    assert (int(d.Nb_paiements.min()), int(d.Nb_paiements.max())) == paymodels.DAY_SEEN["payments"]
    assert (round(d.Total.min(), 2), round(d.Total.max(), 2)) == paymodels.DAY_SEEN["total"]


def _slots(lab):
    """Lab 1's table, built here the way the notebook does, to compare with what the website computes."""
    s = lab["serie"]
    df = pd.DataFrame({"Debut": s.index, "Nb": s.values})
    df["Tranche_horaire"], df["Jour"], df["Mois"], df["Jour_du_mois"] = df.Debut.dt.hour, df.Debut.dt.dayofweek, df.Debut.dt.month, df.Debut.dt.day
    back = lambda n: s.reindex(df.Debut - pd.Timedelta(days=n)).values
    df["Hier"], df["Sem_derniere"] = back(1), back(7)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df["Moy_4_sem"] = np.nanmean([back(7 * k) for k in range(1, 5)], axis=0)
    return df


def test_busy_slot_model_scores_what_its_notebook_says(lab):
    df = _slots(lab)
    hist = ["Hier", "Sem_derniere", "Moy_4_sem"]
    assert df[hist].isnull().sum().tolist() == [216, 78, 36]                                        # lab 1, cell 13
    assert {c: float(df[c].median()) for c in hist} == paymodels.SLOT_MEDIANS                       # lab 1, cell 14
    assert float(df.Nb.median()) == paymodels.BUSY_ABOVE
    for c in hist:
        df[c] = df[c].fillna(paymodels.SLOT_MEDIANS[c])
    df["charge"] = (df.Nb > paymodels.BUSY_ABOVE).astype(int)
    assert df.charge.value_counts().to_dict() == {0: 557, 1: 499}                                   # lab 1, cell 16
    cols = ["Tranche_horaire", "Jour", "Mois", "Jour_du_mois", *hist]
    _, test = train_test_split(df, test_size=0.2, stratify=df.charge, random_state=42)              # lab 1, cell 23
    pred = paymodels.pipe("busy_slot").predict(test[cols])
    got = {"accuracy": accuracy_score(test.charge, pred), "recall": recall_score(test.charge, pred), "f1": f1_score(test.charge, pred)}
    assert len(test) == 212 and {k: round(v, 3) for k, v in got.items()} == registry.describe("busy_slot")["metrics"]


def test_the_website_feeds_the_busy_slot_model_the_notebook_rows(lab, monkeypatch):
    """For every slot of a sample, the inputs built by features() are the notebook's row, and the answer is the pipeline's."""
    monkeypatch.setattr(paymodels, "tables", lambda: lab)
    df = _slots(lab)
    for c, m in paymodels.SLOT_MEDIANS.items():
        df[c] = df[c].fillna(m)
    p = paymodels.pipe("busy_slot")
    for r in df.sample(40, random_state=1).itertuples():
        rec = f"{r.Debut:%Y-%m-%d}|{r.Tranche_horaire}"
        got = {f["name"]: f["value"] for f in features.features("busy_slot", rec)["features"]}
        want = {c: getattr(r, c) for c in got}
        assert got == pytest.approx(want), rec
        res = features.run("busy_slot", rec, {})
        row = pd.DataFrame([want])[list(p.named_steps["encoder"].feature_names_in_)]
        assert res["details"]["class_number"] == int(p.predict(row)[0]) and res["confidence"] == pytest.approx(p.predict_proba(row)[0].max())
        assert res["context"]["actual_payments"] == r.Nb and str(r.Nb) in res["fact"]["en"] and not res["simulation"]


def test_collection_level_and_daily_models_score_what_their_notebooks_say(lab):
    parts = lab["parts"].reset_index()
    parts["Jour"], parts["Mois"] = parts.Day.dt.dayofweek, parts.Day.dt.month
    parts["Niveau"] = pd.qcut(parts.Total, 3, labels=[0, 1, 2]).astype(int)                           # lab 2, cell 11
    cols = ["Nb_paiements", "Part_anonymes", "Part_mode_connu", "Jour", "Mois", "Partie"]
    _, test = train_test_split(parts, test_size=0.3, stratify=parts.Niveau, random_state=42)          # lab 2, cell 13
    p = paymodels.pipe("collection_level")
    got = {"accuracy": round(accuracy_score(test.Niveau, p.predict(test[cols])), 3), "auc": round(roc_auc_score(test.Niveau, p.predict_proba(test[cols]), multi_class="ovr"), 3)}
    assert len(test) == 149 and got == registry.describe("collection_level")["metrics"]

    days = lab["days"].reset_index()
    days["Jour"], days["Mois"] = days.Day.dt.dayofweek, days.Day.dt.month
    train, test = train_test_split(days, test_size=0.2, random_state=42)                              # lab 3, cell 70
    p, cols = paymodels.pipe("daily_collections"), cols[:5]
    assert len(train) == 140 and round(r2_score(train.Total, p.predict(train[cols])), 4) == 0.9687    # lab 3, cell 102
    got = {"r2": round(r2_score(test.Total, p.predict(test[cols])), 4), "mae": round(mean_absolute_error(test.Total, p.predict(test[cols])), 2)}
    assert got == registry.describe("daily_collections")["metrics"]


def test_payment_type_model_gives_the_groups_of_its_notebook(lab):
    pay, p = lab["payments"].sort_values("Id"), paymodels.pipe("payment_type")
    X = pd.DataFrame({"Amount": pay.Amount.clip(upper=paymodels.cap()), "Type_piece": pay.Type_piece, "PaymentMode_Id": pay.PaymentMode_Id})
    groups = p.predict(X)
    assert np.bincount(groups).tolist() == [paymodels.GROUPS[g][2] for g in range(4)] == [7348, 443, 354, 2253]      # lab 4, cell 79
    assert (groups == p.named_steps["modele"].labels_).all()                    # the very labels stored in the model at training time
    assert X.Amount.groupby(groups).mean().round(2).tolist() == [paymodels.GROUPS[g][1] for g in range(4)]            # lab 4, cell 81
    # the names given to the groups say what their centres are: method not recorded (0 and 3), cash (1), card / cheque / credit (2)
    names = list(p.named_steps["scaler"].feature_names_in_)
    centre = lambda g, col: p.named_steps["modele"].cluster_centers_[g][names.index(col)]
    assert centre(0, "PaymentMode_Id_0") > .99 and centre(3, "PaymentMode_Id_0") > .99 and centre(0, "Amount") < centre(3, "Amount")
    assert centre(1, "PaymentMode_Id_11") > .99 and centre(2, "PaymentMode_Id_5") + centre(2, "PaymentMode_Id_1") + centre(2, "PaymentMode_Id_7") > .99


def test_the_website_answers_like_the_pipelines_on_real_records(lab, monkeypatch):
    monkeypatch.setattr(paymodels, "tables", lambda: lab)
    day = features.run("daily_collections", "2024-09-30", {})
    assert day["inputs"]["Nb_paiements"] == 94 and day["context"]["actual_total_as_the_lab_counts"] == pytest.approx(6120.082875)
    want = paymodels.pipe("daily_collections").predict(pd.DataFrame([day["inputs"]])[["Nb_paiements", "Part_anonymes", "Part_mode_connu", "Jour", "Mois"]])[0]
    assert day["prediction"] == pytest.approx(want) and "6,120.083" in day["fact"]["en"] and "7,226.310" in day["fact"]["en"]

    part = features.run("collection_level", "2024-09-30|1", {})
    assert part["inputs"] == pytest.approx({"Nb_paiements": 42, "Part_anonymes": 1.0, "Part_mode_connu": 0.904762, "Jour": 0, "Mois": 9, "Partie": 1}, abs=1e-6)
    assert part["prediction"] == "Fort" and part["context"]["actual_level"]["fr"] == "Fort" and "agrees" in part["fact"]["en"]
    assert [x["label"] for x in part["probabilities"]] == ["Fort", "Moyen", "Faible"] and sum(x["p"] for x in part["probabilities"]) == pytest.approx(1)

    pay = features.run("payment_type", "1", {})                                  # lab 4: first row, 42.38, counter sale, method 5 (card)
    assert pay["inputs"] == {"Amount": 42.38, "Type_piece": "Vente Comptoir", "PaymentMode_Id": 5}
    assert pay["details"]["cluster"] == 2 and pay["prediction"] == paymodels.GROUPS[2][0]["fr"] and sum(g["current"] for g in pay["details"]["groups"]) == 1
    big = lab["payments"][lab["payments"].Amount > 1000].iloc[0]
    res = features.run("payment_type", str(int(big.Id)), {})
    assert res["details"]["capped"] and res["details"]["amount_given_to_model"] == pytest.approx(paymodels.cap()) and res["notes"]


def test_nothing_is_guessed_when_sql_server_has_no_value(lab, monkeypatch):
    monkeypatch.setattr(paymodels, "tables", lambda: lab)
    nxt = lab["next_day"]
    assert nxt == pd.Timestamp("2025-05-01")                                     # the day after the last payments of the window
    # a coming day: the inputs that describe its payments do not exist, so they are asked for, with a suggestion the user may refuse
    got = features.features("daily_collections", "2025-05-01")
    assert got["missing"] == ["Nb_paiements", "Part_anonymes", "Part_mode_connu"] and got["context"]["forecast"]
    assert all(f["value"] is None and "your data" in f["suggestion"]["from"]["en"].lower() for f in got["features"] if f["name"] in got["missing"])
    with pytest.raises(registry.ModelError) as e:
        features.run("daily_collections", "2025-05-01", {})
    assert e.value.fields == got["missing"]
    sim = features.run("daily_collections", "2025-05-01", {"Nb_paiements": "70", "Part_anonymes": "0,85", "Part_mode_connu": 0.05})
    assert sim["simulation"] and sim["fact"] is None and "simulation" in sim["explanation"]["en"] and sim["sources"]["Nb_paiements"] == "user"
    # changing a value read from SQL Server is a simulation too, and is no longer compared with the real day
    edited = features.run("collection_level", "2024-09-30|1", {"Nb_paiements": 10})
    assert edited["sources"]["Nb_paiements"] == "edited" and edited["simulation"] and edited["fact"] is None and edited["prediction"] == "Faible"
    # the slot model can run for the coming day, from the slots SQL Server already holds
    slot = features.features("busy_slot", "2025-05-01|12")
    assert not slot["missing"] and slot["context"]["forecast"] and slot["context"]["actual_payments"] is None
    assert features.run("busy_slot", "2025-05-01|12", {})["fact"] is None
    # a closed earlier day: the lab's rule (training median), shown as a rule and not as a SQL Server value
    first = {f["name"]: (f["value"], f["source"]) for f in features.features("busy_slot", "2024-09-30|8")["features"]}
    assert first["Hier"] == (10.0, "rule") and first["Sem_derniere"] == (8.0, "rule") and first["Moy_4_sem"] == (9.125, "rule")
    for bad in ("2025-06-10|12", "2025-04-27|12", "2025-04-29|9", "nonsense"):   # a far day, a Sunday, a slot that does not exist
        with pytest.raises(registry.ModelError):
            features.features("busy_slot", bad)


def test_the_models_refuse_what_they_never_saw(lab, monkeypatch):
    monkeypatch.setattr(paymodels, "tables", lambda: lab)
    ok = {"Amount": 20, "Type_piece": "Vente Comptoir", "PaymentMode_Id": 11}
    assert registry.predict("payment_type", ok)["details"]["cluster"] == 1
    for change, field in (({"PaymentMode_Id": 3}, "PaymentMode_Id"), ({"Type_piece": "Autre chose"}, "Type_piece"), ({"Amount": "abc"}, "Amount"), ({"Amount": None}, "Amount")):
        with pytest.raises(registry.ModelError) as e:
            registry.predict("payment_type", {**ok, **change})
        assert e.value.fields == [field]
    with pytest.raises(registry.ModelError) as e:                                # a Sunday
        registry.predict("busy_slot", {"Tranche_horaire": 12, "Jour": 6, "Mois": 5, "Jour_du_mois": 4, "Hier": 3, "Sem_derniere": 3, "Moy_4_sem": 3})
    assert e.value.fields == ["Jour"]
    with pytest.raises(registry.ModelError):
        registry.predict("collection_level", {"Nb_paiements": 20, "Part_anonymes": 1.4, "Part_mode_connu": 0, "Jour": 1, "Mois": 3, "Partie": 1})
    far = registry.predict("daily_collections", {"Nb_paiements": 400, "Part_anonymes": 0.9, "Part_mode_connu": 0.1, "Jour": 1, "Mois": 3})
    assert far["outside_training_range"] and far["notes"]
    supplier = next(iter(lab["suppliers"]))
    with pytest.raises(registry.ModelError) as e:
        features.features("payment_type", str(supplier))
    assert "supplier" in e.value.message["en"]


def test_payment_models_through_the_website(client):
    pages = {"payments": ["busy_slot", "payment_type"], "cash": ["collection_level", "daily_collections"]}
    for page, keys in pages.items():
        models = client.get(f"/api/ml/models?page={page}").json()
        assert sorted(m["key"] for m in models if m["status"] == "ready") == keys
        assert any(m["status"] == "reserved" for m in models)                    # a place stays kept for the next model of the page
        for m in models:
            if m["status"] == "ready":
                assert m["caution"]["en"] and m["caution"]["fr"] and m["metrics"] and m["notebook"].endswith(".ipynb")
    days = client.post("/api/ml/busy_slot/records", json={}).json()
    assert days["level"] == "day" and days["items"][0]["meta"].get("forecast")
    day = days["items"][1]["id"]
    slots = client.post("/api/ml/busy_slot/records", json={"parent": day}).json()
    assert [s["id"] for s in slots["items"]] == [f"{day}|{h}" for h in (8, 10, 12, 14, 16, 18)]
    res = client.post("/api/ml/busy_slot/predict", json={"record": slots["items"][2]["id"], "values": {}}).json()
    assert res["prediction"] in ("Calme", "Chargée") and 0.5 < res["confidence"] <= 1 and res["fact"]["fr"] and res["explanation"]["fr"]
    found = client.post("/api/ml/payment_type/records", json={"search": "VC0002/24"}).json()
    assert found["items"] and found["items"][0]["label"] == "Vente Comptoir N° VC0002/24"
    res = client.post("/api/ml/payment_type/predict", json={"record": found["items"][0]["id"], "values": {}}).json()
    assert res["view"] == "group" and len(res["details"]["groups"]) == 4
    r = client.post("/api/ml/daily_collections/predict", json={"record": days["items"][0]["id"], "values": {}})
    assert r.status_code == 422 and r.json()["fields"] == ["Nb_paiements", "Part_anonymes", "Part_mode_connu"]
