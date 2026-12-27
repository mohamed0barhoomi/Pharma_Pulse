"""Business records and model inputs read live from SQL Server.

For each model: which records the decision-maker can pick, and how each training feature is
rebuilt from the current database rows. A feature that SQL Server does not hold is reported as
missing (the user is asked for it); it is never guessed.
"""
import json

import pandas as pd

from .. import db
from ..bi.labels import L, both, num, pct
from ..config import settings
from ..store import store
from . import categories, custmodels, paymodels, pricing, registry

G = settings.db_staging
SQL_SOURCE = L("SQL Server", "SQL Server")


# ------------------------------------------------------------------ records to choose from
def records(key: str, search: str = "", parent: str = "", limit: int = 40) -> dict:
    search = (search or "").strip()
    if key in pricing.KEYS:
        return pricing.records(key, search, parent, limit)
    if key in paymodels.KEYS:
        return paymodels.records(key, search, parent, limit)
    if key in custmodels.KEYS:
        return custmodels.records(key, search, parent, limit)
    if key == "category":
        lines = store.model().purchase_lines()
        if not parent:
            g = lines.groupby("Supplier").agg(n=("Produit", "count"), amount=("montant_total_ht", "sum")).reset_index().sort_values("amount", ascending=False)
            if search:
                g = g[g.Supplier.str.contains(search, case=False, regex=False)]
            return {"level": "supplier", "items": [{"id": r.Supplier, "label": r.Supplier, "meta": {"lines": int(r.n), "amount": float(r.amount)}} for r in g.head(limit).itertuples()],
                    "total": len(g)}
        sub = lines[lines.Supplier == parent].sort_values("montant_total_ht", ascending=False)
        if search:
            sub = sub[sub.Produit.str.contains(search, case=False, regex=False)]
        return {"level": "line", "total": len(sub), "items": [
            {"id": json.dumps([parent, None if pd.isna(r.ProductStock_Id) else float(r.ProductStock_Id), r.Produit]), "label": r.Produit,
             "meta": {"amount": float(r.montant_total_ht), "purchases": int(r.nb_achats)}} for r in sub.head(limit).itertuples()]}
    if key == "payment_days":
        like = f"%{search}%"
        df = db.query(G, """SELECT TOP (?) d.Id, d.DocumentNumber, d.DocumentDate, d.TotalTtc, c.Name, t.IsPayed
            FROM dbo.document d LEFT JOIN dbo.company_list c ON c.Id = d.Company_Id LEFT JOIN dbo.[transaction] t ON t.Id = d.Transaction_Id
            WHERE d.DocumentTypeName = 'FactureFour' AND (? = '' OR d.DocumentNumber LIKE ? OR c.Name LIKE ?) AND (? = '' OR c.Name = ?)
            ORDER BY d.DocumentDate DESC, d.Id DESC""", (int(limit), search, like, like, parent or "", parent or ""))
        return {"level": "invoice", "total": len(df), "items": [
            {"id": str(int(r.Id)), "label": f"{r.DocumentNumber} · {r.Name or 'Fournisseur inconnu'}",
             "meta": {"date": pd.Timestamp(r.DocumentDate).strftime("%Y-%m-%d"), "amount": float(r.TotalTtc or 0), "paid": bool(r.IsPayed)}} for r in df.itertuples()]}
    raise registry.ModelError(L("Unknown model", "Modèle inconnu"))


# ------------------------------------------------------------------ features of one record
def _feature(name, value, source="sql", note=None, suggestion=None):
    return {"name": name, "value": value, "source": source, "note": note, "suggestion": suggestion}


def features(key: str, record: str) -> dict:
    """Returns every training feature of the record with its source: 'sql' or 'missing'."""
    if key in pricing.KEYS:
        return pricing.features(key, record)
    if key in paymodels.KEYS:
        return paymodels.features(key, record)
    if key in custmodels.KEYS:
        return custmodels.features(key, record)
    spec = registry.SPECS[key]
    order = registry.load(key)["meta"]["features"]
    if key == "category":
        supplier, stock_id, produit = json.loads(record)
        lines = store.model().purchase_lines()
        hit = lines[(lines.Supplier == supplier) & (lines.Produit == produit) & (lines.ProductStock_Id.isna() if stock_id is None else lines.ProductStock_Id == stock_id)]
        if hit.empty:
            raise registry.ModelError(L("This purchase line no longer exists in SQL Server.", "Cette ligne d'achat n'existe plus dans SQL Server."))
        vals = categories.line_features(hit.iloc[0])
        feats = [_feature(f, None if pd.isna(vals[f]) else (vals[f] if isinstance(vals[f], str) else float(vals[f])),
                          "sql" if not pd.isna(vals[f]) else "missing") for f in order]
        lab = categories.attach(lines, store.model().version)
        known = lab.loc[hit.index[0]]
        context = {"supplier": supplier, "product": produit,
                   "labelled_category": known.category if known.category_source == "file" else None}
    elif key == "payment_days":
        df = db.query(G, """SELECT d.Id, d.DocumentNumber, d.DocumentDate, d.TotalNetHt, d.TotalTva, d.TotalTtc, d.FinalPrice, d.PaymentMode_Id, d.TotalDiscount,
              d.CreatedDate, d.ValidatedDate, d.TotalRetenueSurTtc, TRY_CAST(JSON_VALUE(d.Extra, '$.cosld') AS float) AS cosld,
              c.Name, c.IsGuest, c.Code, c.Ville, t.IsPayed,
              (SELECT COUNT(DISTINCT di.ProductStock_Id) FROM dbo.document_item di WHERE di.Document_Id = d.Id) AS n_products,
              (SELECT SUM(di.Quantity) FROM dbo.document_item di WHERE di.Document_Id = d.Id) AS total_quantity,
              (SELECT AVG(ISNULL(di.Tva, 19.0)) FROM dbo.document_item di WHERE di.Document_Id = d.Id) AS mean_tva_rate,
              (SELECT MIN(p.PaymentDate) FROM dbo.transaction_payment tp JOIN dbo.payment p ON p.Id = tp.Payment_Id WHERE tp.Transaction_Id = d.Transaction_Id) AS first_payment_date
            FROM dbo.document d LEFT JOIN dbo.company_list c ON c.Id = d.Company_Id LEFT JOIN dbo.[transaction] t ON t.Id = d.Transaction_Id
            WHERE d.DocumentTypeName = 'FactureFour' AND d.Id = ?""", (int(record),))
        if df.empty:
            raise registry.ModelError(L("This supplier invoice no longer exists in SQL Server.", "Cette facture fournisseur n'existe plus dans SQL Server."))
        r = df.iloc[0]
        doc, created, validated = pd.Timestamp(r.DocumentDate), pd.Timestamp(r.CreatedDate), pd.Timestamp(r.ValidatedDate)
        t = lambda x, fmt: None if pd.isna(x) else pd.Timestamp(x).strftime(fmt)
        f = lambda x: None if pd.isna(x) else float(x)
        v = {"DocumentDate": t(doc, "%Y-%m-%d"), "TotalNetHt": f(r.TotalNetHt), "TotalTva": f(r.TotalTva), "TotalTtc": f(r.TotalTtc), "FinalPrice": f(r.FinalPrice),
             "PaymentMode_Id": f(r.PaymentMode_Id), "TotalDiscount": f(r.TotalDiscount), "CreatedDate": t(created, "%Y-%m-%d %H:%M:%S"),
             "ValidatedDate": t(validated, "%Y-%m-%d %H:%M:%S"), "TotalRetenueSurTtc": f(r.TotalRetenueSurTtc), "cosld": f(r.cosld),
             "year": float(doc.year), "month": float(doc.month), "weekday": float(doc.weekday()),
             "validation_delay_h": None if pd.isna(validated) or pd.isna(created) else (validated - created).total_seconds() / 3600,
             "n_products": f(r.n_products), "total_quantity": f(r.total_quantity), "mean_tva_rate": f(r.mean_tva_rate),
             "first_payment_date": t(r.first_payment_date, "%Y-%m-%d %H:%M:%S"), "company_name": r.Name, "company_is_guest": f(r.IsGuest),
             "company_code": r.Code, "supplier_city": r.Ville if r.Code is not None and not pd.isna(r.Ville) else ("autre" if r.Code is not None else None)}
        file_vals = registry.load(key)["meta"].get("supplier_file_values", {}).get(r.Code or "", {})
        feats = []
        for name in order:
            if name in ("supplier_postal_code", "supplier_balance"):
                feats.append(_feature(name, None, "missing", L("Not stored in SQL Server: please type it.", "Absent de SQL Server : à saisir."),
                                      {"value": file_vals.get(name), "from": L("value in the training file for this supplier", "valeur du fichier d'entraînement pour ce fournisseur")}
                                      if file_vals.get(name) is not None else None))
            elif v.get(name) is None:
                note = (L("This invoice has no payment yet in SQL Server. Type the planned payment date to run the model.",
                          "Cette facture n'a pas encore de paiement dans SQL Server. Saisissez la date de paiement prévue pour lancer le modèle.")
                        if name == "first_payment_date" else L("Empty in SQL Server.", "Vide dans SQL Server."))
                feats.append(_feature(name, None, "missing", note))
            else:
                feats.append(_feature(name, v[name]))
        actual = (pd.Timestamp(r.first_payment_date) - doc).total_seconds() / 86400 if not pd.isna(r.first_payment_date) else None
        context = {"invoice": r.DocumentNumber, "supplier": r.Name, "invoice_date": v["DocumentDate"], "paid": bool(r.IsPayed) if not pd.isna(r.IsPayed) else None,
                   "amount": f(r.TotalTtc), "actual_days": actual}
    else:
        raise registry.ModelError(L("Unknown model", "Modèle inconnu"))
    labels = {f: spec["features"][f] for f in order}
    for ft in feats:
        ft["label"], ft["type"] = labels[ft["name"]]
    return {"key": key, "record": record, "features": feats, "missing": [f["name"] for f in feats if f["source"] == "missing"], "context": context,
            "data_version": store.version}


# ------------------------------------------------------------------ prediction + business explanation
def run(key: str, record: str | None, overrides: dict | None) -> dict:
    """Features from SQL Server, completed by the values the user typed, then the real model."""
    if key in pricing.KEYS:
        return pricing.run(key, record, overrides)
    if key in paymodels.KEYS:
        return paymodels.run(key, record, overrides)
    if key in custmodels.KEYS:
        return custmodels.run(key, record, overrides)
    values, context, sources = {}, {}, {}
    if record:
        got = features(key, record)
        context = got["context"]
        for f in got["features"]:
            values[f["name"]] = f["value"]
            sources[f["name"]] = f["source"]
    for k, v in (overrides or {}).items():
        if v not in (None, ""):
            if sources.get(k) == "sql" and str(values.get(k)) != str(v):
                sources[k] = "edited"
            elif sources.get(k) != "sql":
                sources[k] = "user"
            values[k] = v
    res = registry.predict(key, values)
    res.update(context=context, sources=sources, record=record, data_version=store.version)
    res["explanation"] = explain(key, res)
    return res


def explain(key: str, res: dict) -> dict:
    approx = [w for w in res["warnings"]]
    if key == "category":
        p = res["probabilities"]
        known = res["context"].get("labelled_category")

        def text(g):
            s = (f"The model classes this purchase line as “{res['prediction']}” with {pct(res['confidence'], g, 0)} confidence. " if g == "en" else
                 f"Le modèle classe cette ligne d'achat en « {res['prediction']} » avec {pct(res['confidence'], g, 0)} de confiance. ")
            if len(p) > 1 and p[1]["p"] >= 0.05:
                s += (f"Second choice: “{p[1]['label']}” ({pct(p[1]['p'], g, 0)}). " if g == "en" else f"Deuxième choix : « {p[1]['label']} » ({pct(p[1]['p'], g, 0)}). ")
            if known:
                s += ((f"The labelled file gives “{known}”: the model agrees." if known == res["prediction"] else f"The labelled file gives “{known}”: the model disagrees, check this line.") if g == "en" else
                      (f"Le fichier étiqueté indique « {known} » : le modèle est d'accord." if known == res["prediction"] else f"Le fichier étiqueté indique « {known} » : le modèle n'est pas d'accord, vérifiez cette ligne."))
            if res["confidence"] < 0.6:
                s += (" Confidence is low: treat this as a suggestion." if g == "en" else " La confiance est faible : à prendre comme une suggestion.")
            return s
        out = both(text)
    else:
        y, ctx = res["prediction"], res["context"]
        due = None
        if res["inputs"].get("DocumentDate"):
            due = (pd.Timestamp(res["inputs"]["DocumentDate"]) + pd.Timedelta(days=y)).strftime("%Y-%m-%d")

        def text(g):
            s = (f"The model estimates {num(y, g, 1)} days between the invoice and its first payment" if g == "en" else
                 f"Le modèle estime {num(y, g, 1)} jours entre la facture et son premier paiement")
            s += (f" (around {due}). " if due and g == "en" else f" (vers le {due}). " if due else ". ")
            late = y - 30
            s += ((f"That is {num(late, g, 0)} days beyond the 30-day terms. " if late > 0 else "That is within the 30-day terms. ") if g == "en" else
                  (f"Soit {num(late, g, 0)} jours au-delà du délai de 30 jours. " if late > 0 else "C'est dans le délai de 30 jours. "))
            if ctx.get("actual_days") is not None:
                s += (f"Verified fact: this invoice was actually paid after {num(ctx['actual_days'], g, 1)} days (gap {num(abs(y - ctx['actual_days']), g, 1)} days)." if g == "en" else
                      f"Fait vérifié : cette facture a réellement été payée après {num(ctx['actual_days'], g, 1)} jours (écart {num(abs(y - ctx['actual_days']), g, 1)} jours).")
            if res.get("outside_training_range"):
                s += (" The result is outside what the model saw in training: low reliability." if g == "en" else " Le résultat sort de ce que le modèle a vu à l'entraînement : fiabilité faible.")
            return s
        out = both(text)
    if approx:
        names = ", ".join(w["feature"] for w in approx)
        out["en"] += f" Note: {names} had a value never seen in training; it was encoded by its position next to the closest known value, so treat the result with care."
        out["fr"] += f" Attention : {names} avait une valeur jamais vue à l'entraînement ; elle a été encodée par sa position près de la valeur connue la plus proche, résultat à prendre avec prudence."
    return out
