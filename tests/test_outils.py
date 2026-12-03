import json
from datetime import datetime, timedelta

import pytest

from config.profils import CLIENTS
from donnees.fiche_evenement import FicheEvenement
from donnees.stockage import Emplacement
from llm import google_agenda
from llm.outils import OUTILS, OUTILS_GOOGLE, Outils
from metier.agenda import Agenda
from metier.budget import Budget
from metier.devis import CarnetDevis
from metier.invites import ListeInvites, nouvel_invite
from metier.jour_j import JourJ
from metier.messages import Messagerie
from metier.prestataires import Annuaire, Carnet


DEMAIN = f"{datetime.now() + timedelta(days=1):%Y-%m-%d} 10:00"


@pytest.fixture
def outils(tmp_path):
    def ou(nom):
        return Emplacement(tmp_path, "lea", nom)

    outils = Outils(
        FicheEvenement(ou("fiche")), Agenda(ou("agenda"), "lea"), Budget(ou("budget")), Carnet(Annuaire(ou("annuaire")), ou("selection")),
        ListeInvites(ou("invites")), Messagerie(ou("messages")), CarnetDevis(ou("devis")), JourJ(ou("jour_j")), None
    )
    outils.avec_google = False

    return outils


def executer(outils, outil, /, **arguments):
    return json.loads(outils.executer(outil, arguments))


def test_agenda(outils):
    executer(outils, "creer_rdv", titre="Essayage", date_heure=DEMAIN, avec=None)

    assert executer(outils, "creer_rdv", titre="Visite", date_heure=DEMAIN)["erreur"] == "conflit d'horaire"
    assert [rdv["titre"] for rdv in executer(outils, "consulter_agenda")] == ["Essayage"]

    executer(outils, "supprimer_rdv", titre="essayage", date_heure=DEMAIN)
    assert executer(outils, "consulter_agenda") == []
    assert "erreur" in executer(outils, "supprimer_rdv", titre="essayage", date_heure=DEMAIN)


def test_budget(outils):
    outils.budget.ajouter_poste("Traiteur", 5000)
    executer(outils, "ajouter_facture", poste="traiteur", libelle="Acompte", montant=1500, echeance="2026-12-01")

    assert executer(outils, "consulter_budget")["postes"] == [{"nom": "Traiteur", "prevu": 5000, "engage": 1500}]
    assert "introuvable" in executer(outils, "ajouter_facture", poste="Fleurs", libelle="x", montant=1, echeance="2026-12-01")["erreur"]


def test_prestataires_et_devis(outils):
    executer(outils, "ajouter_prestataire", nom="DJ Groove", categorie="DJ / Musiciens")
    executer(outils, "changer_statut_prestataire", nom="dj groove", statut="Réservé")
    lignes = [{"designation": "Soirée", "quantite": 1, "prix_unitaire": 1000}]

    assert executer(outils, "consulter_prestataires")[0]["statut"] == "Réservé"
    assert executer(outils, "creer_devis", emetteur="DJ Groove", lignes=lignes)["ttc"] == 1200
    assert "erreur" in executer(outils, "creer_devis", emetteur="AURORE", lignes=[])


def test_invites(outils):
    executer(outils, "ajouter_invite", nom="paul martin")
    executer(outils, "noter_reponse_invite", nom="Paul Martin", statut="Confirmé", regime="Végan", allergies="noix")
    recap = executer(outils, "consulter_invites")

    assert recap["couverts_confirmes"] == 1
    assert "Paul" not in json.dumps(recap["allergies"])
    assert "info" in executer(outils, "consulter_deroule")


def test_un_message_de_l_ia_reste_a_valider(outils):
    executer(outils, "preparer_message", destinataire="clients", contenu="Bonjour")

    assert [message["statut"] for message in outils.messagerie.messages] == ["à valider"]


def test_l_adresse_postale_n_est_jamais_donnee_a_l_ia(outils):
    outils.liste_invites.remplacer([nouvel_invite("Rosa Martinez", statut="Confirmé", adresse="15 rue Saint-Rémi, 33000 Bordeaux")])

    assert "Saint-Rémi" not in json.dumps(executer(outils, "consulter_invites"), ensure_ascii=False)


def test_les_outils_google_n_existent_que_si_google_est_configure(outils):
    noms = lambda: {schema["function"]["name"] for schema in outils.schemas()}  # noqa: E731

    assert not {"google_agenda", "google_creer_rdv"} & noms()
    assert "erreur" in executer(outils, "google_agenda")

    outils.avec_google = True
    assert {"google_agenda", "google_creer_rdv"} <= noms()
    assert not any("outlook" in nom for nom in noms())

    outils.pour_espace(CLIENTS)
    assert not {"google_agenda", "google_creer_rdv"} & noms()


def test_lire_et_creer_dans_google_agenda(outils, monkeypatch):
    envoyes = []
    outils.avec_google = True
    monkeypatch.setattr(google_agenda, "evenements", lambda jours: [{"titre": "Mariage", "debut": "2026-12-05 10:00", "lieu": ""}])
    monkeypatch.setattr(google_agenda, "creer_evenement", lambda *arguments: envoyes.append(arguments))

    assert executer(outils, "google_agenda", jours=3)[0]["titre"] == "Mariage"
    assert outils.actions == []

    resultat = executer(outils, "google_creer_rdv", titre="Visite", date_heure=DEMAIN, duree_minutes=45, lieu="Salle")

    assert resultat["statut"] == "rendez-vous créé dans Google Agenda"
    assert envoyes == [("Visite", datetime.strptime(DEMAIN, "%Y-%m-%d %H:%M"), 45, "Salle")]
    assert outils.actions == ["google creer rdv"]


def test_une_panne_google_est_rendue_a_l_agent_sans_planter(outils, monkeypatch):
    def panne(*arguments):
        raise ConnectionError("pas de connexion")

    outils.avec_google = True
    monkeypatch.setattr(google_agenda, "creer_evenement", panne)

    assert executer(outils, "google_creer_rdv", titre="Visite", date_heure=DEMAIN) == {"erreur": "pas de connexion"}
    assert outils.actions == []


def test_la_synchronisation_n_envoie_chaque_rendez_vous_qu_une_fois(outils, monkeypatch):
    envoyes = []
    monkeypatch.setattr(google_agenda, "creer_evenement", lambda titre, *reste: envoyes.append(titre) or f"id-{titre}")
    executer(outils, "creer_rdv", titre="Essayage", date_heure=DEMAIN)

    assert outils.synchroniser_google() == 1
    assert outils.synchroniser_google() == 0
    assert envoyes == ["Essayage"]
    assert outils.agenda.rdvs[0]["google_id"] == "id-Essayage"


def test_une_synchronisation_interrompue_garde_ce_qui_est_deja_parti(outils, tmp_path, monkeypatch):
    lendemain = f"{datetime.now() + timedelta(days=2):%Y-%m-%d} 10:00"
    executer(outils, "creer_rdv", titre="Premier", date_heure=DEMAIN)
    executer(outils, "creer_rdv", titre="Second", date_heure=lendemain)

    def une_fois_puis_panne(titre, *reste):
        if titre == "Second":
            raise ConnectionError("coupé")

        return "id-1"

    monkeypatch.setattr(google_agenda, "creer_evenement", une_fois_puis_panne)

    with pytest.raises(ConnectionError):
        outils.synchroniser_google()

    relu = Agenda(Emplacement(tmp_path, "lea", "agenda"), "lea")

    assert {rdv["titre"]: rdv.get("google_id") for rdv in relu.rdvs} == {"Premier": "id-1", "Second": None}


def test_l_agent_peut_distinguer_l_agenda_d_aurore_et_google_agenda():
    descriptions = {outil["function"]["name"]: outil["function"]["description"] for outil in OUTILS + OUTILS_GOOGLE}

    assert "AURORE" in descriptions["consulter_agenda"]
    assert "pas le Google Agenda" in descriptions["consulter_agenda"]
    assert "Google Agenda" in descriptions["google_agenda"]
    assert "demain" in descriptions["google_agenda"]
