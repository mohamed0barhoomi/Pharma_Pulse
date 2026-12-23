"""Product category of each purchase line: label from the user's file when it exists, else the ML model."""
import pandas as pd

from ..config import settings
from . import registry

_labels = None
_cache = (None, -1)
FEATURES = ["ville", "Produit", "nb_achats", "quantite_totale", "prix_unitaire_moyen_ht", "montant_total_ht", "montant_total_ttc", "premier_achat", "dernier_achat"]


def line_features(row) -> dict:
    """The 9 training features of one supplier x product line (ville: missing -> 'autre', as in the notebook)."""
    city = row["City"]
    return {"ville": "autre" if city is None or pd.isna(city) else city, **{f: row[f] for f in FEATURES[1:]}}


def labels() -> pd.DataFrame:
    global _labels
    if _labels is None:
        _labels = pd.read_csv(settings.models_dir / "category_labels.csv", keep_default_na=False, dtype={"SupplierCode": str})
        _labels["ProductStock_Id"] = pd.to_numeric(_labels.ProductStock_Id, errors="coerce")
    return _labels


def attach(lines: pd.DataFrame, version: int) -> pd.DataFrame:
    """Adds 'category' and 'category_source' ('file' or 'model') to the purchase lines."""
    global _cache
    if _cache[1] == version:
        return _cache[0]
    lab = labels()
    df = lines.copy()
    df["_code"] = df.SupplierCode.fillna("")
    df = df.merge(lab.rename(columns={"SupplierCode": "_code"}), on=["_code", "ProductStock_Id", "Produit"], how="left")
    df["category_source"] = df.category.notna().map({True: "file", False: "model"})
    todo = df[df.category.isna()]
    if len(todo) and "category" in registry.available():
        for i, row in todo.iterrows():
            try:
                df.at[i, "category"] = registry.predict("category", line_features(row))["prediction"]
            except registry.ModelError:
                df.at[i, "category_source"] = "none"
    df["category"] = df.category.fillna("Non classé")
    _cache = (df.drop(columns="_code"), version)
    return _cache[0]
