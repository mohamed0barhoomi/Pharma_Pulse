"""Extract the product-category labels from the user's labelled purchase file.

The category of a purchase line exists in no database: it only exists in produits_par_fournisseur.csv
(the file the category model was trained on). The website reads amounts live from SQL Server and takes
only the category label from this extract. Lines that are not in it are categorised by the ML model.
"""
import sys
import pandas as pd

src, out = sys.argv[1:3]
d = pd.read_csv(src).dropna(subset=["Produit"])
d["SupplierCode"] = d.code_fournisseur.where(~d.code_fournisseur.str.startswith(("INCONNU", "SANS")), "")
d = d[["SupplierCode", "ProductStock_Id", "Produit", "category"]].drop_duplicates(["SupplierCode", "ProductStock_Id", "Produit"])
d.to_csv(out, index=False, encoding="utf-8")
print(len(d), "labels,", d.category.nunique(), "categories ->", out)
