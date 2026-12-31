"""The two delivered models: the website must give exactly what the notebook's model gives, and never guess an input."""
import json

import numpy as np
import pytest

from app.config import settings
from app.ml import features, registry


@pytest.mark.parametrize("key", ["category", "payment_days"])
def test_model_reproduces_the_notebook_output(key):
    """Each model file was saved with real rows of the notebook's test set and the answers the notebook's model gave."""
    man = json.loads((settings.models_dir / f"{key}.json").read_text(encoding="utf-8"))
    model = registry.load(key)["model"]
    assert type(model).__name__ == man["algorithm"] and len(man["sample_input"][0]) == len(man["features"])
    out = model.predict(np.array(man["sample_input"], dtype=float))
    if man["classes"]:
        assert [man["classes"][int(i)] if not isinstance(i, str) else i for i in out] == [man["classes"][int(i)] if not isinstance(i, str) else i for i in man["sample_output"]]
    else:
        assert list(out) == pytest.approx(man["sample_output"], rel=1e-9, abs=1e-9)
    assert list(man["features"]) == [f["name"] for f in registry.describe(key)["features"]]  # same inputs, same order


def test_older_models_still_say_what_they_stored(model):
    """These two files were saved with scikit-learn 1.8 and are opened with 1.9. Recompute their answers by hand, straight from the
    numbers stored in the files (trees, coefficients), on real purchase lines and on the notebook's rows: the library must agree."""
    gb = registry.load("category")["model"]
    man = json.loads((settings.models_dir / "category.json").read_text(encoding="utf-8"))
    rng = np.random.RandomState(0)
    base = np.array(man["sample_input"], dtype=float)
    rows = np.vstack([base] + [base[rng.randint(len(base), size=60)] * rng.uniform(0.2, 3.0, size=(60, base.shape[1])) for _ in range(5)])
    raw = np.tile(np.log(gb.init_.class_prior_), (len(rows), 1))
    for stage in gb.estimators_:
        for k, est in enumerate(stage):
            t = est.tree_
            for r, x in enumerate(rows):
                i = 0
                while t.children_left[i] != -1:
                    i = t.children_left[i] if np.float32(x[t.feature[i]]) <= t.threshold[i] else t.children_right[i]
                raw[r, k] += gb.learning_rate * t.value[i, 0, 0]
    by_hand = np.exp(raw - raw.max(axis=1, keepdims=True))
    by_hand /= by_hand.sum(axis=1, keepdims=True)
    assert gb.predict_proba(rows) == pytest.approx(by_hand, abs=1e-9)
    lin = registry.load("payment_days")["model"]
    man = json.loads((settings.models_dir / "payment_days.json").read_text(encoding="utf-8"))
    X = np.array(man["sample_input"], dtype=float)
    assert lin.predict(X) == pytest.approx(X @ lin.coef_ + lin.intercept_, rel=1e-12)


def test_model_refuses_a_missing_input():
    supplier = features.records("category")["items"][0]
    line = features.records("category", parent=supplier["id"])["items"][0]
    values = {f["name"]: f["value"] for f in features.features("category", line["id"])["features"]}
    registry.predict("category", values)                     # complete inputs: fine
    dropped = next(iter(values))
    values.pop(dropped)
    with pytest.raises(registry.ModelError) as err:
        registry.predict("category", values)                 # one input missing: refused, never guessed
    assert dropped in err.value.fields


def test_category_prediction_from_live_sql_server(model):
    supplier = features.records("category")["items"][0]
    line = features.records("category", parent=supplier["id"])["items"][0]
    feats = features.features("category", line["id"])
    assert all(f["source"] == "sql" for f in feats["features"])          # every input comes from SQL Server
    res = features.run("category", line["id"], None)
    classes = json.loads((settings.models_dir / "category.json").read_text(encoding="utf-8"))["classes"]
    assert res["prediction"] in classes and 0 < res["confidence"] <= 1
    assert abs(sum(p["p"] for p in res["probabilities"]) - 1) < 1e-6
    assert res["explanation"]["en"] and res["explanation"]["fr"]


def test_payment_days_asks_for_what_sql_server_does_not_have(client):
    paid = next(i for i in features.records("payment_days", limit=200)["items"] if i["meta"]["paid"])
    feats = features.features("payment_days", paid["id"])
    missing = {f["name"] for f in feats["features"] if f["source"] == "missing"}
    assert missing == {"supplier_postal_code", "supplier_balance"}
    # no silent default: the API refuses to predict until the user provides them
    r = client.post("/api/ml/payment_days/predict", json={"record": paid["id"], "values": {}})
    assert r.status_code == 422 and set(r.json()["fields"]) == missing
    r = client.post("/api/ml/payment_days/predict", json={"record": paid["id"], "values": {"supplier_postal_code": "75003", "supplier_balance": "0"}})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["prediction"], float) and body["algorithm"] == "LinearRegression"
    assert body["context"]["actual_days"] is not None        # the real delay is shown next to the prediction


def test_unpaid_invoice_also_needs_the_payment_date():
    unpaid = next(i for i in features.records("payment_days", limit=200)["items"] if not i["meta"]["paid"])
    missing = {f["name"] for f in features.features("payment_days", unpaid["id"])["features"] if f["source"] == "missing"}
    assert "first_payment_date" in missing


def test_every_page_keeps_a_place_for_future_models(client):
    for page in ("overview", "sales", "payments", "suppliers", "pricing", "cash", "customers", "stock"):
        models = client.get(f"/api/ml/models?page={page}").json()
        assert any(m["status"] != "ready" for m in models), page
        for m in models:
            if m["status"] != "ready":
                assert "prediction" not in m and "metrics" not in m      # a reserved place shows no number at all
    ready = [m["key"] for m in client.get("/api/ml/models?page=suppliers").json() if m["status"] == "ready"]
    assert sorted(ready) == ["category", "payment_days"]
