"""In-memory copy of the SQL Server tables the dashboard needs.

SQL Server stays the single source of truth: this copy is only a cache. The sync watcher
(sync.py) reloads a table as soon as SQL Server reports a change, and bumps `version`.
"""
import threading
import time

import pandas as pd

from . import db
from .config import settings

S, P, G = settings.db_sales, settings.db_payments, settings.db_staging

# dataset key -> (database, physical tables it depends on, SELECT with an explicit column list)
DATASETS = {
    "fact_sales": (S, ["FACT_SALES_STOCK"], """SELECT ProductKey, DateKey, DocumentKey, UserKey, CompanyKey, SalesQuantity, PrixHt,
        DiscountAmount, PrixTotalHt, TotalTva, PrixTotalTtc FROM dbo.FACT_SALES_STOCK"""),
    "dim_date": (S, ["DIM_DATE"], "SELECT DateKey, FullDate, DayOfWeek, Month, Year FROM dbo.DIM_DATE"),
    "dim_company": (S, ["DIM_COMPANY"], "SELECT CompanyKey, CompanyCode, CompanyName, CompanyType, Ville, Pays FROM dbo.DIM_COMPANY"),
    "dim_product": (S, ["DIM_PRODUCT"], "SELECT ProductKey, Libelle, Famille, Marque FROM dbo.DIM_PRODUCT"),
    "dim_document": (S, ["DIM_DOCUMENT"], "SELECT DocumentKey, DocumentNumber, DocumentType FROM dbo.DIM_DOCUMENT"),
    "dim_user": (S, ["DIM_USER"], "SELECT UserKey, FullName FROM dbo.DIM_USER"),
    "dim_stock": (S, ["DIM_STOCK"], "SELECT StockKey, DateKey, ProductId, DocumentId, UserId, Quantity, CurrentBalance FROM dbo.DIM_STOCK"),
    "fact_pay": (P, ["FACT_PAYMENTS"], """SELECT PaymentKey, CompanyKey, DateKey, PaymentModeKey, TransactionKey, PaymentAmount, UsedAmount,
        CashOperationAmount FROM dbo.FACT_PAYMENTS"""),
    "dim_payment": (P, ["DIM_PAYMENT"], "SELECT PaymentKey, IsPurchase FROM dbo.DIM_PAYMENT"),
    "dim_mode": (P, ["DIM_PAYMENT_MODE"], "SELECT PaymentModeKey, PaymentMethodName FROM dbo.DIM_PAYMENT_MODE"),
    "dim_tx": (P, ["DIM_TRANSACTION"], "SELECT TransactionKey, IsPayed, IsDestocked, IsRestocked FROM dbo.DIM_TRANSACTION"),
    # supplier purchase lines: the warehouses hold no supplier on purchase lines, the staging database does
    "purchases": (G, ["document", "document_item", "company_list"], """SELECT di.Id AS LineId, di.Document_Id, di.Description, di.Quantity,
        di.PrixHt, di.PrixTotalHt, di.PrixTotalTtc, di.ProductStock_Id, d.DocumentDate, c.Code AS SupplierCode, c.Name AS Supplier, c.Ville AS City
        FROM dbo.document_item di JOIN dbo.document d ON d.Id = di.Document_Id
        LEFT JOIN dbo.company_list c ON c.Id = d.Company_Id WHERE d.DocumentTypeName = 'FactureFour'"""),
    # payments as the cash register recorded them, one row each: the table the four payment models were trained on
    "pay_lines": (G, ["payment"], "SELECT Id, Amount, PaymentDate, Description, Company_Id, PaymentMode_Id FROM dbo.payment"),
    # no data kept in memory: watched so that prediction forms and Rafik know when invoices or payments change
    "stg_payments": (G, ["transaction", "transaction_payment", "payment", "produit"], None),
    # same idea for the pricing models: product catalogue, sale lines and stock costs
    "stg_pricing": (G, ["produit", "document_item", "document", "stock"], None),
}

# which pages must refresh when a dataset changes
PAGE_DATASETS = {
    "overview": {"fact_sales", "fact_pay", "dim_stock", "dim_payment", "dim_tx", "dim_document", "dim_product"},
    "sales": {"fact_sales", "dim_product", "dim_document", "dim_user"},
    "payments": {"fact_pay", "dim_payment", "dim_mode", "dim_tx", "pay_lines"},
    "suppliers": {"fact_pay", "dim_payment", "dim_mode", "dim_stock", "dim_document", "dim_product", "purchases", "stg_payments"},
    "pricing": {"fact_sales", "dim_product", "dim_document", "stg_pricing"},
    "cash": {"fact_pay", "dim_payment", "dim_mode", "dim_tx", "pay_lines"},
    "customers": {"fact_sales", "fact_pay", "dim_payment", "dim_tx", "dim_document", "dim_user"},
    "stock": {"dim_stock", "dim_document", "dim_product", "dim_user", "fact_sales", "fact_pay"},
}
SHARED = {"dim_date", "dim_company"}


def physical_tables() -> dict:
    """{(database, table): [dataset keys]}"""
    out = {}
    for key, (database, tables, _) in DATASETS.items():
        for t in tables:
            out.setdefault((database, t), []).append(key)
    return out


def pages_for(keys) -> list:
    keys = set(keys)
    if keys & SHARED:
        return list(PAGE_DATASETS)
    return [p for p, ds in PAGE_DATASETS.items() if ds & keys]


class Store:
    def __init__(self):
        self.frames: dict[str, pd.DataFrame] = {}
        self.version = 0
        self.loaded_at = None
        self.lock = threading.RLock()
        self._model = (None, -1)

    @property
    def ready(self) -> bool:
        return len(self.frames) == sum(1 for v in DATASETS.values() if v[2])

    def load(self, keys=None):
        keys = [k for k in (keys or DATASETS) if DATASETS[k][2]]
        fresh = {k: db.query(DATASETS[k][0], DATASETS[k][2]) for k in keys}
        with self.lock:
            self.frames.update(fresh)
            self.version += 1
            self.loaded_at = time.time()
        return self.version

    def model(self):
        """BI semantic model built on the current data version (rebuilt only after a change)."""
        from .bi.core import Model
        with self.lock:
            if not self.ready:
                self.load()
            if self._model[1] != self.version:
                self._model = (Model(dict(self.frames), self.version), self.version)
            return self._model[0]


store = Store()
