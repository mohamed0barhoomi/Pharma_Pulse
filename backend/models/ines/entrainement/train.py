"""Réentraîne et exporte les 3 modèles retenus dans les notebooks.
Usage : python train.py <dossier contenant les 3 fichiers Excel>
Mêmes variables, mêmes hyperparamètres et même découpage (random_state=42) que les notebooks.
"""
import json
import platform
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.metrics import (accuracy_score, f1_score, mean_absolute_error,
                             mean_squared_error, r2_score, silhouette_score)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import LabelEncoder, OneHotEncoder, StandardScaler, TargetEncoder
from xgboost import XGBClassifier

DONNEES = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
SORTIE = Path(__file__).resolve().parent.parent / "modeles"
SORTIE.mkdir(exist_ok=True)


def regression():
    f = DONNEES / "regression_detail_encode1.xlsx"
    df = pd.read_excel(f, sheet_name="regression_detail")
    codes = pd.read_excel(f, sheet_name="correspondances")
    X = df[["cout_achat_ht", "Famille", "Marque", "Tva"]].copy()
    X["cout_achat_ht"] = np.log(X["cout_achat_ht"])
    X = X.rename(columns={"cout_achat_ht": "log_cout"})
    y = np.log(df["prix_vente_ht"])
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, shuffle=True)
    prepa = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore"), ["Famille", "Marque"]),
        ("num", StandardScaler(), ["log_cout", "Tva"]),
    ])
    modele = Pipeline([("prepa", prepa), ("modele", Ridge(alpha=3))]).fit(X_train, y_train)
    joblib.dump(modele, SORTIE / "regression_prix.joblib")
    vrai, pred = np.exp(y_test), np.exp(modele.predict(X_test))
    table = {c: {str(v): int(k) for k, v in g[["code", "valeur"]].values}
             for c, g in codes.groupby("colonne")}
    return {
        "algorithme": "Ridge(alpha=3) sur log(prix)",
        "colonnes": list(X.columns),
        "tva_connues": sorted(int(t) for t in df["Tva"].unique()),
        "test": {"RMSE": round(float(np.sqrt(mean_squared_error(vrai, pred))), 3),
                 "MAE": round(float(mean_absolute_error(vrai, pred)), 3),
                 "erreur_moyenne_pct": round(float(np.mean(np.abs(pred - vrai) / vrai) * 100), 3),
                 "R2": round(float(r2_score(vrai, pred)), 3)},
    }, table


def classification():
    df = pd.read_excel(DONNEES / "pricing_rentabilite_smote.xlsx", sheet_name="produits_rentabilite")
    df.loc[df["profit_net"] <= 0.01, "niveau_rentabilite"] = "Perte"
    numeriques = ["prix_catalogue_ht", "cout_achat_ht", "marge_theorique_pct", "tva", "Product_Id"]
    X = df[numeriques + ["mot1_libelle"]]
    encodeur = LabelEncoder().fit(df["niveau_rentabilite"])
    y = pd.Series(encodeur.transform(df["niveau_rentabilite"]), index=df.index)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    prepa = ColumnTransformer([
        ("gamme", make_pipeline(TargetEncoder(smooth=20, random_state=42), StandardScaler()), ["mot1_libelle"]),
        ("num", StandardScaler(), numeriques),
    ])
    modele = Pipeline([("prepa", prepa), ("modele", XGBClassifier(
        subsample=0.8, colsample_bytree=0.8, min_child_weight=15, reg_lambda=8,
        eval_metric="mlogloss", random_state=42,
        n_estimators=150, max_depth=3, learning_rate=0.1))]).fit(X_train, y_train)
    joblib.dump(modele, SORTIE / "classification_rentabilite.joblib")
    pred = modele.predict(X_test)
    # Les lignes synthétiques (SMOTE) ont toutes un Product_Id > 100000
    reel = (X_test["Product_Id"] < 100000).values
    return {
        "algorithme": "XGBoost",
        "colonnes": list(X.columns),
        "classes": encodeur.classes_.tolist(),
        "test_complet": {"accuracy": round(accuracy_score(y_test, pred), 3),
                         "f1_macro": round(f1_score(y_test, pred, average="macro"), 3)},
        "test_produits_reels_uniquement": {
            "accuracy": round(accuracy_score(y_test[reel], pred[reel]), 3),
            "f1_macro": round(f1_score(y_test[reel], pred[reel], average="macro"), 3)},
    }


def clustering():
    df = pd.read_excel(DONNEES / "produits_clean.xlsx")
    variables = ["Prix d'achat HT", "Prix de vente HT", "Marge_Brute"]
    df = df[(df[variables[0]] > 0) & (df[variables[1]] > 0)].copy()
    df["Marge_Brute"] = df[variables[1]] - df[variables[0]]
    modele = Pipeline([("scaler", StandardScaler()),
                       ("kmeans", KMeans(n_clusters=3, random_state=42, n_init=10))]).fit(df[variables])
    joblib.dump(modele, SORTIE / "clustering_marge.joblib")
    clusters = modele.predict(df[variables])
    marges = df.groupby(clusters)["Marge_Brute"].mean().sort_values()
    return {
        "algorithme": "KMeans(k=3)",
        "colonnes": variables,
        "niveaux": {str(c): n for c, n in zip(marges.index, ["Marge faible", "Marge moyenne", "Marge élevée"])},
        "marge_moyenne": {str(c): round(float(m), 2) for c, m in marges.items()},
        "silhouette": round(float(silhouette_score(modele[:-1].transform(df[variables]), clusters)), 3),
    }


if __name__ == "__main__":
    reg, table = regression()
    meta = {"versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                         "xgboost": xgboost.__version__, "pandas": pd.__version__, "numpy": np.__version__},
            "regression": reg, "classification": classification(), "clustering": clustering()}
    for nom, contenu in [("metadata.json", meta), ("correspondances.json", table)]:
        (SORTIE / nom).write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
