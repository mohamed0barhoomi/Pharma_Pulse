"""The four customer-payment models (zip "modeles_paiement"), used exactly as delivered.

Each model is the pipeline_complet.joblib saved by its notebook; the whole delivery (models and notebooks) is kept in
backend/models/paiement/livraison.zip. Nothing here re-trains, re-tunes or corrects a model. This module rebuilds, from the live
SQL Server payment table, the same table each notebook built from Payment.csv, hands one row of it to the saved pipeline
and words the answer. tests/test_payment_models.py checks that this gives back the numbers printed in the notebooks.
"""
import math
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd

from ..bi.labels import L, both, num, pct
from ..config import settings
from ..store import store
from . import registry

DIR = settings.models_dir / "paiement"
KEYS = ("busy_slot", "payment_type", "daily_collections", "collection_level")
# pipeline_complet.joblib of each delivered folder, copied byte for byte under a short name (Windows refuses the long original paths
# inside a deep folder). The delivery itself is kept whole in livraison.zip; the tests compare the two.
FILE = {"busy_slot": "1_tranche.joblib", "collection_level": "2_niveau.joblib", "daily_collections": "3_jour.joblib", "payment_type": "4_types.joblib"}
FOLDER = {"busy_slot": "1_tranche_horaire_KNN", "collection_level": "2_niveau_encaissement_Logistique",
          "daily_collections": "3_encaissement_jour_Lasso", "payment_type": "4_types_paiements_KMeans"}
LAB = {"busy_slot": "Classification_Tranche_Horaire.ipynb", "collection_level": "Classification_Multiclasse_F.ipynb",
       "daily_collections": "Regression_Encaissement_JourF.ipynb", "payment_type": "clustering_paiements_v7.ipynb"}

# ---- numbers fixed when the models were trained. The model files do not store them: each one is printed in its notebook,
# ---- and the tests rebuild every one of them from SQL Server.
SLOT_HOURS = (8, 10, 12, 14, 16, 18)                                         # lab 1: 2-hour slots from 8h to 20h
SLOT_MEDIANS = {"Hier": 10.0, "Sem_derniere": 8.0, "Moy_4_sem": 9.125}       # lab 1, cell 14: value used when the earlier day was closed
BUSY_ABOVE = 8.0                                                             # lab 1, cell 16: busy = more payments than the median slot
LEVEL_LIMITS = (842.0, 1497.0)                                               # lab 2, cell 11: limits between Faible / Moyen / Fort
PARTS = {0: (L("Morning", "Matin"), 8, 12), 1: (L("Midday", "Midi"), 12, 15), 2: (L("Afternoon", "Après-midi"), 15, 20)}   # lab 2, cell 9
DAY_SEEN = {"payments": (8, 291), "total": (567.72, 25243.97)}               # lab 3: smallest and largest day among the 176 days
SLOT_CLASS = {0: L("Quiet", "Calme"), 1: L("Busy", "Chargée")}               # lab 1, cell 17
LEVEL_CLASS = {0: L("Low", "Faible"), 1: L("Medium", "Moyen"), 2: L("High", "Fort")}   # lab 2, cell 11
# lab 4, cells 81 and 84: what each K-Means group is, its average amount and its size in the training data
GROUPS = {0: (L("Small payments, method not recorded", "Petits paiements, mode non renseigné"), 38.11, 7348),
          1: (L("Cash payments", "Paiements en espèces"), 52.09, 443),
          2: (L("Card, cheque or credit payments", "Paiements par carte, chèque ou crédit"), 82.99, 354),
          3: (L("Large payments, method not recorded", "Gros paiements, mode non renseigné"), 145.54, 2253)}
METHOD = {0: L("not recorded", "non renseigné"), 1: L("cheque", "chèque"), 5: L("bank card", "carte bancaire"), 7: L("credit", "crédit"),
          11: L("cash", "espèces"), 21: L("tokens", "jetons")}              # lab 4, cell 34 (table PaymentsList)
METRICS = {"busy_slot": ({"accuracy": 0.825, "recall": 0.92, "f1": 0.833}, 212), "collection_level": ({"accuracy": 0.826, "auc": 0.948}, 149),
           "daily_collections": ({"r2": 0.9064, "mae": 353.65}, 36), "payment_type": ({"silhouette": 0.681}, None)}
DAYS = [L("Monday", "lundi"), L("Tuesday", "mardi"), L("Wednesday", "mercredi"), L("Thursday", "jeudi"), L("Friday", "vendredi"),
        L("Saturday", "samedi"), L("Sunday", "dimanche")]
MONTHS = [L("January", "janvier"), L("February", "février"), L("March", "mars"), L("April", "avril"), L("May", "mai"), L("June", "juin"),
          L("July", "juillet"), L("August", "août"), L("September", "septembre"), L("October", "octobre"), L("November", "novembre"), L("December", "décembre")]


def installed() -> bool:
    return all((DIR / f).exists() for f in FILE.values())


@lru_cache(maxsize=None)
def pipe(key: str):
    """The complete pipeline saved by the notebook, loaded once and unchanged."""
    return joblib.load(DIR / FILE[key])


def cap() -> float:
    """Largest amount the labs keep (Q3 + 1.5 x IQR = 183.036): above it a payment counts as 183.036. Read from the delivered K-Means scaler."""
    return float(pipe("payment_type").named_steps["scaler"].data_max_[0])


# ------------------------------------------------------------------ the labs' tables, rebuilt from SQL Server
def type_piece(description: pd.Series) -> np.ndarray:
    """Lab 4, cell 54: kind of document read in the description, tested in the same order."""
    d = description.fillna("Aucune")
    return np.select([d.str.contains("Avance"), d.str.contains("Facture client"), d.str.contains("Vente Comptoir")],
                     ["Avance", "Facture client", "Vente Comptoir"], default="Autre")


def build(raw: pd.DataFrame) -> dict:
    """Same steps as the notebooks, on the rows of dbo.payment."""
    raw = raw[raw.PaymentDate.notna() & raw.Amount.notna()].copy()
    raw["Amount"] = raw.Amount.astype(float)
    raw["Date"] = pd.to_datetime(raw.PaymentDate)
    raw["PaymentMode_Id"] = raw.PaymentMode_Id.fillna(0).astype(int)             # empty method -> 0 = "not recorded"
    supplier = raw.Description.str.contains("fournisseur", case=False, na=False)
    cust = raw[~supplier].copy()                                                # customer payments only
    cust["Day"] = cust.Date.dt.normalize()
    cust["Capped"] = cust.Amount.clip(upper=cap())                               # labs 2, 3, 4: extreme amounts are capped, not removed
    cust["Anonymous"] = cust.Company_Id == 2
    cust["Known"] = cust.PaymentMode_Id != 0
    agg = dict(Total=("Capped", "sum"), Real=("Amount", "sum"), Nb_paiements=("Capped", "count"), Part_anonymes=("Anonymous", "mean"), Part_mode_connu=("Known", "mean"))

    # lab 1: payments per 2-hour slot, for every day that has at least one customer payment
    open_days = pd.DatetimeIndex(sorted(cust.Day.unique()))
    slots = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in open_days for h in SLOT_HOURS])
    serie = cust.groupby(cust.Date.dt.floor("2h")).size().reindex(slots, fill_value=0)

    # lab 2: one row per day and part of the day, between 8h and 20h
    hour = cust.Date.dt.hour
    p = cust[(hour >= 8) & (hour < 20)].copy()
    p["Partie"] = pd.cut(p.Date.dt.hour, bins=[8, 12, 15, 20], right=False, labels=[0, 1, 2]).astype(int)
    parts = p.groupby(["Day", "Partie"]).agg(**agg)

    # lab 3: one row per day
    days = cust.groupby("Day").agg(**agg)

    # lab 4: one row per customer payment (that notebook looks for "fournisseur" in lower case only)
    pay = raw[~raw.Description.str.contains("fournisseur", na=False)].copy()
    pay["Type_piece"] = type_piece(pay.Description)
    pay = pay.sort_values(["Date", "Id"], ascending=False).set_index("Id", drop=False).rename_axis(None)

    nxt = None
    if len(open_days):
        known_days = set(int(x) for x in pipe("busy_slot").named_steps["encoder"].named_transformers_["cat"].categories_[1])
        nxt = open_days[-1] + pd.Timedelta(days=1)
        while nxt.dayofweek not in known_days:
            nxt += pd.Timedelta(days=1)
    return {"open_days": open_days, "serie": serie, "parts": parts, "days": days, "payments": pay, "suppliers": set(raw.Id[supplier]), "next_day": nxt}


@lru_cache(maxsize=2)
def _tables(version: int) -> dict:
    return build(store.frames["pay_lines"])


def tables() -> dict:
    """The tables for the data version now in memory: rebuilt only after SQL Server changed."""
    if not store.ready:
        store.model()
    with store.lock:
        return _tables(store.version)


# ------------------------------------------------------------------ model cards
def describe(key: str) -> dict:
    spec, p = registry.SPECS[key], pipe(key)
    model = p.named_steps["modele"]
    metrics, n_test = METRICS[key]
    if key == "busy_slot":
        algo, n_train = f"KNN (k = {model.n_neighbors})", int(model.n_samples_fit_)
        classes = [SLOT_CLASS[int(c)]["fr"] for c in model.classes_]
    elif key == "collection_level":
        algo, n_train = f"Logistic Regression (C = {model.C:g})", int(p.named_steps["scaler"].n_samples_seen_)
        classes = [LEVEL_CLASS[int(c)]["fr"] for c in model.classes_]
    elif key == "daily_collections":
        algo, n_train, classes = f"Lasso (alpha = {model.alpha:g}) · PolynomialFeatures({p.named_steps['poly'].degree})", int(p.named_steps["scaler"].n_samples_seen_), []
    else:
        algo, n_train = f"K-Means (k = {model.n_clusters})", int(p.named_steps["scaler"].n_samples_seen_)
        classes = [GROUPS[c][0]["fr"] for c in sorted(GROUPS)]
    feats = [{"name": f, "label": lab, "type": kind, "encoded": False} for f, (lab, kind) in spec["features"].items()]
    return {"key": key, "page": spec["page"], "task": spec["task"], "view": spec["view"], "title": spec["title"], "summary": spec["summary"], "use": spec["use"],
            "caution": spec.get("caution"), "record": spec["record"], "pick": spec["pick"], "unit": spec.get("unit"), "algorithm": algo, "metrics": metrics,
            "classes": classes, "features": feats, "n_train": n_train, "n_test": n_test, "notebook": f"modeles_paiement/labs/{LAB[key]}",
            "training_file": "Payment.csv", "built": {"scikit-learn": getattr(p, "__sklearn_version__", None) or p.__getstate__().get("_sklearn_version")},
            "status": "ready"}


# ------------------------------------------------------------------ small helpers
def _iso(d) -> str:
    return pd.Timestamp(d).strftime("%Y-%m-%d")


def _day_label(d) -> dict:
    d = pd.Timestamp(d)
    return L(f"{DAYS[d.dayofweek]['en']} {d.day} {MONTHS[d.month - 1]['en']} {d.year}", f"{DAYS[d.dayofweek]['fr']} {d.day} {MONTHS[d.month - 1]['fr']} {d.year}")


def _slot_label(h: int) -> dict:
    return L(f"{h:02d}:00 – {h + 2:02d}:00", f"{h} h – {h + 2} h")


def _part_label(k: int) -> dict:
    lab, a, b = PARTS[k]
    return L(f"{lab['en']} · {a:02d}:00 – {b:02d}:00", f"{lab['fr']} · {a} h – {b} h")


def _payments(n) -> dict:
    n = int(n)
    return L(f"{n} payment{'s' if n != 1 else ''}", f"{n} paiement{'s' if n != 1 else ''}")


def _matches(d, search: str) -> bool:
    if not search:
        return True
    d, lab = pd.Timestamp(d), _day_label(d)
    return search.lower() in f"{_iso(d)} {d.strftime('%d/%m/%Y')} {lab['en']} {lab['fr']}".lower()


def _day(text: str) -> pd.Timestamp:
    try:
        return pd.Timestamp(str(text).strip()[:10]).normalize()
    except Exception:
        raise registry.ModelError(L("Unknown day.", "Jour inconnu."))


def _day_and(record: str, allowed) -> tuple:
    a, _, b = str(record).partition("|")
    try:
        k = int(b)
    except ValueError:
        k = None
    if k not in allowed:
        raise registry.ModelError(L("Unknown record.", "Enregistrement inconnu."))
    return _day(a), k


def _feature(name, value, source="sql", note=None, **more):
    return {"name": name, "value": value, "source": source, "note": note, "suggestion": None, **more}


def _clean_description(text) -> str:
    s = str(text or "").strip()
    if s.startswith("Paiement de la pi") and " : " in s:
        s = s.split(" : ", 1)[1]
    return s.replace("N\ufffd", "N°")


def _usual(frame: pd.DataFrame, day: pd.Timestamp) -> dict | None:
    """Average of the 4 most recent same weekdays before `day`: only offered as a starting value the user may accept."""
    same = frame[(frame.index.dayofweek == day.dayofweek) & (frame.index < day)].tail(4)
    if same.empty:
        return None
    origin = L(f"average of the last {len(same)} {DAYS[day.dayofweek]['en']}s in SQL Server", f"moyenne des {len(same)} derniers {DAYS[day.dayofweek]['fr']}s dans SQL Server")
    return {"Nb_paiements": round(float(same.Nb_paiements.mean())), "Part_anonymes": round(float(same.Part_anonymes.mean()), 3),
            "Part_mode_connu": round(float(same.Part_mode_connu.mean()), 3), "from": origin}


SIMULATE = L("From SQL Server. You can change it to simulate another situation.", "Depuis SQL Server. Vous pouvez le modifier pour simuler une autre situation.")
TO_TYPE = L("No payment is recorded for this day yet: type the value you expect.", "Aucun paiement n'est encore enregistré pour ce jour : saisissez la valeur que vous prévoyez.")


def _activity(row, usual) -> list:
    """The three inputs that describe the payments of a period: read from SQL Server when it exists, to type otherwise."""
    out = []
    for name in ("Nb_paiements", "Part_anonymes", "Part_mode_connu"):
        if row is not None:
            out.append(_feature(name, float(row[name]) if name != "Nb_paiements" else int(row[name]), "sql", SIMULATE, editable=True))
        else:
            f = _feature(name, None, "missing", TO_TYPE)
            if usual:
                f["suggestion"] = {"value": usual[name], "from": usual["from"]}
            out.append(f)
    return out


# ------------------------------------------------------------------ records to choose from
def records(key: str, search: str = "", parent: str = "", limit: int = 40) -> dict:
    t, search = tables(), (search or "").strip()
    nxt = t["next_day"]
    soon = {"note": L("day after the last payments · nothing recorded yet", "jour suivant les derniers paiements · rien d'enregistré encore"), "forecast": True}

    def day_items(frame_days, note):
        days = [d for d in frame_days[::-1] if _matches(d, search)]
        items = [{"id": _iso(d), "label": _day_label(d), "meta": note(d)} for d in days[:limit]]
        if nxt is not None and _matches(nxt, search):
            items = [{"id": _iso(nxt), "label": _day_label(nxt), "meta": soon}] + items[:limit - 1]
        return {"level": "day", "total": len(days) + (nxt is not None), "items": items}

    if key == "busy_slot":
        if not parent:
            return day_items(t["open_days"], lambda d: {"note": _payments(t["days"].Nb_paiements[d])})
        day = _day(parent)
        known = day in t["open_days"]
        return {"level": "slot", "total": len(SLOT_HOURS), "items": [
            {"id": f"{_iso(day)}|{h}", "label": _slot_label(h),
             "meta": {"note": _payments(t["serie"][day + pd.Timedelta(hours=h)])} if known else {"note": L("to forecast", "à prévoir"), "forecast": True}} for h in SLOT_HOURS]}
    if key == "collection_level":
        parts = t["parts"]
        if not parent:
            return day_items(pd.DatetimeIndex(parts.index.get_level_values(0).unique()), lambda d: {"note": _payments(parts.Nb_paiements[d].sum())})
        day = _day(parent)
        have = parts.loc[day] if day in parts.index.get_level_values(0) else None
        return {"level": "part", "total": len(PARTS), "items": [
            {"id": f"{_iso(day)}|{k}", "label": _part_label(k),
             "meta": {"note": _payments(have.Nb_paiements[k]), "amount": float(have.Real[k])} if have is not None and k in have.index
             else {"note": L("no payment recorded · to simulate", "aucun paiement enregistré · à simuler"), "forecast": True}} for k in PARTS]}
    if key == "daily_collections":
        days = t["days"]
        return day_items(days.index, lambda d: {"note": _payments(days.Nb_paiements[d]), "amount": float(days.Real[d])})
    if key == "payment_type":
        pay = t["payments"]
        if search:
            pay = pay[pay.Description.fillna("").str.contains(search, case=False, regex=False) | (pay.Id.astype(str) == search)]
        return {"level": "payment", "total": len(pay), "items": [
            {"id": str(int(r.Id)), "label": _clean_description(r.Description) or f"Paiement n° {int(r.Id)}", "meta": {"date": _iso(r.Date), "price": float(r.Amount)}}
            for r in pay.head(limit).itertuples()]}
    raise registry.ModelError(L("Unknown model", "Modèle inconnu"))


# ------------------------------------------------------------------ inputs of one record, from SQL Server
def features(key: str, record: str) -> dict:
    """Every input of the model for this record, with where it comes from. A value SQL Server does not hold is never guessed."""
    t, spec = tables(), registry.SPECS[key]
    calendar = L("Read from the date.", "Lu sur la date.")
    if key == "busy_slot":
        day, h = _day_and(record, SLOT_HOURS)
        known, serie = day in t["open_days"], t["serie"]
        if not known and day != t["next_day"]:
            raise registry.ModelError(L("SQL Server has no customer payment on this day. Choose a day of the list, or the day after the last payments.",
                                        "SQL Server n'a aucun paiement client ce jour-là. Choisissez un jour de la liste, ou le jour qui suit les derniers paiements."))
        at = lambda n: (lambda s: float(serie[s]) if s in serie.index else None)(day - pd.Timedelta(days=n) + pd.Timedelta(hours=h))
        weeks = [v for v in (at(7 * k) for k in range(1, 5)) if v is not None]
        history = {"Hier": at(1), "Sem_derniere": at(7), "Moy_4_sem": float(np.mean(weeks)) if weeks else None}
        feats = [_feature("Tranche_horaire", h, "calendar", calendar), _feature("Jour", int(day.dayofweek), "calendar", calendar),
                 _feature("Mois", int(day.month), "calendar", calendar), _feature("Jour_du_mois", int(day.day), "calendar", calendar)]
        for name, v in history.items():
            if v is None:
                m = SLOT_MEDIANS[name]
                feats.append(_feature(name, m, "rule", L(f"No payment day in SQL Server at that earlier date (closed day or before the first data): the lab's rule gives the training median, {m:g}.",
                                                         f"Aucun jour de paiement dans SQL Server à cette date antérieure (jour fermé ou avant les premières données) : la règle du lab donne la médiane d'entraînement, {m:g}.")))
            else:
                feats.append(_feature(name, v))
        actual = int(serie[day + pd.Timedelta(hours=h)]) if known else None
        context = {"day": _iso(day), "day_label": _day_label(day), "slot": _slot_label(h), "forecast": not known, "actual_payments": actual,
                   "busy_means_more_than": BUSY_ABOVE, "actually_busy": None if actual is None else bool(actual > BUSY_ABOVE)}
    elif key in ("collection_level", "daily_collections"):
        if key == "collection_level":
            day, k = _day_and(record, PARTS)
            frame = t["parts"].xs(k, level="Partie") if k in t["parts"].index.get_level_values(1) else t["parts"].iloc[0:0].droplevel(1)
        else:
            day, k, frame = _day(record), None, t["days"]
        row = frame.loc[day] if day in frame.index else None
        if row is None and day != t["next_day"] and day not in t["open_days"]:
            raise registry.ModelError(L("SQL Server has no customer payment on this day. Choose a day of the list, or the day after the last payments.",
                                        "SQL Server n'a aucun paiement client ce jour-là. Choisissez un jour de la liste, ou le jour qui suit les derniers paiements."))
        feats = _activity(row, None if row is not None else _usual(frame, day))
        feats += [_feature("Jour", int(day.dayofweek), "calendar", calendar), _feature("Mois", int(day.month), "calendar", calendar)]
        context = {"day": _iso(day), "day_label": _day_label(day), "forecast": row is None,
                   "actual_total_as_the_lab_counts": None if row is None else float(row.Total), "actual_total_real": None if row is None else float(row.Real),
                   "amounts_capped_at": cap()}
        if key == "collection_level":
            feats.append(_feature("Partie", k, "calendar", L("The part of the day you chose.", "La partie de la journée choisie.")))
            context["part"] = _part_label(k)
            context["actual_level"] = None if row is None else LEVEL_CLASS[int(row.Total > LEVEL_LIMITS[0]) + int(row.Total > LEVEL_LIMITS[1])]
            context["level_limits"] = list(LEVEL_LIMITS)
    elif key == "payment_type":
        try:
            pid = int(record)
        except (TypeError, ValueError):
            raise registry.ModelError(L("Unknown payment.", "Paiement inconnu."))
        if pid not in t["payments"].index:
            if pid in t["suppliers"]:
                raise registry.ModelError(L("This is a payment to a supplier. The model was trained on customer payments only.",
                                            "C'est un paiement à un fournisseur. Le modèle a été entraîné sur les paiements clients uniquement."))
            raise registry.ModelError(L("This payment no longer exists in SQL Server.", "Ce paiement n'existe plus dans SQL Server."))
        r = t["payments"].loc[pid]
        amount, mode, top = float(r.Amount), int(r.PaymentMode_Id), cap()
        feats = [_feature("Amount", amount, "sql", L(f"Above {top:.3f}: the lab counts it as {top:.3f}, and so does the model.", f"Au-dessus de {top:.3f} : le lab le compte pour {top:.3f}, le modèle aussi.") if amount > top else None),
                 _feature("Type_piece", str(r.Type_piece), "sql", L("Read in the description of the payment, as the lab does.", "Lu dans la description du paiement, comme dans le lab.")),
                 _feature("PaymentMode_Id", mode, "sql", L(f"Method: {METHOD[mode]['en']}.", f"Mode : {METHOD[mode]['fr']}.") if mode in METHOD else None)]
        context = {"payment_id": pid, "description": _clean_description(r.Description), "date": r.Date.strftime("%Y-%m-%d %H:%M"), "amount": amount,
                   "anonymous_customer": bool(r.Company_Id == 2)}
    else:
        raise registry.ModelError(L("Unknown model", "Modèle inconnu"))
    for ft in feats:
        ft["label"], ft["type"] = spec["features"][ft["name"]]
    return {"key": key, "record": record, "features": feats, "missing": [f["name"] for f in feats if f["source"] == "missing"], "context": context,
            "data_version": store.version}


# ------------------------------------------------------------------ prediction
def _number(name, value, whole=False, low=None, high=None):
    if value is None or str(value).strip() == "" or (isinstance(value, float) and math.isnan(value)):
        raise registry.ModelError(L(f"Missing value: {name}", f"Valeur manquante : {name}"), [name])
    try:
        v = float(str(value).replace(",", ".").replace("\u202f", "").replace(" ", ""))
    except ValueError:
        raise registry.ModelError(L(f"{name}: not a number", f"{name} : nombre invalide"), [name])
    if not math.isfinite(v) or (whole and not v.is_integer()) or (low is not None and v < low) or (high is not None and v > high):
        span = "" if low is None else f" ({low:g} – {high:g})" if high is not None else f" (≥ {low:g})"
        raise registry.ModelError(L(f"{name}: value not allowed{span}", f"{name} : valeur non permise{span}"), [name])
    return int(v) if whole else v


def predict(key: str, values: dict) -> dict:
    """Gives the saved pipeline one row with exactly the columns it was trained on, and returns what it answers."""
    if key not in KEYS or not installed():
        raise registry.ModelError(L("This model is not installed yet.", "Ce modèle n'est pas encore installé."))
    spec, p, notes, details = registry.SPECS[key], pipe(key), [], {}
    missing = [f for f in spec["features"] if values.get(f) is None or str(values.get(f)).strip() == ""]
    if missing:
        raise registry.ModelError(L("Missing inputs: " + ", ".join(missing), "Entrées manquantes : " + ", ".join(missing)), missing)
    if key == "payment_type":
        used = {"Amount": _number("Amount", values["Amount"], low=0), "Type_piece": str(values["Type_piece"]).strip(),
                "PaymentMode_Id": _number("PaymentMode_Id", values["PaymentMode_Id"], whole=True)}
    else:
        share = dict(low=0, high=1)
        rules = {"Tranche_horaire": dict(whole=True), "Jour": dict(whole=True, low=0, high=6), "Mois": dict(whole=True, low=1, high=12),
                 "Jour_du_mois": dict(whole=True, low=1, high=31), "Partie": dict(whole=True), "Nb_paiements": dict(low=1), "Part_anonymes": share,
                 "Part_mode_connu": share, "Hier": dict(low=0), "Sem_derniere": dict(low=0), "Moy_4_sem": dict(low=0)}
        used = {f: _number(f, values[f], **rules[f]) for f in spec["features"]}
    out = {"key": key, "task": spec["task"], "view": spec["view"], "inputs": used, "warnings": [], "notes": notes, "details": details}

    if key == "busy_slot":
        hours, days = (set(int(x) for x in c) for c in p.named_steps["encoder"].named_transformers_["cat"].categories_)
        if used["Tranche_horaire"] not in hours:
            raise registry.ModelError(L("The model only knows the slots starting at 8, 10, 12, 14, 16 and 18 h.", "Le modèle ne connaît que les tranches commençant à 8, 10, 12, 14, 16 et 18 h."), ["Tranche_horaire"])
        if used["Jour"] not in days:
            raise registry.ModelError(L(f"The model never saw a {DAYS[used['Jour']]['en']}: it cannot answer for that day.",
                                        f"Le modèle n'a jamais vu de {DAYS[used['Jour']]['fr']} : il ne peut pas répondre pour ce jour."), ["Jour"])
        labels = SLOT_CLASS
    elif key == "collection_level":
        if used["Partie"] not in PARTS:
            raise registry.ModelError(L("Partie must be 0 (morning), 1 (midday) or 2 (afternoon).", "Partie doit valoir 0 (matin), 1 (midi) ou 2 (après-midi)."), ["Partie"])
        labels = LEVEL_CLASS
    if key in ("busy_slot", "collection_level"):
        names = list(p.named_steps["encoder" if key == "busy_slot" else "scaler"].feature_names_in_)      # the column order of the notebook
        X = pd.DataFrame([used])[names]
        cls, proba = int(p.predict(X)[0]), p.predict_proba(X)[0]
        where = {int(c): i for i, c in enumerate(p.classes_)}
        out.update(prediction=labels[cls]["fr"], prediction_label=labels[cls], confidence=float(proba[where[cls]]),
                   probabilities=[{"label": labels[int(c)]["fr"], "label_en": labels[int(c)]["en"], "p": float(proba[where[int(c)]])} for c in sorted(where, key=lambda c: -proba[where[c]])])
        details.update(class_en=labels[cls]["en"], class_number=cls)
        if key == "busy_slot":
            k = p.named_steps["modele"].n_neighbors
            details.update(neighbours=k, busy_neighbours=round(float(proba[where[1]]) * k), busy_means_more_than=BUSY_ABOVE)
        else:
            details["level_limits"] = list(LEVEL_LIMITS)
            if used["Jour"] == 6:
                notes.append(L("The model never saw a Sunday: low reliability.", "Le modèle n'a jamais vu de dimanche : fiabilité faible."))
    elif key == "daily_collections":
        names = list(p.named_steps["colonnes"].feature_names_in_)
        y = float(p.predict(pd.DataFrame([used])[names])[0])
        lo, hi = DAY_SEEN["total"]
        out.update(prediction=y, training_range=[lo, hi], outside_training_range=bool(y < lo or y > hi))
        a, b = DAY_SEEN["payments"]
        if not a <= used["Nb_paiements"] <= b:
            notes.append(L(f"The model only saw days with {a} to {b} payments: outside that, its answer is not reliable.",
                           f"Le modèle n'a vu que des jours de {a} à {b} paiements : en dehors, sa réponse n'est pas fiable."))
        if used["Jour"] == 6:
            notes.append(L("The model never saw a Sunday: low reliability.", "Le modèle n'a jamais vu de dimanche : fiabilité faible."))
    else:
        enc = p.named_steps["encoder"].named_transformers_["cat"]
        kinds, modes = list(enc.categories_[0]), [int(x) for x in enc.categories_[1]]
        if used["Type_piece"] not in kinds:
            raise registry.ModelError(L(f"Type of document unknown to the model. It knows: {', '.join(kinds)}.", f"Type de pièce inconnu du modèle. Il connaît : {', '.join(kinds)}."), ["Type_piece"])
        if used["PaymentMode_Id"] not in modes:
            raise registry.ModelError(L(f"The model never saw the payment method n° {used['PaymentMode_Id']} in training (it knows {', '.join(map(str, modes))}): it cannot place this payment.",
                                        f"Le modèle n'a jamais vu le mode de paiement n° {used['PaymentMode_Id']} à l'entraînement (il connaît {', '.join(map(str, modes))}) : il ne peut pas classer ce paiement."),
                                      ["PaymentMode_Id"])
        top = cap()
        given = min(used["Amount"], top)                                         # the lab's own step before the model
        X = pd.DataFrame([{"Amount": given, "Type_piece": used["Type_piece"], "PaymentMode_Id": used["PaymentMode_Id"]}])[list(p.named_steps["encoder"].feature_names_in_)]
        c = int(p.predict(X)[0])
        out["prediction"] = GROUPS[c][0]["fr"]
        details.update(cluster=c, label_en=GROUPS[c][0]["en"], amount_given_to_model=given, capped=bool(used["Amount"] > top), method=METHOD.get(used["PaymentMode_Id"]),
                       groups=[{"cluster": g, "label": GROUPS[g][0]["fr"], "label_en": GROUPS[g][0]["en"], "mean_amount": GROUPS[g][1], "size": GROUPS[g][2], "current": g == c}
                               for g in sorted(GROUPS, key=lambda g: GROUPS[g][1])])
        if used["Amount"] > top:
            notes.append(L(f"The amount is above {top:.3f}: the lab counts it as {top:.3f}, and the model received {top:.3f}.",
                           f"Le montant dépasse {top:.3f} : le lab le compte pour {top:.3f}, et le modèle a reçu {top:.3f}."))
    d = describe(key)
    out.update(algorithm=d["algorithm"], metrics=d["metrics"])
    return out


def run(key: str, record: str | None, overrides: dict | None) -> dict:
    """Inputs from SQL Server, completed or changed by what the user typed, then the real model."""
    values, context, sources = {}, {}, {}
    if record:
        got = features(key, record)
        context = got["context"]
        for f in got["features"]:
            values[f["name"]], sources[f["name"]] = f["value"], f["source"]
            if f["source"] == "rule":
                context.setdefault("training_rule_used_for", []).append(f["name"])
    for k, v in (overrides or {}).items():
        if k in registry.SPECS[key]["features"] and v not in (None, ""):
            same = sources.get(k) not in (None, "missing") and str(values.get(k)) == str(v)
            sources[k] = sources[k] if same else "user" if sources.get(k) in (None, "missing") else "edited"
            values[k] = v
    res = predict(key, values)
    res.update(context=context, sources=sources, record=record, data_version=store.version)
    res["simulation"] = any(s in ("user", "edited") for s in sources.values()) or not record
    res["fact"] = fact(key, res)
    res["explanation"] = explain(key, res)
    return res


def fact(key: str, res: dict) -> dict | None:
    """What SQL Server really recorded for this record, next to the model's answer. None when there is nothing to compare."""
    ctx = res["context"]
    if res["simulation"] or ctx.get("forecast") or key == "payment_type":
        return None
    if key == "busy_slot":
        n, busy = ctx["actual_payments"], ctx["actually_busy"]
        right = busy == (res["details"]["class_number"] == 1)

        def text(g):
            s = (f"SQL Server recorded {n} payment{'s' if n != 1 else ''} in this slot: it was {'busy' if busy else 'quiet'} (busy means more than {BUSY_ABOVE:g}). " if g == "en" else
                 f"SQL Server a enregistré {n} paiement{'s' if n != 1 else ''} sur cette tranche : elle était {'chargée' if busy else 'calme'} (chargée = plus de {BUSY_ABOVE:g}). ")
            return s + (("The model agrees." if right else "The model is wrong here.") if g == "en" else ("Le modèle est d'accord." if right else "Le modèle se trompe ici."))
        return both(text)
    real, lab = ctx["actual_total_real"], ctx["actual_total_as_the_lab_counts"]
    if key == "collection_level":
        level = ctx["actual_level"]
        right = level["fr"] == res["prediction"]
        return both(lambda g: (
            f"SQL Server: {num(real, g, 3)} really received; {num(lab, g, 3)} as the lab counts it (each payment capped at {num(cap(), g, 3)}), which is the level “{level['fr']}” ({level['en']}). "
            + ("The model agrees." if right else "The model is wrong here.") if g == "en" else
            f"SQL Server : {num(real, g, 3)} réellement encaissés ; {num(lab, g, 3)} selon le calcul du lab (chaque paiement plafonné à {num(cap(), g, 3)}), soit le niveau « {level['fr']} ». "
            + ("Le modèle est d'accord." if right else "Le modèle se trompe ici.")))
    gap = res["prediction"] - lab
    return both(lambda g: (
        f"SQL Server: {num(real, g, 3)} really received; {num(lab, g, 3)} as the lab counts it (each payment capped at {num(cap(), g, 3)}). "
        f"Gap between the model and that figure: {'+' if gap > 0 else ''}{num(gap, g, 3)} ({pct(gap / lab, g, 1, True)})." if g == "en" else
        f"SQL Server : {num(real, g, 3)} réellement encaissés ; {num(lab, g, 3)} selon le calcul du lab (chaque paiement plafonné à {num(cap(), g, 3)}). "
        f"Écart entre le modèle et ce chiffre : {'+' if gap > 0 else ''}{num(gap, g, 3)} ({pct(gap / lab, g, 1, True)})."))


def explain(key: str, res: dict) -> dict:
    d, ctx, used = res["details"], res["context"], res["inputs"]
    when = lambda g: f"{ctx['day_label'][g]}" if ctx.get("day_label") else ("this day" if g == "en" else "ce jour")
    seen = {"en": " Most past periods were used to train the model, so on a past period this is not an independent test.",
            "fr": " La plupart des périodes passées ont servi à entraîner le modèle : sur une période passée, ce n'est donc pas un test indépendant."}
    simulated = {"en": " You typed or changed inputs: this is a simulation, not a check against the real period.",
                 "fr": " Vous avez saisi ou modifié des entrées : c'est une simulation, pas une vérification sur la période réelle."}
    tail = lambda g: simulated[g] if res["simulation"] else "" if ctx.get("forecast") else seen[g]
    if key == "busy_slot":
        def text(g):
            slot = ctx["slot"][g] if ctx.get("slot") else f"{used['Tranche_horaire']} h"
            s = (f"The model says the slot {slot} of {when(g)} is “{res['prediction']}” ({d['class_en']}): {d['busy_neighbours']} of the {d['neighbours']} most similar slots it remembers were busy "
                 f"(busy = more than {BUSY_ABOVE:g} payments in the 2 hours). " if g == "en" else
                 f"Le modèle dit que la tranche {slot} du {when(g)} est « {res['prediction']} » : {d['busy_neighbours']} des {d['neighbours']} tranches les plus ressemblantes qu'il a en mémoire étaient chargées "
                 f"(chargée = plus de {BUSY_ABOVE:g} paiements sur les 2 heures). ")
            s += (f"It looked at: {num(used['Hier'], g, 0)} payments in the same slot the day before, {num(used['Sem_derniere'], g, 0)} one week before, {num(used['Moy_4_sem'], g, 1)} on average over the 4 weeks before."
                  if g == "en" else
                  f"Il a regardé : {num(used['Hier'], g, 0)} paiements sur la même tranche la veille, {num(used['Sem_derniere'], g, 0)} une semaine avant, {num(used['Moy_4_sem'], g, 1)} en moyenne sur les 4 semaines précédentes.")
            if ctx.get("training_rule_used_for"):
                s += (" For " + ", ".join(ctx["training_rule_used_for"]) + ", SQL Server has no value (closed day): the lab's rule gave the training median." if g == "en" else
                      " Pour " + ", ".join(ctx["training_rule_used_for"]) + ", SQL Server n'a pas de valeur (jour fermé) : la règle du lab a donné la médiane d'entraînement.")
            if res["confidence"] < 0.6:
                s += " The vote is close: treat it as a signal, not a certainty." if g == "en" else " Le vote est serré : à prendre comme un signal, pas comme une certitude."
            return s + tail(g)
    elif key == "collection_level":
        def text(g):
            lo, hi = LEVEL_LIMITS
            part = ctx["part"][g] if ctx.get("part") else PARTS[used["Partie"]][0][g]
            return ((f"The model classes {part} of {when(g)} as “{res['prediction']}” ({d['class_en']}) with {pct(res['confidence'], g, 0)} confidence, from {num(used['Nb_paiements'], g, 0)} payments. "
                     f"Low means up to {num(lo, g, 0)}, medium up to {num(hi, g, 0)}, high above. The level depends mostly on the number of payments of the period itself: "
                     "the model qualifies a period whose payments are known, it does not forecast one." if g == "en" else
                     f"Le modèle classe {part} du {when(g)} en « {res['prediction']} » avec {pct(res['confidence'], g, 0)} de confiance, à partir de {num(used['Nb_paiements'], g, 0)} paiements. "
                     f"Faible = jusqu'à {num(lo, g, 0)}, moyen = jusqu'à {num(hi, g, 0)}, fort au-delà. Le niveau dépend surtout du nombre de paiements de la période elle-même : "
                     "le modèle qualifie une période dont les paiements sont connus, il ne la prévoit pas.") + tail(g))
    elif key == "daily_collections":
        def text(g):
            s = (f"The model estimates {num(res['prediction'], g, 3)} collected from customers on {when(g)}, from {num(used['Nb_paiements'], g, 0)} payments, "
                 f"{pct(used['Part_anonymes'], g, 0)} anonymous customers and {pct(used['Part_mode_connu'], g, 0)} of payments with a recorded method. "
                 f"Payments above {num(cap(), g, 3)} count as {num(cap(), g, 3)} in the lab, so this is not the full cash of a day with large payments. "
                 f"Average error in the lab: {num(METRICS[key][0]['mae'], g, 0)}." if g == "en" else
                 f"Le modèle estime {num(res['prediction'], g, 3)} encaissés auprès des clients le {when(g)}, à partir de {num(used['Nb_paiements'], g, 0)} paiements, "
                 f"{pct(used['Part_anonymes'], g, 0)} de clients anonymes et {pct(used['Part_mode_connu'], g, 0)} de paiements avec un mode renseigné. "
                 f"Les paiements au-dessus de {num(cap(), g, 3)} comptent pour {num(cap(), g, 3)} dans le lab : ce n'est donc pas toute la caisse d'un jour à gros paiements. "
                 f"Erreur moyenne dans le lab : {num(METRICS[key][0]['mae'], g, 0)}.")
            if res.get("outside_training_range"):
                s += " The result is outside what the model saw in training: low reliability." if g == "en" else " Le résultat sort de ce que le modèle a vu à l'entraînement : fiabilité faible."
            return s + tail(g)
    else:
        def text(g):
            grp = GROUPS[d["cluster"]]
            method = d["method"][g] if d.get("method") else str(used["PaymentMode_Id"])
            return (f"The model places this payment in the group “{grp[0]['en']}”: amount {num(used['Amount'], g, 3)}, document “{used['Type_piece']}”, method {method}. "
                    f"In the training data this group holds {num(grp[2], g, 0)} payments, {num(grp[1], g, 2)} on average. "
                    "Most payments have no recorded method, so for them the group only says whether the amount is small or large." if g == "en" else
                    f"Le modèle place ce paiement dans le groupe « {grp[0]['fr']} » : montant {num(used['Amount'], g, 3)}, pièce « {used['Type_piece']} », mode {method}. "
                    f"Dans les données d'entraînement, ce groupe compte {num(grp[2], g, 0)} paiements, de {num(grp[1], g, 2)} en moyenne. "
                    "La plupart des paiements n'ont pas de mode renseigné : pour eux, le groupe dit seulement si le montant est petit ou gros.")
    return both(text)
