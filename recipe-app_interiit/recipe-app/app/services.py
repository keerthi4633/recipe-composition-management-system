"""The recursive logic: tree building, ingredient expansion, cycle detection.

No HTTP in here, only database reads and recursion. Read this file first to understand the project.

Key idea: a recipe line is either an INGREDIENT (base case, stop) or a RECIPE (recurse into it).
"""
from sqlalchemy.orm import Session

from app.models import Recipe, RecipeComponent


class CircularDependencyError(Exception):
    pass


def _name_of(db: Session, recipe_id: str) -> str:
    recipe = db.get(Recipe, recipe_id)
    return recipe.name if recipe else recipe_id


# --------------------------------------------------------------------------- #
# 1. CYCLE DETECTION
# --------------------------------------------------------------------------- #
def find_path(db: Session, start_id: str, target_id: str, visited: set | None = None):
    """Walk DOWN from `start_id` through sub-recipes. Return the list of recipe ids
    leading to `target_id`, or None if the target can't be reached.

    `visited` stops us from re-walking a recipe we already explored (also protects
    against an infinite loop if bad data somehow already contains a cycle)."""
    if visited is None:
        visited = set()
    if start_id == target_id:  # found it
        return [start_id]
    if start_id in visited:  # already explored this branch, nothing there
        return None
    visited.add(start_id)

    recipe = db.get(Recipe, start_id)
    if recipe is None:
        return None
    for comp in recipe.components:
        if comp.child_recipe_id is not None:  # recipe line -> recurse
            sub_path = find_path(db, comp.child_recipe_id, target_id, visited)
            if sub_path is not None:
                return [start_id] + sub_path
    return None


def would_create_cycle(db: Session, parent_id: str, child_id: str):
    """Would adding `child` as a component of `parent` create a loop?

    It does if `parent` is reachable from `child` (or child == parent).
    Returns the cycle as a list of names (e.g. ['A', 'B', 'C', 'A']) or None if safe."""
    path = find_path(db, child_id, parent_id)
    if path is None:
        return None
    return [_name_of(db, parent_id)] + [_name_of(db, rid) for rid in path]


# --------------------------------------------------------------------------- #
# 2. TREE (for the explorer)
# --------------------------------------------------------------------------- #
def build_tree(db: Session, recipe_id: str, quantity: float = 1.0, path: tuple = ()):
    """Return a nested dict: recipe -> children (ingredients and sub-recipes, recursively).

    `quantity` is how many batches of this recipe the parent uses (1 for the root).
    `path` = recipes we are currently inside; seeing one again means a cycle."""
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise LookupError(f"Recipe {recipe_id} not found")
    if recipe_id in path:
        raise CircularDependencyError(f"Circular dependency at '{recipe.name}'")
    path = path + (recipe_id,)

    children = []
    for comp in recipe.components:
        if comp.ingredient_id is not None:  # BASE CASE: raw ingredient
            children.append(
                {
                    "type": "ingredient",
                    "id": comp.ingredient_id,
                    "component_id": comp.id,
                    "name": comp.ingredient.name,
                    "quantity": comp.quantity,
                    "unit": comp.unit,
                }
            )
        else:  # RECURSIVE CASE: sub-recipe
            child = build_tree(db, comp.child_recipe_id, comp.quantity, path)
            child["component_id"] = comp.id
            children.append(child)

    return {
        "type": "recipe",
        "id": recipe.id,
        "name": recipe.name,
        "category": recipe.category,
        "servings": recipe.servings,
        "quantity": quantity,  # batches of this recipe used by the parent
        "unit": None,
        "children": children,
    }


# --------------------------------------------------------------------------- #
# 3. EXPANSION (total ingredients)
# --------------------------------------------------------------------------- #
def _expand(db: Session, recipe_id: str, multiplier: float, totals: dict, path: tuple):
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise LookupError(f"Recipe {recipe_id} not found")
    if recipe_id in path:
        raise CircularDependencyError(f"Circular dependency at '{recipe.name}'")
    path = path + (recipe_id,)

    for comp in recipe.components:
        if comp.ingredient_id is not None:  # BASE CASE: add to the running totals
            key = (comp.ingredient_id, comp.unit)  # same ingredient in different units stays separate
            entry = totals.setdefault(
                key,
                {
                    "ingredient_id": comp.ingredient_id,
                    "name": comp.ingredient.name,
                    "unit": comp.unit,
                    "quantity": 0.0,
                },
            )
            entry["quantity"] += comp.quantity * multiplier
        else:  # RECURSIVE CASE: sub-recipe, scale by the number of batches used
            _expand(db, comp.child_recipe_id, multiplier * comp.quantity, totals, path)


def total_ingredients(db: Session, recipe_id: str, servings: int | None = None):
    """Flatten the whole tree into one consolidated ingredient list.

    If `servings` is given, scale everything from the recipe's own servings to that number."""
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise LookupError(f"Recipe {recipe_id} not found")
    multiplier = (servings / recipe.servings) if servings else 1.0

    totals: dict = {}
    _expand(db, recipe_id, multiplier, totals, ())

    result = sorted(totals.values(), key=lambda e: (e["name"], e["unit"] or ""))
    for entry in result:
        entry["quantity"] = round(entry["quantity"], 2)
    return result


# --------------------------------------------------------------------------- #
# 4. REVERSE LOOKUP
# --------------------------------------------------------------------------- #
def recipes_using(db: Session, recipe_id: str):
    """Recipes that directly use `recipe_id` as a component."""
    rows = (
        db.query(Recipe)
        .join(RecipeComponent, RecipeComponent.recipe_id == Recipe.id)
        .filter(RecipeComponent.child_recipe_id == recipe_id)
        .distinct()
        .all()
    )
    return rows
