import contextlib
import importlib.util
from pathlib import Path


RACINE = Path(__file__).resolve().parent.parent
FICHIER_IDENTIFIANTS = RACINE / "credentials.json"
FICHIER_JETON = RACINE / "token.json"
PORTEE = ["https://www.googleapis.com/auth/calendar.events"]
DELAI_AUTORISATION = 180


def google_disponible():
    if any(importlib.util.find_spec(bibliotheque) is None for bibliotheque in ("googleapiclient", "google_auth_oauthlib")):
        return False

    return FICHIER_IDENTIFIANTS.exists() or FICHIER_JETON.exists()


def enregistrer_jeton(acces):
    FICHIER_JETON.write_text(acces.to_json(), encoding="utf-8")

    with contextlib.suppress(OSError):
        FICHIER_JETON.chmod(0o600)


def identifiants():
    """Réutilise le jeton enregistré ; sinon ouvre le navigateur une fois pour que l'utilisateur autorise AURORE."""
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    acces = Credentials.from_authorized_user_file(str(FICHIER_JETON), PORTEE) if FICHIER_JETON.exists() else None

    if acces and acces.valid:
        return acces

    if acces and acces.expired and acces.refresh_token:
        try:
            acces.refresh(Request())
        except RefreshError:
            acces = None
        else:
            enregistrer_jeton(acces)

            return acces

    if not FICHIER_IDENTIFIANTS.exists():
        raise FileNotFoundError("credentials.json est introuvable à la racine du projet")

    flux = InstalledAppFlow.from_client_secrets_file(str(FICHIER_IDENTIFIANTS), PORTEE)
    acces = flux.run_local_server(port=0, timeout_seconds=DELAI_AUTORISATION)
    enregistrer_jeton(acces)

    return acces


def service():
    from googleapiclient.discovery import build

    return build("calendar", "v3", credentials=identifiants(), cache_discovery=False)
