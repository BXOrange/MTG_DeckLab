"""Singleplay never opens player storage and retains the global deck workflow."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from mtg_analyzer import config
from mtg_analyzer.api import dependencies
from mtg_analyzer.api.app import create_app
from mtg_analyzer.services.deck_database import DeckDatabase


@pytest.fixture
def singleplay(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "SINGLEPLAY", True)
    monkeypatch.setattr(config, "RUN_MODE", "localdev")
    def forbidden(*args, **kwargs):
        pytest.fail("Singleplay opened the player database")
    monkeypatch.setattr(dependencies, "PlayerAssetStore", forbidden)
    monkeypatch.setattr(dependencies, "get_account_store", forbidden)
    database = DeckDatabase(tmp_path / "decks.db")
    app = create_app()
    app.dependency_overrides[dependencies.get_deck_database] = lambda: database
    # Empty decklists do not need card resolution; disallow accidental upstream calls.
    from mtg_analyzer.services.lazy_card_loader import LoadCardsResult
    class Loader:
        def load_cards(self, names):
            assert not names
            return LoadCardsResult(cards={}, not_found=[])
    app.dependency_overrides[dependencies.get_lazy_card_loader] = Loader
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        yield client, database
    database.close()


def test_global_decks_can_be_read_created_and_edited(singleplay):
    client, database = singleplay
    assert client.get("/api/runtime-config").json() == {"singleplay": True}
    assert client.get("/api/health").status_code == 200
    created = client.post("/api/decks/save", json={"name": "Global", "sleeveId": "existing-sleeve"}).json()
    assert database.get_global(created["id"]).name == "Global"
    assert client.get("/api/decks").json()[0]["id"] == created["id"]
    response = client.post("/api/decks/save", json={"id": created["id"], "name": "Edited"})
    assert response.status_code == 200
    assert response.json()["sleeveId"] == "existing-sleeve"
    assert client.get(f'/api/decks/{created["id"]}').json()["name"] == "Edited"
    assert len(database.list_global()) == 1


def test_global_edits_require_a_direct_loopback_request(singleplay):
    client, database = singleplay
    response = client.post("/api/decks/save", json={"name": "Blocked"}, headers={"X-Forwarded-For": "127.0.0.1"})
    assert response.status_code == 403
    assert database.list_global() == []


def test_player_data_and_lobby_are_unavailable(singleplay):
    client, _ = singleplay
    assert client.get("/api/me/sleeves").status_code == 404
    assert client.post("/api/me/favorite-decks", json={"deckId": "x"}).status_code in (404, 405)
    assert client.post("/api/multiplayer/connect", json={"name": "Offline"}).status_code in (404, 405)
    assert client.get("/api/multiplayer/lobby").status_code == 404
    assert client.get("/api/multiplayer/bots").json()["bots"]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/lobby"):
            pytest.fail("Singleplay accepted a lobby connection")


def test_standard_mode_still_exposes_player_routes(monkeypatch):
    monkeypatch.setattr(config, "SINGLEPLAY", False)
    app = create_app()
    paths = app.openapi()["paths"]
    assert "/api/multiplayer/connect" in paths
    assert "/api/me/sleeves" in paths
    assert TestClient(app).get("/api/runtime-config").json() == {"singleplay": False}
