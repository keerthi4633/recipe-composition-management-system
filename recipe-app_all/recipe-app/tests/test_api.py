"""Run with:  pytest -q      (needs: pip install pytest httpx)"""
import os
import tempfile

# Must be set BEFORE the app is imported, so tests use a throwaway database.
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-at-least-32-bytes-long"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def make_user(client, email):
    client.post("/auth/register", json={"email": email, "password": "secret123"})
    token = client.post("/auth/login", data={"username": email, "password": "secret123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_flow():
    with TestClient(app) as client:  # `with` runs startup -> creates tables
        alice = make_user(client, "alice@example.com")
        bob = make_user(client, "bob@example.com")

        flour = client.post("/ingredients", json={"name": "Flour", "unit": "g"}, headers=alice).json()
        egg = client.post("/ingredients", json={"name": "Egg", "unit": "piece"}, headers=alice).json()

        # A: 100g flour
        a = client.post("/recipes", json={"name": "A", "servings": 2, "components": [
            {"type": "ingredient", "ingredient_id": flour["id"], "quantity": 100}]}, headers=alice).json()
        # B: 2 eggs + 1 batch of A
        b = client.post("/recipes", json={"name": "B", "servings": 2, "components": [
            {"type": "ingredient", "ingredient_id": egg["id"], "quantity": 2},
            {"type": "recipe", "recipe_id": a["id"], "quantity": 1}]}, headers=alice).json()
        # C: 2 batches of B
        c = client.post("/recipes", json={"name": "C", "servings": 4, "components": [
            {"type": "recipe", "recipe_id": b["id"], "quantity": 2}]}, headers=alice).json()

        # expansion: C -> 2 x B -> 4 eggs, 200g flour
        totals = {i["name"]: i["quantity"] for i in
                  client.get(f"/recipes/{c['id']}/ingredients").json()["ingredients"]}
        assert totals == {"Egg": 4.0, "Flour": 200.0}

        # tree has 3 levels of recipes
        assert client.get(f"/recipes/{c['id']}/tree").json()["children"][0]["children"][1]["name"] == "A"

        # cycles are rejected: A -> C would give A -> C -> B -> A, and self-reference too
        r = client.post(f"/recipes/{a['id']}/components",
                        json={"type": "recipe", "recipe_id": c["id"], "quantity": 1}, headers=alice)
        assert r.status_code == 400 and "Circular" in r.json()["detail"]
        r = client.post(f"/recipes/{a['id']}/components",
                        json={"type": "recipe", "recipe_id": a["id"], "quantity": 1}, headers=alice)
        assert r.status_code == 400

        # a recipe used by others can't be deleted
        assert client.delete(f"/recipes/{a['id']}", headers=alice).status_code == 400

        # ownership + auth
        assert client.put(f"/recipes/{a['id']}", json={"name": "Hacked"}, headers=bob).status_code == 403
        assert client.put(f"/recipes/{a['id']}", json={"name": "Hacked"}).status_code == 401

        # validation
        assert client.post("/recipes", json={"name": "X", "servings": -1}, headers=alice).status_code == 422

        # deleting from the top works
        assert client.delete(f"/recipes/{c['id']}", headers=alice).status_code == 204
