import json

import pytest

from llm import google_agenda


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
