from datetime import date, datetime
from html import escape

import streamlit as st
from groq import APIError

from config import features
from config.profils import ORGANISATEUR
from donnees.dossiers import libelle_dossier
from donnees.stockage import premier
from metier.accueil import heure_lisible
from metier.achats_salle import POSTE_BUDGET, ListeAchats
from metier.agenda import AUTRE_TYPE, TYPES_RDV, bornes, type_rdv
from metier.description_salle import DescriptionSalle
from metier.direct import avancement, du_soir, en_cours, etapes_du_jour, minutes_restantes, rail, suivante
from metier.jour_j import (
    AUCUNE_TABLE,
    COLONNES_DEROULE,
    ELEMENTS_SALLE,
    FORMES_TABLE,
    MURS,
    TABLE_HONNEUR,
    creer_tables,
    generer_deroule_pdf,
    generer_plan_table_pdf,
    invites_a_placer,
    nettoyer_deroule,
    personnes,
)
from metier.plan_photo import COTE_MAXIMAL_M, COTE_MINIMAL_M, TABLES_MAXIMALES, TYPES_IMAGE, PlanDepuisPhoto
from metier.rgpd import recap_anonyme, recap_sans_sante, recoit_donnees_sante, sante_partageable
from metier.salle import EMPLACEMENTS, MARGE, UNITES_PAR_METRE, chevauchements, couleurs_salle, disposer, tables_necessaires
from metier.salle import emplacement as emplacement_dans_la_salle
from metier.soleil import heures_du_soleil
from textes import CHOIX_TYPE_RDV, date_longue, message_erreur, montant, pluriel
from ui import composants, design
from ui.commun import AUCUN, CONFIG_COLONNES_DEROULE, DELAI_BRIEFING_AUTOMATIQUE, FORMAT_DATE, SECTIONS_ACTIVES, lire_date, ouvrir_onglet
from ui.contexte import Vue
from ui.habillage import duree_lisible, frise_html, legende_plan_html, nom_evenement, plan_salle_html
from ui.web import salle_3d


RAFRAICHISSEMENT_DIRECT = 60

ETIQUETTES_MOMENT = {"premier": "Premier moment", "a_venir": "À venir", "faite": "Dernier moment"}


def pastille_direct_html(maintenant):
    return f'<p class="en-direct"><span class="pouls" aria-hidden="true"></span>En direct · <b class="chiffre">{heure_lisible(maintenant)}</b></p>'


def rail_html(points, maintenant):
    elements = []

    for point in points:
        passe = maintenant and point.genre != "maintenant" and point.quand <= maintenant
        classes = " ".join(filter(None, [point.genre, "passe" if passe else ""]))
        sous = " sous" if point.genre == "maintenant" and point.detail else ""
        elements.append(
            f'<li class="{classes}"><span class="libelle">{escape(point.libelle)}</span>'
            f'<time class="chiffre">{heure_lisible(point.quand)}</time>'
            f'<span class="detail{sous}">{escape(point.detail or point.libelle)}</span></li>'
        )

    return f'<ol class="rail-jour ciel-masque" aria-label="La lumière du jour">{"".join(elements)}</ol>'


def jauge_html(fraction):
    return (
        '<svg class="jauge" viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true">'
        f'<rect class="piste" width="100" height="4" rx="2"/><rect class="avance" width="{fraction * 100:.1f}" height="4" rx="2"/></svg>'
    )


def carte_moment_html(etape, maintenant):
    if etape.etat == "en_cours" and maintenant:
        restant = minutes_restantes(etape, maintenant)
        lumiere = " · dans l'heure dorée" if etape.lumiere == "doree" else f" · {escape(etape.lieu)}" if etape.lieu else ""
        reste = f"<b>encore {duree_lisible(restant)}</b>{lumiere}" if restant is not None else lumiere.removeprefix(" · ")
        etiquette, ligne, jauge = "En cours", reste, jauge_html(avancement(etape, maintenant))
    else:
        lieu = f" · {escape(etape.lieu)}" if etape.lieu else ""
        etiquette, ligne, jauge = ETIQUETTES_MOMENT[etape.etat if maintenant else "premier"], f"à {heure_lisible(etape.debut)}{lieu}", ""

    pouls = '<span class="pouls" aria-hidden="true"></span>' if jauge else ""

    return (
        f'<article class="moment-phare"><p class="etiquette">{pouls}{etiquette}</p>'
        f'<p class="titre" role="heading" aria-level="2">{escape(etape.moment)}</p><p class="ligne">{ligne}</p>{jauge}</article>'
    )


def carte_suite_html(sur_titre, texte):
    return f'<article class="moment-suite"><p class="sur-titre">{escape(sur_titre)}</p><p class="texte">{escape(texte)}</p></article>'


def texte_soiree(etapes):
    premiere, *autres = etapes[:3]
    return ", ".join([f"{premiere.moment} à {heure_lisible(premiere.debut)}", *(etape.moment for etape in autres)])


class VuePlanning(Vue):
    def afficher_rappels_rdv(self):
        for index, rdv in enumerate(self.ctx.agenda.rdvs_proches()):
            debut = datetime.fromisoformat(rdv["date_heure"])
            date_lisible = f"{debut:%d/%m} à {heure_lisible(debut)}"
            design.bandeau(f"rappel-{index}", "info", "Bientôt :", f"{rdv['titre']} le {date_lisible} avec {rdv['avec']}", "event")


    def generer_briefing(self, rdv):
        fiche = self.ctx.carnet.trouver_par_nom(rdv["avec"])
        besoin_sante = type_rdv(rdv) == "Dégustation" or recoit_donnees_sante(fiche)
        avec_sante = besoin_sante and sante_partageable(self.ctx.fiche_evenement.donnees)
        donnees_evenement = self.ctx.fiche_evenement.infos_sans_historique(avec_sante=avec_sante)
        historique, budget = self.ctx.fiche_evenement.donnees["historique"], self.ctx.budget.resume()

        if self.ctx.liste_invites.invites:
            recap = self.ctx.liste_invites.recap_traiteur()
            avec_sante = "allergies_interdits" in donnees_evenement
            donnees_evenement["invites"] = recap_anonyme(recap) if avec_sante else recap_sans_sante(recap)

        return self.ctx.agent.preparer_briefing(rdv, donnees_evenement, historique, budget, fiche)


    @staticmethod
    def briefing(rdv):
        return rdv.get("briefing")


    def preparer_briefing(self, rdv):
        with st.spinner(f"AURORE prépare le briefing de « {rdv['titre']} »…"):
            texte = self.generer_briefing(rdv)

        rdv["briefing"] = texte
        self.ctx.agenda.sauvegarder()


    def briefing_automatique(self, rdv):
        if rdv.get("briefing") or bornes(rdv)[0] - datetime.now() > DELAI_BRIEFING_AUTOMATIQUE:
            return

        try:
            self.preparer_briefing(rdv)
        except APIError:
            st.caption("Le briefing automatique n'a pas pu être préparé. Réessayez avec le bouton ci-dessous.")


    @staticmethod
    def details_rdv(rdv, debut):
        return " · ".join(filter(None, [
            type_rdv(rdv), date_longue(debut), f"{rdv['duree_minutes']} min", rdv["lieu"] or "Lieu à préciser", f"avec {rdv['avec']}" if rdv["avec"] else ""
        ]))


    def afficher_rdv(self, index, rdv, lecture_seule):
        debut = datetime.fromisoformat(rdv["date_heure"])
        cle = f"{rdv['titre']}_{rdv['date_heure']}"
        etat, classe = ("confirmé", "ok") if rdv.get("confirme") else ("à confirmer", "attention")

        with st.container(key=f"rdv-{index}"):
            design.texte_ligne(rdv["titre"], self.details_rdv(rdv, debut), heure_lisible(debut), etat if rdv["avec"] else "", classe)

            with st.container(key=f"actions-rdv-{index}", horizontal=True):
                self.briefing_automatique(rdv)
                libelle = "Mettre à jour le briefing" if self.briefing(rdv) else "Préparer le briefing"

                if st.button(libelle, icon=":material/assignment:", key=f"brief_{cle}"):
                    self.preparer_briefing(rdv)

                if rdv["avec"] and not rdv.get("confirme") and not lecture_seule:
                    st.button(
                        "Marquer confirmé", key=f"confirme_{cle}", icon=":material/check:",
                        on_click=self.ctx.agenda.confirmer, args=(rdv["titre"], rdv["date_heure"], self.ctx.dossier_id)
                    )

                if not lecture_seule and st.button("Supprimer", key=f"del_{cle}", type="tertiary"):
                    self.ctx.agenda.supprimer_rdv(rdv["titre"], rdv["date_heure"])
                    st.session_state.briefings.pop(cle, None)
                    st.rerun()

            if self.briefing(rdv):
                with st.expander("Briefing avant le rendez-vous", icon=":material/assignment:", expanded=True):
                    st.markdown(self.briefing(rdv))


    def afficher_rdvs(self, lecture_seule=False):
        rdvs = self.ctx.agenda.rdvs_a_venir()

        if not rdvs:
            design.vide("Aucun rendez-vous à venir.")

        with st.container(key="agenda-liste"):
            for index, rdv in enumerate(rdvs):
                self.afficher_rdv(index, rdv, lecture_seule)

        with st.container(key="agenda-exports", horizontal=True):
            if rdvs:
                st.download_button(
                    "Exporter vers mon calendrier (.ics)", icon=":material/download:",
                    data=self.ctx.agenda.exporter_ics(rdvs),
                    file_name="aurore_rendez_vous.ics",
                    mime="text/calendar"
                )

            if self.ctx.outils.avec_google and st.button("Envoyer mes rendez-vous vers Google Agenda", icon=":material/outbox:"):
                self.synchroniser_google()


    def synchroniser_google(self):
        try:
            with st.spinner("Synchronisation avec Google Agenda… (une fenêtre d'autorisation peut s'ouvrir dans ton navigateur)"):
                nombre_envoyes = self.ctx.outils.synchroniser_google()
        except Exception as erreur:
            st.error(f"La synchronisation avec Google Agenda a échoué : {erreur}")
            return

        st.success(f"{pluriel(nombre_envoyes, 'rendez-vous ajouté', 'rendez-vous ajoutés')} à Google Agenda.")


    def afficher_rdv_form(self):
        with st.expander("Ajouter un rendez-vous", icon=":material/add:"):
            with st.form("form_rdv", clear_on_submit=True):
                titre = st.text_input("Titre (ex : essayage robe, visite de salle, dégustation)")
                type_choisi = st.selectbox("Type de rendez-vous", [CHOIX_TYPE_RDV, *TYPES_RDV, AUTRE_TYPE])
                jour = st.date_input("Date", format=FORMAT_DATE)
                heure = st.time_input("Heure")
                duree = st.number_input("Durée (minutes)", min_value=15, step=15, value=60)
                lieu = st.text_input("Lieu")

                noms_prestataires = [AUCUN] + [prestataire["nom"] for prestataire in self.ctx.carnet.prestataires]
                prestataire_choisi = st.selectbox("Avec quel prestataire", noms_prestataires)
                autre = st.text_input("Ou avec quelqu'un d'autre (ex : les clients, la témoin)")
                avec = autre or ("" if prestataire_choisi == AUCUN else prestataire_choisi)

                if st.form_submit_button("Ajouter le rendez-vous"):
                    debut = datetime.combine(jour, heure)

                    # Sans ces messages, le rendez-vous n'apparaissait pas et rien n'expliquait pourquoi
                    if not titre.strip():
                        st.error("Indiquez un titre pour le rendez-vous.", icon=":material/warning:")
                        return

                    if debut < datetime.now():
                        st.error(
                            f"Ce créneau ({date_longue(debut)} à {heure_lisible(debut)}) est déjà passé : choisissez une date ou une heure à venir.",
                            icon=":material/warning:"
                        )
                        return

                    conflit = self.ctx.agenda.ajouter_rdv(
                        titre.strip(), debut.isoformat(), duree, lieu, avec, None if type_choisi == CHOIX_TYPE_RDV else type_choisi
                    )

                    if conflit and self.ctx.profil != ORGANISATEUR:
                        st.error("Ce créneau est déjà pris dans l'agenda de l'organisateur. Choisissez un autre horaire.", icon=":material/warning:")
                    elif conflit:
                        st.error(
                            f"Conflit avec « {conflit['titre']} »{self.precision_dossier(conflit)} déjà prévu à ce moment-là. Choisissez un autre créneau.",
                            icon=":material/warning:"
                        )
                    else:
                        st.rerun()


    def precision_dossier(self, rdv):
        dossier = self.ctx.dossiers.get(rdv.get("dossier_id"))

        if not dossier or dossier["id"] == self.ctx.dossier_id:
            return ""

        return f" (dossier {libelle_dossier(dossier)})"


    def afficher_agenda(self):
        with st.container(key="agenda"):
            self.afficher_rappels_rdv()
            self.afficher_rdvs()
            self.afficher_rdv_form()


    def generer_deroule(self):
        reserves = [
            {"nom": prestataire["nom"], "categorie": prestataire["categorie"]}
            for prestataire in self.ctx.carnet.prestataires if prestataire["statut"] == "Réservé"
        ]
        date_evenement = self.ctx.fiche_evenement.donnees["date"] or ""
        rdvs_jour_j = [rdv for rdv in self.ctx.agenda.rdvs if date_evenement and rdv["date_heure"].startswith(date_evenement)]

        with st.spinner("AURORE construit le déroulé de la journée…"):
            deroule = self.ctx.agent.suggerer_deroule(self.ctx.fiche_evenement.infos_pour_prestataire(), reserves, rdvs_jour_j)

        self.ctx.jour_j.definir_deroule(deroule)
        st.session_state["version_deroule"] = st.session_state.get("version_deroule", 0) + 1
        st.rerun()


    @staticmethod
    def en_direct(afficheur, direct, *arguments):
        if direct:
            st.fragment(afficheur, run_every=RAFRAICHISSEMENT_DIRECT)(*arguments, direct)
        else:
            afficheur(*arguments, direct)


    def afficher_pastille(self, direct):
        if direct:
            with st.container(key="jourj-direct", horizontal=True, horizontal_alignment="right"):
                design.afficher_html(pastille_direct_html(datetime.now()))


    def afficher_alertes(self, soleil):
        dossier = self.ctx.dossiers.get(self.ctx.dossier_id)

        if self.ctx.profil == ORGANISATEUR and dossier:
            doubles = [double for double in self.ctx.synthese["doubles_reservations"] if self.ctx.dossier_id in double["dossier_ids"]]

            for index, double in enumerate(doubles):
                autres = ", ".join(
                    nom_evenement(self.ctx.dossiers.get(dossier_id, {})) for dossier_id in double["dossier_ids"] if dossier_id != self.ctx.dossier_id
                )
                texte = f"{double['prestataire']} est réservé deux fois le {date.fromisoformat(double['date']):%d/%m/%Y} ({autres})."

                with design.bandeau(f"jourj-conflit-{index}", "attention", "Conflit :", texte):
                    st.button("Résoudre", key=f"resoudre_{index}", type="primary", on_click=ouvrir_onglet, args=(self.ctx.profil, "budget", "devis"))

        if soleil:
            design.bandeau(
                "jourj-soleil", "info", f"Coucher à {heure_lisible(soleil.coucher)} :",
                f"il fait encore clair jusqu'à {heure_lisible(soleil.nuit)}. Heures du soleil calculées pour Paris.", "wb_twilight"
            )


    def afficher_journee(self, jour, soleil, direct):
        maintenant = datetime.now() if direct else None
        etapes = etapes_du_jour(self.ctx.jour_j.deroule, jour or date.today(), maintenant, soleil)

        if soleil:
            design.afficher_html(rail_html(rail(etapes, soleil, maintenant), maintenant))

        datees = [etape for etape in etapes if etape.debut]

        if not datees:
            return

        phare = en_cours(etapes) or (suivante(etapes) if maintenant else datees[0]) or datees[-1]
        apres = [etape for etape in datees if phare.debut and etape.debut and etape.debut > phare.debut]
        soiree = [etape for etape in du_soir(etapes, jour or date.today(), soleil) if etape is not phare and etape not in apres[:1]]
        cartes = [carte_moment_html(phare, maintenant)]

        if apres:
            suite = apres[0]
            cartes.append(carte_suite_html("Ensuite", f"{suite.moment} à {heure_lisible(suite.debut)}" + (f" · {suite.lieu}" if suite.lieu else "")))

        if soiree:
            cartes.append(carte_suite_html("Ce soir", texte_soiree(soiree)))

        design.afficher_html(f'<div class="triptyque cartes-{len(cartes)}">{"".join(cartes)}</div>')


    def afficher_frise(self, jour, soleil, direct):
        maintenant = datetime.now() if direct else None
        design.afficher_html(f'<div class="ciel-masque">{frise_html(self.ctx.jour_j.deroule, jour=jour, soleil=soleil, maintenant=maintenant)}</div>')


    @staticmethod
    def basculer_edition_deroule():
        st.session_state.edition_deroule = not st.session_state.get("edition_deroule", False)


    def afficher_actions_deroule(self):
        deroule = self.ctx.jour_j.deroule
        edition = st.session_state.get("edition_deroule", False)

        with st.container(key="jourj-actions", horizontal=True):
            libelle = "Régénérer le déroulé avec AURORE" if deroule else "Construire le déroulé avec AURORE"

            if st.button(libelle, icon=":material/auto_awesome:"):
                self.generer_deroule()

            st.button(
                "Fermer l'éditeur" if edition else "Modifier le déroulé", icon=":material/edit:", key="bouton_edition_deroule",
                on_click=self.basculer_edition_deroule
            )

            if deroule:
                st.download_button(
                    "Télécharger le déroulé (PDF)", icon=":material/download:",
                    data=generer_deroule_pdf(deroule, self.ctx.fiche_evenement.donnees),
                    file_name="deroule-jour-j.pdf",
                    mime="application/pdf"
                )

        if edition:
            with st.container(key="jourj-edition"):
                composants.editer_tableau(
                    "deroule", deroule, COLONNES_DEROULE, CONFIG_COLONNES_DEROULE,
                    nettoyer_deroule, self.ctx.jour_j.definir_deroule
                )


    def bouton_section(self, libelle, symbole, section):
        st.button(libelle, icon=symbole, key=f"ouvrir_{section}", on_click=ouvrir_onglet, args=(self.ctx.profil, "planning", section))


    def afficher_apercu_plan(self):
        salle = self.ctx.jour_j.salle
        meta = f"{pluriel(self.invites_prevus(0), 'invité')} · {pluriel(len(salle['tables']), 'table')}" if salle["tables"] else ""

        with st.container(key="jourj-titre-plan", horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom"):
            design.titre_section("Plan de salle")

            if meta:
                design.afficher_html(f'<p class="meta-plan">{escape(meta)}</p>')

        if not salle["tables"]:
            design.vide("Aménagez la salle pour dessiner le plan.")
            self.bouton_section("Aménager la salle", ":material/map:", "plan_salle")
            return None

        disposition = self.disposition_salle(self.ctx.jour_j.par_table(self.ctx.liste_invites.invites))
        design.afficher_html(f'<div class="papier-plan apercu">{plan_salle_html(disposition, "apercu")}</div>{legende_plan_html(disposition)}')
        self.bouton_section("Modifier le plan", ":material/map:", "plan_salle")

        return disposition


    def afficher_apercu_3d(self, disposition):
        design.titre_section("Salle 3D")
        design.afficher_html(f'<div class="salle-apercu" aria-hidden="true"><div class="perspective">{plan_salle_html(disposition, "relief")}</div></div>')
        self.bouton_section("Ouvrir la salle 3D", ":material/view_in_ar:", "salle_3d")


    def afficher_deroule(self):
        jour = lire_date(self.ctx.fiche_evenement.donnees["date"])
        soleil = heures_du_soleil(jour) if jour else None
        direct = jour == date.today() and bool(self.ctx.jour_j.deroule)

        with st.container(key="jourj"):
            self.en_direct(self.afficher_pastille, direct)
            self.afficher_alertes(soleil)
            self.en_direct(self.afficher_journee, direct, jour, soleil)

            with st.container(key="jourj-grille"):
                deroule, cote = st.columns([1.4, 1], gap="large")

            with deroule:
                design.titre_section("Déroulé")
                self.afficher_actions_deroule()

                if self.ctx.jour_j.deroule:
                    self.en_direct(self.afficher_frise, direct, jour, soleil)
                else:
                    design.vide("AURORE peut proposer le programme heure par heure à partir de la fiche et des prestataires réservés.", "Pas encore de déroulé")

            with cote:
                disposition = self.afficher_apercu_plan()

                if disposition and SECTIONS_ACTIVES.get("salle_3d", True):
                    self.afficher_apercu_3d(disposition)


    def invites_prevus(self, total_personnes):
        return max(total_personnes, int(self.ctx.fiche_evenement.donnees["nombre_invites"] or 0))


    def afficher_amenagement(self, total_personnes):
        salle = self.ctx.jour_j.salle

        with st.expander("Aménager la salle", icon=":material/construction:", expanded=not salle["tables"]):
            with st.form("form_salle"):
                honneur = premier(salle["tables"], nom=TABLE_HONNEUR)
                ordinaires = [table for table in salle["tables"] if table["nom"] != TABLE_HONNEUR]
                modele = ordinaires[0] if ordinaires else {"forme": FORMES_TABLE[0], "places": 8}
                gauche, droite = st.columns(2)
                invites = gauche.number_input("Nombre d'invités", min_value=0, max_value=1000, value=self.invites_prevus(total_personnes))
                nombre = droite.number_input(
                    "Nombre de tables", min_value=0, max_value=60, value=len(ordinaires), help="0 : calculé d'après le nombre d'invités."
                )
                gauche, droite = st.columns(2)
                forme = gauche.selectbox("Forme des tables", FORMES_TABLE, index=FORMES_TABLE.index(modele["forme"]))
                places = droite.number_input("Places par table", min_value=2, max_value=20, value=modele["places"])
                gauche, droite = st.columns(2)
                places_honneur = gauche.number_input(
                    "Places à la table d'honneur", min_value=0, max_value=30,
                    value=honneur["places"] if honneur else 0 if salle["tables"] else 10, help="0 : pas de table d'honneur."
                )
                elements = droite.multiselect("Dans la salle", ELEMENTS_SALLE, default=salle["elements"] or ELEMENTS_SALLE[:3])

                if st.form_submit_button("Créer le plan de la salle", type="primary"):
                    nombre = nombre or min(60, tables_necessaires(invites, places, places_honneur))
                    self.ctx.jour_j.amenager(creer_tables(nombre, places, forme, places_honneur), elements)
                    st.session_state["version_placement"] = st.session_state.get("version_placement", 0) + 1
                    st.rerun()

        self.afficher_salle_photo(total_personnes)


    def lecture_photo(self):
        # La lecture n'est gardée que pour le client ouvert
        lecture = st.session_state.get("salle_photo")

        return lecture if lecture and lecture["dossier"] == st.session_state.get("dossier_actif") else None


    def lire_photo_salle(self, contenu):
        with st.spinner("AURORE lit l'image de la salle…"):
            try:
                lecture = self.ctx.agent.lire_plan_salle(contenu, ELEMENTS_SALLE, FORMES_TABLE)
            except APIError as erreur:
                # Le plan actuel reste affiché : seule la lecture a échoué
                st.warning(message_erreur(erreur), icon=":material/cloud_off:")
                return
            except OSError:
                lecture = {}

        if not lecture:
            st.warning("AURORE n'a pas réussi à lire cette image. Essayez une photo plus nette ou un plan vu de dessus.", icon=":material/image_not_supported:")
            return

        st.session_state.salle_photo = {"dossier": st.session_state.get("dossier_actif"), "lecture": lecture, "image": contenu}
        st.rerun()


    def afficher_salle_photo(self, total_personnes):
        if not features.SALLE_DEPUIS_PHOTO:
            return

        lecture = self.lecture_photo()
        dimensions = self.ctx.jour_j.salle.get("dimensions") or {}

        with st.expander("Créer le plan à partir d'une photo", icon=":material/photo_camera:", expanded=bool(lecture)):
            st.caption(
                "Un plan du lieu, une photo de la salle ou un croquis : AURORE en tire les dimensions, "
                "les tables et les éléments. Vous relisez tout avant de créer le plan."
            )

            if dimensions:
                largeur, profondeur = (dimensions[cote] / UNITES_PAR_METRE for cote in ("largeur", "profondeur"))
                st.info(f"La salle actuelle vient d'une photo : {largeur:g} × {profondeur:g} m.", icon=":material/straighten:")

                if st.button("Revenir à une salle standard", icon=":material/restart_alt:"):
                    self.ctx.jour_j.revenir_a_la_salle_standard()
                    st.rerun()

            fichier = st.file_uploader(
                "Photo ou plan de la salle", type=["jpg", "jpeg", "png", "webp"],
                key=f"photo_salle_{st.session_state.get('version_photo_salle', 0)}"
            )

            if fichier and st.button("Lire la photo avec AURORE", icon=":material/auto_awesome:", type="primary"):
                self.lire_photo_salle(fichier.getvalue())

            if lecture:
                self.afficher_lecture_salle(lecture, total_personnes)


    def afficher_lecture_salle(self, lecture, total_personnes):
        plan = PlanDepuisPhoto(lecture["lecture"], self.invites_prevus(total_personnes))
        proposition = plan.proposition()
        image, reglages = st.columns([2, 3])
        image.image(lecture["image"], caption=f"AURORE y voit {TYPES_IMAGE[proposition['type_image']]}.")

        if proposition["remarques"]:
            reglages.caption(f":material/visibility: {proposition['remarques']}")

        if plan.est_une_photo():
            vues, utiles = proposition["tables_vues"], proposition["tables_pour_les_invites"]
            nombre = f"environ {pluriel(vues, 'table')}" if vues else "aucune table"
            besoin = f", il en faut {utiles} pour vos invités" if utiles > vues else ""
            reglages.info(
                f"Sur une photo, AURORE voit {nombre}{besoin}. Elle reprend la forme des tables, les éléments, "
                "l'entrée et les couleurs, mais dispose les tables elle-même : la perspective ne permet pas de les "
                "situer exactement. Pour un placement fidèle, envoyez un plan vu de dessus, même dessiné à la main.",
                icon=":material/photo_camera:"
            )

        if not PlanDepuisPhoto.surface_suffisante(proposition):
            reglages.warning("La salle semble petite pour autant de places : vérifiez les dimensions.", icon=":material/warning:")

        with reglages.form("form_salle_photo"):
            gauche, droite = st.columns(2)
            largeur_m = gauche.number_input(
                "Largeur (m)", min_value=float(COTE_MINIMAL_M), max_value=float(COTE_MAXIMAL_M), value=float(proposition["largeur_m"]), step=0.5
            )
            profondeur_m = droite.number_input(
                "Profondeur (m)", min_value=float(COTE_MINIMAL_M), max_value=float(COTE_MAXIMAL_M),
                value=float(proposition["profondeur_m"]), step=0.5, help="Du fond de la salle jusqu'à l'entrée."
            )
            gauche, droite = st.columns(2)
            nombre = gauche.number_input("Nombre de tables", min_value=1, max_value=TABLES_MAXIMALES, value=max(1, proposition["nombre_tables"]))
            forme = droite.selectbox("Forme des tables", FORMES_TABLE, index=FORMES_TABLE.index(proposition["forme"]))
            gauche, droite = st.columns(2)
            places = gauche.number_input("Places par table", min_value=2, max_value=20, value=proposition["places"])
            places_honneur = droite.number_input(
                "Places à la table d'honneur", min_value=0, max_value=30, value=proposition["places_honneur"], help="0 : pas de table d'honneur."
            )
            elements = st.multiselect("Dans la salle", ELEMENTS_SALLE, default=proposition["elements"], key="elements_salle_photo")
            entree = self.champs_entree(proposition["entree"])

            if not proposition["entree"]["lue"]:
                st.caption("AURORE n'a pas vu l'entrée : vérifiez le mur proposé.")

            couleurs = {}

            if proposition["couleurs"]:
                actuelles = couleurs_salle(self.ctx.jour_j.salle, self.ctx.inspiration.moodboard)
                gauche, droite = st.columns(2)
                couleurs = {
                    "nappe": gauche.color_picker("Nappes (vues sur la photo)", proposition["couleurs"].get("nappe", actuelles["nappe"])),
                    "accent": droite.color_picker("Fleurs et détails (vus sur la photo)", proposition["couleurs"].get("accent", actuelles["accent"]))
                }
            situees = proposition["tables_situees"]
            garder = not plan.est_une_photo() and st.checkbox(
                f"Placer les tables comme sur le plan ({pluriel(situees, 'table située', 'tables situées')})" if situees
                else "Placer les éléments comme sur le plan",
                value=True
            )
            aligner = proposition["alignable"] and st.checkbox(
                "Aligner les tables en rangées droites", value=True,
                help="Redresse les rangées d'un croquis tracé à main levée."
            )

            if st.form_submit_button("Créer ce plan", type="primary", icon=":material/view_in_ar:"):
                choix = {
                    "largeur_m": largeur_m, "profondeur_m": profondeur_m, "nombre_tables": nombre,
                    "forme": forme, "places": places, "places_honneur": places_honneur, "elements": elements,
                    "entree": entree, "couleurs": couleurs, "aligner": aligner
                }
                self.ctx.jour_j.amenager_depuis_photo(plan.salle(choix, garder))
                st.session_state.pop("salle_photo", None)
                st.session_state["version_photo_salle"] = st.session_state.get("version_photo_salle", 0) + 1
                st.session_state["version_placement"] = st.session_state.get("version_placement", 0) + 1
                st.rerun()


    def proposer_placement(self, a_placer):
        invites = [
            {"id": invite["id"], "nom": invite["nom"], "groupe": invite["groupe"], "personnes": personnes(invite)}
            for invite in a_placer
        ]
        tables = [{"nom": table["nom"], "places": table["places"]} for table in self.ctx.jour_j.salle["tables"]]

        with st.spinner("AURORE réfléchit au plan de table…"):
            souhaits = self.ctx.agent.suggerer_placement(invites, tables, self.ctx.fiche_evenement.infos_pour_prestataire())

        if not self.ctx.jour_j.placer(souhaits, self.ctx.liste_invites.invites):
            st.warning("AURORE n'a pas réussi à proposer un placement cette fois-ci. Réessayez, ou placez les invités à la main ci-dessous.")
            return

        st.session_state["version_placement"] = st.session_state.get("version_placement", 0) + 1
        st.rerun()


    def lignes_placement(self, a_placer):
        return [
            {
                "id": invite["id"], "nom": invite["nom"], "groupe": invite["groupe"], "personnes": personnes(invite),
                "table": self.ctx.jour_j.salle["placement"].get(invite["id"], AUCUNE_TABLE)
            }
            for invite in a_placer
        ]


    def afficher_placement(self, a_placer):
        noms_tables = [AUCUNE_TABLE] + [table["nom"] for table in self.ctx.jour_j.salle["tables"]]
        config = {
            "id": None,
            "nom": st.column_config.TextColumn("Invité", disabled=True),
            "groupe": st.column_config.TextColumn("Groupe", disabled=True),
            "personnes": st.column_config.NumberColumn("Personnes", disabled=True),
            "table": st.column_config.SelectboxColumn("Table", options=noms_tables, required=True)
        }

        with st.expander("Modifier le placement", icon=":material/edit:"):
            composants.editer_tableau(
                "placement", self.lignes_placement(a_placer), ["id", "nom", "groupe", "personnes", "table"], config,
                lambda lignes: [{**ligne, "table": ligne["table"] or AUCUNE_TABLE} for ligne in lignes],
                lambda lignes: self.ctx.jour_j.placer({ligne["id"]: ligne["table"] for ligne in lignes}, self.ctx.liste_invites.invites),
                num_rows="fixed"
            )


    def afficher_tables(self, repartition):
        with st.container(key="plan-tables"):
            for table, invites in repartition.items():
                places = next(ligne["places"] for ligne in self.ctx.jour_j.salle["tables"] if ligne["nom"] == table)
                regimes = sorted({invite["regime"] for invite in invites if invite["regime"] != "Aucun"})
                noms = ", ".join(invite["nom"] for invite in invites) or "Personne pour l'instant"
                regimes_html = f'<p class="regimes">{design.symbole_html("restaurant")}{escape(", ".join(regimes))}</p>' if regimes else ""
                design.afficher_html(
                    f'<article class="carte-table"><p class="nom">{escape(table)} <span class="chiffre">'
                    f'{sum(personnes(invite) for invite in invites)}/{places}</span></p><p class="invites">{escape(noms)}</p>{regimes_html}</article>'
                )


    def afficher_plan_salle(self):
        a_placer = invites_a_placer(self.ctx.liste_invites.invites)
        total = sum(personnes(invite) for invite in a_placer)
        self.afficher_amenagement(total)

        if not self.ctx.jour_j.salle["tables"]:
            design.vide("Commence par aménager la salle : nombre de tables, forme, table d'honneur.")
            return

        repartition = self.ctx.jour_j.par_table(self.ctx.liste_invites.invites)
        non_places = self.ctx.jour_j.non_places(self.ctx.liste_invites.invites)
        design.indicateurs({
            ":material/table_restaurant: Tables": len(self.ctx.jour_j.salle["tables"]),
            ":material/chair: Places": sum(table["places"] for table in self.ctx.jour_j.salle["tables"]),
            ":material/groups: Personnes": total,
            "Non placés": len(non_places)
        })

        if not a_placer:
            st.caption("Ajoutez des invités dans l'onglet Invités pour faire le plan de table.")
        elif st.button("Proposer le plan de table avec AURORE", icon=":material/auto_awesome:"):
            self.proposer_placement(a_placer)

        if non_places and len(non_places) < len(a_placer):
            design.bandeau("plan-non-places", "attention", "Pas encore placés :", ", ".join(invite["nom"] for invite in non_places))

        disposition = self.disposition_salle(repartition)
        description = DescriptionSalle(disposition).texte()
        design.afficher_html(f'<div class="papier-plan">{plan_salle_html(disposition)}</div>{legende_plan_html(disposition)}')
        st.caption("Survole une table pour voir qui y est assis.")
        self.afficher_description(description)

        if a_placer:
            self.afficher_placement(a_placer)
            self.afficher_tables(repartition)
            st.download_button(
                "Télécharger le plan de table (PDF)", icon=":material/download:",
                data=generer_plan_table_pdf(repartition, self.ctx.fiche_evenement.donnees, description),
                file_name="plan-de-table.pdf",
                mime="application/pdf"
            )


    def disposition_salle(self, repartition):
        return disposer(self.ctx.jour_j.salle, repartition)


    def deplacer_element(self):
        deplacement = st.session_state["salle_3d"].deplacement

        try:
            self.ctx.jour_j.placer_element(deplacement["nom"], deplacement["x"], deplacement["y"])
        except (KeyError, TypeError, ValueError):
            st.session_state.deplacement_refuse = True


    def afficher_emplacements(self, disposition):
        with st.expander("Placer un élément sans la souris", icon=":material/place:"):
            with st.form("form_emplacement"):
                gauche, droite = st.columns(2)
                nom = gauche.selectbox("Élément", [objet["nom"] for objet in disposition["objets"]])
                choix = droite.selectbox("Emplacement", list(EMPLACEMENTS))

                if st.form_submit_button("Placer"):
                    self.ctx.jour_j.placer_element(nom, *emplacement_dans_la_salle(disposition, nom, choix))
                    st.rerun()

            self.afficher_formulaire_entree(disposition["entree"])


    def afficher_liste_achats(self, achats):
        fiches = achats.fiches()

        with st.expander(f"Louer ou acheter le mobilier — environ {montant(achats.total())}", icon=":material/shopping_cart:"):
            st.caption("Cliquez sur une chaise, une table ou un élément dans la 3D pour voir sa fiche. Prix indicatifs de location pour une journée.")
            st.dataframe(
                [
                    {
                        "Article": fiche["nom"], "Quantité": fiche["quantite"], "Prix unitaire": montant(fiche["prix"]),
                        "Total": montant(fiche["total"]), "Produit": fiche["lien"]
                    }
                    for fiche in fiches.values()
                ],
                column_config={"Produit": st.column_config.LinkColumn(display_text="Voir le produit")},
                hide_index=True, width="stretch"
            )

            if st.button("Ajouter au budget", icon=":material/add_card:", key="achats_au_budget"):
                if achats.ajouter_au_budget(self.ctx.budget):
                    st.success(f"Le poste « {POSTE_BUDGET} » est ajouté au budget.", icon=":material/check_circle:")
                else:
                    st.info("Ce poste est déjà dans le budget.", icon=":material/info:")


    @staticmethod
    def afficher_description(description):
        with st.container(border=True):
            st.markdown("**:material/door_open: Depuis l'entrée**")
            st.caption(description)


    def champs_entree(self, entree):
        """Le mur de l'entrée et sa place le long du mur, à placer dans un formulaire."""
        murs = list(MURS)
        gauche, droite = st.columns(2)
        mur = gauche.selectbox(
            "Mur de l'entrée", murs, index=murs.index(entree["mur"]), format_func=lambda mur: MURS[mur].capitalize()
        )
        position = droite.slider(
            "Place le long du mur", min_value=0, max_value=100, value=round(entree["position"] * 100), step=5, format="%d %%",
            help="0 % : à gauche (ou en haut), 100 % : à droite (ou en bas)."
        )

        return {"mur": mur, "position": position / 100}


    def afficher_formulaire_entree(self, entree):
        with st.form("form_entree"):
            choix = self.champs_entree(entree)

            if st.form_submit_button("Placer l'entrée"):
                self.ctx.jour_j.placer_entree(choix["mur"], choix["position"])
                st.rerun()


    def afficher_couleurs_salle(self, couleurs):
        with st.expander("Couleurs de la décoration", icon=":material/palette:"):
            with st.form("form_couleurs_salle"):
                gauche, droite = st.columns(2)
                nappe = gauche.color_picker("Nappes", couleurs["nappe"])
                accent = droite.color_picker("Fleurs et détails", couleurs["accent"])

                if st.form_submit_button("Appliquer"):
                    self.ctx.jour_j.definir_couleurs({"nappe": nappe, "accent": accent})
                    st.rerun()


    def afficher_controle_salle(self, disposition):
        salle = self.ctx.jour_j.salle
        places = sum(table["places"] for table in salle["tables"])
        a_placer = invites_a_placer(self.ctx.liste_invites.invites)
        attendus = self.invites_prevus(sum(personnes(invite) for invite in a_placer))
        design.indicateurs({"Tables": len(salle["tables"]), "Places": places, "Invités prévus": attendus}, {"Places"} if places < attendus else ())

        if places < attendus:
            design.bandeau("salle-places", "attention", "Places :", f"il manque {pluriel(attendus - places, 'place')} pour asseoir tout le monde.", "chair")

        conflits = [f"{premier_nom} et {second_nom}" for premier_nom, second_nom in chevauchements(disposition)]

        if conflits:
            design.bandeau("salle-chevauchements", "attention", "Chevauchement :", f"ces éléments se touchent : {', '.join(conflits)}.")

        if st.session_state.pop("deplacement_refuse", False):
            design.bandeau("salle-refus", "danger", "Déplacement refusé :", "il n'a pas pu être enregistré.")


    def afficher_salle_3d(self):
        jour_j = self.ctx.jour_j
        self.afficher_amenagement(sum(personnes(invite) for invite in invites_a_placer(self.ctx.liste_invites.invites)))

        if not jour_j.salle["tables"]:
            design.vide("Aménagez la salle pour la voir en 3D.")
            return

        disposition = self.disposition_salle(jour_j.par_table(self.ctx.liste_invites.invites))
        couleurs = couleurs_salle(jour_j.salle, self.ctx.inspiration.moodboard)
        achats = ListeAchats(disposition) if features.PLAN_ACHETABLE else None
        self.afficher_controle_salle(disposition)

        with st.container(key="salle-3d"):
            salle_3d(
                key="salle_3d", data={**disposition, "couleurs": couleurs, "marge": MARGE, "achats": achats.fiches() if achats else None},
                on_deplacement_change=self.deplacer_element
            )

        st.caption("Chaise dorée : place occupée d'après le plan de table. Les positions sont aussi celles du Plan de salle.")
        self.afficher_description(DescriptionSalle(disposition).texte())

        if achats:
            self.afficher_liste_achats(achats)
        self.afficher_couleurs_salle(couleurs)
        self.afficher_emplacements(disposition)

        if jour_j.salle["positions"] and st.button("Revenir à la disposition automatique", icon=":material/restart_alt:"):
            jour_j.reinitialiser_positions()
            st.rerun()
