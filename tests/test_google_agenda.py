import json
from datetime import datetime

import pytest

from llm import google_agenda


class FauxService:
    def __init__(self, items=None):
        self.items = items or []
        self.demandes = []

    def events(self):
        return self

    def list(self, **parametres):
        self.demandes.append(("list", parametres))

        return self

    def insert(self, **parametres):
        self.demandes.append(("insert", parametres))

        return self

    def execute(self):
        return {"items": self.items} if self.demandes[-1][0] == "list" else {"id": "evt-42"}


@pytest.fixture
def faux_service(monkeypatch):
    faux = FauxService()
    monkeypatch.setattr(google_agenda, "service", lambda: faux)

    return faux


def test_les_evenements_sont_lus_dans_l_ordre_avec_leur_lieu(faux_service):
    faux_service.items = [
        {"summary": "Dégustation", "start": {"dateTime": "2026-12-05T10:00:00+01:00"}, "location": "Traiteur"},
        {"start": {"date": "2026-12-06"}}
    ]

    evenements = google_agenda.evenements(7)
    _, parametres = faux_service.demandes[0]

    assert [(e["titre"], e["lieu"]) for e in evenements] == [("Dégustation", "Traiteur"), ("(sans titre)", "")]
    assert evenements[0]["debut"].startswith("2026-12-05")
    assert evenements[1]["debut"] == "2026-12-06"
    assert parametres["singleEvents"] is True
    assert parametres["orderBy"] == "startTime"
    assert parametres["calendarId"] == "primary"


@pytest.mark.parametrize(("jours", "attendu"), [(0, 2), (-5, 2), (1, 2), (7, 8), (1000, 91)])
def test_la_fenetre_couvre_demain_et_reste_raisonnable(faux_service, jours, attendu):
    google_agenda.evenements(jours)
    _, parametres = faux_service.demandes[0]
    debut, fin = (datetime.fromisoformat(parametres[cle]) for cle in ("timeMin", "timeMax"))

    assert (fin - debut).days == attendu


def test_un_rendez_vous_est_cree_avec_son_rappel_et_son_identifiant_est_rendu(faux_service, monkeypatch):
    monkeypatch.setenv("GOOGLE_CALENDAR_ID", "equipe@example.com")

    identifiant = google_agenda.creer_evenement("Essayage", datetime(2026, 12, 5, 10, 0), 90, "Atelier")
    _, parametres = faux_service.demandes[0]
    corps = parametres["body"]

    assert identifiant == "evt-42"
    assert parametres["calendarId"] == "equipe@example.com"
    assert corps["summary"] == "Essayage"
    assert corps["location"] == "Atelier"
    assert (datetime.fromisoformat(corps["end"]["dateTime"]) - datetime.fromisoformat(corps["start"]["dateTime"])).seconds == 90 * 60
    assert corps["reminders"]["overrides"] == [{"method": "popup", "minutes": 60}]


def test_disponible_demande_les_bibliotheques_et_un_fichier_d_acces(tmp_path, monkeypatch):
    monkeypatch.setattr(google_agenda, "FICHIER_IDENTIFIANTS", tmp_path / "credentials.json")
    monkeypatch.setattr(google_agenda, "FICHIER_JETON", tmp_path / "token.json")

    assert not google_agenda.google_disponible()

    (tmp_path / "credentials.json").write_text("{}", encoding="utf-8")
    assert google_agenda.google_disponible()

    monkeypatch.setattr(google_agenda.importlib.util, "find_spec", lambda nom: None)
    assert not google_agenda.google_disponible()


class FauxAcces:
    def __init__(self, valide=False, expire=True, jeton_de_rafraichissement="r", rafraichissement_refuse=False):
        self.valid, self.expired, self.refresh_token = valide, expire, jeton_de_rafraichissement
        self.refuse = rafraichissement_refuse
        self.rafraichi = False

    def refresh(self, requete):
        from google.auth.exceptions import RefreshError

        if self.refuse:
            raise RefreshError("jeton révoqué")

        self.rafraichi, self.valid = True, True

    def to_json(self):
        return json.dumps({"jeton": "ok"})


@pytest.fixture
def fichiers(tmp_path, monkeypatch):
    monkeypatch.setattr(google_agenda, "FICHIER_IDENTIFIANTS", tmp_path / "credentials.json")
    monkeypatch.setattr(google_agenda, "FICHIER_JETON", tmp_path / "token.json")

    return tmp_path


def test_un_jeton_valide_est_reutilise_sans_navigateur(fichiers, monkeypatch):
    from google.oauth2.credentials import Credentials

    (fichiers / "token.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(Credentials, "from_authorized_user_file", lambda *arguments: FauxAcces(valide=True, expire=False))

    assert google_agenda.identifiants().valid


def test_un_jeton_expire_est_rafraichi_et_enregistre(fichiers, monkeypatch):
    from google.oauth2.credentials import Credentials

    (fichiers / "token.json").write_text("{}", encoding="utf-8")
    acces = FauxAcces()
    monkeypatch.setattr(Credentials, "from_authorized_user_file", lambda *arguments: acces)

    assert google_agenda.identifiants() is acces
    assert acces.rafraichi
    assert json.loads((fichiers / "token.json").read_text(encoding="utf-8")) == {"jeton": "ok"}


def test_un_jeton_revoque_relance_l_autorisation(fichiers, monkeypatch):
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    (fichiers / "token.json").write_text("{}", encoding="utf-8")
    (fichiers / "credentials.json").write_text("{}", encoding="utf-8")
    nouveau = FauxAcces(valide=True, expire=False)
    appels = []

    class FauxFlux:
        def run_local_server(self, **options):
            appels.append(options)

            return nouveau

    monkeypatch.setattr(Credentials, "from_authorized_user_file", lambda *arguments: FauxAcces(rafraichissement_refuse=True))
    monkeypatch.setattr(InstalledAppFlow, "from_client_secrets_file", lambda *arguments: FauxFlux())

    assert google_agenda.identifiants() is nouveau
    assert appels == [{"port": 0, "timeout_seconds": google_agenda.DELAI_AUTORISATION}]
    assert (fichiers / "token.json").read_text(encoding="utf-8") == nouveau.to_json()


def test_sans_fichier_d_identifiants_l_erreur_est_claire(fichiers):
    with pytest.raises(FileNotFoundError, match="credentials.json"):
        google_agenda.identifiants()
