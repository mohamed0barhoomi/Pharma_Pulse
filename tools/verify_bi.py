"""Checks that the website gives the same KPI values as the Power BI dashboard.

Power BI Desktop must be open on BI_Pharma.pbip. Each KPI is evaluated by Power BI itself (DAX query on the
open model) and compared with the value the website computes, without filters and under two filter sets.
Run:  python tools/verify_bi.py
"""
import json
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.bi import pages  # noqa: E402
from app.store import store  # noqa: E402

KPI = {  # page -> {kpi id: DAX measure}
    "overview": {"cust_p1": "Customer Alerts Critical", "cust_p2": "Customer Alerts High", "overdue": "Urgent Customer Overdue", "sup_p1": "Supplier Alerts Critical",
                 "sup_p2": "Supplier Alerts High", "low_stock": "Low Stock Products", "week_revenue": "Weekly Revenue HT", "week_change": "Weekly Revenue Change %"},
    "sales": {"revenue": "Sales Revenue HT", "revenue_change": "Revenue Month Change %", "n_sales": "Number of Sales", "units": "Quantity Sold",
              "avg_sale": "Average Sale Amount", "avg_sale_change": "Average Sale Month Change %"},
    "payments": {"received_change": "Received Month Change %", "incoming": "Incoming Payments", "outgoing": "Outgoing Payments", "transactions": "Number of Transactions",
                 "avg_payment": "Average Payment", "paid_change": "Payments Made Month Change %"},
    "suppliers": {"active_suppliers": "Active Suppliers", "avg_paid": "Avg Paid per Supplier", "top_share": "Top Supplier Share Month %", "invoices": "Supplier Invoices Received",
                  "units_received": "Units Received", "bought_vs_sold": "Units Bought vs Sold Month %"},
    "pricing": {"discounted_share": "Discounted Revenue Share %", "avg_price": "Avg Net Unit Price HT", "discount_change": "Discount Rate Month Change (pts)",
                "discount_amount": "Discount Amount", "discount_rate": "Discount Rate %", "price_changes": "Products with Price Changes"},
    "cash": {"net_cash": "Net Cash Flow", "cash_kept": "Cash Kept Month %", "settlement": "Settlement Rate %", "unpaid": "Unpaid Transactions",
             "delivered_not_paid": "Delivered Not Paid", "cash_register": "Cash Register Month Change %"},
    "customers": {"retention": "Customer Retention %", "account_customers": "Account Customers", "account_rev_change": "Account Revenue Month Change %",
                  "top_customer_share": "Top Customer Share %", "avg_days": "Avg Days Since Last Purchase", "open_invoices": "Customers with Open Transactions"},
}
SCENARIOS = {  # name -> (website filters, DAX filters, pages it applies to)
    "no filter": ({}, "", list(KPI)),
    "family + period": ({"famille": ["COMPLEMENTS ALIMENTAIRES"], "from": "2025-01-01", "to": "2025-03-15"},
                        ', DIM_PRODUCT[Famille] = "COMPLEMENTS ALIMENTAIRES", DIM_DATE[FullDate] >= DATE(2025,1,1) && DIM_DATE[FullDate] <= DATE(2025,3,15)',
                        ["sales", "pricing", "suppliers", "customers"]),
    "account customers + period": ({"segment": ["Account customer"], "from": "2024-11-01", "to": "2025-02-28"},
                                   ', DIM_COMPANY[Segment] = "Account customer", DIM_DATE[FullDate] >= DATE(2024,11,1) && DIM_DATE[FullDate] <= DATE(2025,2,28)',
                                   ["sales", "payments", "cash", "customers"]),
    "cheque + outgoing": ({"mode": ["Cheque"], "direction": ["Outgoing"]}, ', DIM_PAYMENT_MODE[PaymentMethodName] = "Cheque", DIM_PAYMENT[Direction] = "Outgoing"',
                          ["payments", "cash", "suppliers"]),
    "walk-in customers + salesperson": ({"segment": ["Walk-in customer"], "user": ["Marie"]}, ', DIM_COMPANY[Segment] = "Walk-in customer", DIM_USER[FullName] = "Marie"',
                                        ["sales", "customers", "pricing"]),
    "brand-less family + channel": ({"famille": ["TOILETTE"], "channel": ["BonLivraison"], "to": "2025-01-31"},
                                    ', DIM_PRODUCT[Famille] = "TOILETTE", DIM_DOCUMENT[Document Label] = "Delivery note", DIM_DATE[FullDate] <= DATE(2025,1,31)',
                                    ["sales", "pricing", "suppliers"]),
    "open status + cash": ({"status": ["Delivered - not paid"], "mode": ["Cash.Tunisia"]},
                           ', DIM_TRANSACTION[Transaction Status] = "Delivered - not paid", DIM_PAYMENT_MODE[PaymentMethodName] = "Cash.Tunisia"', ["payments", "cash"]),
}

queries, index = [], []
for name, (flt, dax, pgs) in SCENARIOS.items():
    for p in pgs:
        cols = ", ".join(f'"{k}", [{m}]' for k, m in KPI[p].items())
        queries.append(f"EVALUATE CALCULATETABLE(ROW({cols}){dax})")
        index.append((name, p, flt))
with tempfile.NamedTemporaryFile("w", suffix=".dax", delete=False, encoding="utf-8") as fh:
    fh.write("\n---\n".join(queries))
raw = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "tools" / "dax.ps1"), "-QueryFile", fh.name],
                     capture_output=True, text=True, encoding="utf-8")
if raw.returncode or not raw.stdout.strip():
    sys.exit("Could not query Power BI Desktop (is BI_Pharma.pbip open?)\n" + raw.stderr[:500])
results = json.loads(raw.stdout)
m = store.model()
ok = bad = 0
for (name, p, flt), res in zip(index, results):
    row = (res[0] if isinstance(res, list) else res) if res else {}
    mine = {k["id"]: k["value"] for k in pages.build(p, flt, m)["kpis"]}
    for kid in KPI[p]:
        pbi, web = row.get(f"[{kid}]"), mine[kid]
        same = (pbi is None and (web is None or web == 0)) or (pbi is not None and web is not None and abs(float(pbi) - float(web)) <= 1e-6 * max(1.0, abs(float(pbi))))
        ok, bad = ok + same, bad + (not same)
        if not same:
            print(f"  DIFFERENT  [{name}] {p}.{kid}: Power BI = {pbi}  website = {web}")
print(f"{ok} KPI values identical to Power BI, {bad} different ({len(index)} page x filter combinations)")
sys.exit(1 if bad else 0)
