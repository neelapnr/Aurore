import contextlib
import importlib.util
import os
from datetime import datetime, timedelta
from pathlib import Path


RACINE = Path(__file__).resolve().parent.parent
FICHIER_IDENTIFIANTS = RACINE / "credentials.json"
FICHIER_JETON = RACINE / "token.json"
PORTEE = ["https://www.googleapis.com/auth/calendar.events"]
FORMAT_DATE_HEURE = "%Y-%m-%d %H:%M"
DELAI_AUTORISATION = 180
RAPPEL_MINUTES = 60
JOURS_MAX = 90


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


def calendrier():
    return os.environ.get("GOOGLE_CALENDAR_ID", "").strip() or "primary"


def en_iso(moment):
    return moment.astimezone().isoformat()


def debut_lisible(debut):
    if "dateTime" in debut:
        return f"{datetime.fromisoformat(debut['dateTime']).astimezone():{FORMAT_DATE_HEURE}}"

    return debut.get("date", "")


def evenements(jours=7):
    """Du début d'aujourd'hui jusqu'à `jours` jours plus tard inclus : avec jours=1, aujourd'hui et demain."""
    debut = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    fin = debut + timedelta(days=min(max(int(jours), 1), JOURS_MAX) + 1)
    reponse = service().events().list(
        calendarId=calendrier(), timeMin=en_iso(debut), timeMax=en_iso(fin), singleEvents=True, orderBy="startTime", maxResults=250
    ).execute()

    return [
        {"titre": evenement.get("summary", "(sans titre)"), "debut": debut_lisible(evenement.get("start", {})), "lieu": evenement.get("location", "")}
        for evenement in reponse.get("items", [])
    ]


def creer_evenement(titre, debut, duree_minutes, lieu=""):
    corps = {
        "summary": titre,
        "location": lieu,
        "start": {"dateTime": en_iso(debut)},
        "end": {"dateTime": en_iso(debut + timedelta(minutes=duree_minutes))},
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": RAPPEL_MINUTES}]}
    }

    return service().events().insert(calendarId=calendrier(), body=corps).execute()["id"]
