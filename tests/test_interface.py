import io
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from groq import APIConnectionError
from PIL import Image
from streamlit.testing.v1 import AppTest

from config.profils import CLIENTS, ORGANISATEUR
from donnees.dossiers import NOM_FICHE, NOM_SELECTION, chemin, emplacement, emplacement_acces, emplacement_agenda, emplacement_annuaire, lister
from donnees.fiche_evenement import FicheEvenement
from donnees.stockage import charger_donnees
from llm import google_agenda
from llm.agent import AgentConversation
from metier.acces import LiensAcces
from metier.accueil import synthese
from metier.achats_salle import POSTE_BUDGET
from metier.agenda import Agenda
from metier.budget import Budget
from metier.documents import Documents
from metier.galerie import Galerie
from metier.inspiration import Inspiration
from metier.invites import ListeInvites, nouvel_invite
from metier.jour_j import JourJ, creer_tables
from metier.prestataires import Annuaire, Carnet
from metier.salle import tables_necessaires
from textes import LIBELLES_PROFIL, LIBELLES_SECTIONS, ONGLETS, PAGES_SANS_DOSSIER
from ui.barre import CLE_CLOCHE
from ui.commun import ESPACES
from ui.commun import pages_du_menu as menu_attendu
from ui.design import sans_icone
from ui.interface import InterfaceUtilisateur


APP = str(Path(__file__).parent.parent / "app.py")

ECRANS = [
    (profil, onglet, section)
    for profil, onglets in ESPACES.items()
    for onglet in onglets
    for section in InterfaceUtilisateur.sections(onglet)
]

PANNE = APIConnectionError(request=httpx.Request("POST", "https://api.groq.com"))


def nouvelle_page(profil=ORGANISATEUR, onglet=None, section=None):
    page = AppTest.from_file(APP, default_timeout=60)
    page.session_state["organisateur"] = True
    page.query_params["profil"] = LIBELLES_PROFIL[profil]

    if onglet:
        page.session_state[f"onglets_{profil}"] = ONGLETS[onglet]

    if section and section != onglet:
        page.session_state[f"sections_{profil}_{onglet}"] = sans_icone(LIBELLES_SECTIONS[section])

    return page


def bouton(page, libelle):
    return next(bouton for bouton in page.button if bouton.label == libelle)


def pages_du_menu(page):
    return [bouton.key.removeprefix("menu_") for bouton in page.sidebar.button if (bouton.key or "").startswith("menu_")]


def champ(page, libelle):
    return next(champ for champ in page.text_input if champ.label == libelle)


def dossier_avec_prestataires():
    nouvelle_page().run()
    dossier = next(dossier for dossier in lister() if dossier["noms"] == "Léa et Liam")

    return dossier["id"], Carnet(Annuaire(emplacement_annuaire()), emplacement(dossier["id"], NOM_SELECTION))


def ecran_du_mariage(profil=ORGANISATEUR, onglet=None, section=None):
    dossier_id, _ = dossier_avec_prestataires()
    page = nouvelle_page(profil, onglet, section)
    page.session_state["dossier_actif"] = dossier_id

    return page, dossier_id


@pytest.mark.parametrize(("profil", "onglet", "section"), ECRANS)
def test_chaque_ecran_s_affiche(profil, onglet, section):
    # Accueil et Clients portent sur tous les dossiers : on les teste sans client ouvert
    avec_dossier = not (profil == ORGANISATEUR and onglet in PAGES_SANS_DOSSIER)

    if avec_dossier:
        page, _ = ecran_du_mariage(profil, onglet, section)
    else:
        page = nouvelle_page(profil, onglet, section)

    page.run()

    assert not page.exception
    assert pages_du_menu(page) == menu_attendu(profil, avec_dossier)
    assert page.button(key=f"menu_{onglet}").proto.type == "primary"


def remplir(dossier_id):
    def ou(nom):
        return emplacement(dossier_id, nom)

    liste = ListeInvites(ou("invites_data"))
    liste.remplacer([
        nouvel_invite("Paul Martin", "Amis", "06", "paul@exemple.fr", 1, "Végan", "noix", "Confirmé", "a"),
        nouvel_invite("Zoé", invite_id="b")
    ])
    liste.definir_faire_part("Nous nous marions !")
    liste.valider_faire_part()

    jour_j = JourJ(ou("jour_j_data"))
    jour_j.amenager(creer_tables(1, 4, "Ronde", 2), ["Buffet"])
    jour_j.placer({"a": "Table 1"}, liste.invites)
    jour_j.definir_deroule([{"heure": "15h", "moment": "Cérémonie", "intervenants": "DJ Groove"}])

    Inspiration(ou("inspiration_data")).definir_moodboard({
        "titre": "Bohème", "couleurs": [{"nom": "Terracotta", "hex": "#CC6644"}], "recherches": {"Fleurs": "bouquet"}
    })

    image = io.BytesIO()
    Image.new("RGB", (8, 8)).save(image, format="PNG")
    galerie = Galerie(ou("galerie_data"), chemin(dossier_id, "galerie"))
    galerie.modifier(galerie.ajouter_photo(image.getvalue(), "image/png")["id"], personnes=False)
    galerie.ajouter_avis("Léa", 5, "Parfait")


@pytest.mark.parametrize(("profil", "onglet", "section"), ECRANS)
def test_chaque_ecran_s_affiche_avec_des_donnees(profil, onglet, section):
    page, dossier_id = ecran_du_mariage(profil, onglet, section)
    remplir(dossier_id)
    page.run()

    assert not page.exception


def test_un_lien_impose_sa_vue_et_son_dossier():
    dossier_id, _ = dossier_avec_prestataires()
    jeton, _ = LiensAcces(emplacement_acces()).creer(dossier_id)
    page = AppTest.from_file(APP, default_timeout=60)
    page.query_params["acces"] = jeton
    page.query_params["profil"] = "Organisateur"
    page.session_state["dossier_actif"] = next(dossier["id"] for dossier in lister() if dossier["id"] != dossier_id)
    page.run()

    assert not page.exception
    assert pages_du_menu(page) == ESPACES[CLIENTS]
    assert "Nouveau dossier" not in [bouton.label for bouton in page.button]
    assert "Tom" not in " ".join(texte.value for texte in page.markdown)


def test_modifier_la_fiche_est_enregistre():
    page, dossier_id = ecran_du_mariage(onglet="fiche")
    page.run()
    champ(page, "Lieu").set_value("Domaine des Lys")
    bouton(page, next(bouton.label for bouton in page.button if bouton.label.startswith("Enregistrer") and "consentement" not in bouton.label)).click().run()

    assert not page.exception
    assert charger_donnees(emplacement(dossier_id, "event_data"), {})["lieu"] == "Domaine des Lys"


def photo_publiable(dossier_id):
    remplir(dossier_id)
    galerie = Galerie(
        emplacement(dossier_id, "galerie_data"), chemin(dossier_id, "galerie")
    )
    photo = galerie.photos[0]
    galerie.modifier(photo["id"], legende="Une table fleurie 🌿")

    return galerie, photo["id"]


def test_publication_instagram_apres_confirmation(monkeypatch):
    from metier.instagram import PublicationInstagram

    publiees = []
    monkeypatch.setenv("INSTAGRAM_TOKEN", "jeton")
    monkeypatch.setenv("INSTAGRAM_USER_ID", "178")
    monkeypatch.setenv("AURORE_URL_PUBLIQUE", "https://aurore.exemple.org")
    monkeypatch.setattr(
        PublicationInstagram, "publier",
        lambda self, contenu, legende: publiees.append(legende) or {
            "id": "1", "lien": "https://www.instagram.com/p/abc/"
        }
    )
    page, dossier_id = ecran_du_mariage(
        onglet="inspiration", section="instagram"
    )
    galerie, photo_id = photo_publiable(dossier_id)
    page.run()

    assert "Publiée" not in [bouton.label for bouton in page.button]

    bouton(page, "Confirmer la publication").click().run()
    galerie.charger()

    assert not page.exception
    assert publiees == ["Une table fleurie 🌿"]
    assert galerie.trouver(photo_id)["publiee"]
    assert galerie.trouver(photo_id)["lien_instagram"].endswith("/p/abc/")


def test_sans_api_la_publication_reste_manuelle(monkeypatch):
    monkeypatch.setattr("metier.instagram.load_dotenv", lambda: None)

    for variable in ("INSTAGRAM_TOKEN", "INSTAGRAM_USER_ID",
                     "AURORE_URL_PUBLIQUE"):
        monkeypatch.delenv(variable, raising=False)

    page, dossier_id = ecran_du_mariage(
        onglet="inspiration", section="instagram"
    )
    galerie, photo_id = photo_publiable(dossier_id)
    page.run()
    bouton(page, "Publiée").click().run()
    galerie.charger()

    assert not page.exception
    assert "Confirmer la publication" not in [b.label for b in page.button]
    assert galerie.trouver(photo_id)["publiee"]


def test_un_message_passe_par_toutes_les_validations():
    page, dossier_id = ecran_du_mariage(onglet="messages", section="a_envoyer")
    page.run()
    next(bouton for bouton in page.button if bouton.label == "Valider").click().run()
    assert "Marquer comme envoyé" in [bouton.label for bouton in page.button]

    bouton(page, "Marquer comme envoyé").click().run()
    statuts = {message["cle"]: message["statut"] for message in charger_donnees(emplacement(dossier_id, "messages_data"), [])}

    assert not page.exception
    assert statuts["demo_menu"] == "envoyé"


def test_message_conserve_pendant_une_panne_puis_renvoye(monkeypatch):
    page, _ = ecran_du_mariage(onglet="messages", section="discussion")
    page.run()

    def panne(*arguments, **options):
        raise PANNE

    monkeypatch.setattr(AgentConversation, "appel", panne)
    page.chat_input[0].set_value("Bonjour AURORE").run()

    assert not page.exception
    assert any("Bonjour AURORE" in texte.value for texte in page.markdown)
    assert pages_du_menu(page)

    monkeypatch.setattr(AgentConversation, "appel", lambda *arguments, **options: SimpleNamespace(content="Me revoilà", tool_calls=None))
    bouton(page, "Réessayer").click().run()

    assert not page.error
    assert "Me revoilà" in [texte.value for texte in page.markdown]


def test_cle_groq_absente(monkeypatch):
    monkeypatch.setenv("GROQ_KEY", "")
    page, _ = ecran_du_mariage()
    page.run()

    assert not page.exception
    assert "GROQ_KEY" in page.error[0].value


def test_creer_puis_revoquer_un_acces_client():
    page, dossier_id = ecran_du_mariage(onglet="fiche")
    page.run()
    avant = {lien["id"] for lien in LiensAcces(emplacement_acces()).du_dossier(dossier_id)}
    bouton(page, "Créer un accès client").click().run()
    nouveau = next(lien["id"] for lien in LiensAcces(emplacement_acces()).du_dossier(dossier_id) if lien["id"] not in avant)
    code, lien = (element.value for element in page.code)

    assert LiensAcces(emplacement_acces()).acces_par_code(code).dossier_id == dossier_id
    assert "acces=" in lien

    page.button(key=f"revoquer_{nouveau}").click().run()
    assert nouveau not in [lien["id"] for lien in LiensAcces(emplacement_acces()).liens]


def test_interroger_un_document_affiche_ses_sources(monkeypatch):
    page, dossier_id = ecran_du_mariage(onglet="budget", section="documents")
    documents = Documents(emplacement(dossier_id, "documents_data"), chemin(dossier_id, "documents"))
    documents.ajouter("abc", "contrat.txt", b"Acompte 30 %", 1)
    reponses = [{"question": "Acompte ?", "reponse": "30 %", "sources": [{"document": "contrat.txt", "page": 1, "texte": "Acompte 30 %"}]}]
    monkeypatch.setattr("ui.contexte.ouvrir_rag", lambda: SimpleNamespace(interroger=lambda *arguments: reponses))
    page.run()
    champ(page, "Votre question").set_value("Acompte ?")
    bouton(page, "Chercher dans les documents").click().run()

    assert not page.exception
    assert "30 %" in [texte.value for texte in page.markdown]
    assert "contrat.txt, page 1" in [texte.value for texte in page.caption]


def test_choisir_la_salle_puis_placer_le_dj():
    page, dossier_id = ecran_du_mariage(onglet="planning", section="salle_3d")
    page.run()
    next(champ for champ in page.number_input if champ.label == "Nombre d'invités").set_value(50)
    next(champ for champ in page.number_input if champ.label == "Nombre de tables").set_value(0)
    next(champ for champ in page.number_input if champ.label == "Places à la table d'honneur").set_value(10)
    bouton(page, "Créer le plan de la salle").click().run()
    salle = charger_donnees(emplacement(dossier_id, "jour_j_data"), {})["salle"]

    assert not page.exception
    assert len(salle["tables"]) == 1 + tables_necessaires(50, salle["tables"][-1]["places"], 10)

    next(champ for champ in page.selectbox if champ.label == "Élément").set_value("Table d'honneur")
    next(champ for champ in page.selectbox if champ.label == "Emplacement").set_value("Devant, à gauche")
    bouton(page, "Placer").click().run()

    assert not page.exception
    assert "Table d'honneur" in charger_donnees(emplacement(dossier_id, "jour_j_data"), {})["salle"]["positions"]



def test_le_budget_s_affiche_avec_deux_factures_du_meme_nom():
    page, dossier_id = ecran_du_mariage(onglet="budget", section="budget")
    budget = Budget(emplacement(dossier_id, "budget_data"))
    poste = budget.postes[0]["nom"]
    budget.ajouter_facture(poste, "Acompte en double", 100, "2027-01-01", False)
    budget.ajouter_facture(poste, "Acompte en double", 100, "2027-01-01", False)
    page.run()

    assert not page.exception
    assert any("Acompte en double" in texte.value for texte in page.markdown)


def test_la_salle_en_3d_donne_la_liste_d_achats_et_l_ajoute_au_budget():
    page, dossier_id = ecran_du_mariage(onglet="planning", section="salle_3d")
    page.run()
    next(champ for champ in page.number_input if champ.label == "Nombre d'invités").set_value(40)
    bouton(page, "Créer le plan de la salle").click().run()

    assert not page.exception
    assert any(etiquette.label.startswith("Louer ou acheter le mobilier") for etiquette in page.expander)

    page.button(key="achats_au_budget").click().run()
    postes = [poste["nom"] for poste in Budget(emplacement(dossier_id, "budget_data")).postes]

    assert not page.exception
    assert POSTE_BUDGET in postes


def test_creer_la_salle_depuis_une_photo():
    page, dossier_id = ecran_du_mariage(onglet="planning", section="salle_3d")
    image = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(image, format="PNG")
    page.session_state["salle_photo"] = {
        "dossier": dossier_id, "image": image.getvalue(),
        "lecture": {
            "type_image": "plan", "largeur_m": 18, "profondeur_m": 12, "remarques": "Plan coté.",
            "tables": [{"forme": "Ronde", "places": 8, "x": 0.3, "y": 0.6}, {"forme": "Ronde", "places": 8, "x": 0.7, "y": 0.6}],
            "elements": [{"nom": "Bar", "x": 0.9, "y": 0.4}],
            "entree": {"mur": "gauche", "position": 0.25}
        }
    }
    page.run()

    assert not page.exception
    assert any("Plan coté." in texte.value for texte in page.caption)

    bouton(page, "Créer ce plan").click().run()
    salle = charger_donnees(emplacement(dossier_id, "jour_j_data"), {})["salle"]

    assert not page.exception
    assert salle["dimensions"] == {"largeur": 720.0, "profondeur": 480.0}
    assert [table["nom"] for table in salle["tables"]] == ["Table 1", "Table 2"]
    assert salle["positions"]["Bar"] == [648.0, 192.0]
    assert "salle_photo" not in page.session_state
    assert any("18 × 12 m" in texte.value for texte in page.info)
    assert salle["entree"] == {"mur": "gauche", "position": 0.25}
    assert any(texte.value.startswith("L'entrée est à gauche du plan.") for texte in page.caption)



def lire_une_photo_pendant_une_panne():
    from types import SimpleNamespace

    import httpx
    import streamlit as st
    from groq import APIConnectionError

    from ui.planning import VuePlanning

    def panne(*arguments):
        raise APIConnectionError(request=httpx.Request("POST", "https://api.groq.com"))

    VuePlanning(SimpleNamespace(agent=SimpleNamespace(lire_plan_salle=panne))).lire_photo_salle(b"image")
    st.write("Le plan reste affiché")


def test_une_panne_pendant_la_lecture_de_la_photo_garde_le_plan():
    page = AppTest.from_function(lire_une_photo_pendant_une_panne).run()

    # Un avertissement, et la suite de la page s'affiche quand même
    assert not page.exception
    assert page.warning and "salle_photo" not in page.session_state
    assert any(texte.value == "Le plan reste affiché" for texte in page.markdown)


def test_le_jour_j_le_deroule_se_suit_en_direct():
    page, dossier_id = ecran_du_mariage(onglet="planning", section="deroule")
    remplir(dossier_id)
    FicheEvenement(emplacement(dossier_id, NOM_FICHE)).mettre_a_jour({"date": str(date.today())})
    JourJ(emplacement(dossier_id, "jour_j_data")).definir_deroule([
        {"heure": "06:00", "moment": "Installation"}, {"heure": "23:59", "moment": "Fin de soirée", "lieu": "Jardin"}
    ])
    page.run()
    contenu = " ".join(texte.value for texte in page.markdown)

    assert not page.exception
    assert "En direct" in contenu and "Installation" in contenu and "Fin de soirée" in contenu


def test_rechercher_un_dossier_l_ouvre():
    page = nouvelle_page(onglet="accueil").run()
    dossier = next(dossier for dossier in lister() if dossier["noms"] == "Tom")
    page.selectbox(key="recherche").set_value(dossier["id"]).run()

    assert not page.exception
    assert page.session_state["dossier_actif"] == dossier["id"]
    assert page.session_state["onglets_organisateur"] == ONGLETS["fiche"]


def test_une_carte_de_l_accueil_ouvre_la_liste_puis_le_detail():
    page = nouvelle_page(onglet="accueil").run()
    page.button(key="ouvrir_paiements").click().run()
    lignes = [bouton for bouton in page.button if (bouton.key or "").startswith("voir_paiements_")]

    # La liste de tous les paiements, sans quitter l'accueil
    assert not page.exception
    assert lignes and page.session_state["onglets_organisateur"] == ONGLETS["accueil"]

    lignes[0].click().run()
    assert any(texte.value.startswith("**Montant**") for texte in page.markdown)

    # Retour à la liste, puis de nouveau le détail et l'ouverture du budget du client
    page.button(key="retour_liste").click().run()
    assert any((bouton.key or "").startswith("voir_paiements_") for bouton in page.button)

    page.button(key="voir_paiements_0").click().run()
    page.button(key="detail_budget").click().run()

    assert not page.exception
    assert page.session_state["onglets_organisateur"] == ONGLETS["budget"]
    assert page.session_state["accueil_liste"] is None


@pytest.mark.parametrize("carte", ["rdv", "dossiers", "conflits"])
def test_chaque_carte_montre_sa_liste_et_le_detail_de_chaque_element(carte):
    page = nouvelle_page(onglet="accueil").run()
    page.button(key=f"ouvrir_{carte}").click().run()
    nombre = sum((bouton.key or "").startswith(f"voir_{carte}_") for bouton in page.button)

    for index in range(nombre):
        page.button(key=f"voir_{carte}_{index}").click().run()
        assert not page.exception
        page.button(key="retour_liste").click().run()

    page.button(key="retour_accueil").click().run()
    assert not page.exception
    assert page.button(key="ouvrir_conflits")


@pytest.mark.parametrize("carte", ["dossiers", "paiements", "conflits"])
def test_dossiers_paiements_et_conflits_sont_seulement_derriere_leur_repere(carte):
    page = nouvelle_page(onglet="accueil").run()
    cles = [bouton.key or "" for bouton in page.button]

    # Ni cartes en haut ni section « À faire » : on passe par le repère, puis la liste, puis un élément
    assert not any(cle.startswith(("paiement_", "double_", "conflit_", "faire_", "definir_", "confirmer_")) for cle in cles)
    assert not any("À faire" in texte.value for texte in page.markdown)

    page.button(key=f"ouvrir_{carte}").click().run()
    assert any((bouton.key or "").startswith(f"voir_{carte}_") for bouton in page.button)


def test_les_donnees_de_demonstration_sont_tout_en_bas_de_l_accueil():
    page = nouvelle_page(onglet="accueil").run()

    # Hors des deux colonnes « Aujourd'hui / AURORE » et « Prochains événements », et en dernier sur la page
    page_accueil = page.main.children[1]
    blocs = [bloc.proto.id.split("-", 2)[-1] for bloc in page_accueil.children.values() if hasattr(bloc.proto, "id")]

    assert blocs[-2:] == ["accueil-grille", "accueil-demo"]


def test_la_frise_du_jour_n_affiche_plus_le_soleil():
    page = nouvelle_page(onglet="accueil").run()
    frise = next(texte.value for texte in page.markdown if "frise-jour" in texte.value)

    assert "lever" not in frise and "coucher" not in frise


def test_le_nom_de_l_organisateur_est_affiche(monkeypatch):
    monkeypatch.setenv("NOM_ORGANISATEUR", "<b>Alix</b> Martin")
    page = nouvelle_page(onglet="accueil").run()

    assert any("&lt;b&gt;Alix&lt;/b&gt;</span></h1>" in texte.value for texte in page.markdown)


def test_se_deconnecter():
    page = nouvelle_page().run()
    bouton(page, "Se déconnecter").click().run()

    assert not pages_du_menu(page)


def test_au_lancement_aucun_client_n_est_ouvert():
    page = nouvelle_page().run()

    assert not page.exception
    assert page.session_state["dossier_actif"] is None
    assert pages_du_menu(page) == ["accueil", "liste_clients", "statistiques"]


def test_la_page_clients_ouvre_la_fiche_du_client_choisi():
    page = nouvelle_page(onglet="liste_clients").run()
    page.segmented_control(key="periode_clients").set_value("Tous").run()
    dossier = next(dossier for dossier in lister() if dossier["noms"] == "Tom")
    page.button(key=f"ouvrir_client_{dossier['id']}").click().run()

    assert not page.exception
    assert page.session_state["dossier_actif"] == dossier["id"]
    assert page.session_state["onglets_organisateur"] == ONGLETS["fiche"]
    assert "liste_clients" not in pages_du_menu(page)


def test_fermer_le_client_revient_aux_pages_globales():
    page, _ = ecran_du_mariage(onglet="fiche")
    page.run()
    page.button(key="fermer_dossier").click().run()

    assert not page.exception
    assert page.session_state["dossier_actif"] is None
    assert page.session_state["onglets_organisateur"] == ONGLETS["accueil"]
    assert pages_du_menu(page) == ["accueil", "liste_clients", "statistiques"]


def test_aller_a_l_accueil_ferme_le_client():
    page, _ = ecran_du_mariage(onglet="fiche")
    page.run()
    page.button(key="menu_accueil").click().run()

    assert not page.exception
    assert page.session_state["dossier_actif"] is None


def test_moodboard_cree_avec_ses_images(monkeypatch):
    from metier.images import BanqueImages
    from tests.test_images import FausseBanque, resultat

    fausse = FausseBanque({
        recherche: [resultat(debut), resultat(debut + 1, "Ben"), resultat(debut + 2, "Cy")]
        for recherche, debut in (("boho arch", 1), ("flower bouquet", 4))
    })
    monkeypatch.setattr(BanqueImages, "lire_url", lambda self, url: fausse.lire_url(url))
    monkeypatch.setattr(
        AgentConversation, "suggerer_moodboard",
        lambda self, donnees, elements: {"titre": "Bohème", "recherches_images": {"Décoration": ["boho arch"]}}
    )
    page, dossier_id = ecran_du_mariage(onglet="inspiration", section="moodboard")
    page.run()
    bouton(page, "Créer le moodboard à partir de la discussion").click().run()

    assert not page.exception
    assert len(page.get("image")) == 6
    assert any("Ana · CC BY 2.0" in texte.value for texte in page.markdown)

    images = charger_donnees(emplacement(dossier_id, "inspiration_data"), {})["moodboard"]["images"]
    assert sorted(images) == ["Décoration", "Fleurs"]
    assert "Autres images" in [bouton.label for bouton in page.button]


def test_l_adresse_postale_est_cachee_aux_clients_et_exportee_pour_l_organisateur():
    dossier_id, _ = dossier_avec_prestataires()
    liste = ListeInvites(emplacement(dossier_id, "invites_data"))
    liste.remplacer([nouvel_invite("Rosa Martinez", adresse="15 rue Saint-Rémi, 33000 Bordeaux")])
    liste.definir_faire_part("Nous nous marions !")
    liste.valider_faire_part()

    clients = nouvelle_page(CLIENTS, "invitations")
    clients.session_state["dossier_actif"] = dossier_id
    clients.run()
    textes = " ".join(texte.value for texte in clients.markdown) + " ".join(str(tableau.value) for tableau in clients.dataframe)

    assert not clients.exception
    assert "Rosa" in textes and "Saint-Rémi" not in textes

    organisateur, _ = ecran_du_mariage(onglet="invites")
    organisateur.run()

    assert not organisateur.exception
    assert any("Saint-Rémi" in texte.value for texte in organisateur.caption)


def test_la_page_statistiques_s_affiche_et_l_avancement_est_dans_l_entete():
    page = nouvelle_page(onglet="statistiques").run()

    assert not page.exception
    assert page.session_state["dossier_actif"] is None
    assert len(page.dataframe) == 1
    assert [onglet.label for onglet in page.tabs] == [":material/checklist: Suivi des clients", ":material/insights: Mon activité"]
    assert any("Honoraires signés" in texte.value for texte in page.markdown)

    organisateur, _ = ecran_du_mariage(onglet="fiche")
    organisateur.run()

    assert any("Avancement" in texte.value for texte in organisateur.markdown)
    assert "Honoraires convenus (€)" in [champ.label for champ in organisateur.number_input]
    assert "statistiques" not in pages_du_menu(organisateur)


def test_le_badge_messages_compte_comme_le_bandeau():
    page, dossier_id = ecran_du_mariage(onglet="fiche")
    page.run()
    dossier = next(element for element in synthese()["a_faire"] if element["dossier_id"] == dossier_id)
    total = sum(dossier[cle] for cle in ("a_preparer", "relances", "a_valider", "a_envoyer"))

    assert not page.exception
    assert total > 1
    assert page.button(key="menu_messages").label.endswith(f"`{total}`")


def test_choisir_un_dossier_dans_la_cloche_referme_la_liste():
    page = nouvelle_page().run()
    dossier = synthese()["a_faire"][0]
    page.button(key=f"cloche_{dossier['dossier_id']}").click().run()

    assert not page.exception
    assert page.session_state["dossier_actif"] == dossier["dossier_id"]
    assert page.session_state[CLE_CLOCHE] is False


def test_les_budgets_des_statistiques_groupent_les_milliers():
    page = nouvelle_page(onglet="statistiques").run()
    budgets = list(page.dataframe[0].value["Budget prévu"])

    assert not page.exception
    assert all(budget.endswith(" €") and not re.search(r"\d{4}", budget) for budget in budgets)


def page_planning_avec_rdv(dossier_id, titre, jours):
    Agenda(emplacement_agenda(), dossier_id).ajouter_rdv(titre, f"{datetime.now() + timedelta(days=jours):%Y-%m-%dT10:00:00}", 60, "", "")
    page = nouvelle_page(ORGANISATEUR, "planning")
    page.session_state["dossier_actif"] = dossier_id
    page.run()

    return page


def test_envoyer_les_rendez_vous_vers_google_agenda(monkeypatch):
    envoyes = []
    dossier_id, _ = dossier_avec_prestataires()
    page = page_planning_avec_rdv(dossier_id, "Test Google", 3)

    assert not any("Google Agenda" in bouton.label or "Outlook" in bouton.label for bouton in page.button)

    monkeypatch.setattr(google_agenda, "google_disponible", lambda: True)
    monkeypatch.setattr(google_agenda, "creer_evenement", lambda titre, *reste: envoyes.append(titre) or "id-1")
    page = page_planning_avec_rdv(dossier_id, "Autre rendez-vous", 4)
    bouton(page, "Envoyer mes rendez-vous vers Google Agenda").click().run()

    assert not page.exception
    assert {"Test Google", "Autre rendez-vous"} <= set(envoyes)
    assert any("Google Agenda" in message.value for message in page.success)


def test_une_panne_de_google_agenda_s_affiche_sans_planter(monkeypatch):
    def panne(*arguments):
        raise ConnectionError("hors ligne")

    monkeypatch.setattr(google_agenda, "google_disponible", lambda: True)
    monkeypatch.setattr(google_agenda, "creer_evenement", panne)
    dossier_id, _ = dossier_avec_prestataires()
    page = page_planning_avec_rdv(dossier_id, "Rendez-vous en panne", 5)
    bouton(page, "Envoyer mes rendez-vous vers Google Agenda").click().run()

    assert not page.exception
    assert any("a échoué : hors ligne" in erreur.value for erreur in page.error)
