"""Model registry: loads the trained models and runs real predictions.

A model = <key>.joblib (the fitted estimator, exactly as produced by the notebook), <key>.enc.joblib
(the LabelEncoder classes of each encoded column) and <key>.json (feature order, metrics, provenance).
Nothing here re-trains or alters a model. A prediction is refused when a required feature is missing.
"""
import json
import math
import sys
import warnings
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd

from ..bi.labels import L
from ..config import settings

DATE_FMT = {"DocumentDate": "%Y-%m-%d", "premier_achat": "%Y-%m-%d", "dernier_achat": "%Y-%m-%d",
            "CreatedDate": "%Y-%m-%d %H:%M:%S", "ValidatedDate": "%Y-%m-%d %H:%M:%S", "first_payment_date": "%Y-%m-%d %H:%M:%S"}

# business description of each model and of its inputs (labels shown to the decision-maker)
SPECS = {
    "category": {
        "page": "suppliers", "task": "classification", "record": "purchase_line",
        "title": L("Product category of a supplier purchase", "Catégorie produit d'un achat fournisseur"),
        "summary": L("Classifies a supplier × product purchase line into one of 8 product categories.",
                     "Classe une ligne d'achat fournisseur × produit dans l'une des 8 catégories de produits."),
        "use": L("Use it to categorise new purchase lines automatically and to follow supplier dependency by category.",
                 "Sert à catégoriser automatiquement les nouvelles lignes d'achat et à suivre la dépendance fournisseur par catégorie."),
        "features": {
            "ville": (L("Supplier city", "Ville du fournisseur"), "text"), "Produit": (L("Product name", "Nom du produit"), "text"),
            "nb_achats": (L("Number of purchases", "Nombre d'achats"), "int"), "quantite_totale": (L("Total quantity bought", "Quantité totale achetée"), "number"),
            "prix_unitaire_moyen_ht": (L("Average unit price (excl. VAT)", "Prix unitaire moyen (HT)"), "number"),
            "montant_total_ht": (L("Total amount (excl. VAT)", "Montant total (HT)"), "number"),
            "montant_total_ttc": (L("Total amount (incl. VAT)", "Montant total (TTC)"), "number"),
            "premier_achat": (L("First purchase date", "Date du premier achat"), "date"), "dernier_achat": (L("Last purchase date", "Date du dernier achat"), "date")},
    },
    "payment_days": {
        "page": "suppliers", "task": "regression", "record": "supplier_invoice", "unit": L("days", "jours"),
        "title": L("Days to payment of a supplier invoice", "Délai de paiement d'une facture fournisseur"),
        "summary": L("Estimates how many days pass between a supplier invoice and its first payment.",
                     "Estime le nombre de jours entre une facture fournisseur et son premier paiement."),
        "use": L("Use it to check an invoice's payment delay against the 30-day terms.", "Sert à comparer le délai de paiement d'une facture au délai de 30 jours."),
        "caution": L("This forecast uses the date of the first payment as one of its starting points. For an invoice that is not paid yet, that date does not exist in your data: you must type the planned payment date, and the result mostly reflects it.",
                     "Cette prévision utilise la date du premier paiement parmi ses informations de départ. Pour une facture pas encore payée, cette date n'existe pas dans vos données : il faut saisir la date de paiement prévue, et le résultat la reflète en grande partie."),
        "features": {
            "DocumentDate": (L("Invoice date", "Date de la facture"), "date"), "TotalNetHt": (L("Net total (excl. VAT)", "Total net (HT)"), "number"),
            "TotalTva": (L("VAT total", "Total TVA"), "number"), "TotalTtc": (L("Total (incl. VAT)", "Total (TTC)"), "number"),
            "FinalPrice": (L("Final price", "Prix final"), "number"), "PaymentMode_Id": (L("Payment method number", "Numéro du mode de paiement"), "number"),
            "TotalDiscount": (L("Total discount", "Remise totale"), "number"), "CreatedDate": (L("Created on", "Créée le"), "datetime"),
            "ValidatedDate": (L("Validated on", "Validée le"), "datetime"), "TotalRetenueSurTtc": (L("Withholding on total", "Retenue sur TTC"), "number"),
            "cosld": (L("Supplier balance on the document", "Solde fournisseur sur le document"), "number"),
            "year": (L("Year", "Année"), "int"), "month": (L("Month", "Mois"), "int"), "weekday": (L("Day of the week (0 = Monday … 6 = Sunday)", "Jour de la semaine (0 = lundi … 6 = dimanche)"), "int"),
            "validation_delay_h": (L("Validation delay (hours)", "Délai de validation (heures)"), "number"),
            "n_products": (L("Different products", "Produits différents"), "int"), "total_quantity": (L("Total quantity", "Quantité totale"), "number"),
            "mean_tva_rate": (L("Average VAT rate", "Taux de TVA moyen"), "number"),
            "first_payment_date": (L("First payment date", "Date du premier paiement"), "datetime"),
            "company_name": (L("Supplier name", "Nom du fournisseur"), "text"), "company_is_guest": (L("Occasional supplier (1 = yes, 0 = no)", "Fournisseur occasionnel (1 = oui, 0 = non)"), "int"),
            "company_code": (L("Supplier code", "Code fournisseur"), "text"), "supplier_city": (L("Supplier city", "Ville du fournisseur"), "text"),
            "supplier_postal_code": (L("Supplier postal code", "Code postal du fournisseur"), "number"),
            "supplier_balance": (L("Supplier balance", "Solde du fournisseur"), "number")},
    },
    # ---- product pricing: the three models delivered by Ines, run through her own predict.py (see pricing.py)
    "price_reco": {
        "engine": "pricing", "page": "pricing", "task": "regression", "view": "price", "record": "product", "unit": L("excl. VAT", "HT"),
        "optional": ("prix_actuel_ht", "elasticite"),
        "title": L("Recommended selling price of a product", "Prix de vente conseillé d'un produit"),
        "summary": L("Estimates the selling price (excl. VAT) of a product from its purchase cost, family, brand and VAT rate, then advises to raise, lower or keep the current price.",
                     "Estime le prix de vente (HT) d'un produit à partir de son coût d'achat, de sa famille, de sa marque et de sa TVA, puis conseille d'augmenter, de baisser ou de garder le prix actuel."),
        "use": L("Use it to check whether a product's price is in line with similar products, before changing a price.",
                 "Sert à vérifier si le prix d'un produit est cohérent avec les produits comparables, avant de modifier un prix."),
        "caution": L("The advice stays within ±10 % of the current price and never goes under cost × 1.20: these safety limits are built in. A family or brand the system has never seen is ignored by it, and a warning is shown.",
                     "Le conseil reste dans ±10 % du prix actuel et ne descend jamais sous coût × 1,20 : ces limites font partie du système livré. Une famille ou une marque jamais vue par le système est ignorée, et un avertissement s'affiche."),
        "features": {"cout_achat_ht": (L("Purchase cost (excl. VAT)", "Coût d'achat (HT)"), "number"), "famille": (L("Product family", "Famille"), "text"),
                     "marque": (L("Brand", "Marque"), "text"), "tva": (L("VAT rate (%)", "Taux de TVA (%)"), "number"),
                     "prix_actuel_ht": (L("Current selling price (excl. VAT)", "Prix de vente actuel (HT)"), "number"),
                     "elasticite": (L("Price elasticity (optional)", "Élasticité-prix (facultatif)"), "number")},
    },
    "profitability": {
        "engine": "pricing", "page": "pricing", "task": "classification", "view": "class", "record": "sold_product",
        "title": L("Profitability level of a product", "Niveau de rentabilité d'un produit"),
        "summary": L("Classes a sold product as Perte (loss), Faible (low profit) or Rentable (profitable) from its catalogue price, purchase cost, VAT and product range, with an advised action.",
                     "Classe un produit vendu en Perte, Faible ou Rentable à partir de son prix catalogue, de son coût d'achat, de sa TVA et de sa gamme, avec une action conseillée."),
        "use": L("Use it to spot products whose price or discounts should be reviewed.", "Sert à repérer les produits dont le prix ou les remises sont à revoir."),
        "caution": L("It is right for about 78 % of real products. The level “Faible” (low profit) is the least reliable: 42 % of such products are recognised. "
                     "The catalogue price and the cost are proposed from your data (last counter-sale list price, last supplier-invoice price) and you can correct them before running.",
                     "Elle est juste pour environ 78 % des produits réels. Le niveau « Faible » est le moins fiable : 42 % de ces produits sont reconnus. "
                     "Le prix catalogue et le coût sont proposés d'après vos données (dernier prix affiché en vente comptoir, dernier prix de facture fournisseur) et vous pouvez les corriger avant de lancer."),
        "features": {"product_id": (L("Product number", "Numéro du produit"), "int"), "libelle": (L("Product label", "Libellé du produit"), "text"),
                     "prix_catalogue_ht": (L("Catalogue price (excl. VAT)", "Prix catalogue (HT)"), "number"),
                     "cout_achat_ht": (L("Purchase cost (excl. VAT)", "Coût d'achat (HT)"), "number"), "tva": (L("VAT rate (%)", "Taux de TVA (%)"), "number")},
    },
    "margin_segment": {
        "engine": "pricing", "page": "pricing", "task": "clustering", "view": "segment", "record": "product", "unit": L("excl. VAT", "HT"),
        "title": L("Margin group of a product", "Groupe de marge d'un produit"),
        "summary": L("Places a product in one of three groups (low, medium or high margin) from its purchase price, selling price and gross margin.",
                     "Place un produit dans l'un des trois groupes (marge faible, moyenne ou élevée) à partir de son prix d'achat, de son prix de vente et de sa marge brute."),
        "use": L("Use it to see quickly which products bring a small or a large margin per unit.", "Sert à voir rapidement quels produits rapportent une petite ou une grande marge par unité."),
        "caution": L("The groups depend mostly on the price level, not on the margin rate: an expensive product with a modest rate can land in “high margin”.",
                     "Les groupes dépendent surtout du niveau de prix, pas du taux de marge : un produit cher avec un taux modeste peut se retrouver en « marge élevée »."),
        "features": {"prix_achat_ht": (L("Purchase price (excl. VAT)", "Prix d'achat (HT)"), "number"), "prix_vente_ht": (L("Selling price (excl. VAT)", "Prix de vente (HT)"), "number")},
    },
    # ---- customer payments: the four models of the zip "modeles_paiement", run as delivered (see paymodels.py)
    "busy_slot": {
        "engine": "payments", "page": "payments", "task": "classification", "view": "class", "record": "time_slot",
        "pick": [L("1 · Choose a day", "1 · Choisir un jour"), L("2 · Choose a 2-hour slot", "2 · Choisir une tranche de 2 h")],
        "title": L("Busy or quiet 2-hour slot at the counter", "Tranche de 2 h chargée ou calme au comptoir"),
        "summary": L("Says whether a 2-hour slot between 8 h and 20 h will be busy (more than 8 customer payments) or quiet, from the day, the hour and the number of payments "
                     "in the same slot the day before, one week before and on average over the 4 weeks before.",
                     "Dit si une tranche de 2 h entre 8 h et 20 h sera chargée (plus de 8 paiements clients) ou calme, à partir du jour, de l'heure et du nombre de paiements "
                     "sur la même tranche la veille, une semaine avant et en moyenne sur les 4 semaines précédentes."),
        "use": L("Use it to plan who is at the counter: it can be run for the next opening day, before any payment is recorded.",
                 "Sert à organiser la présence au comptoir : il peut être lancé pour le prochain jour d'ouverture, avant tout paiement enregistré."),
        "caution": L("It finds 92 % of the busy slots but is right 82.5 % of the time overall: it sometimes announces a busy slot that turns out quiet. It never saw a Sunday and refuses one. "
                     "When the day before or the week before was closed, the missing figure is replaced by the usual value. "
                     "It learned from most past slots, so a past slot is not a true test of it.",
                     "Il retrouve 92 % des tranches chargées mais a raison 82,5 % du temps au total : il annonce parfois une tranche chargée qui s'avère calme. Il n'a jamais vu de dimanche et le refuse. "
                     "Quand la veille ou la semaine d'avant était fermée, le chiffre manquant est remplacé par la valeur habituelle. "
                     "Il a appris de la plupart des tranches passées : une tranche passée n'est donc pas un vrai test."),
        "features": {"Tranche_horaire": (L("Start hour of the slot", "Heure de début de la tranche"), "int"), "Jour": (L("Day of the week (0 = Monday … 6 = Sunday)", "Jour de la semaine (0 = lundi … 6 = dimanche)"), "int"),
                     "Mois": (L("Month", "Mois"), "int"), "Jour_du_mois": (L("Day of the month", "Jour du mois"), "int"),
                     "Hier": (L("Payments in the same slot the day before", "Paiements sur la même tranche la veille"), "number"),
                     "Sem_derniere": (L("Payments in the same slot one week before", "Paiements sur la même tranche une semaine avant"), "number"),
                     "Moy_4_sem": (L("Average of the same slot over the 4 weeks before", "Moyenne de la même tranche sur les 4 semaines précédentes"), "number")},
    },
    "payment_type": {
        "engine": "payments", "page": "payments", "task": "clustering", "view": "group", "record": "payment",
        "pick": [L("1 · Choose a customer payment", "1 · Choisir un paiement client")],
        "title": L("Type of a customer payment", "Type d'un paiement client"),
        "summary": L("Places a customer payment in one of 4 groups, from its amount, its kind of document and its payment method: small or large payments with no recorded method, "
                     "cash payments, card / cheque / credit payments.",
                     "Place un paiement client dans l'un des 4 groupes, à partir de son montant, de son type de pièce et de son mode de paiement : petits ou gros paiements sans mode renseigné, "
                     "paiements en espèces, paiements par carte / chèque / crédit."),
        "use": L("Use it to see what kind of payment the pharmacy receives and how each group weighs.", "Sert à voir quels types de paiements la pharmacie reçoit et le poids de chaque groupe."),
        "caution": L("88 % of the payments have no recorded method: for them the group only says whether the amount is small or large. Amounts above 183.036 count as 183.036. "
                     "A payment method the system has never seen is refused, not guessed. The 4 groups were chosen because they make business sense.",
                     "88 % des paiements n'ont pas de mode renseigné : pour eux, le groupe dit seulement si le montant est petit ou gros. Les montants au-dessus de 183,036 comptent pour 183,036. "
                     "Un mode de paiement jamais vu par le système est refusé, pas deviné. Les 4 groupes ont été retenus parce qu'ils ont un sens métier."),
        "features": {"Amount": (L("Amount of the payment", "Montant du paiement"), "number"), "Type_piece": (L("Kind of document", "Type de pièce"), "text"),
                     "PaymentMode_Id": (L("Payment method number (0 = not recorded)", "Numéro du mode de paiement (0 = non renseigné)"), "int")},
    },
    "daily_collections": {
        "engine": "payments", "page": "cash", "task": "regression", "view": "amount", "record": "day", "unit": L("per day", "par jour"),
        "pick": [L("1 · Choose a day", "1 · Choisir un jour")],
        "title": L("Customer collections of a day", "Encaissement client d'une journée"),
        "summary": L("Estimates the total collected from customers in a day from the number of payments, the share of anonymous customers, the share of payments with a recorded method, the weekday and the month.",
                     "Estime le total encaissé auprès des clients sur une journée à partir du nombre de paiements, de la part de clients anonymes, de la part de paiements avec un mode renseigné, du jour de semaine et du mois."),
        "use": L("Use it to simulate a day: type the number of payments you expect and read the collections that go with it.",
                 "Sert à simuler une journée : saisissez le nombre de paiements prévu et lisez l'encaissement correspondant."),
        "caution": L("It needs the number of payments of the day itself, so it does not forecast alone: for a coming day you must type that number. Payments above 183.036 count as 183.036 here, "
                     "so a day with large payments really brings in more. It learned from 140 days only, with one exceptional day (29/11/2024).",
                     "Il a besoin du nombre de paiements du jour lui-même : il ne prévoit donc pas seul, pour un jour à venir il faut saisir ce nombre. Les paiements au-dessus de 183,036 comptent pour 183,036 ici : "
                     "un jour à gros paiements rapporte donc plus en réalité. Il a appris sur 140 jours seulement, dont un jour exceptionnel (29/11/2024)."),
        "features": {"Nb_paiements": (L("Number of payments in the day", "Nombre de paiements du jour"), "number"),
                     "Part_anonymes": (L("Share of anonymous customers (0 to 1)", "Part de clients anonymes (0 à 1)"), "number"),
                     "Part_mode_connu": (L("Share of payments with a recorded method (0 to 1)", "Part de paiements avec un mode renseigné (0 à 1)"), "number"),
                     "Jour": (L("Day of the week (0 = Monday … 6 = Sunday)", "Jour de la semaine (0 = lundi … 6 = dimanche)"), "int"), "Mois": (L("Month", "Mois"), "int")},
    },
    "collection_level": {
        "engine": "payments", "page": "cash", "task": "classification", "view": "class", "record": "day_part",
        "pick": [L("1 · Choose a day", "1 · Choisir un jour"), L("2 · Choose a part of the day", "2 · Choisir une partie de la journée")],
        "title": L("Collection level of a part of the day", "Niveau d'encaissement d'une partie de la journée"),
        "summary": L("Classes the morning (8–12 h), midday (12–15 h) or afternoon (15–20 h) of a day as low, medium or high collections (limits 842 and 1,497), from the number of payments, "
                     "the share of anonymous customers, the share of payments with a recorded method, the weekday and the month.",
                     "Classe le matin (8–12 h), le midi (12–15 h) ou l'après-midi (15–20 h) d'un jour en encaissement faible, moyen ou fort (limites 842 et 1 497), à partir du nombre de paiements, "
                     "de la part de clients anonymes, de la part de paiements avec un mode renseigné, du jour de semaine et du mois."),
        "use": L("Use it to compare the parts of a day, or to simulate one by typing the number of payments you expect.",
                 "Sert à comparer les parties d'une journée, ou à en simuler une en saisissant le nombre de paiements prévu."),
        "caution": L("It needs the number of payments of the period itself: it qualifies a period whose payments are known, it does not forecast one. Payments above 183.036 count as 183.036. "
                     "It learned from most past periods, so a past period is not a true test of it.",
                     "Il a besoin du nombre de paiements de la période elle-même : il qualifie une période dont les paiements sont connus, il ne la prévoit pas. Les paiements au-dessus de 183,036 comptent pour 183,036. "
                     "Il a appris de la plupart des périodes passées : une période passée n'est donc pas un vrai test."),
        "features": {"Nb_paiements": (L("Number of payments in the period", "Nombre de paiements de la période"), "number"),
                     "Part_anonymes": (L("Share of anonymous customers (0 to 1)", "Part de clients anonymes (0 à 1)"), "number"),
                     "Part_mode_connu": (L("Share of payments with a recorded method (0 to 1)", "Part de paiements avec un mode renseigné (0 à 1)"), "number"),
                     "Jour": (L("Day of the week (0 = Monday … 6 = Sunday)", "Jour de la semaine (0 = lundi … 6 = dimanche)"), "int"), "Mois": (L("Month", "Mois"), "int"),
                     "Partie": (L("Part of the day (0 morning, 1 midday, 2 afternoon)", "Partie de la journée (0 matin, 1 midi, 2 après-midi)"), "int")},
    },
    # ---- customer late payment: the three models of the zip "Projet_ML_Parapharmacie", run as delivered on an invoice the user describes (see custmodels.py)
    "late_or_not": {
        "engine": "customers", "page": "customers", "task": "classification", "view": "late_flag", "record": "simulation", "unit": L("days late", "jours de retard"),
        "title": L("Will this invoice be paid late?", "Cette facture sera-t-elle payée en retard ?"),
        "summary": L("You describe an invoice and its customer (amount, payment terms, credit, past delays). The system says whether it will be paid late or on time, "
                     "with the risk of delay.",
                     "Vous décrivez une facture et son client (montant, délai de paiement, crédit, retards passés). Le système dit si elle sera payée en retard ou à temps, "
                     "avec le risque de retard."),
        "use": L("Use it to simulate an invoice before giving credit: fill in the values, or start from the usual values, then get the result.",
                 "Sert à simuler une facture avant d'accorder un crédit : saisissez les valeurs, ou partez des valeurs habituelles, puis obtenez le résultat."),
        "caution": L("This is a simulator. The system learned from a separate set of 632 invoices to pharmacies, clinics, medical practices, beauty institutes and wholesalers, "
                     "not on this platform's own data, which does not hold these columns (due date, credit limit, order channel, history of delays). Nothing is read from your data "
                     "and no customer of the database is scored. Tested on 127 invoices only. "
                     "The percentage is a risk score, not an exact probability.",
                     "C'est un simulateur. Le système a appris sur un ensemble séparé de 632 factures à des pharmacies, cliniques, cabinets médicaux, instituts de beauté et grossistes, "
                     "pas sur les propres données de cette plateforme, qui ne contiennent pas ces colonnes (échéance, plafond de crédit, canal de commande, historique des retards). Rien n'est lu dans vos données "
                     "et aucun client de la base n'est noté. Testé sur 127 factures seulement. "
                     "Le pourcentage est un score de risque, pas une probabilité exacte."),
        "features": {
            "customer_type": (L("Type of customer", "Type de client"), "text"), "product_category": (L("Product category", "Catégorie de produits"), "text"),
            "invoice_amount": (L("Invoice amount", "Montant de la facture"), "number"), "discount_percent": (L("Discount (%)", "Remise (%)"), "number"),
            "payment_term_days": (L("Days allowed to pay", "Délai de paiement accordé (jours)"), "int"), "invoice_month": (L("Month of the invoice", "Mois de la facture"), "int"),
            "payment_method": (L("Payment method", "Mode de paiement"), "text"), "order_channel": (L("How the order was placed", "Canal de commande"), "text"),
            "is_paperless": (L("Paperless invoice", "Facture sans papier"), "int"),
            "customer_tenure_months": (L("Customer for how many months", "Ancienneté du client (mois)"), "int"),
            "credit_limit": (L("Credit limit of the customer", "Plafond de crédit du client"), "number"),
            "credit_utilization_ratio": (L("Share of the credit limit already used (0.5 = half)", "Part du plafond de crédit déjà utilisée (0,5 = la moitié)"), "number"),
            "prev_invoices_count": (L("Earlier invoices of this customer", "Factures précédentes de ce client"), "int"),
            "prev_late_count": (L("Earlier invoices paid late", "Factures précédentes payées en retard"), "int"),
            "prev_recent3_late_rate": (L("Late among the last 3 invoices", "En retard parmi les 3 dernières factures"), "number"),
            "prev_avg_days_late": (L("Average days late on earlier invoices", "Retard moyen des factures précédentes (jours)"), "number"),
            "prev_last_days_late": (L("Days late on the last invoice", "Retard de la dernière facture (jours)"), "int")},
    },
}

# the two other questions asked about the same described invoice: same inputs, each card runs its own delivered model
_late = SPECS["late_or_not"]
_tail = lambda g, old, new: {g2: _late["caution"][g2].replace(old[g2], new[g2]) for g2 in ("en", "fr")}
SPECS["days_late"] = dict(
    _late, task="regression", view="late_days",
    title=L("How many days late will this invoice be paid?", "De combien de jours cette facture sera-t-elle en retard ?"),
    summary=L("You describe an invoice and its customer (amount, payment terms, credit, past delays). The system estimates how many days after the due date it will be paid.",
              "Vous décrivez une facture et son client (montant, délai de paiement, crédit, retards passés). Le système estime combien de jours après l'échéance elle sera payée."),
    use=L("Use it to plan your cash: fill in the values, or start from the usual values, then get the result.",
          "Sert à prévoir votre trésorerie : saisissez les valeurs, ou partez des valeurs habituelles, puis obtenez le résultat."),
    caution=_tail("x", L("The percentage is a risk score, not an exact probability.", "Le pourcentage est un score de risque, pas une probabilité exacte."),
                  L("On those invoices it was wrong by about 3 days on average.", "Sur ces factures, il se trompait d'environ 3 jours en moyenne.")))
SPECS["delay_level"] = dict(
    _late, view="late_level",
    title=L("Small or big delay for this invoice?", "Petit ou grand retard pour cette facture ?"),
    summary=L("You describe an invoice and its customer (amount, payment terms, credit, past delays). The system places it in one of three groups: on time, small delay (1 to 15 days) or big delay (more than 15 days).",
              "Vous décrivez une facture et son client (montant, délai de paiement, crédit, retards passés). Le système la place dans l'un des trois groupes : à temps, petit retard (1 à 15 jours) ou grand retard (plus de 15 jours)."),
    use=L("Use it to decide how closely to follow an invoice: fill in the values, or start from the usual values, then get the result.",
          "Sert à décider du niveau de suivi d'une facture : saisissez les valeurs, ou partez des valeurs habituelles, puis obtenez le résultat."),
    caution=_tail("x", L("The percentage is a risk score, not an exact probability.", "Le pourcentage est un score de risque, pas une probabilité exacte."),
                  L("Small delays (1 to 15 days) are the hardest to recognise.", "Les petits retards (1 à 15 jours) sont les plus difficiles à reconnaître.")))

# business areas waiting for their model: shown on the page as a reserved place, never as a fake prediction
RESERVED = {p: 1 for p in ("overview", "sales", "payments", "suppliers", "pricing", "cash", "customers", "stock")}


class ModelError(ValueError):
    def __init__(self, message: dict, fields: list | None = None):
        super().__init__(message["en"])
        self.message, self.fields = message, fields or []


def _open(path):
    """Opens a model file saved with scikit-learn 1.8 under the 1.9 now installed (the version the pricing models need).

    1.8 wrote the address of one internal class as '_loss'; in 1.9 the same class lives at 'sklearn._loss._loss'. The old address
    is pointed to the new one, nothing else. tests/test_ml.py checks that each model still answers exactly what its saved trees
    or coefficients say, so the version notice printed by scikit-learn is silenced here.
    """
    import sklearn._loss._loss as moved
    from sklearn.exceptions import InconsistentVersionWarning
    sys.modules.setdefault("_loss", moved)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", InconsistentVersionWarning)
        return joblib.load(path)


@lru_cache(maxsize=None)
def load(key: str) -> dict:
    d = settings.models_dir
    meta = json.loads((d / f"{key}.json").read_text(encoding="utf-8"))
    return {"meta": meta, "model": _open(d / f"{key}.joblib"), "enc": joblib.load(d / f"{key}.enc.joblib")}


def _pricing():
    from . import pricing      # imported late: pricing.py itself needs this module
    return pricing


def _engine(key: str):
    """The module that runs a delivered set of models (its own files, its own inputs), or None for the models run here."""
    name = SPECS[key].get("engine")
    if name == "pricing":
        return _pricing()
    if name == "payments":
        from . import paymodels
        return paymodels
    if name == "customers":
        from . import custmodels
        return custmodels
    return None


def available() -> list:
    return [k for k in SPECS if (_engine(k).installed() if _engine(k) else (settings.models_dir / f"{k}.joblib").exists())]


def describe(key: str) -> dict:
    if _engine(key):
        return _engine(key).describe(key)
    spec, m = SPECS[key], load(key)["meta"]
    feats = [{"name": f, "label": spec["features"][f][0], "type": spec["features"][f][1], "encoded": f in m["encoded"]} for f in m["features"]]
    return {"key": key, "page": spec["page"], "task": spec["task"], "title": spec["title"], "summary": spec["summary"], "use": spec["use"],
            "caution": spec.get("caution"), "record": spec["record"], "unit": spec.get("unit"), "algorithm": m["algorithm"], "metrics": m["metrics"],
            "classes": m["classes"], "features": feats, "n_train": m["n_train"], "n_test": m["n_test"], "notebook": m["notebook"],
            "training_file": m["training_file"], "built": m["built"], "status": "ready"}


def catalogue(page: str | None = None) -> list:
    out = [describe(k) for k in available() if page in (None, SPECS[k]["page"])]
    if page:
        out += [{"key": f"reserved_{page}_{i}", "page": page, "status": "reserved"} for i in range(RESERVED.get(page, 0))]
    return out


def _encode(key: str, name: str, value, warnings: list) -> float:
    classes = load(key)["enc"][name]
    s = str(value)
    i = int(np.searchsorted(classes, s))
    if i < len(classes) and classes[i] == s:
        return float(i)
    if settings.ml_strict:
        raise ModelError(L(f"'{s}' is a value the system has never seen for {name}.", f"« {s} » est une valeur que le système n'a jamais vue pour {name}."), [name])
    pos = min(max(i - 1, 0), len(classes) - 1)
    outside = i == 0 or i == len(classes)
    warnings.append({"feature": name, "value": s, "nearest": str(classes[pos]), "outside": bool(outside)})
    return float(pos)


def _clean(key: str, name: str, value):
    """Validate one raw input and return it in the form used in training."""
    kind = SPECS[key]["features"][name][1]
    if value is None or (isinstance(value, float) and math.isnan(value)) or str(value).strip() == "":
        raise ModelError(L(f"Missing value: {name}", f"Valeur manquante : {name}"), [name])
    if kind in ("date", "datetime"):
        try:
            ts = pd.Timestamp(str(value))
        except Exception:
            raise ModelError(L(f"{name}: not a valid date", f"{name} : date invalide"), [name])
        return ts.strftime(DATE_FMT[name])
    if kind in ("int", "number"):
        try:
            v = float(str(value).replace(",", ".")) if not isinstance(value, (bool, np.bool_)) else float(value)
        except ValueError:
            raise ModelError(L(f"{name}: not a number", f"{name} : nombre invalide"), [name])
        if not math.isfinite(v):
            raise ModelError(L(f"{name}: not a number", f"{name} : nombre invalide"), [name])
        return v
    return str(value).strip()


def predict(key: str, values: dict) -> dict:
    """Run the real model on one record. `values` must hold exactly the training features."""
    if key not in available():
        raise ModelError(L("This forecast is not available yet.", "Cette prévision n'est pas encore disponible."))
    if _engine(key):
        return _engine(key).predict(key, values)
    bundle = load(key)
    meta, model = bundle["meta"], bundle["model"]
    missing = [f for f in meta["features"] if values.get(f) in (None, "") or (isinstance(values.get(f), float) and math.isnan(values[f]))]
    if missing:
        raise ModelError(L("Missing information: " + ", ".join(missing), "Informations manquantes : " + ", ".join(missing)), missing)
    warnings, row, used = [], [], {}
    for f in meta["features"]:  # exact training order
        v = _clean(key, f, values[f])
        used[f] = v
        row.append(_encode(key, f, v, warnings) if f in meta["encoded"] else float(v))
    X = pd.DataFrame([row], columns=meta["features"])
    out = {"key": key, "task": SPECS[key]["task"], "inputs": used, "warnings": warnings, "algorithm": meta["algorithm"], "metrics": meta["metrics"]}
    if SPECS[key]["task"] == "classification":
        proba = model.predict_proba(X)[0]
        order = np.argsort(proba)[::-1]
        out["prediction"] = str(model.classes_[order[0]])
        out["confidence"] = float(proba[order[0]])
        out["probabilities"] = [{"label": str(model.classes_[i]), "p": float(proba[i])} for i in order]
        imp = getattr(model, "feature_importances_", None)
        if imp is not None:
            out["drivers"] = [{"feature": meta["features"][i], "label": SPECS[key]["features"][meta["features"][i]][0], "weight": float(imp[i])}
                              for i in np.argsort(imp)[::-1][:4]]
    else:
        y = float(model.predict(X)[0])
        out["prediction"] = y
        out["training_range"] = [meta["target_min"], meta["target_max"]]
        out["outside_training_range"] = bool(y < meta["target_min"] or y > meta["target_max"])
    return out
