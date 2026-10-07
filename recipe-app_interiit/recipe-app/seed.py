"""Load the provided dataset into the database.   Run:  python seed.py   (safe to run twice)"""
import json
import os
from pathlib import Path

from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from app.models import Ingredient, Recipe, RecipeComponent, User

DATA_DIR = Path(__file__).parent / "data"


def has_cycle(recipes: list[dict]) -> bool:
    """Sanity-check the dataset itself (depth-first search with a 'currently visiting' set)."""
    graph = {r["id"]: [c["recipe_id"] for c in r["components"] if c["type"] == "recipe"] for r in recipes}
    done, visiting = set(), set()

    def visit(node):
        if node in visiting:
            return True
        if node in done:
            return False
        visiting.add(node)
        if any(visit(nxt) for nxt in graph.get(node, [])):
            return True
        visiting.discard(node)
        done.add(node)
        return False

    return any(visit(n) for n in graph)


def seed():
    Base.metadata.create_all(bind=engine)
    ingredients = json.loads((DATA_DIR / "ingredients.json").read_text())
    recipes = json.loads((DATA_DIR / "recipes.json").read_text())

    if has_cycle(recipes):
        raise SystemExit("Dataset contains a circular recipe dependency. Aborting.")

    db = SessionLocal()
    try:
        if db.query(Recipe).count() > 0:
            print("Database already seeded, nothing to do.")
            return

        email = os.getenv("SEED_USER_EMAIL", "admin@example.com")
        password = os.getenv("SEED_USER_PASSWORD", "admin123")
        owner = db.query(User).filter(User.email == email).first()
        if owner is None:
            owner = User(email=email, password_hash=hash_password(password))
            db.add(owner)
            db.flush()  # assigns owner.id

        # 1) ingredients
        for ing in ingredients:
            if db.get(Ingredient, ing["id"]) is None:
                db.add(Ingredient(id=ing["id"], name=ing["name"], unit=ing["unit"]))

        # 2) recipe rows first (no components yet) so that sub-recipes always exist...
        for r in recipes:
            db.add(
                Recipe(
                    id=r["id"],
                    owner_id=owner.id,
                    name=r["name"],
                    category=r.get("category"),
                    description=r.get("description"),
                    servings=r["servings"],
                )
            )
        db.flush()

        # 3) ...then the components, which may point at any recipe
        for r in recipes:
            for c in r["components"]:
                if c["type"] == "ingredient":
                    db.add(
                        RecipeComponent(
                            recipe_id=r["id"],
                            ingredient_id=c["ingredient_id"],
                            quantity=c["quantity"],
                            unit=c.get("unit"),
                        )
                    )
                else:
                    db.add(
                        RecipeComponent(
                            recipe_id=r["id"],
                            child_recipe_id=c["recipe_id"],
                            quantity=c["quantity"],  # number of batches
                            unit=None,
                        )
                    )
        db.commit()
        print(f"Seeded {len(ingredients)} ingredients and {len(recipes)} recipes.")
        print(f"Login with  {email} / {password}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
