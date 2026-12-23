"""Fonctions à appeler depuis l'application : recommander_prix, predire_rentabilite, segmenter_marge."""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

DOSSIER = Path(__file__).resolve().parent / "modeles"
META = json.loads((DOSSIER / "metadata.json").read_text(encoding="utf-8"))
CODES = json.loads((DOSSIER / "correspondances.json").read_text(encoding="utf-8"))
CODES = {col: {nom.strip().upper(): code for nom, code in t.items()} for col, t in CODES.items()}

_regression = joblib.load(DOSSIER / "regression_prix.joblib")
_classification = joblib.load(DOSSIER / "classification_rentabilite.joblib")
_clustering = joblib.load(DOSSIER / "clustering_marge.joblib")

ACTIONS = {
    "Perte": "Prix à revoir : hausse du catalogue, plafond de remise, renégociation du coût",
    "Faible": "À surveiller : produit fragile, limiter les remises",
    "Rentable": "Prix sain : ne pas toucher",
}


def _positif(**valeurs):
    for nom, v in valeurs.items():
        if not np.isfinite(v) or v <= 0:
            raise ValueError(f"{nom} doit être un nombre strictement positif")


def _code(colonne, nom, avertissements):
    code = CODES[colonne].get(nom.strip().upper())
    if code is None:
        avertissements.append(f"{colonne} « {nom} » inconnue du modèle : elle est ignorée")
        return -1  # ignoré par OneHotEncoder(handle_unknown="ignore")
    return code


def _type_elasticite(e):
    if e is None or not np.isfinite(e) or e >= 0:
        return "inconnue"
    return "peu élastique" if -e <= 1 else "moyenne" if -e <= 2 else "très élastique"


def recommander_prix(cout_achat_ht, famille, marque, tva, prix_actuel_ht=None, elasticite=None):
    """Prix de vente HT conseillé. Sans prix_actuel_ht : pas de limite ±10 % ni de décision."""
    _positif(cout_achat_ht=cout_achat_ht)
    if prix_actuel_ht is not None:
        _positif(prix_actuel_ht=prix_actuel_ht)
    avertissements = []
    if tva not in META["regression"]["tva_connues"]:
        avertissements.append(f"TVA {tva} jamais vue à l'entraînement")
    X = pd.DataFrame([{
        "log_cout": np.log(cout_achat_ht),
        "Famille": _code("Famille", famille, avertissements),
        "Marque": _code("Marque", marque, avertissements),
        "Tva": tva,
    }])[META["regression"]["colonnes"]]
    predit = float(np.exp(_regression.predict(X)[0]))

    type_e = _type_elasticite(elasticite)
    prix = predit * {"peu élastique": 1.03, "très élastique": 0.97}.get(type_e, 1.0)
    prix = max(prix, cout_achat_ht * 1.20)
    ecart = decision = None
    if prix_actuel_ht is not None:
        prix = min(max(prix, prix_actuel_ht * 0.90), prix_actuel_ht * 1.10)
        ecart = (prix / prix_actuel_ht - 1) * 100
        decision = "Augmenter" if ecart > 5 else "Baisser" if ecart < -5 else "Garder"
        if prix < cout_achat_ht * 1.20 - 1e-9:
            avertissements.append("Prix inférieur à coût × 1,20 : la limite de +10 % l'emporte")
        ecart = round(ecart, 2)
    return {"prix_predit": round(predit, 3), "prix_recommande": round(prix, 3), "ecart_pct": ecart,
            "decision": decision, "type_elasticite": type_e, "avertissements": avertissements}


def predire_rentabilite(product_id, libelle, prix_catalogue_ht, cout_achat_ht, tva):
    """Classe Perte / Faible / Rentable, avec probabilités et action conseillée."""
    _positif(prix_catalogue_ht=prix_catalogue_ht, cout_achat_ht=cout_achat_ht)
    if not libelle.strip():
        raise ValueError("libelle est vide")
    avertissements = []
    if product_id >= 100000:
        avertissements.append("Product_Id >= 100000 : plage des lignes synthétiques, prédiction non fiable")
    X = pd.DataFrame([{
        "prix_catalogue_ht": prix_catalogue_ht,
        "cout_achat_ht": cout_achat_ht,
        "marge_theorique_pct": round((prix_catalogue_ht - cout_achat_ht) / cout_achat_ht * 100, 2),
        "tva": tva,
        "Product_Id": product_id,
        "mot1_libelle": libelle.split()[0].upper(),
    }])[META["classification"]["colonnes"]]
    probas = _classification.predict_proba(X)[0]
    classes = META["classification"]["classes"]
    classe = classes[int(probas.argmax())]
    return {"classe": classe, "confiance": round(float(probas.max()), 3),
            "probabilites": {c: round(float(p), 3) for c, p in zip(classes, probas)},
            "action": ACTIONS[classe], "avertissements": avertissements}


def segmenter_marge(prix_achat_ht, prix_vente_ht):
    """Groupe K-Means du produit selon ses prix et sa marge brute."""
    _positif(prix_achat_ht=prix_achat_ht, prix_vente_ht=prix_vente_ht)
    marge = prix_vente_ht - prix_achat_ht
    X = pd.DataFrame([[prix_achat_ht, prix_vente_ht, marge]], columns=META["clustering"]["colonnes"])
    cluster = int(_clustering.predict(X)[0])
    return {"cluster": cluster, "niveau": META["clustering"]["niveaux"][str(cluster)],
            "marge_brute": round(float(marge), 3)}


if __name__ == "__main__":
    print(recommander_prix(24.99, "COMPLEMENTS ALIMENTAIRES", "INCONNU", 19, prix_actuel_ht=36.24))
    print(predire_rentabilite(7, "ELMEX DENTIFRICE SENSITIVE PRO BLANCHEUR", 14.364, 10.64, 19))
    print(segmenter_marge(60, 84))
