"""Bilingual labels (English / French) for values stored in the databases and for generated text."""


def L(en: str, fr: str) -> dict:
    return {"en": en, "fr": fr}


CHANNEL = {"VenteComptoir": L("Counter sale", "Vente comptoir"), "BonLivraison": L("Delivery note", "Bon de livraison"),
           "FactureClient": L("Customer invoice", "Facture client"), "AvoirClient": L("Customer credit note", "Avoir client"),
           "BonRetour": L("Customer return", "Bon de retour"), "FactureFour": L("Supplier invoice", "Facture fournisseur"),
           "AvoirFour": L("Supplier credit note", "Avoir fournisseur")}
SEGMENT = {"Account customer": L("Account customer", "Client en compte"), "Supplier": L("Supplier", "Fournisseur"),
           "Walk-in customer": L("Walk-in customer", "Client de passage")}
DIRECTION = {"Incoming": L("Money in", "Encaissements"), "Outgoing": L("Money out", "Décaissements")}
STATUS = {"Paid & delivered": L("Paid & delivered", "Payée et livrée"), "Paid - no delivery": L("Paid · no delivery", "Payée · sans livraison"),
          "Delivered - not paid": L("Delivered · not paid", "Livrée · non payée"), "Returned - not paid": L("Returned · not paid", "Retournée · non payée"),
          "Open - not paid": L("Open · not paid", "Ouverte · non payée")}
MODE = {"Non précisé": L("Not specified", "Non précisé"), "Cheque": L("Cheque", "Chèque"), "BankCard": L("Bank card", "Carte bancaire"),
        "Credit": L("Credit", "Crédit"), "Cash.Tunisia": L("Cash", "Espèces"), "Jetons": L("Tokens", "Jetons")}
WEEKDAY = {"1": L("Monday", "Lundi"), "2": L("Tuesday", "Mardi"), "3": L("Wednesday", "Mercredi"), "4": L("Thursday", "Jeudi"),
           "5": L("Friday", "Vendredi"), "6": L("Saturday", "Samedi"), "7": L("Sunday", "Dimanche")}
OTHER = {"Fournisseur inconnu": L("Unknown supplier", "Fournisseur inconnu"), "Inconnu": L("Unknown", "Inconnu"),
         "Particulier": L("Walk-in (Particulier)", "Particulier")}
PRIORITY = {4: L("P1 · Critical", "P1 · Critique"), 3: L("P2 · High", "P2 · Élevée"), 2: L("P3 · Medium", "P3 · Moyenne"), 1: L("P4 · Low", "P4 · Faible")}
ALL_LABELS = {**CHANNEL, **SEGMENT, **DIRECTION, **STATUS, **MODE, **WEEKDAY, **OTHER}

FILTER_LABELS = {"period": L("Period", "Période"), "famille": L("Product family", "Famille de produits"), "marque": L("Brand", "Marque"),
                 "product": L("Product", "Produit"), "segment": L("Customer type", "Type de client"), "company": L("Company", "Société"),
                 "ville": L("City", "Ville"), "channel": L("Sales channel", "Canal de vente"), "user": L("Salesperson", "Vendeur"),
                 "mode": L("Payment method", "Mode de paiement"), "direction": L("Direction (in / out)", "Sens (entrée / sortie)"),
                 "status": L("Settlement status", "Statut de règlement")}

CUSTOMER_ACTION = {4: L("Call today · hold new credit sales until settled", "Appeler aujourd'hui · suspendre les ventes à crédit jusqu'au règlement"),
                   3: L("Call this week · send a formal reminder", "Appeler cette semaine · envoyer une relance formelle"),
                   2: L("Send a payment reminder (email / SMS)", "Envoyer un rappel de paiement (e-mail / SMS)"),
                   1: L("Not overdue yet · remind on the due date", "Pas encore en retard · relancer à l'échéance")}
SUPPLIER_ACTION_OPEN = {4: L("Pay now or agree a payment plan · supply at risk", "Payer maintenant ou convenir d'un échéancier · approvisionnement à risque"),
                        3: L("Schedule payment this week", "Planifier le paiement cette semaine"),
                        2: L("Add to the next payment run", "Ajouter au prochain lot de paiements"),
                        1: L("Monitor · not overdue yet", "Surveiller · pas encore en retard")}
SUPPLIER_ACTION_OTHER = {4: L("Check now for unpaid invoices · key supplier", "Vérifier maintenant les factures impayées · fournisseur clé"),
                         3: L("Check for unpaid invoices · usual payment missed", "Vérifier les factures impayées · paiement habituel manqué"),
                         2: L("Review account · payment later than usual", "Revoir le compte · paiement plus tardif que d'habitude"),
                         1: L("High dependency · secure terms or a backup supplier", "Forte dépendance · sécuriser les conditions ou un fournisseur de secours")}


def num(v, lang: str, dec: int = 0) -> str:
    if v is None:
        return "—"
    s = f"{v:,.{dec}f}"
    return s.replace(",", "\u202f").replace(".", ",") if lang == "fr" else s


def pct(v, lang: str, dec: int = 1, signed: bool = False) -> str:
    if v is None:
        return "—"
    s = f"{v * 100:+.{dec}f}" if signed else f"{v * 100:.{dec}f}"
    return (s.replace(".", ",") + "\u00a0%") if lang == "fr" else s + "%"


def both(fn) -> dict:
    """Build a {en, fr} text from a function of the language."""
    return {"en": fn("en"), "fr": fn("fr")}


def name_of(key, lang: str) -> str:
    lab = ALL_LABELS.get(str(key))
    return lab[lang] if lab else str(key)
