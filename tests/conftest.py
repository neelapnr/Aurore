import os
import tempfile

import pytest


os.environ["AURORE_DONNEES"] = tempfile.mkdtemp(prefix="aurore-tests-")
os.environ["GROQ_KEY"] = "cle-de-test"


@pytest.fixture(autouse=True)
def sans_vrais_fichiers_google(tmp_path, monkeypatch):
    """Les tests ne lisent jamais le vrai credentials.json ni le vrai token.json du projet."""
    from llm import google_agenda

    monkeypatch.setattr(google_agenda, "FICHIER_IDENTIFIANTS", tmp_path / "credentials.json")
    monkeypatch.setattr(google_agenda, "FICHIER_JETON", tmp_path / "token.json")
