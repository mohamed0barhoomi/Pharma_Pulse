"""BI semantic model: the Power BI measures of BI_Pharma, ported one by one.

Each function mirrors a DAX measure of the original dashboard (same name in the comments),
including the way slicers propagate: a filter only reaches the tables its dimension is related to.
"""
import datetime as dt
import math

import numpy as np
import pandas as pd

ACC, SUP, WALK = "Account customer", "Supplier", "Walk-in customer"
CREDIT = {"AvoirClient", "BonRetour"}                       # excluded from 'Number of Sales'
SOLD = {"VenteComptoir", "BonLivraison", "FactureClient"}   # 'Units Sold (stock)'
# settings kept as measures in Power BI (folder "Settings")
PAYMENT_TERMS, MIN_ALERT_BALANCE, SMALL_BALANCE_LIMIT = 30, 10, 250
LOW_STOCK_THRESHOLD, TOP_SUPPLIER_LIMIT, RETENTION_TARGET, DEPENDENCY_THRESHOLD = 3, 0.30, 0.50, 0.50
DORMANT_DAYS = 90                                 # Stock page: a product in stock with no movement for this long is 'dormant'
# Upper limit raised from 110% to 115% on 23 December 2026, at the owner's request. Power BI's own setting
# ('Bought vs Sold High %') stays at 110% until it is changed there too: the figure is the same, only the colour can differ.
BOUGHT_SOLD_LOW, BOUGHT_SOLD_HIGH = 0.9, 1.15

# filter key -> column, per fact table (absent = the filter does not reach that table)
FILTER_COLS = {
    "fs": {"famille": "Famille", "marque": "Marque", "product": "Libelle", "segment": "Segment", "company": "CompanyName",
           "ville": "Ville", "channel": "DocumentType", "user": "FullName"},
    "st": {"famille": "Famille", "marque": "Marque", "product": "Libelle", "channel": "DocumentType", "user": "FullName"},
    "fp": {"segment": "Segment", "company": "CompanyName", "ville": "Ville", "mode": "Mode", "direction": "Direction", "status": "Status"},
    "tx": {"status": "Status"},
}
FILTER_KEYS = ["from", "to", "famille", "marque", "product", "segment", "company", "ville", "channel", "user", "mode", "direction", "status"]


def div(a, b):
    """DAX DIVIDE: blank when the denominator is zero or blank."""
    if a is None or b is None or (isinstance(b, float) and math.isnan(b)) or abs(b) < 1e-9:
        return None  # sums of SQL decimals are exact zeros in Power BI; here a zero can come back as 1e-15
    return float(a) / float(b)


def change(cur, prev):
    return div(cur - prev, prev) if prev else None


def round_half_up(x):
    return int(math.floor(x + 0.5))


def clean_filters(raw: dict | None) -> dict:
    out = {}
    for k in FILTER_KEYS:
        v = (raw or {}).get(k)
        if v in (None, "", [], "all"):
            continue
        if k in ("from", "to"):
            out[k] = pd.Timestamp(str(v)[:10])
        else:
            out[k] = [str(x) for x in (v if isinstance(v, list) else [v])]
    return out


class Model:
    def __init__(self, t: dict, version: int):
        self.version = version
        d = t["dim_date"].copy()
        d["date"] = pd.to_datetime(d["FullDate"])
        d["ym"] = d["Year"] * 100 + d["Month"]
        self.dates = d
        co = t["dim_company"].copy()
        co["Segment"] = np.where(co.CompanyType == "Fournisseur", SUP, np.where(co.CompanyName == "Particulier", WALK, ACC))
        self.companies = co
        self.products = t["dim_product"]
        doc = t["dim_document"]
        dcols = d[["DateKey", "date", "ym", "DayOfWeek"]]

        fs = (t["fact_sales"].merge(dcols, on="DateKey").merge(self.products, on="ProductKey")
              .merge(co[["CompanyKey", "CompanyName", "Segment", "Ville"]], on="CompanyKey")
              .merge(doc[["DocumentKey", "DocumentType"]], on="DocumentKey").merge(t["dim_user"], on="UserKey"))
        self.fs = fs

        st = t["dim_stock"].merge(dcols, on="DateKey", how="left")
        st = st.merge(self.products.rename(columns={"ProductKey": "ProductId"}), on="ProductId", how="left")
        st = st.merge(doc[["DocumentKey", "DocumentType"]].rename(columns={"DocumentKey": "DocumentId"}), on="DocumentId", how="left")
        st = st.merge(t["dim_user"].rename(columns={"UserKey": "UserId"}), on="UserId", how="left")
        self.st = st

        tx = t["dim_tx"].copy()
        for c in ("IsPayed", "IsDestocked", "IsRestocked"):
            tx[c] = tx[c].fillna(False).astype(bool)
        tx["Status"] = np.select([tx.IsPayed & tx.IsDestocked, tx.IsPayed, tx.IsDestocked, tx.IsRestocked],
                                 ["Paid & delivered", "Paid - no delivery", "Delivered - not paid", "Returned - not paid"], "Open - not paid")
        self.tx = tx
        pay = t["dim_payment"].copy()
        pay["Direction"] = np.where(pay.IsPurchase.fillna(False).astype(bool), "Outgoing", "Incoming")
        fp = (t["fact_pay"].merge(dcols, on="DateKey").merge(co[["CompanyKey", "CompanyName", "Segment", "Ville"]], on="CompanyKey")
              .merge(pay[["PaymentKey", "Direction"]], on="PaymentKey")
              .merge(t["dim_mode"].rename(columns={"PaymentMethodName": "Mode"}), on="PaymentModeKey")
              .merge(tx[["TransactionKey", "IsPayed", "Status"]], on="TransactionKey"))
        self.fp = fp

        pu = t["purchases"].copy()
        pu["Supplier"] = pu.Supplier.fillna("Fournisseur inconnu")
        pu["Produit"] = pu.Description.str.upper()
        pu["day"] = pd.to_datetime(pu.DocumentDate).dt.strftime("%Y-%m-%d")
        self.pu = pu

        # 'Data As Of' = last day with sales or payments
        k = max(int(fs.DateKey.max()) if len(fs) else 0, int(fp.DateKey.max()) if len(fp) else 0)
        hit = d[d.DateKey == k]
        self.asof = hit.date.iloc[0] if len(hit) else d.date.max()
        self.dim_max = d.date.max()
        self._cache = {}

    # ---------------------------------------------------------------- filters
    def sel(self, name: str, F: dict, dates: bool = True, drop: tuple = ()) -> pd.DataFrame:
        """Rows of a fact table under the page filters. dates=False = REMOVEFILTERS(DIM_DATE)."""
        df = getattr(self, name)
        m = np.ones(len(df), dtype=bool)
        for key, col in FILTER_COLS[name].items():
            if key in F and key not in drop:
                m &= df[col].isin(F[key]).to_numpy()
        if dates and name != "tx":
            if "from" in F:
                m &= (df.date >= F["from"]).to_numpy()
            if "to" in F:
                m &= (df.date <= F["to"]).to_numpy()
        return df[m]

    def max_date(self, F: dict):
        """MAX(DIM_DATE[FullDate]) in the current filter context."""
        d = self.dates.date
        if "from" in F:
            d = d[d >= F["from"]]
        if "to" in F:
            d = d[d <= F["to"]]
        return d.max() if len(d) else self.dim_max

    def month_window(self, F: dict):
        """_end, month start, previous month start/end: the VAR block shared by all '... Month ...' measures."""
        end = min(self.asof, self.max_date(F))
        ms = end.replace(day=1)
        pe = ms - pd.Timedelta(days=1)
        return ms, end, pe.replace(day=1), pe

    @staticmethod
    def between(df, a, b):
        return df[(df.date >= a) & (df.date <= b)]

    # ---------------------------------------------------------------- base measures
    @staticmethod
    def revenue(df):
        return float(df.PrixTotalHt.sum())

    @staticmethod
    def n_sales(df):  # 'Number of Sales'
        return int(df.loc[~df.DocumentType.isin(CREDIT), "DocumentKey"].nunique())

    def avg_sale(self, df):  # 'Average Sale Amount'
        return div(float(df.PrixTotalTtc.sum()), self.n_sales(df))

    @staticmethod
    def discount_rate(df):  # 'Discount Rate %'
        disc = float(df.DiscountAmount.sum())
        return div(disc, float(df.PrixTotalHt.sum()) + disc)

    @staticmethod
    def incoming(df):
        return float(df.loc[df.Direction == "Incoming", "PaymentAmount"].sum())

    @staticmethod
    def outgoing(df):
        return float(df.loc[df.Direction == "Outgoing", "PaymentAmount"].sum())

    @staticmethod
    def units_received(df):  # 'Units Received'
        return float(df.loc[df.DocumentType == "FactureFour", "Quantity"].sum())

    @staticmethod
    def units_sold_stock(df):  # 'Units Sold (stock)'
        return float(-df.loc[df.DocumentType.isin(SOLD), "Quantity"].sum())

    def month_pair(self, name, F, fn, drop=()):
        """(current month-to-date, previous month) of a measure, date slicer removed, other slicers kept."""
        ms, end, ps, pe = self.month_window(F)
        df = self.sel(name, F, dates=False, drop=drop)
        return fn(self.between(df, ms, end)), fn(self.between(df, ps, pe))

    # ---------------------------------------------------------------- alerts (page 0)
    def customer_alerts(self) -> pd.DataFrame:
        key = "cust_alerts"
        if key in self._cache:
            return self._cache[key]
        fs = self.fs[self.fs.Segment == ACC]
        fp = self.fp[(self.fp.Segment == ACC) & (self.fp.Direction == "Incoming")]
        billed = fs.groupby("CompanyName").PrixTotalTtc.sum()
        received = fp.groupby("CompanyName").PaymentAmount.sum()
        last_pay = fp.groupby("CompanyName").date.max()
        balance = billed.sub(received, fill_value=0.0)
        outstanding_total = float(balance[balance >= MIN_ALERT_BALANCE].sum())
        cut = self.asof - pd.Timedelta(days=PAYMENT_TERMS)
        rows = []
        for name, bal in balance.items():
            if bal < MIN_ALERT_BALANCE:
                continue
            rec = float(received.get(name, 0.0))
            mine = fs[fs.CompanyName == name]
            cum = mine.groupby("DateKey").PrixTotalTtc.sum().sort_index().cumsum()
            first = cum[cum > rec + 1]
            oldest = self.dates.loc[self.dates.DateKey == first.index[0], "date"].iloc[0] if len(first) else None
            od = max(0, (self.asof - oldest).days - PAYMENT_TERMS) if oldest is not None else None
            due = float(mine.loc[mine.date <= cut, "PrixTotalTtc"].sum())
            x = min(due - rec, bal)
            share = div(bal, outstanding_total) or 0.0
            base = 4 if (od or 0) > 90 else 3 if (od or 0) > 30 else 2 if (od or 0) > 0 else 1
            lvl = min(4, base + (1 if share >= 0.10 and (od or 0) > 0 else 0))
            if bal < SMALL_BALANCE_LIMIT:
                lvl = min(lvl, 2)
            rows.append({"name": name, "balance": float(bal), "overdue": float(x) if x >= 1 else None, "days_overdue": od,
                         "oldest_unpaid": oldest, "due_date": oldest + pd.Timedelta(days=PAYMENT_TERMS) if oldest is not None else None,
                         "share": share, "level": lvl, "last_payment": last_pay.get(name)})
        out = pd.DataFrame(rows, columns=["name", "balance", "overdue", "days_overdue", "oldest_unpaid", "due_date", "share", "level", "last_payment"])
        self._cache[key] = out
        return out

    def supplier_alerts(self) -> pd.DataFrame:
        key = "sup_alerts"
        if key in self._cache:
            return self._cache[key]
        fp = self.fp[(self.fp.Segment == SUP) & (self.fp.Direction == "Outgoing")]
        total = float(fp.PaymentAmount.sum())
        rows = []
        for name, g in fp.groupby("CompanyName"):
            paid = float(g.PaymentAmount.sum())
            n_days = g.DateKey.nunique()
            last, first = g.date.max(), g.date.min()
            since = (self.asof - last).days
            cycle = round_half_up((last - first).days / (n_days - 1)) if n_days >= 3 else None
            share = div(paid, total) or 0.0
            opened = g[~g.IsPayed]
            n_open = opened.TransactionKey.nunique()
            open_od = max(0, (self.asof - opened.date.min()).days - PAYMENT_TERMS) if n_open else None
            ratio = div(since, cycle)
            if n_open > 0 and (open_od or 0) > 60:
                base = 4
            elif n_open > 0 and (open_od or 0) > 30:
                base = 3
            elif n_open > 0 and (open_od or 0) > 0:
                base = 2
            elif ratio is not None and ratio >= 3 and since > 60:
                base = 3
            elif ratio is not None and ratio >= 2 and since > 30:
                base = 2
            elif n_open > 0 or share >= 0.25:
                base = 1
            else:
                base = None
            lvl = min(4, base + (1 if share >= 0.15 and base >= 2 else 0)) if base else None
            late = max(0, since - cycle) if cycle is not None else 0
            reason = ("open", n_open) if n_open > 0 else ("silent", since, cycle) if cycle and since >= 2 * cycle else ("share", share)
            rows.append({"name": name, "paid": paid, "share": share, "last_payment": last, "since": since, "cycle": cycle,
                         "open": n_open, "typical": div(paid, len(g)), "level": lvl,
                         "days_overdue": max(late, open_od or 0) if lvl else None, "reason": reason})
        out = pd.DataFrame(rows, columns=["name", "paid", "share", "last_payment", "since", "cycle", "open", "typical", "level", "days_overdue", "reason"])
        self._cache[key] = out
        return out

    def low_stock(self) -> pd.DataFrame:
        """Products whose available quantity (balance of the latest stock movement) is under the threshold."""
        key = "low_stock"
        if key in self._cache:
            return self._cache[key]
        st = self.st[self.st.ProductId.isin(self.products.ProductKey)]
        last = st.loc[st.groupby("ProductId").StockKey.idxmax(), ["ProductId", "Libelle", "Famille", "CurrentBalance"]]
        low = last[last.CurrentBalance.notna() & (last.CurrentBalance < LOW_STOCK_THRESHOLD)].copy()
        win = st[(st.date >= self.asof - pd.Timedelta(days=29)) & (st.date <= self.asof) & st.DocumentType.isin(SOLD)]
        sold = (-win.groupby("ProductId").Quantity.sum()).rename("sold30")
        low = low.merge(sold, left_on="ProductId", right_index=True, how="left").fillna({"sold30": 0.0})
        low = low.rename(columns={"CurrentBalance": "qty"}).sort_values(["sold30", "qty"], ascending=[False, True]).reset_index(drop=True)
        self._cache[key] = low
        return low

    def stock_levels(self) -> pd.DataFrame:
        """Every catalogue product that has a stock movement: quantity available (balance of its latest movement, the rule of low_stock),
        date of that movement, days without movement, and units sold in the last 30 days."""
        key = "stock_levels"
        if key in self._cache:
            return self._cache[key]
        st = self.st[self.st.ProductId.isin(self.products.ProductKey)]
        lv = st.loc[st.groupby("ProductId").StockKey.idxmax(), ["ProductId", "Libelle", "Famille", "Marque", "CurrentBalance", "date"]]
        lv = lv[lv.CurrentBalance.notna()].rename(columns={"CurrentBalance": "qty", "date": "last_move"})
        win = st[(st.date >= self.asof - pd.Timedelta(days=29)) & (st.date <= self.asof) & st.DocumentType.isin(SOLD)]
        sold = (-win.groupby("ProductId").Quantity.sum()).rename("sold30")
        lv = lv.merge(sold, left_on="ProductId", right_index=True, how="left").fillna({"sold30": 0.0})
        lv["idle"] = (self.asof - lv.last_move).dt.days.clip(lower=0)
        lv = lv.reset_index(drop=True)
        self._cache[key] = lv
        return lv

    def weekly(self) -> pd.DataFrame:
        """Revenue per 'Week Ending' (7-day blocks counted back from Data As Of) and week-on-week %."""
        fs = self.fs
        back = ((self.asof - fs.date).dt.days // 7)
        w = fs.groupby(back).PrixTotalHt.sum()
        rows = []
        for b in range(11, -1, -1):
            cur, prev = float(w.get(b, 0.0)), float(w.get(b + 1, 0.0))
            rows.append({"week_end": self.asof - pd.Timedelta(days=7 * b), "weeks_back": b, "revenue": cur,
                         "wow": div(cur - prev, prev) if (b + 1) in w.index else None})
        return pd.DataFrame(rows)

    # ---------------------------------------------------------------- purchases (staging database)
    def purchase_lines(self) -> pd.DataFrame:
        """One row per supplier x product, the same grain as the file the category model was trained on."""
        key = "purchase_lines"
        if key in self._cache:
            return self._cache[key]
        pu = self.pu[self.pu.Produit.notna()]
        g = pu.groupby(["Supplier", "SupplierCode", "City", "ProductStock_Id", "Produit"], dropna=False).agg(
            nb_achats=("Document_Id", "nunique"), quantite_totale=("Quantity", "sum"), prix_unitaire_moyen_ht=("PrixHt", "mean"),
            montant_total_ht=("PrixTotalHt", "sum"), montant_total_ttc=("PrixTotalTtc", "sum"),
            premier_achat=("day", "min"), dernier_achat=("day", "max")).reset_index()
        for c in ("quantite_totale", "prix_unitaire_moyen_ht", "montant_total_ht", "montant_total_ttc"):
            g[c] = g[c].round(3)
        self._cache[key] = g
        return g


def iso(d):
    if d is None or (isinstance(d, float) and math.isnan(d)) or d is pd.NaT:
        return None
    return d.strftime("%Y-%m-%d") if isinstance(d, (pd.Timestamp, dt.date, dt.datetime)) else str(d)
