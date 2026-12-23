# Modèles ML pharmacie

Trois modèles entraînés, prêts à être appelés depuis une application.

| Fonction Python | Route API | Rôle |
|---|---|---|
| `recommander_prix` | `POST /prix` | prix de vente HT conseillé (Ridge) |
| `predire_rentabilite` | `POST /rentabilite` | Perte / Faible / Rentable (XGBoost) |
| `segmenter_marge` | `POST /segment` | marge faible / moyenne / élevée (K-Means) |

## Installation (Python 3.12 ou plus)

```bash
python -m venv venv
venv\Scripts\activate        # Windows  (Linux/Mac : source venv/bin/activate)
pip install -r requirements.txt
python predict.py            # affiche un exemple par modèle
```

Garder les versions de `requirements.txt` : une autre version de scikit-learn ou de XGBoost peut empêcher le chargement des modèles.

## Intégration

**Application Python (Django, Flask)** : copier `predict.py` et `modeles/` côte à côte dans le projet.

```python
from predict import recommander_prix
recommander_prix(24.99, "COMPLEMENTS ALIMENTAIRES", "INCONNU", 19, prix_actuel_ht=36.24)
# {'prix_predit': 34.597, 'prix_recommande': 34.597, 'ecart_pct': -4.54, 'decision': 'Garder', ...}
```

**Autre technologie (React, Angular, Java, mobile)** : lancer l'API.

```bash
uvicorn api:app --reload     # documentation et tests : http://localhost:8000/docs
```

```js
const r = await fetch("http://localhost:8000/segment", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ prix_achat_ht: 60, prix_vente_ht: 84 }),
});
const { niveau } = await r.json();   // "Marge moyenne"
```

Adapter `allow_origins` dans `api.py` à l'adresse du front. L'API n'a pas d'authentification : en ajouter une avant de la mettre en ligne.

## Entrées

**Prix** : `cout_achat_ht`, `famille`, `marque`, `tva` (0, 7 ou 19). Facultatifs : `prix_actuel_ht` (nécessaire pour la décision Augmenter / Baisser / Garder) et `elasticite`. Les familles et marques reconnues sont dans `modeles/correspondances.json` ; utiliser `INCONNU` si la valeur manque.

**Rentabilité** : `product_id`, `libelle`, `prix_catalogue_ht`, `cout_achat_ht`, `tva` (7 ou 19). La gamme (premier mot du libellé) et la marge théorique sont calculées automatiquement.

**Segment** : `prix_achat_ht`, `prix_vente_ht`.

Toujours afficher ou journaliser le champ `avertissements` quand il n'est pas vide.

## Performances et limites

- **Prix** : erreur moyenne de 3,6 %, R² 0,994 sur le test.
- **Rentabilité** : accuracy de **77,7 % sur les produits réels** (F1 macro 0,69). Le chiffre de 84,4 % du notebook inclut des lignes synthétiques SMOTE dans le test. La classe « Faible » est la moins fiable : 42 % des produits Faible sont retrouvés.
- **Rentabilité, `product_id`** : les produits réels de l'entraînement vont de 7 à 8909. Au-delà de 100000 la prédiction n'est pas fiable (un avertissement est renvoyé).
- **Segment** : silhouette 0,61. Les groupes dépendent surtout du niveau de prix, pas du taux de marge.

## Réentraîner

```bash
python entrainement/train.py <dossier des 3 fichiers Excel>
```
