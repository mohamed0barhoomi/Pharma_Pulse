"""Rafik's tools: the only way the assistant can reach data, models or the screen.

No tool accepts SQL. Every tool reads through the same semantic model as the dashboard pages (read-only
SQL Server user, whitelisted datasets, dimensions and metrics), so Rafik and the charts always agree.
"""
import json

import numpy as np
import pandas as pd

from ..bi import core, pages
from ..bi.core import ACC, CREDIT, SUP, div, iso
from ..bi.labels import CUSTOMER_ACTION, PRIORITY, name_of
from ..ml import features, registry
from ..store import store
from ..sync import watcher

MAX_RESULT_CHARS = 14000
PAGE_IDS = list(pages.PAGES)

FILTERS = {"type": "object", "additionalProperties": False, "description": "Dashboard filters. Omit a key to leave it unfiltered.", "properties": {
    "from": {"type": "string", "description": "First day, YYYY-MM-DD"}, "to": {"type": "string", "description": "Last day, YYYY-MM-DD"},
    **{k: {"type": "array", "items": {"type": "string"}, "description": d} for k, d in {
        "famille": "Product families (exact names)", "marque": "Brands", "product": "Product names",
        "segment": "Partner type: 'Account customer', 'Walk-in customer' or 'Supplier'", "company": "Customer or supplier names", "ville": "Cities",
        "channel": "Sales document type: VenteComptoir, BonLivraison, FactureClient, AvoirClient, BonRetour", "user": "Salesperson names",
        "mode": "Payment method names", "direction": "'Incoming' or 'Outgoing'", "status": "Transaction settlement status"}.items()}}}

# dataset -> frame, dimensions (name -> column) and metrics
QUERY = {
    "sales": {"frame": "fs", "dims": {"month": "month", "date": "day", "weekday": "DayOfWeek", "family": "Famille", "brand": "Marque", "product": "Libelle",
                                      "customer": "CompanyName", "customer_type": "Segment", "city": "Ville", "channel": "DocumentType", "salesperson": "FullName"},
              "metrics": ["revenue_excl_vat", "revenue_incl_vat", "units_sold", "number_of_sales", "discount_amount", "discount_rate", "average_sale_incl_vat",
                          "average_unit_price_excl_vat", "customers", "products"]},
    "payments": {"frame": "fp", "dims": {"month": "month", "date": "day", "weekday": "DayOfWeek", "partner": "CompanyName", "partner_type": "Segment", "city": "Ville",
                                         "method": "Mode", "direction": "Direction", "status": "Status"},
                 "metrics": ["total_amount", "received", "paid_out", "net_cash", "number_of_payments", "transactions", "partners"]},
    "purchases": {"frame": "pu", "dims": {"month": "month", "supplier": "Supplier", "product": "Produit", "city": "City"},
                  "metrics": ["purchases_excl_vat", "purchases_incl_vat", "quantity", "supplier_invoices", "products"]},
}


def _tool(name, description, properties=None, required=()):
    return {"name": name, "description": description, "eager_input_streaming": True,
            "input_schema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


PAGE = {"type": "string", "enum": PAGE_IDS, "description": "Dashboard page id"}
MODEL = {"type": "string", "description": "Model key from list_models, e.g. 'category', 'payment_days', 'price_reco', 'profitability', 'margin_segment', 'busy_slot', 'payment_type', 'daily_collections', 'collection_level' or 'late_or_not', 'days_late', 'delay_level'"}
TOOLS = [
    _tool("get_page", "Headline, KPI cards (value, status, definition) and the list of charts of one dashboard page, computed live from SQL Server under the "
          "given filters. Start here for any question about what a page shows or about a KPI.", {"page": PAGE, "filters": FILTERS}, ["page"]),
    _tool("get_visual_data", "The data behind one chart or table of a page (ids come from get_page), with its definition and the insight shown under it. "
          "Use it to explain a chart or read exact values from it.",
          {"page": PAGE, "visual_id": {"type": "string"}, "filters": FILTERS, "limit": {"type": "integer", "description": "Max rows (default 20, max 60)"}},
          ["page", "visual_id"]),
    _tool("query_data", "Ad-hoc analysis: one or two metrics grouped by one dimension, from a whitelisted dataset. Use it when no existing chart answers the "
          "question (rankings, breakdowns, a single total with group_by omitted). Datasets, dimensions and metrics: " + json.dumps(
              {k: {"group_by": list(v["dims"]), "metrics": v["metrics"]} for k, v in QUERY.items()}) +
          ". Purchases accept only the from/to filters and company (supplier name).",
          {"dataset": {"type": "string", "enum": list(QUERY)}, "metrics": {"type": "array", "items": {"type": "string"}, "description": "1 to 3 metric names"},
           "group_by": {"type": "string", "description": "One dimension name, or omit for a single total"}, "filters": FILTERS,
           "top": {"type": "integer", "description": "Rows to return (default 10, max 50)"},
           "order": {"type": "string", "enum": ["highest", "lowest", "chronological"], "description": "Sort on the first metric (default highest; chronological for month/date)"}},
          ["dataset", "metrics"]),
    _tool("compare_periods", "Compare metrics between two date ranges (same dataset and metric names as query_data). Returns both values and the change.",
          {"dataset": {"type": "string", "enum": list(QUERY)}, "metrics": {"type": "array", "items": {"type": "string"}},
           "period_a": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"], "additionalProperties": False},
           "period_b": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"], "additionalProperties": False},
           "filters": FILTERS}, ["dataset", "metrics", "period_a", "period_b"]),
    _tool("get_alerts", "Follow-up alerts with priority, reason and recommended action: overdue customers, suppliers at risk, or products low on stock.",
          {"kind": {"type": "string", "enum": ["customers", "suppliers", "stock"]}, "limit": {"type": "integer", "description": "Max rows (default 10, max 40)"}}, ["kind"]),
    _tool("lookup_entity", "Find a customer, supplier or product by (part of) its name and return its profile: sales, payments, alert level, stock, top items. "
          "Returns candidates when several names match.",
          {"kind": {"type": "string", "enum": ["customer", "supplier", "product"]}, "name": {"type": "string"}}, ["kind", "name"]),
    _tool("list_models", "The machine-learning models installed on the platform (purpose, page, quality metrics) and the places reserved for models not delivered yet."),
    _tool("describe_model", "Full description of one ML model: what it predicts, its exact input features, training metrics and cautions.", {"model": MODEL}, ["model"]),
    _tool("find_records", "List the business records a model can be run on. category: suppliers, then (with parent = supplier name) that supplier's purchase "
          "lines. payment_days: supplier invoices (search by invoice number or supplier name). price_reco and margin_segment: catalogue products (search by "
          "product name, brand or family). profitability: sold products (search by product name). busy_slot and collection_level: days (search by date, e.g. '2025-04' or '29/04/2025'), then (with "
          "parent = the day id) that day's 2-hour slots or parts of the day. daily_collections: days. payment_type: customer payments (search by document number, "
          "e.g. 'VC0002/24', or payment id). late_or_not, days_late, delay_level: three simulators on the same described invoice (same inputs, one question each), each with one record, 'new' (an invoice the user describes; nothing comes from SQL Server). A day marked forecast has no payment recorded yet. Returns the record ids for prepare_prediction / run_prediction.",
          {"model": MODEL, "search": {"type": "string"}, "parent": {"type": "string", "description": "Supplier name, or day id (YYYY-MM-DD), to list its records"}}, ["model"]),
    _tool("prepare_prediction", "Fetch every input feature of a record from SQL Server and report which ones are missing. Call it before run_prediction; "
          "ask the user only for the MISSING features. OPTIONAL features may stay empty; EDITABLE ones come from SQL Server and the user may correct them.", {"model": MODEL, "record": {"type": "string", "description": "Record id from find_records"}}, ["model", "record"]),
    _tool("run_prediction", "Run the real trained model. Features come from SQL Server for the record; 'values' supplies the features the user gave "
          "(or overrides). Fails, listing what is missing, if a required feature has no value. Never estimate a prediction yourself.",
          {"model": MODEL, "record": {"type": "string"}, "values": {"type": "object", "description": "feature name -> value, only for user-provided features"}}, ["model"]),
    _tool("ui_action", "Act on the user's screen: open a page, highlight a chart, apply or clear filters, or open a model's prediction panel. "
          "Use it when the user asks to see something, or when pointing at a chart makes the answer clearer.",
          {"action": {"type": "string", "enum": ["navigate", "highlight", "set_filters", "clear_filters", "open_model"]}, "page": PAGE,
           "visual_id": {"type": "string"}, "filters": FILTERS, "model": MODEL}, ["action"]),
    _tool("get_sync_status", "State of the live link with SQL Server: data version, last check, last change and which tables changed recently."),
]
SCHEMAS = {t["name"]: t["input_schema"] for t in TOOLS}
LABELS = {
    "get_page": ("Reading the page figures", "Lecture des chiffres de la page"), "get_visual_data": ("Reading the chart data", "Lecture des données du graphique"),
    "query_data": ("Analysing your live data", "Analyse de vos données en direct"), "compare_periods": ("Comparing periods", "Comparaison des périodes"),
    "get_alerts": ("Checking alerts", "Vérification des alertes"), "lookup_entity": ("Looking up the record", "Recherche de la fiche"),
    "list_models": ("Listing the forecasts available", "Liste des prévisions disponibles"), "describe_model": ("Reading how the forecast works", "Lecture du fonctionnement de la prévision"),
    "find_records": ("Searching your data", "Recherche dans vos données"), "prepare_prediction": ("Gathering the information needed", "Collecte des informations nécessaires"),
    "run_prediction": ("Calculating the forecast", "Calcul de la prévision"), "ui_action": ("Updating your screen", "Mise à jour de l'écran"),
    "get_sync_status": ("Checking that the data is up to date", "Vérification de la mise à jour des données"),
}


class ToolError(ValueError):
    pass


# ------------------------------------------------------------------ input validation (eager streaming: the server does not validate)
def validate(value, schema, path="input"):
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict):
            raise ToolError(f"{path} must be an object")
        props = schema.get("properties")
        for k in schema.get("required", []):
            if k not in value:
                raise ToolError(f"{path}.{k} is required")
        for k, v in value.items():
            if props is not None and k in props:
                validate(v, props[k], f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                raise ToolError(f"{path}.{k} is not a known field (allowed: {', '.join(props or {})})")
    elif t == "array":
        if not isinstance(value, list):
            raise ToolError(f"{path} must be a list")
        for i, v in enumerate(value):
            validate(v, schema.get("items", {}), f"{path}[{i}]")
    elif t == "string":
        if not isinstance(value, str):
            raise ToolError(f"{path} must be text")
        if "enum" in schema and value not in schema["enum"]:
            raise ToolError(f"{path} must be one of: {', '.join(schema['enum'])}")
    elif t == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ToolError(f"{path} must be a whole number")


def _filters(raw):
    try:
        return core.clean_filters(raw or {})
    except Exception:
        raise ToolError("filters: 'from' and 'to' must be dates like 2025-03-31")


def _txt(v, lang):
    return v.get(lang) or v.get("en") if isinstance(v, dict) and ("en" in v or "fr" in v) else v


def _cap(n, default, most):
    return max(1, min(most, int(n or default)))


# ------------------------------------------------------------------ BI
def get_page(a, ctx):
    lang = ctx["lang"]
    p = pages.build(a["page"], a.get("filters") or {}, store.model())
    kp = lambda k: {"id": k["id"], "label": _txt(k["label"], lang), "value": k["value"], "format": k["fmt"], "status": k["tone"],
                    "note": _txt(k.get("note"), lang), "definition": _txt(k.get("definition"), lang)}
    out = {"page": a["page"], "title": _txt(p["title"], lang), "data_as_of": p["as_of"], "data_version": p["version"], "filters_applied": p["applied"],
           "headline": _txt(p["headline"], lang), "kpis": [kp(k) for k in p["kpis"]],
           "visuals": [{"id": v["id"], "title": _txt(v["title"], lang), "type": v["type"]} for v in p["visuals"]],
           "available_filters": [f["key"] for f in p["filters"]]}
    if p.get("pulse"):
        out["pulse"] = [kp(k) for k in p["pulse"]]
        out["act_today"] = [_txt(x["text"], lang) for x in p["act"]]
    return out


def get_visual_data(a, ctx):
    lang, limit = ctx["lang"], _cap(a.get("limit"), 20, 60)
    p = pages.build(a["page"], a.get("filters") or {}, store.model())
    v = next((v for v in p["visuals"] if v["id"] == a["visual_id"]), None)
    if v is None:
        raise ToolError(f"No visual '{a['visual_id']}' on page {a['page']}. Available: " + ", ".join(x["id"] for x in p["visuals"]))
    out = {"page": a["page"], "id": v["id"], "title": _txt(v["title"], lang), "type": v["type"], "definition": _txt(v.get("definition"), lang),
           "insight_shown": _txt(v.get("insight"), lang), "note": _txt(v.get("note"), lang), "power_bi_visual": v.get("pbi"),
           "data_as_of": p["as_of"], "filters_applied": p["applied"]}
    if v["type"] == "cartesian":
        xs = [name_of(x, lang) for x in v["x"]["values"]]
        out["series"] = [{"name": _txt(s["name"], lang), "format": s["fmt"]} for s in v["series"]]
        rows = [{"x": x, **{_txt(s["name"], lang): s["data"][i] for s in v["series"]}} for i, x in enumerate(xs)]
        out["rows"], out["total_rows"] = rows[:limit], len(rows)
    elif v["type"] in ("donut", "treemap"):
        total = sum(i["value"] for i in v["items"]) or None
        out["format"] = v["fmt"]
        out["rows"] = [{"name": name_of(i["key"], lang), "value": i["value"], "share": div(i["value"], total)} for i in v["items"][:limit]]
        out["total"], out["total_rows"] = total, len(v["items"])
    elif v["type"] == "table":
        out["columns"] = [{"key": c["key"], "name": _txt(c["name"], lang), "format": c["fmt"]} for c in v["columns"]]
        keys = [c["key"] for c in v["columns"]]
        rows = v["rows"] + (v.get("more_rows") or [])
        out["rows"] = [{k: _txt(r.get(k), lang) for k in keys} for r in rows[:limit]]
        out["total_rows"] = len(rows)
    elif v["type"] == "scatter":
        pts = sorted(v["points"], key=lambda q: -(q.get("size") or 0))
        out["axes"] = {k: _txt(v[k]["name"], lang) for k in ("x", "y", "size")}
        out["rows"], out["total_rows"] = [{"name": name_of(q["key"], lang), "x": q["x"], "y": q["y"], "size": q["size"]} for q in pts[:limit]], len(pts)
    elif v["type"] == "calendar":
        days = sorted(v["days"], key=lambda d: -d[1])
        vals = [d[1] for d in v["days"]]
        out.update(range=v["range"], days=len(vals), total=sum(vals), average_per_day=div(sum(vals), len(vals)),
                   best_days=[{"date": d, "value": x} for d, x in days[:8]], weakest_days=[{"date": d, "value": x} for d, x in days[-5:]])
    elif v["type"] == "sankey":
        out["money_in_by_method"] = [{"name": name_of(i["key"], lang), "value": i["value"]} for i in v["left"]]
        out["money_out_by_method"] = [{"name": name_of(i["key"], lang), "value": i["value"]} for i in v["right"]]
    return out


def _frame(m, dataset, F):
    spec = QUERY[dataset]
    if dataset == "purchases":
        df = m.pu
        if "from" in F:
            df = df[df.day >= F["from"].strftime("%Y-%m-%d")]
        if "to" in F:
            df = df[df.day <= F["to"].strftime("%Y-%m-%d")]
        if "company" in F:
            df = df[df.Supplier.isin(F["company"])]
        return df.assign(month=df.day.str[:7])
    df = m.sel(spec["frame"], F)
    df = df.assign(month=df.date.dt.strftime("%Y-%m"), day=df.date.dt.strftime("%Y-%m-%d"))
    if dataset == "sales":
        df = df.assign(_sale=df.DocumentKey.where(~df.DocumentType.isin(CREDIT)))
    else:
        df = df.assign(_in=df.PaymentAmount.where(df.Direction == "Incoming", 0.0), _out=df.PaymentAmount.where(df.Direction == "Outgoing", 0.0))
    return df


def _measure(dataset, g, metrics):
    """g: a DataFrame or a GroupBy. Returns {metric: number or Series}."""
    s = lambda col: g[col].sum()
    u = lambda col: g[col].nunique()
    safe = lambda a, b: (a / b.where(b != 0)) if isinstance(b, pd.Series) else div(a, b)
    out = {}
    for mname in metrics:
        if dataset == "sales":
            out[mname] = {"revenue_excl_vat": lambda: s("PrixTotalHt"), "revenue_incl_vat": lambda: s("PrixTotalTtc"), "units_sold": lambda: s("SalesQuantity"),
                          "number_of_sales": lambda: u("_sale"), "discount_amount": lambda: s("DiscountAmount"),
                          "discount_rate": lambda: safe(s("DiscountAmount"), s("PrixTotalHt") + s("DiscountAmount")),
                          "average_sale_incl_vat": lambda: safe(s("PrixTotalTtc"), u("_sale")),
                          "average_unit_price_excl_vat": lambda: safe(s("PrixTotalHt"), s("SalesQuantity")),
                          "customers": lambda: u("CompanyKey"), "products": lambda: u("ProductKey")}[mname]()
        elif dataset == "payments":
            out[mname] = {"total_amount": lambda: s("PaymentAmount"), "received": lambda: s("_in"), "paid_out": lambda: s("_out"), "net_cash": lambda: s("_in") - s("_out"),
                          "number_of_payments": lambda: g["PaymentKey"].count(), "transactions": lambda: u("TransactionKey"), "partners": lambda: u("CompanyKey")}[mname]()
        else:
            out[mname] = {"purchases_excl_vat": lambda: s("PrixTotalHt"), "purchases_incl_vat": lambda: s("PrixTotalTtc"), "quantity": lambda: s("Quantity"),
                          "supplier_invoices": lambda: u("Document_Id"), "products": lambda: u("Produit")}[mname]()
    return out


def _check_metrics(dataset, metrics):
    bad = [x for x in metrics if x not in QUERY[dataset]["metrics"]]
    if bad or not 1 <= len(metrics) <= 3:
        raise ToolError(f"metrics for {dataset} must be 1 to 3 of: {', '.join(QUERY[dataset]['metrics'])}")


def _num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    return float(v)


def query_data(a, ctx):
    ds, metrics, lang = a["dataset"], a["metrics"], ctx["lang"]
    _check_metrics(ds, metrics)
    F = _filters(a.get("filters"))
    m = store.model()
    df = _frame(m, ds, F)
    out = {"dataset": ds, "data_as_of": iso(m.asof), "filters_applied": {k: (iso(v) if k in ("from", "to") else v) for k, v in F.items()},
           "rows_matched": int(len(df)), "totals": {k: _num(v) for k, v in _measure(ds, df, metrics).items()}}
    dim = a.get("group_by")
    if not dim:
        return out
    if dim not in QUERY[ds]["dims"]:
        raise ToolError(f"group_by for {ds} must be one of: {', '.join(QUERY[ds]['dims'])}")
    col = QUERY[ds]["dims"][dim]
    res = pd.DataFrame(_measure(ds, df.groupby(col), metrics))
    order = a.get("order") or ("chronological" if dim in ("month", "date", "weekday") else "highest")
    res = res.sort_index() if order == "chronological" else res.sort_values(metrics[0], ascending=order == "lowest", na_position="last")
    top = _cap(a.get("top"), 10, 50)
    out.update(group_by=dim, groups=int(len(res)), order=order,
               rows=[{dim: name_of(k, lang), **{c: _num(r[c]) for c in metrics}} for k, r in res.head(top).iterrows()])
    return out


def compare_periods(a, ctx):
    ds, metrics = a["dataset"], a["metrics"]
    _check_metrics(ds, metrics)
    m, vals = store.model(), []
    for p in (a["period_a"], a["period_b"]):
        F = _filters({**(a.get("filters") or {}), "from": p["from"], "to": p["to"]})
        vals.append({k: _num(v) for k, v in _measure(ds, _frame(m, ds, F), metrics).items()})
    return {"dataset": ds, "period_a": {**a["period_a"], **vals[0]}, "period_b": {**a["period_b"], **vals[1]},
            "change_b_vs_a": {k: {"absolute": None if vals[0][k] is None or vals[1][k] is None else vals[1][k] - vals[0][k],
                                  "relative": div((vals[1][k] or 0) - (vals[0][k] or 0), vals[0][k])} for k in metrics},
            "data_available": {"from": iso(m.dates.date.min()), "to": iso(m.asof)}}


def get_alerts(a, ctx):
    lang, limit, m = ctx["lang"], _cap(a.get("limit"), 10, 40), store.model()
    if a["kind"] == "stock":
        low = m.low_stock()
        return {"threshold_units": core.LOW_STOCK_THRESHOLD, "products_below_threshold": int(len(low)), "at_zero_or_below": int((low.qty <= 0).sum()),
                "out_of_stock_but_sold_last_30_days": int(((low.qty <= 0) & (low.sold30 > 0)).sum()), "ranking": "units sold in the last 30 days",
                "rows": [{"product": r.Libelle, "family": r.Famille, "stock_units": float(r.qty), "sold_last_30_days": float(r.sold30)} for r in low.head(limit).itertuples()]}
    p = pages.build("overview", {}, m)
    v = next(x for x in p["visuals"] if x["id"] == ("customers_alerts" if a["kind"] == "customers" else "suppliers_alerts"))
    rows = v["rows"] + v["more_rows"]
    counts = {}
    for r in rows:
        counts[_txt(r["priority"], lang)] = counts.get(_txt(r["priority"], lang), 0) + 1
    return {"kind": a["kind"], "data_as_of": p["as_of"], "payment_terms_days": core.PAYMENT_TERMS, "count_by_priority": counts, "rule": _txt(v["definition"], lang),
            "rows": [{k: _txt(x, lang) for k, x in r.items() if k != "level"} for r in rows[:limit]], "total_rows": len(rows)}


def _match(names, q):
    q = q.casefold().strip()
    names = sorted({str(n) for n in names if isinstance(n, str)})
    exact = [n for n in names if n.casefold() == q]
    return exact or [n for n in names if q in n.casefold()]


def lookup_entity(a, ctx):
    m, kind, lang = store.model(), a["kind"], ctx["lang"]
    if len(a["name"].strip()) < 2:
        raise ToolError("name: give at least 2 characters")
    top = lambda s, n=5: [{"name": str(k), "value": float(v)} for k, v in s.sort_values(ascending=False).head(n).items()]
    if kind == "product":
        hits = _match(m.products.Libelle, a["name"])
        if len(hits) != 1:
            return {"matches": hits[:15], "total_matches": len(hits), "note": "Give the exact product name to get its profile." if hits else "No product with that name."}
        name = hits[0]
        prod = m.products[m.products.Libelle == name].iloc[0]
        fs = m.fs[m.fs.Libelle == name]
        st = m.st[m.st.Libelle == name]
        last = st.loc[st.StockKey.idxmax()] if len(st) else None
        win = st[(st.date >= m.asof - pd.Timedelta(days=29)) & (st.date <= m.asof) & st.DocumentType.isin(core.SOLD)]
        pu = m.pu[m.pu.Produit == name.upper()]
        price = fs[fs.PrixHt > 0].PrixHt
        return {"product": name, "family": prod.Famille, "brand": prod.Marque, "revenue_excl_vat": m.revenue(fs), "units_sold": float(fs.SalesQuantity.sum()),
                "number_of_sales": m.n_sales(fs), "discount_rate": m.discount_rate(fs), "lowest_unit_price": _num(price.min()), "highest_unit_price": _num(price.max()),
                "last_sale": iso(fs.date.max()) if len(fs) else None, "stock_units_now": None if last is None else _num(last.CurrentBalance),
                "units_sold_last_30_days": float(-win.Quantity.sum()), "top_customers": top(fs.groupby("CompanyName").PrixTotalHt.sum(), 3),
                "suppliers": top(pu.groupby("Supplier").PrixTotalHt.sum(), 3), "data_as_of": iso(m.asof)}
    co = m.companies[m.companies.Segment == SUP] if kind == "supplier" else m.companies[m.companies.Segment != SUP]
    hits = _match(co.CompanyName, a["name"])
    if len(hits) != 1:
        return {"matches": hits[:15], "total_matches": len(hits), "note": "Give the exact name to get the profile." if hits else f"No {kind} with that name."}
    name = hits[0]
    row = co[co.CompanyName == name].iloc[0]
    fp = m.fp[m.fp.CompanyName == name]
    out = {kind: name, "type": name_of(row.Segment, lang), "city": row.Ville, "data_as_of": iso(m.asof),
           "payments_received_from_them": m.incoming(fp), "payments_made_to_them": m.outgoing(fp), "last_payment": iso(fp.date.max()) if len(fp) else None,
           "open_transactions": int(fp[~fp.IsPayed].TransactionKey.nunique())}
    if kind == "customer":
        fs = m.fs[m.fs.CompanyName == name]
        al = m.customer_alerts()
        hit = al[al.name == name]
        out.update(revenue_excl_vat=m.revenue(fs), billed_incl_vat=float(fs.PrixTotalTtc.sum()), number_of_sales=m.n_sales(fs), average_sale_incl_vat=m.avg_sale(fs),
                   first_purchase=iso(fs.date.min()) if len(fs) else None, last_purchase=iso(fs.date.max()) if len(fs) else None,
                   top_products=top(fs.groupby("Libelle").PrixTotalHt.sum()), top_families=top(fs.groupby("Famille").PrixTotalHt.sum(), 3))
        if len(hit):
            r = hit.iloc[0]
            out["alert"] = {"priority": PRIORITY[int(r.level)][lang], "amount_owed": r.balance, "overdue": r.overdue, "days_overdue": r.days_overdue,
                            "due_date": iso(r.due_date), "action": CUSTOMER_ACTION[int(r.level)][lang]}
        else:
            out["alert"] = None
    else:
        pu = m.pu[m.pu.Supplier == name]
        al = m.supplier_alerts()
        hit = al[al.name == name]
        out.update(purchases_excl_vat=float(pu.PrixTotalHt.sum()), supplier_invoices=int(pu.Document_Id.nunique()), top_products_bought=top(pu.groupby("Produit").PrixTotalHt.sum()),
                   last_invoice=pu.day.max() if len(pu) else None)
        if len(hit) and hit.iloc[0].level is not None and not pd.isna(hit.iloc[0].level):
            r = hit.iloc[0]
            out["alert"] = {"priority": PRIORITY[int(r.level)][lang], "share_of_supplier_payments": r.share, "days_since_last_payment": r.since,
                            "usual_payment_interval_days": r.cycle, "open_transactions": r.open, "days_late": r.days_overdue}
        else:
            out["alert"] = None
        out["note"] = "The warehouse holds no supplier debt amount; only payments and open transactions are known."
    return out


# ------------------------------------------------------------------ ML
def _model_key(a):
    if a["model"] not in registry.available():
        raise ToolError(f"Unknown model '{a['model']}'. Installed: {', '.join(registry.available())}")
    return a["model"]


def list_models(a, ctx):
    lang, out = ctx["lang"], []
    for k in registry.available():
        d = registry.describe(k)
        out.append({"model": k, "page": d["page"], "title": _txt(d["title"], lang), "predicts": _txt(d["summary"], lang), "algorithm": d["algorithm"],
                    "test_metrics": d["metrics"], "caution": _txt(d["caution"], lang)})
    return {"installed": out, "reserved_places": {p: n for p, n in registry.RESERVED.items()},
            "note": "Reserved places are waiting for models that are not delivered yet. They produce no prediction."}


def describe_model(a, ctx):
    lang, d = ctx["lang"], registry.describe(_model_key(a))
    return {"model": d["key"], "title": _txt(d["title"], lang), "predicts": _txt(d["summary"], lang), "use": _txt(d["use"], lang), "caution": _txt(d["caution"], lang),
            "task": d["task"], "algorithm": d["algorithm"], "test_metrics": d["metrics"], "trained_on_rows": d["n_train"], "tested_on_rows": d["n_test"],
            "classes": d["classes"], "unit": _txt(d["unit"], lang), "source_notebook": d["notebook"],
            "input_features": [{"name": f["name"], "meaning": _txt(f["label"], lang), "type": f["type"]} for f in d["features"]]}


def find_records(a, ctx):
    return features.records(_model_key(a), a.get("search") or "", a.get("parent") or "", 15)


def prepare_prediction(a, ctx):
    lang, got = ctx["lang"], features.features(_model_key(a), a["record"])
    return {"model": a["model"], "record": a["record"], "context": got["context"], "missing_features": got["missing"],
            "features": [{"name": f["name"], "meaning": _txt(f["label"], lang), "value": f["value"], "source": ("SQL Server (EDITABLE)" if f.get("editable") else "SQL Server") if f["source"] == "sql" else "read from the date" if f["source"] == "calendar"
                          else "TRAINING RULE, not SQL Server (see note)" if f["source"] == "rule" else "OPTIONAL" if f.get("optional") else "MISSING",
                          **({"note": _txt(f["note"], lang)} if f["note"] else {}),
                          **({"suggestion": f["suggestion"]["value"], "suggestion_origin": _txt(f["suggestion"]["from"], lang)} if f["suggestion"] else {})}
                         for f in got["features"]]}


def run_prediction(a, ctx):
    res = features.run(_model_key(a), a.get("record") or None, a.get("values") or {})
    out = {k: res.get(k) for k in ("prediction", "confidence", "probabilities", "drivers", "training_range", "outside_training_range", "warnings", "context", "algorithm", "metrics", "details")
           if res.get(k) is not None}
    out.update(model=a["model"], value_sources=res["sources"], explanation=res["explanation"][ctx["lang"]], kind="real model output")
    if res.get("notes"):
        out["model_warnings"] = [_txt(n, ctx["lang"]) for n in res["notes"]]
    if res.get("action"):
        out["advised_action"] = _txt(res["action"], ctx["lang"])
    if res.get("fact"):
        out["verified_fact_from_sql_server"] = _txt(res["fact"], ctx["lang"])
    if res.get("simulation"):
        out["simulation"] = "Some inputs were typed or changed by the user: present this as a simulation, not as a check against the real period."
    if out.get("drivers"):
        out["drivers"] = [{"feature": d["feature"], "weight": d["weight"]} for d in out["drivers"]]
        out["drivers_note"] = "Global importance of each feature in the model, not specific to this record."
    return out


# ------------------------------------------------------------------ screen and sync
def ui_action(a, ctx):
    act = {"action": a["action"]}
    if a["action"] in ("navigate", "highlight", "set_filters"):
        if "page" not in a:
            raise ToolError("page is required for this action")
        act["page"] = a["page"]
    if a["action"] == "highlight":
        ids = [v["id"] for v in pages.build(a["page"], {}, store.model())["visuals"]]
        if a.get("visual_id") not in ids:
            raise ToolError("visual_id must be one of: " + ", ".join(ids))
        act["visual"] = a["visual_id"]
    if a["action"] == "set_filters":
        F = _filters(a.get("filters"))
        if not F:
            raise ToolError("filters is required for set_filters")
        act["filters"] = {k: (iso(v) if k in ("from", "to") else v) for k, v in F.items()}
    if a["action"] == "clear_filters" and a.get("page"):
        act["page"] = a["page"]
    if a["action"] == "open_model":
        act.update(model=_model_key(a), page=registry.SPECS[a["model"]]["page"])
    ctx["actions"].append(act)
    return {"done": True, "note": "The user's screen was updated."}


def get_sync_status(a, ctx):
    s = watcher.status()
    ts = lambda t: None if not t else pd.Timestamp(t, unit="s", tz="UTC").tz_convert(None).strftime("%Y-%m-%d %H:%M:%S UTC")
    return {"state": s["state"], "error": s["error"], "data_version": s["version"], "check_every_seconds": s["interval"], "method": s["method"],
            "last_check": ts(s["last_check"]), "last_change": ts(s["last_change"]), "tables_watched": s["tables_watched"],
            "recent_changes": [{"at": ts(c["at"]), "tables": c["tables"], "pages_refreshed": c["pages"]} for c in watcher.changes[:5]]}


FUNCTIONS = {f.__name__: f for f in (get_page, get_visual_data, query_data, compare_periods, get_alerts, lookup_entity, list_models, describe_model,
                                     find_records, prepare_prediction, run_prediction, ui_action, get_sync_status)}


def run(name: str, args, ctx: dict) -> tuple[str, bool]:
    """Executes one tool call. Returns (JSON text for the model, is_error)."""
    try:
        if name not in FUNCTIONS:
            raise ToolError(f"Unknown tool {name}")
        validate(args, SCHEMAS[name])
        text = json.dumps(pages.plain(FUNCTIONS[name](args, ctx)), ensure_ascii=False, default=str)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + '... [truncated: ask for fewer rows with "limit" or "top"]'
        return text, False
    except ToolError as exc:
        return json.dumps({"error": str(exc)}), True
    except registry.ModelError as exc:
        return json.dumps({"error": exc.message[ctx["lang"]], "missing_or_invalid_features": exc.fields}, ensure_ascii=False), True
    except Exception as exc:  # never let a tool failure break the conversation; the model reports it
        return json.dumps({"error": f"The tool failed ({type(exc).__name__}). Tell the user this information is unavailable right now."}), True
