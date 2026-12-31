"""The three customer late-payment models (zip "Projet_ML_Parapharmacie"), used exactly as delivered, as a SIMULATOR.

The lab trained three XGBoost pipelines on the same 18 columns of parapharmacie_paiements_2_dd.csv (632 invoices to pharmacies,
clinics, wholesalers...): days late (regression), late or not (binary) and on time / small delay / big delay (3 classes).
The whole delivery is kept in backend/models/clients/livraison.zip. Nothing here re-trains, re-tunes or corrects a model.

your data does not hold these columns (no due date, credit limit, order channel, customer history of delays...), so this module
reads nothing from the database and guesses nothing: the user describes an invoice, and the three saved pipelines answer.
Three cards, one per question; each shows the answer of its own model for the invoice described. tests/test_customer_models.py checks the answers against the examples
delivered with the models.
"""
import math
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd

from ..bi.labels import L, both, num, pct
from ..config import settings
from . import registry, xgb_compat

DIR = settings.models_dir / "clients"
KEYS = ("late_or_not", "days_late", "delay_level")          # one card per question, each runs its own delivered model
WHICH = {"late_or_not": "late", "days_late": "days", "delay_level": "level"}
FILE = {"days": "xgb_regression.joblib", "late": "xgb_binaire.joblib", "level": "xgb_multiclasse.joblib"}
RECORD = "new"                                     # the only "record": an invoice the user describes

SMALL_UNTIL = 15                                   # lab, cell 11: small delay = 1 to 15 days, big delay = more than 15
LATE = {0: L("On time", "À temps"), 1: L("Late", "En retard")}
LEVEL = {0: L("On time", "À temps"), 1: L("Small delay (1 to 15 days)", "Petit retard (1 à 15 jours)"), 2: L("Big delay (more than 15 days)", "Grand retard (plus de 15 jours)")}
# test-set scores (127 invoices, the lab's own split); the tests compute them again from the delivered file and models
METRICS = {"days_late": {"r2": 0.932, "mae": 3.078}, "late_or_not": {"accuracy": 0.874, "f1": 0.871}, "delay_level": {"accuracy": 0.811, "f1_macro": 0.786}}
N_TRAIN, N_TEST = 505, 127
# smallest and largest value of each number in the training file (the tests read them again in the delivered file)
SEEN = {"payment_term_days": (15, 60), "invoice_amount": (172.6, 8309.48), "discount_percent": (0, 10), "customer_tenure_months": (5, 45),
        "credit_limit": (1541.45, 19755.51), "credit_utilization_ratio": (0.11, 1.683), "prev_invoices_count": (0, 31), "prev_late_count": (0, 30),
        "prev_avg_days_late": (0, 46.5), "prev_last_days_late": (0, 50)}
WHOLE = {"payment_term_days", "customer_tenure_months", "prev_invoices_count", "prev_late_count", "prev_last_days_late", "invoice_month", "is_paperless"}
TEXT = ("customer_type", "product_category", "payment_method", "order_channel")
WORDS = {"Cabinet_Medical": L("Medical practice", "Cabinet médical"), "Clinique": L("Clinic", "Clinique"), "Grossiste_Local": L("Local wholesaler", "Grossiste local"),
         "Institut_Beaute": L("Beauty institute", "Institut de beauté"), "Pharmacie": L("Pharmacy", "Pharmacie"),
         "Complements_Alimentaires": L("Food supplements", "Compléments alimentaires"), "Dermocosmetique": L("Dermocosmetics", "Dermocosmétique"),
         "Hygiene_Bebe": L("Baby hygiene", "Hygiène bébé"), "Materiel_Medical": L("Medical equipment", "Matériel médical"), "Soins_Capillaires": L("Hair care", "Soins capillaires"),
         "Carte_Bancaire": L("Bank card", "Carte bancaire"), "Cheque_Differe": L("Post-dated cheque", "Chèque différé"), "Traite": L("Bill of exchange", "Traite"),
         "Virement": L("Bank transfer", "Virement"), "Commercial": L("Sales representative", "Commercial"), "Comptoir": L("Counter", "Comptoir"),
         "Portail_B2B": L("B2B portal", "Portail B2B"), "Telephone": L("Telephone", "Téléphone")}
MONTHS = [L("January", "Janvier"), L("February", "Février"), L("March", "Mars"), L("April", "Avril"), L("May", "Mai"), L("June", "Juin"),
          L("July", "Juillet"), L("August", "Août"), L("September", "Septembre"), L("October", "Octobre"), L("November", "Novembre"), L("December", "Décembre")]
RECENT = {0.0: L("None of the last 3", "Aucune des 3 dernières"), 0.333: L("1 of the last 3", "1 des 3 dernières"),
          0.667: L("2 of the last 3", "2 des 3 dernières"), 1.0: L("All of the last 3", "Les 3 dernières")}
TYPICAL = L("usual value in the invoices the system learned from", "valeur habituelle dans les factures que le système a apprises")


def installed() -> bool:
    return all((DIR / f).exists() for f in FILE.values())


@lru_cache(maxsize=None)
def pipe(which: str):
    """One delivered pipeline (preparation + XGBoost), loaded once and unchanged."""
    xgb_compat.install()          # the files were saved on another system: same trees, see xgb_compat
    return joblib.load(DIR / FILE[which])


def _prep(which: str = "days"):
    return pipe(which).steps[0][1]


def columns() -> tuple:
    """(numbers, texts): the 18 column names, as the delivered pipeline holds them."""
    by = {name: list(cols) for name, _, cols in _prep().transformers_}
    return by["num"], by["cat"]


def categories() -> dict:
    enc = _prep().named_transformers_["cat"].steps[-1][1]
    return {c: [str(v) for v in k] for c, k in zip(columns()[1], enc.categories_)}


def usual() -> dict:
    """The value the delivered pipeline itself uses for an empty cell (median, or most frequent text): offered as a starting value."""
    nums, cats = columns()
    t = _prep().named_transformers_
    out = {c: float(v) for c, v in zip(nums, t["num"].steps[0][1].statistics_)}
    out.update({c: str(v) for c, v in zip(cats, t["cat"].steps[0][1].statistics_)})
    return out


def _choices(name: str) -> list | None:
    if name in TEXT:
        return [{"value": v, "label": WORDS.get(v, L(v.replace("_", " "), v.replace("_", " ")))} for v in categories()[name]]
    if name == "invoice_month":
        return [{"value": str(i + 1), "label": m} for i, m in enumerate(MONTHS)]
    if name == "is_paperless":
        return [{"value": "1", "label": L("Yes", "Oui")}, {"value": "0", "label": L("No", "Non")}]
    if name == "prev_recent3_late_rate":
        return [{"value": f"{v:g}", "label": lab} for v, lab in RECENT.items()]
    return None


# ------------------------------------------------------------------ model card
def describe(key: str) -> dict:
    spec = registry.SPECS[key]
    feats = [{"name": f, "label": lab, "type": kind, "encoded": f in TEXT} for f, (lab, kind) in spec["features"].items()]
    return {"key": key, "page": spec["page"], "task": spec["task"], "view": spec["view"], "title": spec["title"], "summary": spec["summary"], "use": spec["use"],
            "caution": spec.get("caution"), "record": spec["record"], "unit": spec.get("unit"), "algorithm": "XGBoost", "metrics": METRICS[key],
            "classes": [] if key == "days_late" else [(LATE if key == "late_or_not" else LEVEL)[c]["fr"] for c in sorted(LEVEL if key == "delay_level" else LATE)], "features": feats, "n_train": N_TRAIN, "n_test": N_TEST,
            "notebook": "Projet_ML_Parapharmacie/Projet_ML_Parapharmacie.ipynb", "training_file": "parapharmacie_paiements_2_dd.csv",
            "built": {"scikit-learn": pipe(WHICH[key]).__getstate__().get("_sklearn_version")}, "status": "ready"}


def records(key: str, search: str = "", parent: str = "", limit: int = 40) -> dict:
    """There is no record to pick: the invoice is described by the user."""
    return {"level": "simulation", "total": 1, "items": [{"id": RECORD, "label": L("An invoice you describe", "Une facture que vous décrivez"),
                                                         "meta": {"note": L("nothing is read from your data", "rien n'est lu dans vos données")}}]}


def features(key: str, record: str) -> dict:
    """The inputs to type, each with its list of choices and the model's own usual value as a starting point."""
    spec, base, feats = registry.SPECS[key], usual(), []
    for name, (lab, kind) in spec["features"].items():
        v = base[name]
        if name == "prev_recent3_late_rate":
            v = min(RECENT, key=lambda k: abs(k - v))
        shown = v if name in TEXT else int(round(v)) if name in WHOLE else round(float(v), 3)
        lo_hi = SEEN.get(name)
        note = L(f"The system has seen values from {lo_hi[0]:g} to {lo_hi[1]:g}.", f"Le système a vu des valeurs de {lo_hi[0]:g} à {lo_hi[1]:g}.") if lo_hi else None
        f = {"name": name, "label": lab, "type": kind, "value": None, "source": "missing", "note": note,
             "suggestion": {"value": f"{shown:g}" if isinstance(shown, float) else str(shown), "from": TYPICAL}}
        if _choices(name):
            f["choices"] = _choices(name)
        feats.append(f)
    return {"key": key, "record": RECORD, "features": feats, "missing": [f["name"] for f in feats], "context": {"simulation": True, "source": "typed by the user, not SQL Server"},
            "data_version": 0}


# ------------------------------------------------------------------ prediction
def _number(name, value, whole=False, low=None, high=None):
    try:
        v = float(str(value).replace(",", ".").replace("\u202f", "").replace(" ", ""))
    except ValueError:
        raise registry.ModelError(L(f"{name}: not a number", f"{name} : nombre invalide"), [name])
    if not math.isfinite(v) or (whole and not v.is_integer()) or (low is not None and v < low) or (high is not None and v > high):
        span = "" if low is None else f" ({low:g} – {high:g})" if high is not None else f" (≥ {low:g})"
        raise registry.ModelError(L(f"{name}: value not allowed{span}", f"{name} : valeur non permise{span}"), [name])
    return int(v) if whole else v


def predict(key: str, values: dict) -> dict:
    """Gives the three saved pipelines one row with exactly the 18 columns they were trained on, and returns what they answer."""
    if key not in KEYS or not installed():
        raise registry.ModelError(L("This forecast is not available yet.", "Cette prévision n'est pas encore disponible."))
    spec = registry.SPECS[key]
    missing = [f for f in spec["features"] if values.get(f) is None or str(values.get(f)).strip() == ""]
    if missing:
        raise registry.ModelError(L("Missing information: " + ", ".join(missing), "Informations manquantes : " + ", ".join(missing)), missing)
    cats, used, notes = categories(), {}, []
    for f in spec["features"]:
        if f in TEXT:
            used[f] = str(values[f]).strip()
            if used[f] not in cats[f]:
                raise registry.ModelError(L(f"{f}: the system only knows {', '.join(cats[f])}.", f"{f} : le système ne connaît que {', '.join(cats[f])}."), [f])
        elif f == "invoice_month":
            used[f] = _number(f, values[f], whole=True, low=1, high=12)
        elif f == "is_paperless":
            used[f] = _number(f, values[f], whole=True, low=0, high=1)
        elif f == "prev_recent3_late_rate":
            used[f] = _number(f, values[f], low=0, high=1)
        else:
            used[f] = _number(f, values[f], whole=f in WHOLE, low=0)
    if used["prev_late_count"] > used["prev_invoices_count"]:
        raise registry.ModelError(L("Earlier late invoices cannot be more than earlier invoices.", "Les factures précédentes en retard ne peuvent pas dépasser les factures précédentes."),
                                  ["prev_late_count"])
    # the share of earlier invoices paid late is, in the training file, exactly late / invoices (0 when there is no earlier invoice)
    row = dict(used, prev_late_rate=round(used["prev_late_count"] / used["prev_invoices_count"], 3) if used["prev_invoices_count"] else 0.0)
    nums, texts = columns()
    X = pd.DataFrame([row])[nums + texts]

    outside = [f for f, (lo, hi) in SEEN.items() if not lo <= used[f] <= hi]
    if outside:
        labels = lambda g: ", ".join(spec["features"][f][0][g] for f in outside)
        notes.append(L(f"Outside what the system has seen before: {labels('en')}. The answer is less reliable.",
                       f"En dehors de ce que le système a déjà vu : {labels('fr')}. La réponse est moins fiable."))

    days_raw = float(pipe("days").predict(X)[0])
    p_late = float(pipe("late").predict_proba(X)[0][list(pipe("late").classes_).index(1)])
    late = int(pipe("late").predict(X)[0])
    lv = pipe("level")
    proba = lv.predict_proba(X)[0]
    where = {int(c): i for i, c in enumerate(lv.classes_)}
    level = int(lv.predict(X)[0])
    days = max(0.0, round(days_raw, 1))                                    # the lab reads a negative answer as "no delay"
    if (late == 0) != (level == 0):
        notes.append(L("The forecasts of the three cards do not fully agree on this invoice (one says on time, another says late): treat it as a borderline case.",
                       "Les prévisions des trois cartes ne sont pas tout à fait d'accord sur cette facture (l'une dit à temps, l'autre en retard) : c'est un cas limite."))
    if key == "days_late":
        own = {"prediction": days}
    elif key == "late_or_not":
        own = {"prediction": LATE[late]["fr"], "prediction_label": LATE[late], "confidence": p_late if late else 1 - p_late,
               "probabilities": [{"label": LATE[c]["fr"], "label_en": LATE[c]["en"], "p": p_late if c else 1 - p_late} for c in (0, 1)]}
    else:
        own = {"prediction": LEVEL[level]["fr"], "prediction_label": LEVEL[level], "confidence": float(proba[where[level]]),
               "probabilities": [{"label": LEVEL[c]["fr"], "label_en": LEVEL[c]["en"], "p": float(proba[where[c]])} for c in sorted(where)]}
    return {"key": key, "task": spec["task"], "view": spec["view"], "inputs": row, "warnings": [], "notes": notes, **own,
            "details": {"late": bool(late), "late_probability": p_late, "days_late": days, "days_late_raw": days_raw, "level": level, "level_label": LEVEL[level],
                        "class_en": LATE[late]["en"], "small_delay_until_days": SMALL_UNTIL},
            "algorithm": "XGBoost", "metrics": METRICS[key]}


def run(key: str, record: str | None, overrides: dict | None) -> dict:
    """Only what the user typed goes to the models: there is nothing to read in your data for them."""
    feats = registry.SPECS[key]["features"]
    values = {k: v for k, v in (overrides or {}).items() if k in feats and v not in (None, "")}
    res = predict(key, values)
    res.update(context={"simulation": True, "source": "typed by the user, not SQL Server"}, sources={k: "user" for k in values}, record=record,
               data_version=0, simulation=True, fact=None)
    res["explanation"] = explain(key, res)
    return res


def explain(key: str, res: dict) -> dict:
    d, used = res["details"], res["inputs"]

    def text(g):
        late, days = d["late"], num(d["days_late"], g, 1)
        if g == "en":
            s = {"late_or_not": f"For this invoice the system says: {'late' if late else 'on time'}, with {pct(d['late_probability'], g, 0)} risk of delay. ",
                 "days_late": f"For this invoice the system estimates about {days} day(s) of delay after the due date. ",
                 "delay_level": f"For this invoice the system says: “{d['level_label']['en']}”. "}[key]
            s += (f"The customer had {num(used['prev_invoices_count'], g, 0)} earlier invoice(s), {num(used['prev_late_count'], g, 0)} of them paid late; "
                  f"the last one was {num(used['prev_last_days_late'], g, 0)} day(s) late. Past delays are what the system looks at most. ")
            return s + "This is a simulation on values you typed: the system learned from a separate set of invoices, not from your own data."
        s = {"late_or_not": f"Pour cette facture, le système dit : {'en retard' if late else 'à temps'}, avec {pct(d['late_probability'], g, 0)} de risque de retard. ",
             "days_late": f"Pour cette facture, le système estime environ {days} jour(s) de retard après l'échéance. ",
             "delay_level": f"Pour cette facture, le système dit : « {d['level_label']['fr']} ». "}[key]
        s += (f"Le client avait {num(used['prev_invoices_count'], g, 0)} facture(s) précédente(s), dont {num(used['prev_late_count'], g, 0)} payée(s) en retard ; "
              f"la dernière avait {num(used['prev_last_days_late'], g, 0)} jour(s) de retard. Les retards passés sont ce que le système regarde le plus. ")
        return s + "C'est une simulation sur des valeurs que vous avez saisies : le système a appris sur un autre ensemble de factures, pas sur vos propres données."
    return both(text)
