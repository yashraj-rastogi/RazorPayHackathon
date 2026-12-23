"""Prevent unit tests from initializing Firestore or using local secrets."""
import os
from unittest.mock import MagicMock

import pytest

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
from backend.db import firestore


@pytest.fixture(autouse=True)
def firestore_client(monkeypatch):

    client = MagicMock(name="offline_firestore")
    monkeypatch.setattr(firestore, "_db", client)
    return client
