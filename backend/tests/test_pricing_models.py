"""The three product-pricing models delivered by Ines: used as delivered, with inputs read from SQL Server."""
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from app.ml import features, pricing, registry, xgb_compat

KEYS = ["price_reco", "profitability", "margin_segment"]


def test_the_documented_examples_come_out_the_same():
    """Her README gives two worked examples; the website must return exactly those results."""
    out = registry.predict("price_reco", {"cout_achat_ht": 24.99, "famille": "COMPLEMENTS ALIMENTAIRES", "marque": "INCONNU", "tva": 19, "prix_actuel_ht": 36.24})
    assert out["raw"] == {"prix_predit": 34.597, "prix_recommande": 34.597, "ecart_pct": -4.54, "decision": "Garder", "type_elasticite": "inconnue", "avertissements": []}
    assert out["prediction"] == 34.597 and out["details"]["decision"] == "Garder"
    assert registry.predict("margin_segment", {"prix_achat_ht": 60, "prix_vente_ht": 84})["raw"]["niveau"] == "Marge moyenne"


def test_the_website_runs_her_own_code_and_files_untouched():
    e = pricing.engine()
    assert e.__file__.endswith("predict.py") and {"recommander_prix", "predire_rentabilite", "segmenter_marge"} <= set(dir(e))
    assert e.META["versions"]["scikit-learn"] == __import__("sklearn").__version__      # same library version as the one that saved the models
    assert e.META["versions"]["xgboost"] == __import__("xgboost").__version__
    # fingerprints of the files as they came out of her zip: nothing was edited
    files = [pricing.DIR / "predict.py", *sorted((pricing.DIR / "modeles").glob("*.joblib"))]
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in files} == {
        "predict.py": "baa5cfcad83b5f0e", "classification_rentabilite.joblib": "86800c90b9bec3d2",
        "clustering_marge.joblib": "1cb49ceb030cc781", "regression_prix.joblib": "1e6a5e9276509ccf"}


def test_the_tree_model_answers_exactly_what_its_saved_trees_say():
    """The XGBoost file was saved on another system: only its trees are loaded. Check them one by one, by hand, against XGBoost's answer."""
    e = pricing.engine()
    clf = e._classification
    raw = (pricing.DIR / "modeles" / "classification_rentabilite.joblib").read_bytes()
    k = raw.find(b"bytearray")
    n = int.from_bytes(raw[k + 13:k + 17], "little")
    doc, _ = xgb_compat.read(xgb_compat.model_part(raw[k + 17:k + 17 + n]))
    gb = doc["learner"]["gradient_booster"]["model"]
    base = np.array(json.loads(doc["learner"]["learner_model_param"]["base_score"]), dtype=float)
    assert len(gb["trees"]) == 450 == clf[-1].n_estimators * 3 and clf[-1].get_booster().num_boosted_rounds() == 150

    def by_hand(x):
        margin = base.copy()
        for tree, cls in zip(gb["trees"], gb["tree_info"]):
            i = 0
            while tree["left_children"][i] != -1:
                left = np.float32(x[tree["split_indices"][i]]) < tree["split_conditions"][i]
                i = tree["left_children"][i] if left else tree["right_children"][i]
            margin[cls] += tree["split_conditions"][i]
        p = np.exp(margin - margin.max())
        return p / p.sum()

    rows = [(7, "ELMEX DENTIFRICE", 14.364, 10.64, 19), (4157, "RIVADERM MOUSSE", 34.25, 20.0, 19), (120, "NATULYN SOUPE", 3.99, 3.9, 7), (8000, "ZZZ", 120.0, 50.0, 19), (2500, "AVENE CICALFATE", 22.5, 21.9, 19)]
    for pid, lib, price, cost, tva in rows:
        X = pd.DataFrame([{"prix_catalogue_ht": price, "cout_achat_ht": cost, "marge_theorique_pct": round((price - cost) / cost * 100, 2), "tva": tva,
                           "Product_Id": pid, "mot1_libelle": lib.split()[0].upper()}])[e.META["classification"]["colonnes"]]
        assert clf.predict_proba(X)[0] == pytest.approx(by_hand(clf[0].transform(X)[0]), abs=1e-5)


def test_price_and_segment_inputs_all_come_from_sql_server(model):
    product = features.records("price_reco", "PEDIAKID BEBE GAZ")["items"][0]
    feats = features.features("price_reco", product["id"])
    by = {f["name"]: f for f in feats["features"]}
    assert all(f["source"] == "sql" for n, f in by.items() if n != "elasticite") and by["elasticite"]["source"] == "optional"
    res = features.run("price_reco", product["id"], None)          # the optional input stays empty: the model runs
    assert res["raw"]["type_elasticite"] == "inconnue" and res["raw"]["decision"] in ("Augmenter", "Baisser", "Garder")
    assert res["details"]["current_price"] == by["prix_actuel_ht"]["value"] and res["explanation"]["en"] and res["explanation"]["fr"]
    seg = features.run("margin_segment", product["id"], None)
    assert all(s == "sql" for s in seg["sources"].values()) and seg["prediction"] in registry.describe("margin_segment")["classes"]
    assert seg["details"]["gross_margin"] == pytest.approx(by["prix_actuel_ht"]["value"] - by["cout_achat_ht"]["value"], abs=1e-3)


def test_profitability_from_live_sql_server(client):
    product = features.records("profitability", "ELMEX DENTIFRICE SENSITIVE PRO")["items"][0]
    feats = {f["name"]: f for f in features.features("profitability", product["id"])["features"]}
    assert feats["product_id"]["value"] == 7 and feats["prix_catalogue_ht"]["editable"] and feats["prix_catalogue_ht"]["note"]["en"].startswith("From SQL Server")
    r = client.post("/api/ml/profitability/predict", json={"record": product["id"], "values": {}})
    assert r.status_code == 200
    body = r.json()
    assert body["prediction"] in ("Perte", "Faible", "Rentable") and abs(sum(p["p"] for p in body["probabilities"]) - 1) < 0.01
    assert body["action"]["fr"] and body["algorithm"] == "XGBoost" and body["metrics"]["accuracy"] == 0.777
    # the user corrects a value read from SQL Server: it is used, and marked as edited
    r = client.post("/api/ml/profitability/predict", json={"record": product["id"], "values": {"prix_catalogue_ht": "20"}})
    assert r.status_code == 200 and r.json()["sources"]["prix_catalogue_ht"] == "edited" and r.json()["inputs"]["prix_catalogue_ht"] == 20


def test_nothing_is_guessed_and_the_models_warnings_are_shown(client):
    r = client.post("/api/ml/margin_segment/predict", json={"values": {"prix_achat_ht": "10"}})
    assert r.status_code == 422 and r.json()["fields"] == ["prix_vente_ht"]                      # a missing input is refused
    r = client.post("/api/ml/margin_segment/predict", json={"values": {"prix_achat_ht": "-5", "prix_vente_ht": "10"}})
    assert r.status_code == 422                                                                  # the model's own refusal is passed on
    out = registry.predict("price_reco", {"cout_achat_ht": 10, "famille": "FAMILLE JAMAIS VUE", "marque": "INCONNU", "tva": 13})
    assert len(out["notes"]) == 2 and out["details"]["decision"] is None                         # unknown family + unseen VAT rate: both warnings kept
    out = registry.predict("profitability", {"product_id": 250000, "libelle": "ZZZQ TEST", "prix_catalogue_ht": 10, "cout_achat_ht": 8, "tva": 19})
    assert any("100000" in n["fr"] for n in out["notes"]) and not out["details"]["range_known"]


def test_pricing_page_lists_the_three_models_and_keeps_a_free_place(client):
    models = client.get("/api/ml/models?page=pricing").json()
    assert [m["key"] for m in models if m["status"] == "ready"] == KEYS and sum(m["status"] == "reserved" for m in models) == 1
    for m in models[:3]:
        assert m["metrics"] and m["n_train"] > 0 and m["caution"]["en"] and m["caution"]["fr"]
