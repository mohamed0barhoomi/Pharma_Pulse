"""Create the model files from the ORIGINAL notebooks, without changing their code.

The notebooks never saved a model. This script reads each .ipynb, runs its code cells
verbatim (no edit, no re-tuning) up to the chosen model, and saves the fitted objects.

Skipped cells only draw charts or print tables; none of them changes the data or the model.
The only instrumentation is a LabelEncoder that remembers the classes of each column, because
the notebooks reuse one `le` object for every column and would otherwise lose them.

Run with the notebooks' own environment:
  python tools/build_models_from_notebooks.py <notebook folder> <output folder>
"""
import datetime as dt
import hashlib
import json
import os
import sys
import warnings

import joblib
import matplotlib

matplotlib.use("Agg")
import numpy as np
import sklearn
from sklearn import preprocessing

warnings.filterwarnings("ignore")
src, out = map(os.path.abspath, sys.argv[1:3])
os.makedirs(out, exist_ok=True)
os.chdir(src)

ENCODED = []
_Original = preprocessing.LabelEncoder


class RecordingLabelEncoder(_Original):
    def fit_transform(self, y):
        res = super().fit_transform(y)
        ENCODED.append((getattr(y, "name", None), self.classes_.copy()))
        return res


preprocessing.LabelEncoder = RecordingLabelEncoder

JOBS = {
    "category": dict(
        nb="classification_fourniseur.ipynb", model="GB", raw="produits_par_fournisseur.csv",
        # imports, data prep, split, GB training, GB scores
        cells=[0, 1, 5, 7, 9, 10, 11, 14, 25, 47, 48], drop_import="from lazypredict"),
    "payment_days": dict(
        nb="regression_fourniseur.ipynb", model="Lr_model", raw="merged_fournisseurs.csv",
        cells=[0, 1, 3, 4, 6, 7, 9, 19, 20, 22], drop_import=None),
}

for key, job in JOBS.items():
    ENCODED.clear()
    raw_nb = open(job["nb"], "rb").read()
    cells = json.loads(raw_nb)["cells"]
    ns = {}
    for i in job["cells"]:
        code = "".join(cells[i]["source"])
        if job["drop_import"]:  # LazyClassifier is only used for a comparison table
            code = "\n".join(l for l in code.splitlines() if not l.startswith(job["drop_import"]))
        exec(compile(code, f"{job['nb']}[cell {i}]", "exec"), ns)
    model, x_test, y_test = ns[job["model"]], ns["x_test"], ns["y_test"]
    metrics = ({"accuracy": ns["acc_GB"], "f1_macro": ns["f1_GB"], "precision_macro": ns["prec_GB"], "recall_macro": ns["rec_GB"]}
               if key == "category" else
               {"r2": ns["r2_l"], "mae": ns["mae_l"], "rmse": ns["rmse_l"]})
    features = list(ns["fut"].columns)
    joblib.dump(model, os.path.join(out, key + ".joblib"))
    joblib.dump({c: v for c, v in ENCODED if c in features}, os.path.join(out, key + ".enc.joblib"))
    meta = dict(key=key, notebook=job["nb"], notebook_sha256=hashlib.sha256(raw_nb).hexdigest(),
                training_file=job["raw"], algorithm=type(model).__name__, features=features,
                encoded=[c for c, _ in ENCODED if c in features], n_train=len(ns["x_train"]), n_test=len(x_test),
                metrics={k: float(v) for k, v in metrics.items()},
                target_min=None if key == "category" else float(ns["targ"].min()),
                target_max=None if key == "category" else float(ns["targ"].max()),
                classes=[str(c) for c in getattr(model, "classes_", [])], sklearn=sklearn.__version__,
                built=dt.datetime.now().isoformat(timespec="seconds"),
                sample_input=x_test.iloc[:5].astype(float).values.tolist(),
                sample_output=[p if isinstance(p, str) else float(p) for p in model.predict(x_test.iloc[:5]).tolist()])
    if key == "payment_days":  # values that exist only in the training file, kept as labelled suggestions
        import pandas as pd
        raw = pd.read_csv(job["raw"]).drop_duplicates("company_code")
        meta["supplier_file_values"] = {r.company_code: {"supplier_postal_code": None if pd.isna(r.supplier_postal_code) else float(r.supplier_postal_code),
                                                         "supplier_balance": None if pd.isna(r.supplier_balance) else float(r.supplier_balance)}
                                        for r in raw.itertuples()}
    json.dump(meta, open(os.path.join(out, key + ".json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(key, meta["algorithm"], meta["metrics"], len(features), "features", meta["encoded"])
