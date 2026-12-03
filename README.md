# AURORE

**Vos événements, organisés de bout en bout.**

AURORE est un assistant pour les organisateurs d'événements : wedding planners, mais aussi organisateurs de baby showers, d'anniversaires, d'EVJF, de fiançailles, de crémaillères et d'événements d'entreprise (séminaires, conférences, team building, soirées de gala). L'application rassemble au même endroit les dossiers clients, le calendrier, les prestataires, le budget, les devis, les invités et les messages. Une IA (Groq) prépare le travail, et l'organisateur garde toujours la main.

Application Streamlit, en Python.

## Fonctionnalités

### Vue Organisateur

| Onglet | Ce qu'on y fait |
|---|---|
| **Accueil** | La journée sur tous les dossiers : rendez-vous du jour, choses à faire (messages à valider, relances, confirmations attendues, champs encore « À définir » à J-45 et moins), paiements en retard ou à 7 jours, dossiers à surveiller, conflits d'agenda et prestataires réservés deux fois le même jour. Chaque ligne ouvre le bon dossier. |
| **Messages** | La discussion avec AURORE et les messages à préparer, relire, valider puis envoyer. |
| **Fiche client** | Les champs du dossier selon le type d'événement, les consentements RGPD, l'historique des échanges, l'export et la suppression des données. |
| **Planning** | Les rendez-vous, avec type, confirmation et briefing automatique dans les 24 h ; le déroulé du jour J ; le plan de salle. |
| **Budget & devis** | Les postes, les factures et leurs échéances ; des devis en PDF qui, une fois acceptés, créent l'acompte et le solde ; les documents du dossier (contrats, devis reçus) que l'on peut interroger. |
| **Invités** | La liste (avec l'adresse postale), l'import de contacts avec aperçu, les faire-parts (par message ou par courrier, avec le fichier d'adresses pour l'imprimeur) et le récapitulatif pour le traiteur. |
| **Inspiration & galerie** | Le moodboard (ambiance, palette, mots-clés et images libres de droits avec leurs crédits), les photos taguées décor / avec personnes, le droit à l'image, les avis. |

La barre latérale permet de changer de dossier et d'en créer un nouveau (Mariage, Baby shower, Anniversaire, Entreprise ou Autre). Un dossier Entreprise a ses propres champs : entreprise cliente, format et facturation ; la facturation reste interne et n'est jamais montrée aux prestataires. Le matériel technique (vidéoprojecteur pour un diaporama, sono et micros, éclairage, piste lumineuse…) se note pour tous les types d'événements. Changer le type d'un dossier demande une confirmation : les champs propres à l'ancien type sont masqués, pas supprimés. La zone de saisie en bas de page comprend le langage naturel : « ajoute une dégustation jeudi 14h ».

### Vues partagées, en lecture seule

- **Clients** : le récap du dossier, les prochains rendez-vous, le suivi du budget et des factures, les invitations.
- **Prestataire** : ses rendez-vous, ses devis et factures, et seulement les informations utiles à son métier (allergies pour le traiteur, musique pour le DJ, matériel technique pour l'audiovisuel et la salle…).

Dans ces deux vues, l'IA consulte les données mais ne modifie rien.

### Messages : toujours une validation humaine

`brouillon` → `à valider` → `validé` → `envoyé` (ou `annulé`)

Tout ce qu'AURORE rédige arrive « à valider ». Les boutons WhatsApp et email n'apparaissent que sur un message validé : ils ouvrent l'application avec le texte prérempli, et c'est l'organisateur qui envoie. Chaque envoi est ajouté à l'historique du dossier.

### RGPD

- **Données de santé** (allergies, régimes, interdits) : consentement explicite sur le dossier. Elles ne sont partagées qu'avec le traiteur et n'entrent dans les prompts de l'IA que lorsque c'est nécessaire (dégustation, traiteur), sans les noms des invités.
- **Droit à l'image** : un consentement par personne, avec un périmètre (aucun, portfolio, réseaux sociaux) et une date. Sans consentement, seules les photos de décor sont publiables.
- **Import de contacts** : uniquement à l'initiative de l'utilisateur, après un aperçu.
- **Adresse postale des invités** : seulement pour les faire-parts papier. Elle n'est jamais envoyée à l'IA et n'apparaît pas dans la vue Clients ; elle fait partie de l'export des données du client.
- **Export JSON et suppression** de toutes les données d'un client.

## Publication Instagram

Dans **Inspiration & galerie › Instagram**, seules les photos publiables apparaissent : photos de décor, ou photos des clients avec leur consentement de droit à l'image pour les réseaux sociaux. AURORE rédige la légende, que l'organisateur relit et modifie. Dans **Avis**, un avis client devient un post témoignage : une carte carrée aux couleurs d'AURORE (citation, étoiles, auteur) et sa légende.

- **Sans configuration** : on télécharge l'image, on ouvre Instagram et on publie à la main, puis on marque le post comme publié.
- **Avec l'API** : le bouton **Publier** demande une confirmation, puis AURORE publie et garde le lien du post. L'IA ne publie jamais seule.

Pour activer l'API :

1. Passer le compte Instagram d'AURORE en compte professionnel (créateur ou entreprise).
2. Créer une application sur [developers.facebook.com](https://developers.facebook.com), ajouter le produit **Instagram** (API avec connexion Instagram) et l'autorisation `instagram_business_content_publish`.
3. Générer un jeton d'accès pour le compte, et relever son identifiant.
4. Mettre en ligne AURORE (par exemple sur Streamlit Community Cloud) : Instagram télécharge l'image à une adresse publique. L'image est déposée dans `static/publications/` le temps de la publication, puis supprimée.
5. Renseigner `INSTAGRAM_TOKEN`, `INSTAGRAM_USER_ID` et `AURORE_URL_PUBLIQUE` dans le `.env` (ou les secrets de l'hébergeur).

En local, sans adresse publique, la publication reste manuelle.

## Feature flags

Dans `config/features.py`. Un module désactivé n'apparaît pas dans l'interface, mais son code reste en place.

| Flag | Défaut | Rôle |
|---|---|---|
| `INSTAGRAM_FEEDBACK` | `True` | Publication Instagram des photos autorisées et des avis transformés en cartes témoignage |
| `PINTEREST_MOODBOARD_AUTO` | `True` | Liens Pinterest générés pour le moodboard |
| `MOODBOARD_IMAGES` | `True` | Images libres de droits (Openverse) dans le moodboard et son PDF |
| `DIGITAL_EVENT_REPRESENTATION` | `True` | Salle en 3D |
| `SALLE_DEPUIS_PHOTO` | `True` | Plan de salle créé à partir d'une photo, d'un plan ou d'un croquis |
| `PLAN_ACHETABLE` | `True` | Dans la 3D, un clic sur une chaise, une table ou un élément ouvre sa fiche (prix, quantité, lien vers le produit) |
| `VENDOR_RECOMMENDATIONS` | `False` | Recommandations de boutiques et de maquilleurs |
| `CLIENT_PORTAL` | `True` | Vue Clients (lecture seule) |

## Lancer le projet

Prérequis : Python 3.13 ou plus récent.

```powershell
python -m venv env
.\env\Scripts\Activate.ps1
pip install -r requirements.txt
python definir_mot_de_passe.py
streamlit run app.py
```

L'application s'ouvre sur http://localhost:8501. Au tout premier lancement, des données de démonstration sont créées (un mariage, un anniversaire, une baby shower, datés à partir d'aujourd'hui) pour que l'accueil soit rempli. Elles se retirent et se remettent depuis **Accueil › Données de démonstration**, sans toucher à vos propres données.

## Variables d'environnement

À mettre dans un fichier `.env` à la racine. Il est ignoré par git.

| Variable | Obligatoire | Rôle |
|---|---|---|
| `GROQ_KEY` | oui | Clé de l'API Groq (chat, vision, transcription audio) |
| `MOT_DE_PASSE_HACHE` | oui | Mot de passe organisateur haché, écrit par `python definir_mot_de_passe.py` |
| `NOM_ORGANISATEUR` | non | Nom affiché dans le menu et l'accueil |
| `AURORE_DONNEES` | non | Dossier où enregistrer les données (par défaut, celui du projet) |
| `GOOGLE_CALENDAR_ID` | non | Agenda Google à utiliser pour la synchronisation (par défaut, ton agenda principal) |
| `INSTAGRAM_TOKEN` | non | Jeton d'accès de l'API Instagram, pour publier depuis AURORE |
| `INSTAGRAM_USER_ID` | non | Identifiant du compte Instagram professionnel |
| `AURORE_URL_PUBLIQUE` | non | Adresse en ligne de l'application (ex. `https://aurore.streamlit.app`) : Instagram y télécharge l'image |

Aucune clé n'est écrite dans le code.

## Google Agenda

AURORE peut lire ton Google Agenda, y créer des rendez-vous et y envoyer ceux de l'onglet Planning. Sans configuration, la fonction est simplement absente.

1. Dans la [console Google Cloud](https://console.cloud.google.com), créer un projet, activer **Google Calendar API**, configurer l'écran de consentement (type Externe, statut En test, ton adresse en utilisateur test), puis créer un identifiant OAuth de type **Application de bureau**.
2. Télécharger le JSON, le renommer `credentials.json` et le mettre à la racine du projet. Il est ignoré par git : ne jamais le publier.
3. Au premier usage (bouton « Envoyer mes rendez-vous vers Google Agenda » ou demande à l'agent), une fenêtre Google s'ouvre dans le navigateur de la machine qui fait tourner AURORE : autoriser l'accès. Le jeton est gardé dans `token.json` (ignoré par git).

Le jeton d'une application en test expire au bout de 7 jours : AURORE rouvre alors la fenêtre d'autorisation. L'accès demandé se limite aux événements du calendrier (`calendar.events`).

## Accès

- **Organisateur** : mot de passe. Sans mot de passe défini, l'application reste fermée.
- **Clients** : sur la page de connexion, « Vous êtes : Client », puis le code d'accès. L'organisateur le crée dans **Fiche client › Accès du client**, avec un lien direct équivalent. Code et lien ouvrent un seul dossier, en lecture seule, expirent au bout de 90 jours et se révoquent. Ils ne sont affichés qu'une fois.
- **Prestataires** : ils n'ont pas d'espace. L'organisateur leur écrit depuis Messages.

## Images du moodboard

Quand AURORE crée le moodboard, elle propose aussi, pour chaque élément (décoration, fleurs, tenues, gâteau, table, papeterie), trois recherches en anglais, de la plus précise à la plus générale, qui contiennent toutes le type d'événement. Les images viennent d'[Openverse](https://openverse.org), un catalogue d'images sous licence Creative Commons : gratuit, sans clé ni compte.

- Trois images par élément, d'auteurs différents quand c'est possible, sans la même photo dans deux éléments.
- Les recherches sont essayées dans l'ordre, sans accents. Seules les photos dont le titre parle de l'élément sont gardées (« cake » pour le gâteau, « table » ou « centerpiece » pour la table…) : Openverse rapproche sinon « velvet decor » de « red velvet cake ».
- **Autres images** propose une nouvelle sélection.
- Les images sont recadrées en carré et rangées dans `dossiers/<client>/moodboard/` : elles partent avec la suppression du dossier, et le PDF se génère hors ligne.
- Chaque image affiche son auteur, sa licence et un lien vers la source ; le PDF se termine par la page des crédits.
- Sans internet, le moodboard reste utilisable sans images.

## Plan de salle à partir d'une photo

Dans **Planning → Plan de salle** ou **Salle en 3D**, l'onglet « Créer le plan à partir d'une photo » accepte un plan d'architecte, une photo prise sur place ou un croquis à la main.

- Le modèle vision de Groq lit l'image et rend une description en JSON : dimensions en mètres (les cotes écrites si le plan en a, sinon une estimation d'après les tables et les portes), tables avec leur forme, leurs places et leur position, table d'honneur, éléments visibles (bar, buffet, piste de danse…).
- **Plan ou croquis vu de dessus** : AURORE reprend la place de chaque table et de chaque élément. La case **Aligner les tables en rangées droites** redresse les rangées d'un croquis tracé à main levée ; une disposition libre n'est pas touchée.
- **Photo** : le modèle vision compte et situe mal les tables sur une vraie photo (essayé sur des photos de salles : 3 ou 4 tables vues pour une douzaine, une piste placée au fond au lieu du premier plan). AURORE n'en garde donc que ce qui est fiable : le nombre approximatif de tables (au moins assez pour les invités prévus), leur forme et leurs places, la table d'honneur, les éléments, l'entrée et les couleurs. Elle dispose ensuite les tables elle-même, et le dit à la relecture. La disposition automatique tient dans les dimensions de la salle : les allées se resserrent (de 1,75 m à 0,9 m) jusqu'à ce que toutes les rangées tiennent.
- `metier/plan_photo.py` vérifie tout avant usage : dimensions entre 6 et 80 m, 60 tables au plus, éléments reconnus parmi ceux que la 3D sait dessiner. Une salle vide sur la photo reçoit autant de tables que d'invités prévus.
- L'organisateur relit et corrige la proposition (dimensions, tables, éléments), puis clique sur **Créer ce plan**. Les tables sont posées là où la photo les montre, ou disposées automatiquement si on décoche la case.
- La salle garde ses vraies dimensions dans le plan 2D et la 3D. **Revenir à une salle standard** retrouve la salle par défaut.
- **L'entrée** est lue sur l'image (son mur et sa place le long du mur) puis dessinée : un trait doré sur le plan 2D, une porte et son tapis en 3D. Le bouton **Depuis l'entrée** montre la salle telle qu'un invité la découvre en arrivant. On peut aussi la placer à la main dans « Placer un élément sans la souris ».
- **Les couleurs** des nappes et des détails sont reprises d'une photo en couleur (pas d'un plan en noir et blanc) et restent modifiables.
- **La description « Depuis l'entrée »**, sous le plan 2D, la 3D et en tête du PDF du plan de table, situe chaque élément comme le verrait un invité : « La table d'honneur est au fond, face à l'entrée. Les 8 tables rondes sont regroupées au centre de la salle, en 2 rangées de 4. Le bar est sur le côté droit… ». Elle est calculée à partir des positions (`metier/description_salle.py`), sans IA : elle suit toujours le plan, même après un déplacement.
- Un avertissement apparaît si la surface semble trop petite pour le nombre de places (environ 1,3 m² par personne assise).

## Plan de salle achetable

Dans **Planning → Salle en 3D**, chaque objet de la salle se loue ou s'achète.

- **Un clic** sur une chaise, une table, une nappe, un centre de table ou un élément (piste de danse, bar, DJ, arche…) l'entoure en doré et ouvre sa fiche : le prix indicatif de location à la pièce, la quantité qu'il faut pour cette salle, le total, et un bouton **Voir le produit**. Glisser fait toujours tourner la vue ; un clic sans glisser ouvre la fiche.
- **Les quantités** se comptent sur la disposition : une chaise par place, une nappe par table, un centre de table par table ronde et un tous les 3 m sur une table rectangulaire, une pièce par élément. Elles suivent la salle : ajouter des tables ou des invités change la liste.
- **La liste d'achats** sous la 3D récapitule tout (article, quantité, prix, total, lien) et donne le total estimé. **Ajouter au budget** crée le poste « Mobilier & décoration de salle » avec ce total.
- **Le catalogue** (`metier/achats_salle.py`) donne pour chaque article un nom, un prix et une recherche de produit. Le lien ouvre une recherche Google Shopping plutôt qu'une boutique précise : il ne casse pas quand un produit change de page ou de prix.

## Recherche dans les documents (RAG)

Dans **Budget & devis › Documents**, l'organisateur ajoute des contrats ou devis (PDF, TXT, MD) et pose ses questions. La discussion avec AURORE y a aussi accès. Les réponses citent leurs sources et se limitent au dossier ouvert. Au premier usage, le modèle d'embedding (environ 500 Mo) est téléchargé.

1. La demande est découpée en questions atomiques.
2. Chaque question est vectorisée et comparée aux extraits du dossier (20 plus proches).
3. Le LLM ne garde que les extraits utiles.
4. Il répond uniquement à partir de ces extraits.

## Tests et qualité

```powershell
pip install -r requirements-dev.txt
pytest --cov       # tests et couverture
ruff check .       # style et erreurs courantes
mypy               # vérification des types
```

Les trois commandes sont lancées automatiquement par GitHub Actions à chaque push (`.github/workflows/qualite.yml`). Leur configuration est dans `pyproject.toml`.

Les tests couvrent la logique métier, les PDF, l'agent et ses outils, le RAG, la sécurité et chaque écran (AppTest). Ils n'écrivent que dans des dossiers temporaires et n'appellent jamais Groq. Une couverture sous 80 % fait échouer la CI.

## Structure

```
app.py                point d'entrée : connexion, puis interface
DECISIONS.md          choix techniques et leurs limites
textes.py             libellés de l'interface, noms propres, pluriels
config/               evenements.py (types et champs par type), features.py (flags), profils.py (les trois vues)
ui/                   contexte.py (état du dossier ouvert), interface.py (mise en page), une vue par page, design.py (composants), styles/ (jetons, coquille, widgets, composants, une feuille par page), habillage.py (frise, plan)
metier/               agenda, budget, devis, messages, invités, galerie, images du moodboard, jour J, accueil, RGPD
donnees/              base SQLite, reprise des anciens JSON, dossiers clients, fiche, démonstration
llm/                  agent Groq, outils de l'agent, Google Agenda, prompt système
llm/rag/              recherche dans les documents : extraits, base vectorielle, reclassement, prompts
exemples/             documents fictifs pour essayer la recherche (dont un piégé)
index_documents/      base vectorielle ChromaDB (créée au premier import, ignorée par git)
assets/               salle 3D
static/               photos de l'accueil
tests/                tests unitaires (pytest)
.github/workflows/     intégration continue (ruff, mypy, pytest)
dossiers/             photos et documents des clients, un sous-dossier par client (ignoré par git)
```

À la racine, `aurore.db` (base SQLite, ignorée par git) contient toutes les données, sauf les photos et les documents importés. Si la base est vide et que d'anciens fichiers JSON existent, leur contenu est repris au lancement ; ces fichiers sont conservés et ne servent plus ensuite.
