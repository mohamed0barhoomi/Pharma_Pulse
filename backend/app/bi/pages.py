"""The pages of the platform: every visual of the Power BI report, rebuilt from the semantic model.

Each visual keeps the id of its Power BI original ("pbi") so the two can be compared one to one.
"""
import json
import threading

import numpy as np
import pandas as pd

from . import core
from .core import ACC, SUP, CREDIT, Model, change, div, iso
from .labels import (CUSTOMER_ACTION, FILTER_LABELS, PRIORITY, SUPPLIER_ACTION_OPEN, SUPPLIER_ACTION_OTHER, L, both, name_of, num, pct)

TOP = 10
DIR = ("direction",)


# ------------------------------------------------------------------ small builders
def kpi(id, label, value, fmt, tone="neutral", definition=None, pbi=None, note=None, spark=None):
    return {"id": id, "label": label, "value": value, "fmt": fmt, "tone": tone, "definition": definition, "pbi": pbi, "note": note, "spark": spark}


def tone_sign(v, good_when_positive=True):
    if v is None:
        return "neutral"
    return "good" if (v >= 0) == good_when_positive else "bad"


def months(df):
    return sorted(int(x) for x in df.ym.dropna().unique())


def ym_key(ym):
    return f"{ym // 100}-{ym % 100:02d}"


def by_month(df, fn, order):
    g = {int(k): fn(v) for k, v in df.groupby("ym")}
    return [g.get(m) for m in order]


def items(series, limit=None):
    s = series[series.notna()].sort_values(ascending=False)
    if limit:
        s = s.head(limit)
    return [{"key": str(k), "value": float(v)} for k, v in s.items()]


def cart(id, title, x_kind, x_values, series, span=6, pbi=None, horizontal=False, filter_key=None, insight=None, definition=None, note=None, height=None):
    return {"id": id, "type": "cartesian", "title": title, "x": {"kind": x_kind, "values": x_values}, "series": series, "span": span, "pbi": pbi,
            "horizontal": horizontal, "filter_key": filter_key, "insight": insight, "definition": definition, "note": note, "height": height}


def ser(name, data, fmt, kind="bar", axis=0, colors=None, tone=None):
    return {"name": name, "data": data, "fmt": fmt, "kind": kind, "axis": axis, "colors": colors, "tone": tone}


def pie(id, title, its, fmt, span=4, pbi=None, filter_key=None, insight=None, definition=None, kind="donut", name=None):
    return {"id": id, "type": kind, "title": title, "items": its, "fmt": fmt, "span": span, "pbi": pbi, "filter_key": filter_key,
            "insight": insight, "definition": definition, "name": name}


def table(id, title, columns, rows, span=6, pbi=None, filter_key=None, insight=None, definition=None, page_size=None, note=None, extra=None):
    return {"id": id, "type": "table", "title": title, "columns": columns, "rows": rows, "span": span, "pbi": pbi, "filter_key": filter_key,
            "insight": insight, "definition": definition, "page_size": page_size, "note": note, **(extra or {})}


def col(key, name, fmt="text", align=None):
    return {"key": key, "name": name, "fmt": fmt, "align": align or ("left" if fmt in ("text", "priority", "date") else "right")}


def top_insight(its, total, what_en, what_fr, fmt="money"):
    if not its or not total:
        return None
    a = its[0]
    share = a["value"] / total
    top3 = sum(i["value"] for i in its[:3]) / total
    if len(its) <= 3 or top3 > 1:
        return both(lambda g: f"{name_of(a['key'], g)} leads with {pct(share, g)} of {what_en}." if g == "en" else f"{name_of(a['key'], g)} arrive en tête avec {pct(share, g)} {what_fr}.")
    return both(lambda g: (f"{name_of(a['key'], g)} leads with {pct(share, g)} of {what_en}; the top 3 make {pct(top3, g)}." if g == "en" else
                           f"{name_of(a['key'], g)} arrive en tête avec {pct(share, g)} {what_fr} ; le top 3 pèse {pct(top3, g)}."))


def trend_insight(order, values, what_en, what_fr):
    vals = [(m, v) for m, v in zip(order, values) if v is not None]
    if len(vals) < 2:
        return None
    best = max(vals, key=lambda t: t[1])
    (m1, v1), (m0, v0) = vals[-1], vals[-2]
    ch = change(v1, v0)
    return {"en": f"Best month: {ym_key(best[0])} ({num(best[1], 'en')}). Latest month {ym_key(m1)}: {pct(ch, 'en', signed=True)} vs {ym_key(m0)} for {what_en}.",
            "fr": f"Meilleur mois : {ym_key(best[0])} ({num(best[1], 'fr')}). Dernier mois {ym_key(m1)} : {pct(ch, 'fr', signed=True)} vs {ym_key(m0)} pour {what_fr}."}


def options(values, limit=400):
    vals = sorted({str(v) for v in values if v is not None and str(v) != "nan"})
    return {"options": vals[:limit], "total": len(vals)}


def flt(key, values, label=None):
    return {"key": key, "label": label or FILTER_LABELS[key], **options(values)}


MONTH_DEF = L("Compares the current month to date with the whole previous month, up to the last day with data.",
              "Compare le mois en cours (jusqu'au dernier jour de données) au mois précédent complet.")


# ------------------------------------------------------------------ page 0 · Executive overview (Power BI: Alerts & Follow-up)
def overview(m: Model, F: dict, raw: dict) -> dict:
    ca, sa, low, wk = m.customer_alerts(), m.supplier_alerts(), m.low_stock(), m.weekly()
    week_end = pd.Timestamp(str(raw.get("week"))[:10]) if raw.get("week") else m.asof
    cur_w = float(m.fs[(m.fs.date > week_end - pd.Timedelta(days=7)) & (m.fs.date <= week_end)].PrixTotalHt.sum())
    prev_w = float(m.fs[(m.fs.date > week_end - pd.Timedelta(days=14)) & (m.fs.date <= week_end - pd.Timedelta(days=7))].PrixTotalHt.sum())
    wchg = div(cur_w - prev_w, prev_w)
    c1, c2 = int((ca.level == 4).sum()), int((ca.level == 3).sum())
    s1, s2 = int((sa.level == 4).sum()), int((sa.level == 3).sum())
    urgent = float(ca.loc[ca.level >= 3, "overdue"].sum())
    out_selling = int(((low.qty <= 0) & (low.sold30 > 0)).sum())
    rev_c, rev_p = m.month_pair("fs", {}, m.revenue)
    in_c, _ = m.month_pair("fp", {}, m.incoming)
    out_c, _ = m.month_pair("fp", {}, m.outgoing)
    rev_chg = change(rev_c, rev_p)

    def cust_row(r):
        return {"level": int(r.level), "priority": PRIORITY[int(r.level)], "name": r["name"], "overdue": r.overdue, "days": r.days_overdue,
                "action": CUSTOMER_ACTION[int(r.level)], "balance": r.balance, "due_date": iso(r.due_date), "last_payment": iso(r.last_payment)}

    def sup_reason(r):
        kind = r.reason[0]
        if kind == "open":
            return L(f"{r.reason[1]} transaction(s) still open", f"{r.reason[1]} transaction(s) encore ouverte(s)")
        if kind == "silent":
            return L(f"No payment for {r.reason[1]} days (usually every {r.reason[2]})", f"Aucun paiement depuis {r.reason[1]} jours (habituellement tous les {r.reason[2]})")
        return both(lambda g: f"Takes {pct(r.reason[1], g, 0)} of supplier spend" if g == "en" else f"Représente {pct(r.reason[1], g, 0)} des dépenses fournisseurs")

    def sup_row(r):
        lvl = int(r.level)
        return {"level": lvl, "priority": PRIORITY[lvl], "name": r["name"], "why": sup_reason(r), "days": r.days_overdue,
                "action": (SUPPLIER_ACTION_OPEN if r.open > 0 else SUPPLIER_ACTION_OTHER)[lvl], "paid": r.paid, "share": r.share,
                "last_payment": iso(r.last_payment), "cycle": r.cycle}

    cust = ca.sort_values(["level", "overdue"], ascending=[False, False])
    sup = sa[sa.level.notna()].sort_values(["level", "days_overdue"], ascending=[False, False])
    cust_cols = [col("priority", L("Priority", "Priorité"), "priority"), col("name", L("Customer", "Client")), col("overdue", L("Overdue", "En retard"), "money"),
                 col("days", L("Days late", "Jours de retard"), "int"), col("action", L("Action", "Action"))]
    sup_cols = [col("priority", L("Priority", "Priorité"), "priority"), col("name", L("Supplier", "Fournisseur")), col("why", L("Why", "Pourquoi")),
                col("days", L("Days late", "Jours de retard"), "int"), col("action", L("Action", "Action"))]
    low10 = low.head(TOP)
    wk12 = wk
    best = wk12.loc[wk12.revenue.idxmax()]
    # Overview cards: only 'Products < 3 units' is kept, and it sits in the top strip
    # with the other measures. Customers P1/P2, Overdue P1-P2, Suppliers P1/P2, 'Revenue · selected week' and 'vs previous week' are no longer cards: the alerts stay in the two
    # tables and in 'Urgent alerts', and the weekly revenue and its week-on-week change stay in the weekly revenue chart.
    kpis = []
    pulse = [
        kpi("pulse_revenue", L("Revenue this month (excl. VAT)", "CA du mois (HT)"), rev_c, "money", tone_sign(rev_chg),
            note=both(lambda g: f"{pct(rev_chg, g, signed=True)} vs last month"if g == "en" else f"{pct(rev_chg, g, signed=True)} vs mois dernier"),
            spark=by_month(m.fs, m.revenue, months(m.fs))),
        kpi("pulse_cash", L("Net cash this month", "Trésorerie nette du mois"), in_c - out_c, "money", tone_sign(in_c - out_c),
            note=both(lambda g: f"In {num(in_c, g)} · out {num(out_c, g)}" if g == "en" else f"Entrées {num(in_c, g)} · sorties {num(out_c, g)}"),
            spark=by_month(m.fp, lambda d: m.incoming(d) - m.outgoing(d), months(m.fp))),
        kpi("pulse_alerts", L("Urgent alerts (P1 + P2)", "Alertes urgentes (P1 + P2)"), c1 + c2 + s1 + s2, "int", "bad" if c1 + s1 else "warn" if c2 + s2 else "good",
            note=L(f"{c1 + c2} customers · {s1 + s2} suppliers", f"{c1 + c2} clients · {s1 + s2} fournisseurs")),
        kpi("pulse_stock", L("Best sellers out of stock", "Meilleures ventes en rupture"), out_selling, "int", "bad" if out_selling else "good",
            note=L("Sold in the last 30 days, stock at zero", "Vendus sur 30 jours, stock à zéro")),
        kpi("low_stock", L("Products < 3 units", "Produits < 3 unités"), len(low), "int", "warn", pbi="p0_alerts_009",
            definition=L("Products whose available quantity (balance of their latest stock movement) is below 3 units.",
                         "Produits dont la quantité disponible (solde du dernier mouvement de stock) est inférieure à 3 unités."),
            note=both(lambda g: f"{num(out_selling, g)} sold in the last 30 days are out of stock" if g == "en" else f"{num(out_selling, g)} vendus sur 30 jours sont en rupture")),
    ]
    act = [
        {"kind": "customers", "tone": "bad" if c1 else "warn" if c2 else "good", "target": "customers",
         "text": both(lambda g: ("No urgent customer" if c1 + c2 == 0 else f"Call {c1} now · {c2} this week · {num(urgent, g)} overdue") if g == "en" else
                      ("Aucun client urgent" if c1 + c2 == 0 else f"Appeler {c1} maintenant · {c2} cette semaine · {num(urgent, g)} en retard"))},
        {"kind": "suppliers", "tone": "bad" if s1 else "warn" if s2 else "good", "target": "suppliers",
         "text": L("No urgent supplier" if s1 + s2 == 0 else f"Pay {s1} now · review {s2} this week",
                   "Aucun fournisseur urgent" if s1 + s2 == 0 else f"Payer {s1} maintenant · revoir {s2} cette semaine")},
        {"kind": "stock", "tone": "bad" if out_selling else "good", "target": "sales",
         "text": both(lambda g: f"Reorder {num(out_selling, g)} best sellers now out of stock" if g == "en" else f"Réapprovisionner {num(out_selling, g)} meilleures ventes en rupture")},
    ]
    fam = m.fs.groupby("Famille").PrixTotalHt.sum().sort_values(ascending=False)
    total_rev = m.revenue(m.fs)
    atoms = [{"key": str(k), "value": float(v), "share": div(float(v), total_rev)} for k, v in fam.head(7).items() if v > 0]
    visuals = [
        table("customers_alerts", L("Customers · who to call first", "Clients · qui appeler en premier"), cust_cols, [cust_row(r) for _, r in cust[cust.level >= 3].iterrows()],
              span=6, pbi="p0_alerts_010", extra={"more_rows": [cust_row(r) for _, r in cust[cust.level < 3].iterrows()], "tone_key": "level", "link": "customers"},
              definition=L("Amount owed = sales billed (incl. VAT) minus payments received. Payments are applied to the oldest sales first; the oldest uncovered sale gives the due date (sale date + 30 days). Shows P1 and P2 only.",
                           "Montant dû = ventes facturées (TTC) moins paiements reçus. Les paiements soldent d'abord les ventes les plus anciennes ; la plus ancienne vente non couverte donne l'échéance (date + 30 jours). Affiche P1 et P2."),
              insight=both(lambda g: f"{len(ca)} account customers owe money; {c1 + c2} need a call now or this week." if g == "en" else f"{len(ca)} clients en compte ont un solde dû ; {c1 + c2} sont à appeler maintenant ou cette semaine.")),
        table("suppliers_alerts", L("Suppliers · highest risk first", "Fournisseurs · risque le plus élevé d'abord"), sup_cols, [sup_row(r) for _, r in sup[sup.level >= 3].iterrows()],
              span=6, pbi="p0_alerts_011", extra={"more_rows": [sup_row(r) for _, r in sup[sup.level < 3].iterrows()], "tone_key": "level", "link": "suppliers"},
              definition=L("The amount owed to each supplier is not recorded in your data, so a supplier is flagged when a transaction is still open past the 30-day terms, or when no payment was made for 2x / 3x its usual interval. One level higher if it takes 15%+ of supplier spend.",
                           "Le montant dû à chaque fournisseur n'est pas enregistré dans vos données : un fournisseur est signalé si une transaction reste ouverte au-delà de 30 jours, ou sans paiement depuis 2x / 3x son intervalle habituel. Un niveau de plus s'il pèse 15 %+ des dépenses.")),
        cart("low_stock", L("Low stock · actual stock of the 10 most critical products", "Stock bas · stock réel des 10 produits les plus critiques"), "cat",
             [str(x) for x in low10.Libelle], [ser(L("Actual stock (units)", "Stock réel (unités)"), [float(x) for x in low10.qty], "int",
                                                  colors=["#B42318" if q <= 0 else "#E5484D" for q in low10.qty]),
                                              ser(L("Sold last 30 days", "Vendus sur 30 jours"), [float(x) for x in low10.sold30], "int", kind="line", axis=1)],
             span=6, pbi="p0_alerts_012", horizontal=True,
             definition=L("Products under 3 units, ranked by units sold in the last 30 days so best sellers come first. Dark red = out of stock.",
                          "Produits sous 3 unités, classés par unités vendues sur 30 jours pour faire ressortir les meilleures ventes. Rouge foncé = rupture."),
             insight=both(lambda g: f"{num(len(low), g)} products are under 3 units, {num(int((low.qty <= 0).sum()), g)} of them at zero or below." if g == "en" else
                          f"{num(len(low), g)} produits sont sous 3 unités, dont {num(int((low.qty <= 0).sum()), g)} à zéro ou moins.")),
        cart("weekly_revenue", L("Weekly revenue · last 12 weeks", "CA hebdomadaire · 12 dernières semaines"), "week", [iso(x) for x in wk12.week_end],
             [ser(L("Revenue (excl. VAT)", "CA (HT)"), [float(x) for x in wk12.revenue], "money"),
              ser(L("% vs previous week", "% vs semaine précédente"), [None if pd.isna(x) else float(x) for x in wk12.wow], "pct_signed", kind="line", axis=1)],
             span=6, pbi="p0_alerts_014",
             definition=L("7-day blocks counted back from the last day with data.",
                          "Blocs de 7 jours comptés à rebours depuis le dernier jour de données."),
             insight=both(lambda g: f"Best week ended {iso(best.week_end)} ({num(best.revenue, g)}). Latest week: {pct(wk12.wow.iloc[-1], g, signed=True)}." if g == "en" else
                          f"Meilleure semaine terminée le {iso(best.week_end)} ({num(best.revenue, g)}). Dernière semaine : {pct(wk12.wow.iloc[-1], g, signed=True)}.")),
    ]
    head = both(lambda g: (f"{c1 + c2 + s1 + s2} urgent alerts: {c1} critical customer(s) holding {num(urgent, g)} overdue, {s2 + s1} supplier(s) to review. "
                           f"Revenue this month is {pct(rev_chg, g, signed=True)} vs last month.") if g == "en" else
                (f"{c1 + c2 + s1 + s2} alertes urgentes : {c1} client(s) critique(s) pour {num(urgent, g)} en retard, {s2 + s1} fournisseur(s) à revoir. "
                 f"Le CA du mois est à {pct(rev_chg, g, signed=True)} vs le mois dernier."))
    return {"title": L("Executive overview", "Vue d'ensemble"), "subtitle": L("What needs action today: customers, suppliers and stock", "Ce qui demande une action aujourd'hui : clients, fournisseurs et stock"),
            "pbi_page": "p0_alerts · Alerts & Follow-up", "filters": [], "kpis": kpis, "pulse": pulse, "act": act, "visuals": visuals, "headline": head,
            "context": both(lambda g: f"Alerts calculated on data up to {iso(m.asof)} · Payment terms: {core.PAYMENT_TERMS} days · Amounts incl. VAT" if g == "en" else
                            f"Alertes calculées sur les données jusqu'au {iso(m.asof)} · Délai de paiement : {core.PAYMENT_TERMS} jours · Montants TTC"),
            "molecule": {"total": total_rev, "atoms": atoms}}


# ------------------------------------------------------------------ page 1 · Sales
def sales(m: Model, F: dict, raw: dict) -> dict:
    df = m.sel("fs", F)
    rev, n, qty, avg = m.revenue(df), m.n_sales(df), float(df.SalesQuantity.sum()), m.avg_sale(df)
    rc, rp = m.month_pair("fs", F, m.revenue)
    ac, ap = m.month_pair("fs", F, m.avg_sale)
    rchg, achg = change(rc, rp), (change(ac, ap) if ac is not None and ap else None)
    order = months(df)
    rev_m, n_m = by_month(df, m.revenue, order), by_month(df, m.n_sales, order)
    ch = items(df.groupby("DocumentType").PrixTotalHt.sum())
    prod = items(df.groupby("Libelle").PrixTotalHt.sum(), TOP)
    fam = items(df.groupby("Famille").PrixTotalHt.sum())
    wd = df.groupby("DayOfWeek").PrixTotalHt.sum()
    wd_keys = [str(i) for i in range(1, 8) if i in wd.index]
    daily = df.groupby("date").PrixTotalHt.sum()
    busiest = max(wd_keys, key=lambda k: wd[int(k)]) if wd_keys else None
    kpis = [
        kpi("revenue", L("Revenue (excl. VAT)", "Chiffre d'affaires (HT)"), rev, "money", pbi="p1_sales_008", spark=rev_m,
            definition=L("Sum of the net amount excl. VAT of all sales lines (credit notes and returns are negative).", "Somme du montant net HT de toutes les lignes de vente (avoirs et retours en négatif).")),
        kpi("revenue_change", L("Revenue · vs last month", "CA · vs mois dernier"), rchg, "pct_signed", tone_sign(rchg), MONTH_DEF, "p1_sales_009"),
        kpi("n_sales", L("Number of sales", "Nombre de ventes"), n, "int", pbi="p1_sales_010", spark=n_m,
            definition=L("Distinct sales documents, excluding customer credit notes and returns.", "Documents de vente distincts, hors avoirs clients et retours.")),
        kpi("units", L("Units sold", "Unités vendues"), qty, "int", pbi="p1_sales_011"),
        kpi("avg_sale", L("Average sale (incl. VAT)", "Vente moyenne (TTC)"), avg, "money2", pbi="p1_sales_012",
            definition=L("Revenue incl. VAT divided by the number of sales.", "CA TTC divisé par le nombre de ventes.")),
        kpi("avg_sale_change", L("Average sale · vs last month", "Vente moyenne · vs mois dernier"), achg, "pct_signed", tone_sign(achg), MONTH_DEF, "p1_sales_013"),
    ]
    visuals = [
        cart("revenue_by_month", L("How revenue and sales volume evolve each month", "Évolution mensuelle du CA et du volume de ventes"), "month", [ym_key(x) for x in order],
             [ser(L("Revenue (excl. VAT)", "CA (HT)"), rev_m, "money"), ser(L("Number of sales", "Nombre de ventes"), n_m, "int", kind="line", axis=1)],
             span=8, pbi="p1_sales_014", insight=trend_insight(order, rev_m, "revenue", "le CA")),
        pie("revenue_by_channel", L("Where the revenue comes from", "D'où vient le chiffre d'affaires"), ch, "money", span=4, pbi="p1_sales_015", filter_key="channel",
            insight=top_insight([i for i in ch if i["value"] > 0], rev, "revenue", "du CA"), name=L("Sales channel", "Canal de vente")),
        cart("top_products", L("Top 10 best-selling products", "Top 10 des produits les plus vendus"), "cat", [i["key"] for i in prod],
             [ser(L("Revenue (excl. VAT)", "CA (HT)"), [i["value"] for i in prod], "money")], span=6, pbi="p1_sales_016", horizontal=True, filter_key="product",
             insight=both(lambda g: f"The top 10 products make {pct(div(sum(i['value'] for i in prod), rev), g)} of revenue." if g == "en" else f"Le top 10 des produits représente {pct(div(sum(i['value'] for i in prod), rev), g)} du CA.")),
        pie("revenue_by_family", L("Revenue by product family", "CA par famille de produits"), [i for i in fam if i["value"] > 0], "money", span=6, pbi="p1_sales_017",
            filter_key="famille", kind="treemap", insight=top_insight([i for i in fam if i["value"] > 0], rev, "revenue", "du CA"), name=L("Product family", "Famille")),
        cart("revenue_by_weekday", L("Busiest days of the week", "Jours les plus actifs de la semaine"), "weekday", wd_keys,
             [ser(L("Revenue (excl. VAT)", "CA (HT)"), [float(wd[int(k)]) for k in wd_keys], "money")], span=5, pbi="p1_sales_018",
             insight=both(lambda g: f"{name_of(busiest, g)} is the busiest day with {pct(div(float(wd[int(busiest)]), rev), g)} of revenue." if g == "en" else
                          f"{name_of(busiest, g)} est le jour le plus actif avec {pct(div(float(wd[int(busiest)]), rev), g)} du CA.") if busiest else None),
        {"id": "sales_calendar", "type": "calendar", "title": L("Daily revenue calendar", "Calendrier du CA quotidien"), "span": 7, "fmt": "money", "pbi": None,
         "days": [[iso(d), float(v)] for d, v in daily.items()], "range": [iso(daily.index.min()), iso(daily.index.max())] if len(daily) else None,
         "definition": L("Extra view: revenue excl. VAT of each day. Darker = higher.", "Vue supplémentaire : CA HT de chaque jour. Plus foncé = plus élevé."),
         "insight": both(lambda g: f"Best day: {iso(daily.idxmax())} with {num(float(daily.max()), g)}." if g == "en" else f"Meilleur jour : {iso(daily.idxmax())} avec {num(float(daily.max()), g)}.") if len(daily) else None},
    ]
    head = both(lambda g: f"Revenue is {num(rev, g)} over {num(n, g)} sales. This month is {pct(rchg, g, signed=True)} vs last month; the average sale is {num(avg, g, 2)}." if g == "en" else
                f"Le CA est de {num(rev, g)} pour {num(n, g)} ventes. Ce mois est à {pct(rchg, g, signed=True)} vs le mois dernier ; la vente moyenne est de {num(avg, g, 2)}.")
    filters = [flt("famille", m.products.Famille), flt("segment", [ACC, core.WALK]), flt("channel", m.fs.DocumentType.unique(), L("Sales channel", "Canal de vente")),
               flt("user", m.fs.FullName.unique())]
    return {"title": L("Sales", "Ventes"), "subtitle": L("Revenue, volumes and best sellers", "Chiffre d'affaires, volumes et meilleures ventes"), "pbi_page": "p1_sales · Sales Overview",
            "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head}


# ------------------------------------------------------------------ page 2 · Payments
def payments(m: Model, F: dict, raw: dict) -> dict:
    df = m.sel("fp", F)
    # In Power BI, [Incoming Payments] and [Outgoing Payments] set their own Direction filter, which replaces the Direction slicer
    nd = m.sel("fp", F, drop=DIR)
    inc, out, total = m.incoming(nd), m.outgoing(nd), float(df.PaymentAmount.sum())
    ic, ip = m.month_pair("fp", F, m.incoming, DIR)
    oc, op = m.month_pair("fp", F, m.outgoing, DIR)
    ichg, ochg = change(ic, ip), change(oc, op)
    order = months(nd)
    in_m, out_m = by_month(nd, m.incoming, order), by_month(nd, m.outgoing, order)
    modes = items(df.groupby("Mode").PaymentAmount.sum())
    cnt = df.groupby(["Mode", "Direction"]).size().unstack(fill_value=0)
    cnt = cnt.loc[cnt.sum(axis=1).sort_values(ascending=False).index] if len(cnt) else cnt
    wd = df.groupby("DayOfWeek").PaymentAmount.sum()
    wd_keys = [str(i) for i in range(1, 8) if i in wd.index]
    g = df.groupby("CompanyName")
    partners = pd.DataFrame({"incoming": nd[nd.Direction == "Incoming"].groupby("CompanyName").PaymentAmount.sum(),
                             "outgoing": nd[nd.Direction == "Outgoing"].groupby("CompanyName").PaymentAmount.sum(), "count": g.size()}).fillna({"count": 0})
    partners = partners.sort_values("incoming", ascending=False, na_position="last")
    rows = [{"name": k, "incoming": None if pd.isna(r.incoming) else float(r.incoming), "outgoing": None if pd.isna(r.outgoing) else float(r.outgoing), "count": int(r["count"])}
            for k, r in partners.iterrows()]
    in_modes = nd[nd.Direction == "Incoming"].groupby("Mode").PaymentAmount.sum()
    out_modes = nd[nd.Direction == "Outgoing"].groupby("Mode").PaymentAmount.sum()
    kpis = [
        kpi("received_change", L("Received · vs last month", "Encaissé · vs mois dernier"), ichg, "pct_signed", tone_sign(ichg), MONTH_DEF, "p2_payments_008"),
        kpi("incoming", L("Payments received", "Paiements reçus"), inc, "money", pbi="p2_payments_009", spark=in_m,
            definition=L("Payments that are not purchases: money coming from customers.", "Paiements hors achats : argent reçu des clients.")),
        kpi("outgoing", L("Payments made", "Paiements émis"), out, "money", pbi="p2_payments_010", spark=out_m,
            definition=L("Payments recorded as purchases: money paid to suppliers.", "Paiements enregistrés comme achats : argent versé aux fournisseurs.")),
        kpi("transactions", L("Transactions paid", "Transactions payées"), int(df.TransactionKey.nunique()), "int", pbi="p2_payments_011"),
        kpi("avg_payment", L("Average payment", "Paiement moyen"), div(total, len(df)), "money2", pbi="p2_payments_012"),
        kpi("paid_change", L("Paid out · vs last month", "Décaissé · vs mois dernier"), ochg, "pct_signed",
            "neutral" if ochg is None else ("bad" if ochg > (ichg or 0) else "good"), pbi="p2_payments_013",
            definition=L("Red when payments made grow faster than payments received.", "Rouge quand les décaissements augmentent plus vite que les encaissements.")),
    ]
    visuals = [
        cart("in_out_by_month", L("Money in vs money out, month by month", "Entrées vs sorties d'argent, mois par mois"), "month", [ym_key(x) for x in order],
             [ser(L("Payments received", "Paiements reçus"), in_m, "money", tone="good"), ser(L("Payments made", "Paiements émis"), out_m, "money", tone="bad")],
             span=8, pbi="p2_payments_014",
             insight=both(lambda g: f"Money in exceeded money out in {sum(1 for a, b in zip(in_m, out_m) if (a or 0) > (b or 0))} of {len(order)} months." if g == "en" else
                          f"Les entrées ont dépassé les sorties sur {sum(1 for a, b in zip(in_m, out_m) if (a or 0) > (b or 0))} mois sur {len(order)}.")),
        pie("payments_by_mode", L("How payments are made", "Comment les paiements sont effectués"), modes, "money", span=4, pbi="p2_payments_015", filter_key="mode",
            insight=top_insight(modes, total, "payments", "des paiements"), name=L("Payment method", "Mode de paiement")),
        cart("mode_by_direction", L("Payment methods used, in and out", "Modes de paiement utilisés, entrées et sorties"), "cat", [str(i) for i in cnt.index],
             [ser(name_label, [int(v) for v in cnt[d]] if d in cnt.columns else [0] * len(cnt), "int", tone=t)
              for d, name_label, t in (("Incoming", L("Money in", "Encaissements"), "good"), ("Outgoing", L("Money out", "Décaissements"), "bad"))],
             span=6, pbi="p2_payments_016", horizontal=True, filter_key="mode"),
        cart("payments_by_weekday", L("Payment activity by day of the week", "Activité de paiement par jour de la semaine"), "weekday", wd_keys,
             [ser(L("Total payments", "Total des paiements"), [float(wd[int(k)]) for k in wd_keys], "money")], span=6, pbi="p2_payments_017"),
        table("partners", L("Main payment partners", "Principaux partenaires de paiement"),
              [col("name", L("Customer / supplier", "Client / fournisseur")), col("incoming", L("Payments received", "Paiements reçus"), "money"),
               col("outgoing", L("Payments made", "Paiements émis"), "money"), col("count", L("Number of payments", "Nombre de paiements"), "int")],
              rows, span=7, pbi="p2_payments_018", filter_key="company", page_size=8),
        {"id": "payments_flow", "type": "sankey", "title": L("Where the money flows", "Où circule l'argent"), "span": 5, "fmt": "money", "pbi": None,
         "left": [{"key": str(k), "value": float(v)} for k, v in in_modes.sort_values(ascending=False).items() if v > 0],
         "right": [{"key": str(k), "value": float(v)} for k, v in out_modes.sort_values(ascending=False).items() if v > 0],
         "center": L("Treasury", "Trésorerie"),
         "definition": L("Extra view: money received by payment method on the left, money paid out by method on the right.",
                         "Vue supplémentaire : argent reçu par mode de paiement à gauche, argent versé par mode à droite.")},
    ]
    head = both(lambda g: f"{num(inc, g)} received and {num(out, g)} paid out: net {num(inc - out, g)}. Receipts this month are {pct(ichg, g, signed=True)} vs last month." if g == "en" else
                f"{num(inc, g)} encaissés et {num(out, g)} décaissés : net {num(inc - out, g)}. Les encaissements du mois sont à {pct(ichg, g, signed=True)} vs le mois dernier.")
    filters = [flt("mode", m.fp.Mode.unique()), flt("direction", ["Incoming", "Outgoing"]), flt("segment", m.companies.Segment.unique(), L("Partner type", "Type de partenaire")),
               flt("company", m.fp.CompanyName.unique(), L("Customer / supplier", "Client / fournisseur"))]
    return {"title": L("Payments", "Paiements"), "subtitle": L("Money in, money out and payment methods", "Entrées, sorties et modes de paiement"), "pbi_page": "p2_payments · Payment Overview",
            "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head}


# ------------------------------------------------------------------ page 3 · Suppliers
def suppliers(m: Model, F: dict, raw: dict) -> dict:
    fp, st = m.sel("fp", F), m.sel("st", F)
    out = m.outgoing(fp)
    outg = fp[fp.Direction == "Outgoing"]
    active = int(outg.CompanyKey.nunique())
    ms, end, ps, pe = m.month_window(F)
    month_out = m.between(m.sel("fp", F, dates=False), ms, end)
    month_out = month_out[month_out.Direction == "Outgoing"]
    by_sup_month = month_out.groupby("CompanyName").PaymentAmount.sum()
    top_share = div(float(by_sup_month.max()), float(by_sup_month.sum())) if len(by_sup_month) else None
    top_name = by_sup_month.idxmax() if len(by_sup_month) else None
    st_month = m.between(m.sel("st", F, dates=False), ms, end)
    bought_sold = div(m.units_received(st_month), m.units_sold_stock(st_month))
    recv = st[st.DocumentType == "FactureFour"]
    order = months(recv)
    units_m = by_month(recv, lambda d: float(d.Quantity.sum()), order)
    prods_m = by_month(recv, lambda d: int(d.ProductId.nunique()), order)
    top_paid = items(outg.groupby("CompanyName").PaymentAmount.sum(), TOP)
    fam = items(recv.groupby("Famille").Quantity.sum())
    modes = items(outg.groupby("Mode").PaymentAmount.sum())
    lines = m.purchase_lines()
    from ..ml import categories
    lines = categories.attach(lines, m.version)
    pur = lines.groupby("Supplier").montant_total_ht.sum().sort_values(ascending=False)
    pur_total = float(pur.sum())
    pur10 = pur.head(TOP)
    dep = []
    for cat, g in lines.groupby("category"):
        s = g.groupby("Supplier").montant_total_ht.sum()
        if s.sum() > 0:
            dep.append({"category": cat, "supplier": s.idxmax(), "share": float(s.max() / s.sum()), "amount": float(s.sum())})
    dep.sort(key=lambda d: -d["share"])
    n_pred = int((lines.category_source == "model").sum())
    risky = [d for d in dep if d["share"] >= core.DEPENDENCY_THRESHOLD]
    kpis = [
        kpi("active_suppliers", L("Suppliers paid", "Fournisseurs payés"), active, "int", pbi="p3_suppliers_008",
            definition=L("Distinct companies that received at least one outgoing payment.", "Sociétés distinctes ayant reçu au moins un paiement sortant.")),
        kpi("avg_paid", L("Average paid per supplier", "Montant moyen payé par fournisseur"), div(out, active), "money", pbi="p3_suppliers_009"),
        kpi("top_share", L("Top supplier · share", "Premier fournisseur · part"), top_share, "pct", "neutral" if top_share is None else ("good" if top_share < core.TOP_SUPPLIER_LIMIT else "bad"),
            pbi="p3_suppliers_010", note=L(f"{top_name} · limit 30%", f"{top_name} · limite 30 %") if top_name else None,
            definition=L("Share of this month's supplier payments that went to the #1 supplier. Green below 30%.", "Part des paiements fournisseurs du mois versée au premier fournisseur. Vert sous 30 %.")),
        kpi("invoices", L("Supplier invoices received", "Factures fournisseurs reçues"), int(recv.DocumentId.nunique()), "int", pbi="p3_suppliers_011"),
        kpi("units_received", L("Units received", "Unités reçues"), m.units_received(st), "int", pbi="p3_suppliers_012", spark=units_m,
            definition=L("Quantity of the stock movements created by supplier invoices.", "Quantité des mouvements de stock créés par les factures fournisseurs.")),
        kpi("bought_vs_sold", L("Bought vs sold · this month", "Acheté vs vendu · ce mois"), bought_sold, "pct0",
            "neutral" if bought_sold is None else ("good" if core.BOUGHT_SOLD_LOW <= bought_sold <= core.BOUGHT_SOLD_HIGH else "bad"), pbi="p3_suppliers_013",
            definition=L(f"Units received divided by units sold this month. Green between {round(core.BOUGHT_SOLD_LOW * 100)}% and {round(core.BOUGHT_SOLD_HIGH * 100)}%: buying keeps pace with selling.",
                         f"Unités reçues divisées par unités vendues ce mois. Vert entre {round(core.BOUGHT_SOLD_LOW * 100)} % et {round(core.BOUGHT_SOLD_HIGH * 100)} % : les achats suivent les ventes.")),
    ]
    visuals = [
        cart("top_suppliers_paid", L("Top 10 suppliers by amount paid", "Top 10 des fournisseurs par montant payé"), "cat", [i["key"] for i in top_paid],
             [ser(L("Amount paid", "Montant payé"), [i["value"] for i in top_paid], "money")], span=6, pbi="p3_suppliers_015", horizontal=True, filter_key="company",
             insight=top_insight(top_paid, out, "supplier payments", "des paiements fournisseurs")),
        cart("received_by_month", L("Goods received from suppliers each month", "Marchandises reçues des fournisseurs chaque mois"), "month", [ym_key(x) for x in order],
             [ser(L("Units received", "Unités reçues"), units_m, "int"), ser(L("Different products received", "Produits différents reçus"), prods_m, "int", kind="line", axis=1)],
             span=6, pbi="p3_suppliers_016", insight=trend_insight(order, units_m, "units received", "les unités reçues")),
        cart("received_by_family", L("Units received by product family", "Unités reçues par famille de produits"), "cat", [i["key"] for i in fam],
             [ser(L("Units received", "Unités reçues"), [i["value"] for i in fam], "int")], span=4, pbi="p3_suppliers_017", horizontal=True, filter_key="famille"),
        pie("supplier_pay_modes", L("How suppliers are paid", "Comment les fournisseurs sont payés"), modes, "money", span=3, pbi="p3_suppliers_018", filter_key="mode",
            insight=top_insight(modes, out, "supplier payments", "des paiements fournisseurs"), name=L("Payment method", "Mode de paiement")),
        cart("biggest_suppliers", L("Who are our biggest suppliers?", "Qui sont nos plus gros fournisseurs ?"), "cat", [str(k) for k in pur10.index],
             [ser(L("Purchases (excl. VAT)", "Achats (HT)"), [float(v) for v in pur10], "money",
                  colors=["#A9AFC8" if k == "Fournisseur inconnu" else None for k in pur10.index])], span=5, pbi="p3_suppliers_019", horizontal=True,
             note=L("Purchases read live from your supplier invoices. The page filters do not apply to this chart, as in Power BI.",
                    "Achats lus en direct dans vos factures fournisseurs. Les filtres de la page ne s'appliquent pas, comme dans Power BI."),
             insight=both(lambda g: f"{name_of(pur10.index[0], g)} is the #1 supplier with {pct(div(float(pur10.iloc[0]), pur_total), g)} of purchases." if g == "en" else
                          f"{name_of(pur10.index[0], g)} est le premier fournisseur avec {pct(div(float(pur10.iloc[0]), pur_total), g)} des achats.") if len(pur10) else None),
        cart("supplier_dependency", L("Are we too dependent on one supplier?", "Sommes-nous trop dépendants d'un seul fournisseur ?"), "cat",
             [f"{d['category']} ({d['supplier']})" for d in dep],
             [ser(L("Share of main supplier", "Part du fournisseur principal"), [d["share"] for d in dep], "pct0",
                  colors=["#D64562" if d["share"] >= core.DEPENDENCY_THRESHOLD else None for d in dep])], span=12, pbi="p3_suppliers_020", horizontal=True, height=320,
             definition=L("For each product category, the share of purchases bought from its #1 supplier. Red at 50% or more.",
                          "Pour chaque catégorie de produits, la part des achats réalisée auprès du premier fournisseur. Rouge à 50 % ou plus."),
             note=both(lambda g: (f"Amounts are live from your data. Categories come from your reference list of purchases; {n_pred} new line(s) were categorised automatically by the system."
                                  if g == "en" else
                                  f"Les montants viennent en direct de vos données. Les catégories viennent de votre liste de référence des achats ; {n_pred} nouvelle(s) ligne(s) ont été classées automatiquement par le système.")),
             insight=both(lambda g: (f"{len(risky)} of {len(dep)} categories depend on one supplier for 50% or more: " + ", ".join(d["category"] for d in risky[:3]) + "." if risky else
                                     "No category depends on a single supplier for 50% or more.") if g == "en" else
                          (f"{len(risky)} catégories sur {len(dep)} dépendent d'un seul fournisseur à 50 % ou plus : " + ", ".join(d["category"] for d in risky[:3]) + "." if risky else
                           "Aucune catégorie ne dépend d'un seul fournisseur à 50 % ou plus."))),
    ]
    head = both(lambda g: (f"{active} suppliers were paid {num(out, g)}. The #1 supplier takes {pct(top_share, g)} of this month's payments; "
                           f"{len(risky)} product categories rely on a single supplier for half or more of their purchases.") if g == "en" else
                (f"{active} fournisseurs ont été payés {num(out, g)}. Le premier fournisseur reçoit {pct(top_share, g)} des paiements du mois ; "
                 f"{len(risky)} catégories dépendent d'un seul fournisseur pour la moitié ou plus de leurs achats."))
    sup_names = m.companies.loc[m.companies.Segment == SUP, "CompanyName"]
    filters = [flt("company", sup_names, L("Supplier", "Fournisseur")), flt("mode", m.fp.Mode.unique()), flt("famille", m.products.Famille), flt("marque", m.products.Marque)]
    return {"title": L("Supplier management", "Gestion des fournisseurs"), "subtitle": L("Purchases, payments and dependency on suppliers", "Achats, paiements et dépendance aux fournisseurs"),
            "pbi_page": "p3_suppliers · Supplier Management", "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head}


# ------------------------------------------------------------------ page 4 · Pricing
def pricing(m: Model, F: dict, raw: dict) -> dict:
    df = m.sel("fs", F)
    rev, qty, disc = m.revenue(df), float(df.SalesQuantity.sum()), float(df.DiscountAmount.sum())
    rate = m.discount_rate(df)
    ms, end, ps, pe = m.month_window(F)
    nod = m.sel("fs", F, dates=False)
    cur, prev = m.between(nod, ms, end), m.between(nod, ps, pe)
    share_c = div(float(cur.loc[cur.DiscountAmount > 0, "PrixTotalHt"].sum()), m.revenue(cur))
    share_p = div(float(prev.loc[prev.DiscountAmount > 0, "PrixTotalHt"].sum()), m.revenue(prev))
    rc, rp = m.discount_rate(cur), m.discount_rate(prev)
    pts = (rc or 0.0) * 100 - (rp or 0.0) * 100 if (rc is not None or rp is not None) else None
    pos = df[df.PrixHt > 0].groupby("ProductKey").PrixHt.min()
    mx = df.groupby("ProductKey").PrixHt.max()
    spread = ((mx - pos) / pos).dropna()
    changed = int((spread > 0.001).sum())
    order = months(df)
    price_m = by_month(df, lambda d: div(m.revenue(d), float(d.SalesQuantity.sum())), order)
    rate_m = by_month(df, m.discount_rate, order)
    fam = df.groupby("Famille").agg(rev=("PrixTotalHt", "sum"), disc=("DiscountAmount", "sum"), qty=("SalesQuantity", "sum"))
    points = [{"key": str(k), "x": float(r.rev), "y": div(float(r.disc), float(r.rev + r.disc)), "size": float(r.qty)} for k, r in fam.iterrows()]
    chan = df.groupby("DocumentType").agg(rev=("PrixTotalHt", "sum"), disc=("DiscountAmount", "sum"))
    chan["rate"] = chan.disc / (chan.rev + chan.disc).where((chan.rev + chan.disc).abs() > 1e-9)
    chan = chan[chan.rate.notna()].sort_values("rate", ascending=False)
    g = df.groupby(["Libelle", "Famille"], dropna=False)
    t = g.agg(rev=("PrixTotalHt", "sum"), disc=("DiscountAmount", "sum"), qty=("SalesQuantity", "sum"), pmax=("PrixHt", "max"))
    t["pmin"] = df[df.PrixHt > 0].groupby(["Libelle", "Famille"], dropna=False).PrixHt.min()
    t["spread"] = (t.pmax - t.pmin) / t.pmin
    t["avg"] = t.rev / t.qty.where(t.qty != 0)
    t["rate"] = t.disc / (t.rev + t.disc).where((t.rev + t.disc).abs() > 1e-9)
    t = t.reset_index().sort_values(["rate", "rev"], ascending=[False, False], na_position="last")
    f = lambda v: None if pd.isna(v) else float(v)
    rows = [{"product": r.Libelle, "famille": r.Famille, "pmin": f(r.pmin), "pmax": f(r.pmax), "spread": f(r.spread), "avg": f(r.avg), "rate": f(r.rate),
             "qty": f(r.qty), "rev": f(r.rev)} for r in t.itertuples()]
    kpis = [
        kpi("discounted_share", L("Revenue sold at a discount", "CA vendu avec remise"), share_c, "pct",
            "neutral" if share_c is None else ("bad" if (share_p is not None and share_c > share_p) else "good"), pbi="p4_pricing_008",
            definition=L("Share of this month's revenue that comes from lines with a discount. Red when higher than last month.",
                         "Part du CA du mois provenant de lignes avec remise. Rouge si supérieure au mois dernier."),
            note=both(lambda g: f"Last month: {pct(share_p, g)}" if g == "en" else f"Mois dernier : {pct(share_p, g)}")),
        kpi("avg_price", L("Avg selling price (excl. VAT)", "Prix de vente moyen (HT)"), div(rev, qty), "price", pbi="p4_pricing_009", spark=price_m,
            definition=L("Revenue excl. VAT divided by units sold: the price really obtained after discounts.", "CA HT divisé par les unités vendues : le prix réellement obtenu après remises.")),
        kpi("discount_change", L("Discount rate · vs last month", "Taux de remise · vs mois dernier"), pts, "pts", "neutral" if pts is None else ("bad" if pts > 0 else "good"),
            MONTH_DEF, "p4_pricing_010"),
        kpi("discount_amount", L("Discounts given", "Remises accordées"), disc, "money", pbi="p4_pricing_011"),
        kpi("discount_rate", L("Discount rate", "Taux de remise"), rate, "pct", pbi="p4_pricing_012", spark=rate_m,
            definition=L("Discount amount divided by revenue before discount.", "Montant des remises divisé par le CA avant remise.")),
        kpi("price_changes", L("Products with price changes", "Produits avec changement de prix"), changed, "int", pbi="p4_pricing_013",
            definition=L("Products sold at more than one unit price in the period (highest vs lowest price above zero).", "Produits vendus à plus d'un prix unitaire sur la période (prix le plus haut vs le plus bas, hors zéro).")),
    ]
    worst = max((p for p in points if p["y"] is not None and p["x"] > 0), key=lambda p: p["y"], default=None)
    visuals = [
        {"id": "revenue_vs_discount", "type": "scatter", "title": L("Revenue vs discount by product family", "CA vs remise par famille de produits"), "span": 6, "pbi": "p4_pricing_014",
         "points": points, "x": {"name": L("Revenue (excl. VAT)", "CA (HT)"), "fmt": "money", "log": True}, "y": {"name": L("Discount rate", "Taux de remise"), "fmt": "pct"},
         "size": {"name": L("Units sold", "Unités vendues"), "fmt": "int"}, "filter_key": "famille",
         "insight": both(lambda g: f"{worst['key']} has the highest discount rate ({pct(worst['y'], g)}) for {num(worst['x'], g)} of revenue." if g == "en" else
                         f"{worst['key']} a le taux de remise le plus élevé ({pct(worst['y'], g)}) pour {num(worst['x'], g)} de CA.") if worst else None},
        cart("discount_by_channel", L("Discount rate by sales channel", "Taux de remise par canal de vente"), "cat", [str(k) for k in chan.index],
             [ser(L("Discount rate", "Taux de remise"), [float(v) for v in chan.rate], "pct")], span=6, pbi="p4_pricing_015", horizontal=True, filter_key="channel"),
        cart("price_trend", L("Selling price and discount trend", "Tendance du prix de vente et des remises"), "month", [ym_key(x) for x in order],
             [ser(L("Avg selling price (excl. VAT)", "Prix de vente moyen (HT)"), price_m, "price"), ser(L("Discount rate", "Taux de remise"), rate_m, "pct", kind="line", axis=1)],
             span=12, pbi="p4_pricing_016", height=300),
        table("pricing_review", L("Pricing review: most discounted products first", "Revue des prix : produits les plus remisés d'abord"),
              [col("product", L("Product", "Produit")), col("famille", L("Product family", "Famille")), col("pmin", L("Lowest unit price", "Prix unitaire min"), "price"),
               col("pmax", L("Highest unit price", "Prix unitaire max"), "price"), col("spread", L("Price spread", "Écart de prix"), "pct"),
               col("avg", L("Avg selling price", "Prix de vente moyen"), "price"), col("rate", L("Discount rate", "Taux de remise"), "pct"),
               col("qty", L("Units sold", "Unités vendues"), "int"), col("rev", L("Revenue (excl. VAT)", "CA (HT)"), "money")],
              rows, span=12, pbi="p4_pricing_017", filter_key="product", page_size=12),
    ]
    head = both(lambda g: (f"{num(disc, g)} of discounts were given, a rate of {pct(rate, g)}. {pct(share_c, g)} of this month's revenue was sold at a discount "
                           f"({pct(share_p, g)} last month); {num(changed, g)} products were sold at more than one price.") if g == "en" else
                (f"{num(disc, g)} de remises accordées, soit un taux de {pct(rate, g)}. {pct(share_c, g)} du CA du mois a été vendu avec remise "
                 f"({pct(share_p, g)} le mois dernier) ; {num(changed, g)} produits ont été vendus à plus d'un prix."))
    filters = [flt("famille", m.products.Famille), flt("marque", m.products.Marque), flt("channel", m.fs.DocumentType.unique()), flt("product", m.fs.Libelle.unique())]
    return {"title": L("Product pricing", "Prix des produits"), "subtitle": L("Selling prices, discounts and products to review", "Prix de vente, remises et produits à revoir"),
            "pbi_page": "p4_pricing · Product Price Management", "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head}


# ------------------------------------------------------------------ page 5 · Cash & collections
def cash(m: Model, F: dict, raw: dict) -> dict:
    df, tx = m.sel("fp", F), m.sel("tx", F)
    nd = m.sel("fp", F, drop=DIR)  # in / out measures replace the Direction slicer, as in Power BI
    inc, out = m.incoming(nd), m.outgoing(nd)
    net = inc - out
    kept = lambda d: div(m.incoming(d) - m.outgoing(d), m.incoming(d))
    kc, kp = m.month_pair("fp", F, kept, DIR)
    cc, cp = m.month_pair("fp", F, lambda d: float(d.CashOperationAmount.sum()))
    cchg = change(cc, cp)
    n_tx = len(tx)
    paid = int(tx.IsPayed.sum())
    unpaid = n_tx - paid
    dnp = int((~tx.IsPayed & tx.IsDestocked).sum())
    order = months(df)
    net_m = by_month(nd, lambda d: m.incoming(d) - m.outgoing(d), order)
    alld = m.sel("fp", F, dates=False, drop=DIR)
    lim = m.max_date(F)
    cum = []
    for ym in order:
        month_end = min(lim, m.dates.loc[m.dates.ym == ym, "date"].max())
        d = alld[alld.date <= month_end]
        cum.append(m.incoming(d) - m.outgoing(d))
    status = [{"key": str(k), "value": int(v)} for k, v in tx.Status.value_counts().items()]
    open_paid = items(df[~df.IsPayed].groupby("CompanyName").PaymentAmount.sum(), TOP)
    total = float(df.PaymentAmount.sum())
    mode_rows = []
    for k, g in nd.groupby("Mode"):
        i, o = m.incoming(g), m.outgoing(g)
        mode_rows.append({"mode": k, "incoming": i, "outgoing": o, "net": i - o, "share": div(float(df.loc[df.Mode == k, "PaymentAmount"].sum()), total)})
    mode_rows.sort(key=lambda r: -r["net"])
    cash_m = by_month(df, lambda d: float(d.CashOperationAmount.sum()), order)
    rate = div(paid, n_tx)
    kpis = [
        kpi("net_cash", L("Net cash flow (in − out)", "Flux de trésorerie net (entrées − sorties)"), net, "money", tone_sign(net), pbi="p5_cash_008", spark=net_m,
            definition=L("Payments received minus payments made.", "Paiements reçus moins paiements émis.")),
        kpi("cash_kept", L("Cash kept · this month", "Trésorerie conservée · ce mois"), kc, "pct",
            "neutral" if kc is None else ("bad" if (kp is not None and kc < kp) or kc < 0 else "good"), pbi="p5_cash_009",
            definition=L("Of every 100 received this month, how much stayed after paying suppliers. Red when lower than last month or negative.",
                         "Sur 100 encaissés ce mois, ce qui reste après paiement des fournisseurs. Rouge si inférieur au mois dernier ou négatif."),
            note=both(lambda g: f"Last month: {pct(kp, g)}" if g == "en" else f"Mois dernier : {pct(kp, g)}")),
        kpi("settlement", L("Transactions fully paid", "Transactions entièrement payées"), rate, "pct", pbi="p5_cash_010",
            definition=L("Paid transactions divided by all transactions. This count ignores the period and company filters (the transaction table has no date or company).",
                         "Transactions payées divisées par toutes les transactions. Ce compte ignore les filtres période et société (la table des transactions n'a ni date ni société).")),
        kpi("unpaid", L("Unpaid transactions", "Transactions impayées"), unpaid, "int", "warn" if unpaid else "good", pbi="p5_cash_011"),
        kpi("delivered_not_paid", L("Delivered but not paid", "Livrées mais non payées"), dnp, "int", "bad" if dnp else "good", pbi="p5_cash_012",
            definition=L("Transactions whose goods left the stock but that are not marked as paid.", "Transactions dont la marchandise est sortie du stock mais non marquées payées.")),
        kpi("cash_register", L("Cash register · vs last month", "Caisse · vs mois dernier"), cchg, "pct_signed", tone_sign(cchg), MONTH_DEF, "p5_cash_013"),
    ]
    visuals = [
        cart("cash_by_month", L("Monthly cash flow and running cash position", "Flux de trésorerie mensuel et position cumulée"), "month", [ym_key(x) for x in order],
             [ser(L("Net cash flow (in − out)", "Flux net (entrées − sorties)"), net_m, "money", colors=["#D64562" if (v or 0) < 0 else None for v in net_m]),
              ser(L("Cumulative cash position", "Position de trésorerie cumulée"), cum, "money", kind="line", axis=1)], span=8, pbi="p5_cash_014",
             insight=both(lambda g: f"{sum(1 for v in net_m if (v or 0) < 0)} of {len(order)} months had a negative net cash flow; the running position ends at {num(cum[-1], g)}." if g == "en" else
                          f"{sum(1 for v in net_m if (v or 0) < 0)} mois sur {len(order)} ont un flux net négatif ; la position cumulée termine à {num(cum[-1], g)}.") if order else None),
        pie("tx_status", L("How many transactions are settled", "Combien de transactions sont soldées"), status, "int", span=4, pbi="p5_cash_015", filter_key="status",
            name=L("Settlement status", "Statut de règlement")),
        cart("open_partly_paid", L("Open transactions already partly paid (top 10)", "Transactions ouvertes déjà partiellement payées (top 10)"), "cat", [i["key"] for i in open_paid],
             [ser(L("Paid so far", "Payé à ce jour"), [i["value"] for i in open_paid], "money")], span=6, pbi="p5_cash_016", horizontal=True, filter_key="company",
             definition=L("Payments recorded on transactions that are still not marked as paid.", "Paiements enregistrés sur des transactions encore non marquées payées.")),
        table("net_by_mode", L("Net cash by payment method", "Trésorerie nette par mode de paiement"),
              [col("mode", L("Payment method", "Mode de paiement")), col("incoming", L("Money in", "Entrées"), "money"), col("outgoing", L("Money out", "Sorties"), "money"),
               col("net", L("Net cash flow", "Flux net"), "money"), col("share", L("Share of payments", "Part des paiements"), "pct")],
              mode_rows, span=6, pbi="p5_cash_017", filter_key="mode", extra={"tone_col": "net"}),
        cart("cash_ops_by_month", L("Cash register operations by month", "Opérations de caisse par mois"), "month", [ym_key(x) for x in order],
             [ser(L("Cash register operations", "Opérations de caisse"), cash_m, "money")], span=12, pbi="p5_cash_018", height=260),
    ]
    head = both(lambda g: (f"Net cash flow is {num(net, g)}. {pct(rate, g)} of transactions are fully paid; {num(unpaid, g)} are unpaid, "
                           f"including {num(dnp, g)} already delivered.") if g == "en" else
                (f"Le flux de trésorerie net est de {num(net, g)}. {pct(rate, g)} des transactions sont entièrement payées ; {num(unpaid, g)} sont impayées, "
                 f"dont {num(dnp, g)} déjà livrées."))
    filters = [flt("direction", ["Incoming", "Outgoing"]), flt("mode", m.fp.Mode.unique()), flt("status", m.tx.Status.unique()), flt("company", m.fp.CompanyName.unique())]
    return {"title": L("Cash & collections", "Trésorerie et recouvrement"), "subtitle": L("Cash flow, settlements and open transactions", "Flux de trésorerie, règlements et transactions ouvertes"),
            "pbi_page": "p5_cash · Cash & Collections", "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head}


# ------------------------------------------------------------------ page 6 · Customers
def customers(m: Model, F: dict, raw: dict) -> dict:
    df, fp = m.sel("fs", F), m.sel("fp", F)
    # [Account Customers] and the account-revenue measures set Segment = "Account customer" themselves (replaces the Segment slicer)
    ns = m.sel("fs", F, drop=("segment",))
    acc = ns[ns.Segment == ACC]
    n_acc = int(acc.CompanyKey.nunique())
    acc_rev = m.revenue(acc)
    by_name = df[df.Segment == ACC].groupby("CompanyName").PrixTotalHt.sum()
    top_share = div(float(by_name.max()), acc_rev) if len(by_name) else None
    last = df.groupby("CompanyName").date.max()
    days = (m.dim_max - last).dt.days
    avg_days = float(days.mean()) if len(days) else None
    fpd = m.sel("fp", F, drop=DIR)
    open_cust = int(fpd[(~fpd.IsPayed) & (fpd.Direction == "Incoming")].CompanyKey.nunique())
    ms, end, ps, pe = m.month_window(F)
    nod = m.sel("fs", F, dates=False)
    real = nod[(nod.Segment == ACC) & ~nod.DocumentType.isin(CREDIT)]
    before = set(m.between(real, ps, pe).CompanyKey)
    recent = set(m.between(real, ms, end).CompanyKey)
    retained = len(before & recent)
    retention = div(retained, len(before))
    ac, ap = m.month_pair("fs", F, lambda d: m.revenue(d[d.Segment == ACC]))
    achg = change(ac, ap)
    total = m.revenue(df)
    g = df.groupby(["CompanyName", "Segment"])
    rank = g.agg(rev=("PrixTotalHt", "sum"), ttc=("PrixTotalTtc", "sum"), last=("date", "max")).reset_index().sort_values("rev", ascending=False)
    rank["rank"] = rank.rev.rank(method="dense", ascending=False).astype(int)
    nsale = df[~df.DocumentType.isin(CREDIT)].groupby(["CompanyName", "Segment"]).DocumentKey.nunique()
    rows, pts = [], []
    for r in rank.itertuples():
        n = int(nsale.get((r.CompanyName, r.Segment), 0))
        rows.append({"rank": int(r.rank), "name": r.CompanyName, "segment": r.Segment, "rev": float(r.rev), "share": div(float(r.rev), total), "sales": n,
                     "days": int((m.dim_max - r.last).days)})
        if n:
            pts.append({"key": r.CompanyName, "x": n, "y": div(float(r.ttc), n), "size": float(r.rev)})
    # customers to win back: bought last month, nothing this month
    prev_rev = m.between(nod[nod.Segment == ACC], ps, pe).groupby("CompanyName").PrixTotalHt.sum()
    recent_names = set(m.between(real, ms, end).CompanyName)
    upto = nod[nod.date <= end].groupby("CompanyName").date.max()
    lost = [{"name": k, "rev": float(v), "last": iso(upto.get(k)), "days": int((end - upto.get(k)).days)} for k, v in prev_rev.items() if v > 0 and k not in recent_names]
    lost.sort(key=lambda r: -r["rev"])
    order = months(df)
    acc_m = by_month(ns, lambda d: int(d[d.Segment == ACC].CompanyKey.nunique()), order)
    rpc_m = by_month(ns, lambda d: div(m.revenue(d[d.Segment == ACC]), int(d[d.Segment == ACC].CompanyKey.nunique())), order)
    seg = items(df.groupby("Segment").PrixTotalHt.sum())
    kpis = [
        kpi("retention", L("Retained from last month", "Fidélisés depuis le mois dernier"), retention, "pct",
            "neutral" if retention is None else ("good" if retention >= core.RETENTION_TARGET else "bad"), pbi="p6_customers_008",
            definition=L("Account customers who bought last month and bought again this month. Target 50%.", "Clients en compte ayant acheté le mois dernier et de nouveau ce mois. Objectif 50 %."),
            note=L(f"Kept {retained} of {len(before)} · {len(before) - retained} lost", f"{retained} conservés sur {len(before)} · {len(before) - retained} perdus")),
        kpi("account_customers", L("Active account customers", "Clients en compte actifs"), n_acc, "int", pbi="p6_customers_009", spark=acc_m),
        kpi("account_rev_change", L("Account rev. · vs last month", "CA comptes · vs mois dernier"), achg, "pct_signed", tone_sign(achg), MONTH_DEF, "p6_customers_010"),
        kpi("top_customer_share", L("Largest customer share", "Part du plus gros client"), top_share, "pct", pbi="p6_customers_011",
            note=L(str(by_name.idxmax()), str(by_name.idxmax())) if len(by_name) else None,
            definition=L("Share of account-customer revenue made with the largest customer.", "Part du CA des clients en compte réalisée avec le plus gros client.")),
        kpi("avg_days", L("Avg days since last purchase", "Jours moyens depuis le dernier achat"), avg_days, "days", pbi="p6_customers_012"),
        kpi("open_invoices", L("Customers with open invoices", "Clients avec factures ouvertes"), open_cust, "int", "warn" if open_cust else "good", pbi="p6_customers_013",
            definition=L("Customers with at least one payment on a transaction that is not fully paid.", "Clients ayant au moins un paiement sur une transaction non entièrement payée.")),
    ]
    visuals = [
        table("customer_ranking", L("Customer ranking", "Classement des clients"),
              [col("rank", L("Rank", "Rang"), "int"), col("name", L("Customer", "Client")), col("segment", L("Type", "Type")), col("rev", L("Revenue (excl. VAT)", "CA (HT)"), "money"),
               col("share", L("Share", "Part"), "pct"), col("sales", L("Sales", "Ventes"), "int"), col("days", L("Days since last purchase", "Jours depuis le dernier achat"), "int")],
              rows, span=7, pbi="p6_customers_014", filter_key="company", page_size=9, extra={"warn_col": "days", "warn_above": 30}),
        table("win_back", L("Customers to win back", "Clients à reconquérir"),
              [col("name", L("Customer", "Client")), col("rev", L("Revenue last month", "CA du mois dernier"), "money"), col("last", L("Last purchase", "Dernier achat"), "date"),
               col("days", L("Days silent", "Jours sans achat"), "int")], lost, span=5, pbi="p6_customers_015", filter_key="company", page_size=9,
              insight=both(lambda g: f"Kept {retained} of {len(before)} last-month buyers · {len(before) - retained} did not buy this month, biggest first." if g == "en" else
                           f"{retained} acheteurs du mois dernier conservés sur {len(before)} · {len(before) - retained} n'ont pas acheté ce mois, les plus gros d'abord.")),
        pie("revenue_by_segment", L("Revenue by customer type", "CA par type de client"), seg, "money", span=4, pbi="p6_customers_016", filter_key="segment",
            insight=top_insight(seg, total, "revenue", "du CA"), name=L("Customer type", "Type de client")),
        {"id": "frequency_vs_basket", "type": "scatter", "title": L("Buying frequency vs average sale", "Fréquence d'achat vs vente moyenne"), "span": 8, "pbi": "p6_customers_017",
         "points": pts, "x": {"name": L("Number of sales", "Nombre de ventes"), "fmt": "int", "log": True}, "y": {"name": L("Average sale (incl. VAT)", "Vente moyenne (TTC)"), "fmt": "money2", "log": True},
         "size": {"name": L("Revenue (excl. VAT)", "CA (HT)"), "fmt": "money"}, "filter_key": "company"},
        cart("accounts_by_month", L("Active account customers and revenue per customer", "Clients en compte actifs et CA par client"), "month", [ym_key(x) for x in order],
             [ser(L("Active account customers", "Clients en compte actifs"), acc_m, "int"), ser(L("Revenue per account customer", "CA par client en compte"), rpc_m, "money", kind="line", axis=1)],
             span=12, pbi="p6_customers_018", height=280),
    ]
    head = both(lambda g: (f"{n_acc} account customers are active. {pct(retention, g)} of last month's buyers came back this month; "
                           f"{len(lost)} customers are worth {num(sum(r['rev'] for r in lost), g)} of last month's revenue and have not bought since.") if g == "en" else
                (f"{n_acc} clients en compte sont actifs. {pct(retention, g)} des acheteurs du mois dernier sont revenus ce mois ; "
                 f"{len(lost)} clients représentant {num(sum(r['rev'] for r in lost), g)} de CA le mois dernier n'ont pas racheté."))
    cust = m.companies[m.companies.Segment != SUP]
    filters = [flt("segment", [ACC, core.WALK]), flt("company", cust.CompanyName, L("Customer", "Client")), flt("ville", cust.Ville), flt("user", m.fs.FullName.unique())]
    return {"title": L("Customer management", "Gestion des clients"), "subtitle": L("Who buys, how much, and who to win back", "Qui achète, combien, et qui reconquérir"),
            "pbi_page": "p6_customers · Customer Management", "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head}


# ------------------------------------------------------------------ Stock (new page, not in the Power BI report: built from the same stock movements)
def stock(m: Model, F: dict, raw: dict) -> dict:
    st = m.sel("st", F)
    lv = m.stock_levels()
    for key, column in (("famille", "Famille"), ("marque", "Marque"), ("product", "Libelle")):
        if key in F:
            lv = lv[lv[column].isin(F[key])]
    have, out = lv[lv.qty > 0], lv[lv.qty <= 0]
    low = have[have.qty < core.LOW_STOCK_THRESHOLD]
    units = float(have.qty.sum())
    negative = int((lv.qty < 0).sum())
    out_selling = int(((lv.qty <= 0) & (lv.sold30 > 0)).sum())
    dormant = have[have.idle >= core.DORMANT_DAYS].sort_values(["qty", "idle"], ascending=False)
    dormant_units = float(dormant.qty.sum())
    recv, sold = m.units_received(st), m.units_sold_stock(st)
    ms, end, _, _ = m.month_window(F)
    st_month = m.between(m.sel("st", F, dates=False), ms, end)
    bought_sold = div(m.units_received(st_month), m.units_sold_stock(st_month))
    order = months(st)
    recv_m, sold_m = by_month(st, m.units_received, order), by_month(st, m.units_sold_stock, order)
    fam = items(have.groupby("Famille").qty.sum())
    crit = lv[lv.qty < core.LOW_STOCK_THRESHOLD].sort_values(["sold30", "qty"], ascending=[False, True]).head(TOP)
    moving = have[have.sold30 > 0].copy()
    moving["days_left"] = moving.qty / (moving.sold30 / 30)
    short = moving.sort_values(["days_left", "sold30"], ascending=[True, False]).head(TOP)
    full = lv.copy()
    full["days_left"] = np.where((full.qty > 0) & (full.sold30 > 0), full.qty / (full.sold30 / 30).replace(0, np.nan), np.nan)
    full = full.sort_values(["sold30", "qty"], ascending=[False, True])

    def row(r, with_cover=False):
        d = {"product": r.Libelle, "family": r.Famille, "brand": r.Marque, "qty": float(r.qty), "sold30": float(r.sold30), "last_move": iso(r.last_move), "idle": int(r.idle)}
        if with_cover:
            d["days_left"] = None if pd.isna(r.days_left) else float(r.days_left)
        return d

    kpis = [
        kpi("in_stock", L("Products in stock", "Produits en stock"), len(have), "int",
            definition=L("Products whose available quantity is above zero. The available quantity is the balance of the product's latest stock movement.",
                         "Produits dont la quantité disponible est supérieure à zéro. La quantité disponible est le solde du dernier mouvement de stock du produit."),
            note=both(lambda g: f"out of {num(len(lv), g)} products with a stock history" if g == "en" else f"sur {num(len(lv), g)} produits ayant un historique de stock")),
        kpi("units", L("Units in stock", "Unités en stock"), units, "int",
            definition=L("Sum of the available quantity of the products in stock.", "Somme de la quantité disponible des produits en stock.")),
        kpi("out", L("Products out of stock", "Produits en rupture"), len(out), "int", "bad" if len(out) else "good",
            definition=L("Products whose available quantity is zero or below.", "Produits dont la quantité disponible est à zéro ou moins."),
            note=both(lambda g: f"{num(negative, g)} show a negative quantity: check them" if g == "en" else f"{num(negative, g)} affichent une quantité négative : à vérifier") if negative else None),
        kpi("low", L("Products with 1 or 2 units left", "Produits à 1 ou 2 unités"), len(low), "int", "warn" if len(low) else "good",
            definition=L("Products still in stock but under 3 units.", "Produits encore en stock mais sous 3 unités.")),
        kpi("out_selling", L("Best sellers out of stock", "Meilleures ventes en rupture"), out_selling, "int", "bad" if out_selling else "good",
            definition=L("Products sold in the last 30 days whose stock is now at zero or below: reorder them first.",
                         "Produits vendus sur les 30 derniers jours dont le stock est maintenant à zéro ou moins : à réapprovisionner en premier.")),
        kpi("dormant", L("Dormant products", "Produits dormants"), len(dormant), "int", "warn" if len(dormant) else "good",
            definition=L(f"Products in stock with no stock movement for {core.DORMANT_DAYS} days or more.", f"Produits en stock sans aucun mouvement depuis {core.DORMANT_DAYS} jours ou plus."),
            note=both(lambda g: f"{num(dormant_units, g)} units not moving" if g == "en" else f"{num(dormant_units, g)} unités immobiles")),
        kpi("units_received", L("Units received", "Unités reçues"), recv, "int", spark=recv_m,
            definition=L("Quantity of the stock movements created by supplier invoices, over the selected period.", "Quantité des mouvements de stock créés par les factures fournisseurs, sur la période choisie.")),
        kpi("units_sold", L("Units sold", "Unités vendues"), sold, "int", spark=sold_m,
            definition=L("Quantity that left the stock through counter sales, delivery notes and customer invoices, over the selected period.",
                         "Quantité sortie du stock par ventes comptoir, bons de livraison et factures clients, sur la période choisie.")),
        kpi("bought_vs_sold", L("Bought vs sold · this month", "Acheté vs vendu · ce mois"), bought_sold, "pct0",
            "neutral" if bought_sold is None else ("good" if core.BOUGHT_SOLD_LOW <= bought_sold <= core.BOUGHT_SOLD_HIGH else "bad"),
            definition=L(f"Units received divided by units sold this month. Green between {round(core.BOUGHT_SOLD_LOW * 100)}% and {round(core.BOUGHT_SOLD_HIGH * 100)}%: buying keeps pace with selling.",
                         f"Unités reçues divisées par unités vendues ce mois. Vert entre {round(core.BOUGHT_SOLD_LOW * 100)} % et {round(core.BOUGHT_SOLD_HIGH * 100)} % : les achats suivent les ventes.")),
    ]
    cols_list = [col("product", L("Product", "Produit")), col("family", L("Family", "Famille")), col("brand", L("Brand", "Marque")), col("qty", L("In stock", "En stock"), "int"),
                 col("sold30", L("Sold · 30 days", "Vendus · 30 jours"), "int"), col("days_left", L("Days of stock left", "Jours de stock restants"), "int"),
                 col("last_move", L("Last movement", "Dernier mouvement"), "date")]
    cols_dormant = [col("product", L("Product", "Produit")), col("family", L("Family", "Famille")), col("qty", L("In stock", "En stock"), "int"),
                    col("last_move", L("Last movement", "Dernier mouvement"), "date"), col("idle", L("Days without movement", "Jours sans mouvement"), "int")]
    visuals = [
        cart("in_out_by_month", L("Units received vs units sold, month by month", "Unités reçues vs unités vendues, mois par mois"), "month", [ym_key(x) for x in order],
             [ser(L("Units received", "Unités reçues"), recv_m, "int"), ser(L("Units sold", "Unités vendues"), sold_m, "int")], span=7,
             definition=L("Received = supplier invoices. Sold = counter sales, delivery notes and customer invoices.", "Reçues = factures fournisseurs. Vendues = ventes comptoir, bons de livraison et factures clients."),
             insight=both(lambda g: f"Over the period: {num(recv, g)} units received and {num(sold, g)} units sold." if g == "en" else f"Sur la période : {num(recv, g)} unités reçues et {num(sold, g)} unités vendues.")),
        pie("stock_by_family", L("Where the stock is · units by product family", "Où se trouve le stock · unités par famille de produits"), fam, "int", span=5, filter_key="famille",
            insight=top_insight(fam, units, "the units in stock", "des unités en stock", "int")),
        cart("critical", L("To reorder first · out of stock or under 3 units, best sellers first", "À réapprovisionner en premier · en rupture ou sous 3 unités, meilleures ventes d'abord"), "cat",
             [str(x) for x in crit.Libelle], [ser(L("In stock (units)", "En stock (unités)"), [float(x) for x in crit.qty], "int", colors=["#B42318" if q <= 0 else "#E5484D" for q in crit.qty]),
                                              ser(L("Sold last 30 days", "Vendus sur 30 jours"), [float(x) for x in crit.sold30], "int", kind="line", axis=1)],
             span=6, horizontal=True,
             definition=L("Products under 3 units, ranked by units sold in the last 30 days. Dark red = out of stock. Same rule as the low-stock chart of the Executive overview.",
                          "Produits sous 3 unités, classés par unités vendues sur 30 jours. Rouge foncé = rupture. Même règle que le graphique de stock bas de la Vue d'ensemble."),
             insight=both(lambda g: f"{num(len(out) + len(low), g)} products are under 3 units, {num(len(out), g)} of them out of stock." if g == "en" else
                          f"{num(len(out) + len(low), g)} produits sont sous 3 unités, dont {num(len(out), g)} en rupture.")),
        cart("running_out", L("About to run out · days of stock left at the current pace", "Bientôt en rupture · jours de stock restants au rythme actuel"), "cat",
             [str(x) for x in short.Libelle], [ser(L("Days of stock left", "Jours de stock restants"), [float(round(x, 1)) for x in short.days_left], "int"),
                                               ser(L("In stock (units)", "En stock (unités)"), [float(x) for x in short.qty], "int", kind="line", axis=1)],
             span=6, horizontal=True,
             definition=L("For products in stock that sold in the last 30 days: units in stock divided by the units sold per day over those 30 days. It assumes sales continue at the same pace.",
                          "Pour les produits en stock vendus sur les 30 derniers jours : unités en stock divisées par les unités vendues par jour sur ces 30 jours. Suppose que les ventes continuent au même rythme."),
             insight=both(lambda g: f"{num(int((moving.days_left < 7).sum()), g)} products have less than 7 days of stock left at the current pace." if g == "en" else
                          f"{num(int((moving.days_left < 7).sum()), g)} produits ont moins de 7 jours de stock au rythme actuel.") if len(moving) else None),
        table("dormant", L("Dormant stock · in stock but not moving", "Stock dormant · en stock mais immobile"), cols_dormant, [row(r) for r in dormant.itertuples()], span=6,
              definition=L(f"Products in stock with no stock movement for {core.DORMANT_DAYS} days or more, biggest quantities first.",
                           f"Produits en stock sans aucun mouvement depuis {core.DORMANT_DAYS} jours ou plus, plus grosses quantités d'abord."),
              insight=both(lambda g: f"{num(len(dormant), g)} products ({num(dormant_units, g)} units) have not moved for {core.DORMANT_DAYS} days or more." if g == "en" else
                           f"{num(len(dormant), g)} produits ({num(dormant_units, g)} unités) n'ont pas bougé depuis {core.DORMANT_DAYS} jours ou plus.")),
        table("stock_list", L("Stock of every product", "Stock de chaque produit"), cols_list, [row(r, True) for r in full.itertuples()], span=6,
              definition=L("Every product with a stock history, best sellers first. Days of stock left is shown only for products in stock that sold in the last 30 days.",
                           "Tous les produits ayant un historique de stock, meilleures ventes d'abord. Les jours de stock restants ne sont affichés que pour les produits en stock vendus sur 30 jours.")),
    ]
    head = both(lambda g: (f"{num(len(have), g)} products are in stock ({num(units, g)} units). {num(len(out), g)} are out of stock, {num(out_selling, g)} of them sold in the last 30 days. "
                           f"{num(len(dormant), g)} products have not moved for {core.DORMANT_DAYS} days.") if g == "en" else
                (f"{num(len(have), g)} produits sont en stock ({num(units, g)} unités). {num(len(out), g)} sont en rupture, dont {num(out_selling, g)} vendus sur les 30 derniers jours. "
                 f"{num(len(dormant), g)} produits n'ont pas bougé depuis {core.DORMANT_DAYS} jours."))
    filters = [flt("famille", m.products.Famille), flt("marque", m.products.Marque)]
    return {"title": L("Stock", "Stock"), "subtitle": L("What you have, what is running out, what is not moving", "Ce que vous avez, ce qui s'épuise, ce qui ne bouge pas"),
            "pbi_page": None, "filters": filters, "kpis": kpis, "visuals": visuals, "headline": head,
            "context": both(lambda g: f"Stock levels on {iso(m.asof)} (they do not follow the period filter) · Received and sold units follow the period" if g == "en" else
                            f"Niveaux de stock au {iso(m.asof)} (ils ne suivent pas le filtre de période) · Unités reçues et vendues selon la période")}


def plain(o):
    """Plain JSON values only: numpy numbers become Python numbers, NaN becomes null, dates become text."""
    if isinstance(o, dict):
        return {str(k): plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plain(v) for v in o]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return None if (np.isnan(o) or np.isinf(o)) else float(o)
    if isinstance(o, (pd.Timestamp, np.datetime64)) or o is pd.NaT:
        return iso(o)
    return o


PAGES = {"overview": overview, "sales": sales, "payments": payments, "suppliers": suppliers, "pricing": pricing, "cash": cash, "customers": customers, "stock": stock}
PAGE_META = [
    {"id": "overview", "icon": "activity", "title": L("Executive overview", "Vue d'ensemble"), "about": L("Alerts and what needs action today", "Alertes et actions du jour")},
    {"id": "sales", "icon": "trending-up", "title": L("Sales", "Ventes"), "about": L("Revenue, volumes, best sellers", "CA, volumes, meilleures ventes")},
    {"id": "payments", "icon": "credit-card", "title": L("Payments", "Paiements"), "about": L("Money in, money out, payment methods", "Entrées, sorties, modes de paiement")},
    {"id": "suppliers", "icon": "truck", "title": L("Suppliers", "Fournisseurs"), "about": L("Purchases, supplier payments, dependency", "Achats, paiements fournisseurs, dépendance")},
    {"id": "pricing", "icon": "tag", "title": L("Pricing", "Prix"), "about": L("Selling prices and discounts", "Prix de vente et remises")},
    {"id": "cash", "icon": "wallet", "title": L("Cash & collections", "Trésorerie"), "about": L("Cash flow, settlements, open transactions", "Flux, règlements, transactions ouvertes")},
    {"id": "customers", "icon": "users", "title": L("Customers", "Clients"), "about": L("Ranking, retention, win-back", "Classement, fidélisation, reconquête")},
    {"id": "stock", "icon": "package", "title": L("Stock", "Stock"), "about": L("Levels, shortages, dormant stock", "Niveaux, ruptures, stock dormant")},
]
_cache: dict = {}
_bodies: dict = {}
_guard = threading.Lock()
_building: dict = {}
TABLE_INLINE = 60  # tables longer than this are sent page by page


def _key(page: str, raw: dict, m: Model) -> tuple:
    return (page, m.version, json.dumps(raw, sort_keys=True, default=str))


def build(page: str, raw_filters: dict | None, m: Model) -> dict:
    """Full page (cached per data version and filter set).

    Two requests for the same page at the same moment (or a request and the background warm-up) compute it once:
    the second one waits for the first and reads its result."""
    raw = raw_filters or {}
    key = _key(page, raw, m)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    with _guard:
        lock = _building.setdefault(key, threading.Lock())
    with lock:
        hit = _cache.get(key)
        if hit is None:
            F = core.clean_filters(raw)
            hit = plain(PAGES[page](m, F, raw))
            hit.update(id=page, version=m.version, as_of=iso(m.asof), period={"min": iso(m.dates.date.min()), "max": iso(m.dim_max)},
                       applied={k: (iso(v) if k in ("from", "to") else v) for k, v in F.items()})
            with _guard:
                if len(_cache) > 80:
                    for k in [k for k in _cache if k[1] != m.version] or list(_cache)[:40]:
                        _cache.pop(k, None)
                        _bodies.pop(k, None)
                _cache[key] = hit
    with _guard:
        _building.pop(key, None)
    return hit


def slim(spec: dict) -> dict:
    """Long tables travel page by page: only the first rows are sent with the page."""
    out = dict(spec)
    out["visuals"] = []
    for v in spec["visuals"]:
        if v["type"] == "table" and len(v["rows"]) > TABLE_INLINE:
            v = {**v, "rows": v["rows"][: v.get("page_size") or 10], "total": len(v["rows"]), "paged": True}
        out["visuals"].append(v)
    return out


def body(page: str, raw_filters: dict | None, m: Model) -> bytes:
    """The page as the browser receives it, written once per data version and filter set (same content as `slim(build(...))`)."""
    raw = raw_filters or {}
    key = _key(page, raw, m)
    spec = build(page, raw, m)
    hit = _bodies.get(key)
    if hit is None or hit[0] is not spec:
        hit = (spec, json.dumps(slim(spec), ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))
        with _guard:
            if len(_bodies) > 120:
                _bodies.clear()
            _bodies[key] = hit
    return hit[1]
