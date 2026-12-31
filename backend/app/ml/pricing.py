"""The three product-pricing models delivered by Ines (zip "modeles_pharmacie"), used exactly as delivered.

Her own predict.py is loaded unchanged from backend/models/ines/ and her own functions are called:
recommander_prix, predire_rentabilite, segmenter_marge. Nothing here re-trains, re-tunes or corrects a model.
This module only finds the product in your data, hands the system its inputs and words the result.
"""
import importlib.util
import math
from functools import lru_cache

import pandas as pd

from .. import db
from ..bi.labels import L, both, num
from ..config import settings
from ..store import store
from . import registry, xgb_compat

G = settings.db_staging
DIR = settings.models_dir / "ines"
KEYS = ("price_reco", "profitability", "margin_segment")
CUSTOMER_DOCS = ("VenteComptoir", "BonLivraison", "FactureClient")
DECISION = {"Augmenter": L("Raise the price", "Augmenter le prix"), "Baisser": L("Lower the price", "Baisser le prix"), "Garder": L("Keep the price", "Garder le prix")}
ELASTICITY = {"inconnue": L("unknown", "inconnue"), "peu élastique": L("low (demand reacts little to price)", "peu élastique"),
              "moyenne": L("medium", "moyenne"), "très élastique": L("high (demand reacts strongly to price)", "très élastique")}
CLASS_EN = {"Perte": "Loss", "Faible": "Low profit", "Rentable": "Profitable"}
ACTION_EN = {"Perte": "Price to review: raise the catalogue price, cap discounts, renegotiate the cost",
             "Faible": "To watch: fragile product, limit discounts", "Rentable": "Healthy price: do not touch"}
LEVEL_EN = {"Marge faible": "Low margin", "Marge moyenne": "Medium margin", "Marge élevée": "High margin"}


def installed() -> bool:
    return (DIR / "predict.py").exists() and (DIR / "modeles" / "metadata.json").exists()


@lru_cache(maxsize=1)
def engine():
    """Ines's predict.py, loaded once and unchanged."""
    xgb_compat.install()
    spec = importlib.util.spec_from_file_location("ines_predict", DIR / "predict.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------ model cards
def describe(key: str) -> dict:
    spec, e = registry.SPECS[key], engine()
    meta, classes, n_test = e.META, [], None
    if key == "price_reco":
        t, part, pipe = meta["regression"]["test"], meta["regression"], e._regression
        metrics = {"r2": t["R2"], "mape": t["erreur_moyenne_pct"] / 100, "mae": t["MAE"], "rmse": t["RMSE"]}
        n_train, training_file = int(pipe[0].named_transformers_["num"].n_samples_seen_), "regression_detail_encode1.xlsx"
    elif key == "profitability":
        part, pipe = meta["classification"], e._classification
        metrics = {"accuracy": part["test_produits_reels_uniquement"]["accuracy"], "f1_macro": part["test_produits_reels_uniquement"]["f1_macro"]}
        classes, training_file = part["classes"], "pricing_rentabilite_smote.xlsx"
        n_train = int(pipe[0].named_transformers_["num"].n_samples_seen_)
    else:
        part, pipe = meta["clustering"], e._clustering
        metrics = {"silhouette": part["silhouette"]}
        classes = [part["niveaux"][c] for c in sorted(part["niveaux"], key=lambda c: part["marge_moyenne"][c])]
        n_train, training_file = int(pipe[0].n_samples_seen_), "produits_clean.xlsx"
    feats = [{"name": f, "label": lab, "type": kind, "encoded": False, "optional": f in spec.get("optional", ())} for f, (lab, kind) in spec["features"].items()]
    return {"key": key, "page": spec["page"], "task": spec["task"], "view": spec["view"], "title": spec["title"], "summary": spec["summary"], "use": spec["use"],
            "caution": spec.get("caution"), "record": spec["record"], "unit": spec.get("unit"), "algorithm": part["algorithme"], "metrics": metrics,
            "classes": classes, "features": feats, "n_train": n_train, "n_test": n_test, "notebook": "modeles_pharmacie/entrainement/train.py (Ines)",
            "training_file": training_file, "built": meta["versions"], "status": "ready"}


# ------------------------------------------------------------------ products to choose from
def records(key: str, search: str = "", parent: str = "", limit: int = 40) -> dict:
    like = f"%{search}%"
    if key in ("price_reco", "margin_segment"):
        df = db.query(G, """SELECT TOP (?) ProductId, Libelle, Marque, Famille, PrixAchatHt, PrixVenteHt FROM dbo.produit
            WHERE (? = '' OR Libelle LIKE ? OR Marque LIKE ? OR Famille LIKE ?) ORDER BY Libelle, ProductId""", (int(limit), search, like, like, like))
        return {"level": "product", "total": len(df), "items": [
            {"id": str(int(r.ProductId)), "label": r.Libelle, "meta": {"price": None if pd.isna(r.PrixVenteHt) else float(r.PrixVenteHt),
                                                                    "sub": " · ".join(str(x) for x in (r.Famille, r.Marque) if x and not pd.isna(x))}} for r in df.itertuples()]}
    marks = ", ".join("?" * len(CUSTOMER_DOCS))
    df = db.query(G, f"""SELECT TOP (?) x.ProductStock_Id, x.Description, x.n FROM (
            SELECT di.ProductStock_Id, MAX(di.Description) AS Description, COUNT(*) AS n
            FROM dbo.document_item di JOIN dbo.document d ON d.Id = di.Document_Id
            WHERE di.ProductStock_Id IS NOT NULL AND d.DocumentTypeName IN ({marks}) GROUP BY di.ProductStock_Id) x
        WHERE (? = '' OR x.Description LIKE ?) ORDER BY x.n DESC, x.ProductStock_Id""", (int(limit), *CUSTOMER_DOCS, search, like))
    return {"level": "sold_product", "total": len(df), "items": [
        {"id": str(int(r.ProductStock_Id)), "label": r.Description, "meta": {"lines": int(r.n), "sub": f"n° {int(r.ProductStock_Id)}"}} for r in df.itertuples()]}


# ------------------------------------------------------------------ inputs of one product, from your data
def _feature(name, value, source="sql", note=None, **more):
    return {"name": name, "value": value, "source": source, "note": note, "suggestion": None, **more}


def _f(x):
    return None if x is None or pd.isna(x) else float(x)


def _day(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def _catalogue_product(record: str):
    try:
        pid = int(record)
    except (TypeError, ValueError):
        raise registry.ModelError(L("Unknown product.", "Produit inconnu."))
    df = db.query(G, "SELECT ProductId, Libelle, Marque, Famille, PrixAchatHt, PrixVenteHt, Tva FROM dbo.produit WHERE ProductId = ?", (pid,))
    if df.empty:
        raise registry.ModelError(L("This product no longer exists in your data.", "Ce produit n'existe plus dans vos données."))
    return df.iloc[0]


def features(key: str, record: str) -> dict:
    """Every input of the system for this product, with where it comes from. A value your data does not hold is never guessed."""
    spec = registry.SPECS[key]
    empty = L("Not filled in your data: please type it.", "Non renseigné dans vos données : à saisir.")
    if key in ("price_reco", "margin_segment"):
        r = _catalogue_product(record)
        cost, price = _f(r.PrixAchatHt), _f(r.PrixVenteHt)
        cost, price = (cost if cost and cost > 0 else None), (price if price and price > 0 else None)
        context = {"product": r.Libelle, "product_id": int(r.ProductId), "family": r.Famille, "brand": r.Marque, "purchase_price": cost, "selling_price": price}
        if key == "price_reco":
            vals = {"cout_achat_ht": cost, "famille": r.Famille, "marque": r.Marque, "tva": _f(r.Tva), "prix_actuel_ht": price}
            feats = [_feature(n, v) if v is not None else _feature(n, None, "missing", empty) for n, v in vals.items()]
            feats.append(_feature("elasticite", None, "optional", L(
                "Not available in your data. Leave it empty if you do not know it: the system then treats it as unknown. A negative number, for example -1.5.",
                "Absente de vos données. Laissez vide si vous ne la connaissez pas : le système la traite alors comme inconnue. Un nombre négatif, par exemple -1,5."), optional=True))
        else:
            vals = {"prix_achat_ht": cost, "prix_vente_ht": price}
            feats = [_feature(n, v) if v is not None else _feature(n, None, "missing", empty) for n, v in vals.items()]
    elif key == "profitability":
        try:
            pid = int(record)
        except (TypeError, ValueError):
            raise registry.ModelError(L("Unknown product.", "Produit inconnu."))
        last = """SELECT TOP 1 di.Description, di.PrixHt, di.Tva, d.DocumentTypeName, d.DocumentDate FROM dbo.document_item di
            JOIN dbo.document d ON d.Id = di.Document_Id WHERE di.ProductStock_Id = ? AND d.DocumentTypeName IN ({}) AND di.PrixHt > 0
            ORDER BY d.DocumentDate DESC, di.Id DESC"""
        sale = db.query(G, last.format("?"), (pid, "VenteComptoir"))
        counter = not sale.empty
        if sale.empty:
            sale = db.query(G, last.format("?, ?"), (pid, "BonLivraison", "FactureClient"))
        if sale.empty:
            raise registry.ModelError(L("This product has no sale line in your data.", "Ce produit n'a aucune ligne de vente dans vos données."))
        s = sale.iloc[0]
        buy = db.query(G, last.format("?"), (pid, "FactureFour"))
        cost_note, cost = None, None
        if not buy.empty:
            cost = _f(buy.iloc[0].PrixHt)
            cost_note = L(f"From your data: unit price of the last supplier invoice ({_day(buy.iloc[0].DocumentDate)}). You can correct it.",
                          f"D'après vos données : prix unitaire de la dernière facture fournisseur ({_day(buy.iloc[0].DocumentDate)}). Vous pouvez le corriger.")
        else:
            st = db.query(G, """SELECT TOP 1 TRY_CAST(JSON_VALUE(Extra, '$.prc') AS float) AS prc, MovementDate FROM dbo.stock
                WHERE ProductStock_Id = ? AND TRY_CAST(JSON_VALUE(Extra, '$.prc') AS float) > 0 ORDER BY MovementDate DESC, Id DESC""", (pid,))
            if not st.empty:
                cost = _f(st.iloc[0].prc)
                cost_note = L(f"From your data: cost price of the last stock movement ({_day(st.iloc[0].MovementDate)}); no supplier invoice for this product. You can correct it.",
                              f"D'après vos données : prix de revient du dernier mouvement de stock ({_day(st.iloc[0].MovementDate)}) ; aucune facture fournisseur pour ce produit. Vous pouvez le corriger.")
        kind = L("counter sale", "vente comptoir") if counter else L("delivery note / customer invoice (no counter sale)", "bon de livraison / facture client (aucune vente comptoir)")
        price_note = L(f"From your data: list price of the last {kind['en']} ({_day(s.DocumentDate)}). You can correct it.",
                       f"D'après vos données : prix affiché de la dernière {kind['fr']} ({_day(s.DocumentDate)}). Vous pouvez le corriger.")
        feats = [_feature("product_id", float(pid)), _feature("libelle", s.Description),
                 _feature("prix_catalogue_ht", _f(s.PrixHt), "sql", price_note, editable=True),
                 _feature("cout_achat_ht", cost, "sql", cost_note, editable=True) if cost else _feature("cout_achat_ht", None, "missing", L(
                     "No purchase cost found in your data for this product: please type it.", "Aucun coût d'achat trouvé dans vos données pour ce produit : à saisir.")),
                 _feature("tva", _f(s.Tva)) if _f(s.Tva) is not None else _feature("tva", None, "missing", empty)]
        context = {"product": s.Description, "product_id": pid, "last_sale": _day(s.DocumentDate)}
    else:
        raise registry.ModelError(L("Unknown forecast", "Prévision inconnue"))
    for ft in feats:
        ft["label"], ft["type"] = spec["features"][ft["name"]]
    return {"key": key, "record": record, "features": feats, "missing": [f["name"] for f in feats if f["source"] == "missing"], "context": context,
            "data_version": store.version}


# ------------------------------------------------------------------ prediction
def _number(name, value, optional=False):
    if value is None or str(value).strip() == "" or (isinstance(value, float) and math.isnan(value)):
        if optional:
            return None
        raise registry.ModelError(L(f"Missing value: {name}", f"Valeur manquante : {name}"), [name])
    try:
        v = float(str(value).replace(",", ".").replace("\u202f", "").replace(" ", ""))
    except ValueError:
        raise registry.ModelError(L(f"{name}: not a number", f"{name} : nombre invalide"), [name])
    if not math.isfinite(v):
        raise registry.ModelError(L(f"{name}: not a number", f"{name} : nombre invalide"), [name])
    return v


def _whole(v):
    return int(v) if float(v).is_integer() else v


def predict(key: str, values: dict) -> dict:
    """Calls Ines's function with exactly the inputs it expects. Returns her result, untouched, under 'raw'."""
    if key not in KEYS or not installed():
        raise registry.ModelError(L("This forecast is not available yet.", "Cette prévision n'est pas encore disponible."))
    spec, e = registry.SPECS[key], engine()
    optional = spec.get("optional", ())
    missing = [f for f in spec["features"] if f not in optional and (values.get(f) is None or str(values.get(f)).strip() == "")]
    if missing:
        raise registry.ModelError(L("Missing information: " + ", ".join(missing), "Informations manquantes : " + ", ".join(missing)), missing)
    used = {f: (str(values[f]).strip() if kind == "text" else _number(f, values.get(f), f in optional)) for f, (_, kind) in spec["features"].items()}
    try:
        if key == "price_reco":
            raw = e.recommander_prix(used["cout_achat_ht"], used["famille"], used["marque"], _whole(used["tva"]), prix_actuel_ht=used["prix_actuel_ht"], elasticite=used["elasticite"])
        elif key == "profitability":
            if not float(used["product_id"]).is_integer():
                raise registry.ModelError(L("product_id: not a whole number", "product_id : doit être un entier"), ["product_id"])
            raw = e.predire_rentabilite(int(used["product_id"]), used["libelle"], used["prix_catalogue_ht"], used["cout_achat_ht"], _whole(used["tva"]))
        else:
            raw = e.segmenter_marge(used["prix_achat_ht"], used["prix_vente_ht"])
    except registry.ModelError:
        raise
    except ValueError as exc:                               # the model's own refusal (for example a price that is not positive)
        raise registry.ModelError(L(f"These values were not accepted: {exc}", f"Ces valeurs n'ont pas été acceptées : {exc}"))
    desc = describe(key)
    out = {"key": key, "task": spec["task"], "view": spec["view"], "inputs": used, "warnings": [], "algorithm": desc["algorithm"], "metrics": desc["metrics"], "raw": raw,
           "notes": [L(f"Warning: {a}", f"Attention : {a}") for a in raw.get("avertissements", [])]}
    if key == "price_reco":
        out["prediction"] = raw["prix_recommande"]
        out["details"] = {"model_estimate": raw["prix_predit"], "advised_price": raw["prix_recommande"], "current_price": used["prix_actuel_ht"], "gap_pct": raw["ecart_pct"],
                          "decision": raw["decision"], "decision_label": DECISION.get(raw["decision"]), "elasticity": ELASTICITY[raw["type_elasticite"]],
                          "cost": used["cout_achat_ht"], "floor": round(used["cout_achat_ht"] * 1.20, 3)}
    elif key == "profitability":
        order = sorted(raw["probabilites"].items(), key=lambda kv: kv[1], reverse=True)
        gamme = used["libelle"].split()[0].upper()
        known = gamme in set(e._classification[0].named_transformers_["gamme"][0].categories_[0])
        out.update(prediction=raw["classe"], confidence=raw["confiance"], probabilities=[{"label": c, "p": p} for c, p in order],
                   action=L(ACTION_EN[raw["classe"]], raw["action"]))
        out["details"] = {"class_en": CLASS_EN[raw["classe"]], "range": gamme, "range_known": known,
                          "theoretical_margin_pct": round((used["prix_catalogue_ht"] - used["cout_achat_ht"]) / used["cout_achat_ht"] * 100, 2)}
        if not known:
            out["notes"].append(L(f"The range “{gamme}” (first word of the label) is new to the system: it uses its overall average for it.",
                                  f"La gamme « {gamme} » (premier mot du libellé) est nouvelle pour le système : il utilise sa moyenne générale."))
    else:
        part = e.META["clustering"]
        groups = [{"cluster": int(c), "label": part["niveaux"][c], "label_en": LEVEL_EN.get(part["niveaux"][c], part["niveaux"][c]), "mean_margin": part["marge_moyenne"][c],
                   "current": int(c) == raw["cluster"]} for c in sorted(part["niveaux"], key=lambda c: part["marge_moyenne"][c])]
        out["prediction"] = raw["niveau"]
        out["details"] = {"cluster": raw["cluster"], "gross_margin": raw["marge_brute"], "groups": groups, "label_en": LEVEL_EN.get(raw["niveau"], raw["niveau"]),
                          "margin_rate": raw["marge_brute"] / used["prix_achat_ht"]}
    return out


def run(key: str, record: str | None, overrides: dict | None) -> dict:
    """Inputs from your data, completed or corrected by what the user typed, then the real model."""
    values, context, sources = {}, {}, {}
    if record:
        got = features(key, record)
        context = got["context"]
        for f in got["features"]:
            values[f["name"]], sources[f["name"]] = f["value"], f["source"]
    for k, v in (overrides or {}).items():
        if k in registry.SPECS[key]["features"] and v not in (None, ""):
            sources[k] = "edited" if sources.get(k) == "sql" and str(values.get(k)) != str(v) else sources.get(k) if sources.get(k) == "sql" else "user"
            values[k] = v
    res = predict(key, values)
    res.update(context=context, sources=sources, record=record, data_version=store.version)
    res["explanation"] = explain(key, res)
    return res


def explain(key: str, res: dict) -> dict:
    d, raw = res["details"], res["raw"]
    if key == "price_reco":
        def text(g):
            p = lambda v: num(v, g, 3)
            s = (f"The system estimates a selling price of {p(d['model_estimate'])} excl. VAT for this product. " if g == "en" else
                 f"Le système estime un prix de vente de {p(d['model_estimate'])} HT pour ce produit. ")
            if d["current_price"] is None:
                return s + (f"Advised price: {p(d['advised_price'])} (never under cost × 1.20 = {p(d['floor'])}). No current price was given, so there is no raise / lower / keep decision."
                            if g == "en" else
                            f"Prix conseillé : {p(d['advised_price'])} (jamais sous coût × 1,20 = {p(d['floor'])}). Aucun prix actuel n'a été fourni : pas de décision augmenter / baisser / garder.")
            gap = num(d["gap_pct"], g, 2)
            sign = "+" if d["gap_pct"] > 0 else ""
            s += (f"After the built-in safety limits (never under cost × 1.20, at most ±10 % from the current price), the advised price is {p(d['advised_price'])}: "
                  f"{sign}{gap} % against the current {p(d['current_price'])}. Decision: {d['decision_label']['en'].lower()}" if g == "en" else
                  f"Après les limites de sécurité intégrées (jamais sous coût × 1,20, au plus ±10 % autour du prix actuel), le prix conseillé est {p(d['advised_price'])} : "
                  f"{sign}{gap} % par rapport au prix actuel de {p(d['current_price'])}. Décision : {d['decision_label']['fr'].lower()}")
            s += ((" (the gap is within ±5 %)." if raw["decision"] == "Garder" else " (the gap is beyond 5 %).") if g == "en" else
                  (" (l'écart reste dans ±5 %)." if raw["decision"] == "Garder" else " (l'écart dépasse 5 %)."))
            return s
    elif key == "profitability":
        def text(g):
            conf = num(res["confidence"] * 100, g, 0)
            s = (f"The system classes this product as “{raw['classe']}” ({d['class_en']}) with {conf} % confidence. " if g == "en" else
                 f"Le système classe ce produit en « {raw['classe']} » avec {conf} % de confiance. ")
            s += (f"Theoretical margin used: {num(d['theoretical_margin_pct'], g, 1)} % of cost. Advised action: {res['action']['en']}. " if g == "en" else
                  f"Marge théorique utilisée : {num(d['theoretical_margin_pct'], g, 1)} % du coût. Action conseillée : {res['action']['fr']}. ")
            if res["confidence"] < 0.6:
                s += "Confidence is low: treat this as a signal to check, not as a fact. " if g == "en" else "La confiance est faible : à prendre comme un signal à vérifier, pas comme un fait. "
            if raw["classe"] == "Faible":
                s += ("“Faible” is the class this forecast finds least reliably." if g == "en" else "« Faible » est la classe que cette prévision retrouve le moins bien.")
            return s
    else:
        def text(g):
            grp = next(x for x in d["groups"] if x["current"])
            return (f"The system places this product in the group “{raw['niveau']}” ({d['label_en']}). Its gross margin is {num(d['gross_margin'], g, 3)} per unit "
                    f"({num(d['margin_rate'] * 100, g, 1)} % of the purchase price); the average of this group is {num(grp['mean_margin'], g, 2)}. "
                    "The groups follow the price level more than the margin rate." if g == "en" else
                    f"Le système place ce produit dans le groupe « {raw['niveau']} ». Sa marge brute est de {num(d['gross_margin'], g, 3)} par unité "
                    f"({num(d['margin_rate'] * 100, g, 1)} % du prix d'achat) ; la moyenne de ce groupe est {num(grp['mean_margin'], g, 2)}. "
                    "Les groupes suivent surtout le niveau de prix, plus que le taux de marge.")
    return both(text)
