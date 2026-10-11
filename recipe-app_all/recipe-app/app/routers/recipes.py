import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import services
from app.auth import get_current_user
from app.database import get_db
from app.models import Ingredient, Recipe, RecipeComponent, User
from app.schemas import ComponentIn, ComponentUpdate, RecipeCreate, RecipeUpdate

router = APIRouter(prefix="/recipes", tags=["recipes"])


# ------------------------------ helpers ------------------------------------ #
def component_out(c: RecipeComponent) -> dict:
    if c.ingredient_id is not None:
        return {
            "id": c.id,
            "type": "ingredient",
            "ingredient_id": c.ingredient_id,
            "name": c.ingredient.name,
            "quantity": c.quantity,
            "unit": c.unit,
        }
    return {
        "id": c.id,
        "type": "recipe",
        "recipe_id": c.child_recipe_id,
        "name": c.child_recipe.name,
        "quantity": c.quantity,  # number of batches of the sub-recipe
        "unit": None,
    }


def recipe_out(r: Recipe) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "category": r.category,
        "description": r.description,
        "servings": r.servings,
        "owner_id": r.owner_id,
        "components": [component_out(c) for c in r.components],
    }


def get_recipe_or_404(db: Session, recipe_id: str) -> Recipe:
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return recipe


def require_owner(recipe: Recipe, user: User):
    if recipe.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You can only modify your own recipes")


def build_component(db: Session, parent_id: str, data: ComponentIn) -> RecipeComponent:
    """Validate one incoming component and turn it into a database row (not yet saved)."""
    if data.type == "ingredient":
        ingredient = db.get(Ingredient, data.ingredient_id)
        if ingredient is None:
            raise HTTPException(status_code=404, detail=f"Ingredient '{data.ingredient_id}' not found")
        return RecipeComponent(
            recipe_id=parent_id,
            ingredient_id=ingredient.id,
            quantity=data.quantity,
            unit=data.unit or ingredient.unit,  # default to the ingredient's own unit
        )

    child = db.get(Recipe, data.recipe_id)
    if child is None:
        raise HTTPException(status_code=404, detail=f"Recipe '{data.recipe_id}' not found")
    cycle = services.would_create_cycle(db, parent_id, child.id)  # <-- the cycle check
    if cycle is not None:
        raise HTTPException(
            status_code=400,
            detail="Circular dependency: " + " -> ".join(cycle),
        )
    return RecipeComponent(recipe_id=parent_id, child_recipe_id=child.id, quantity=data.quantity, unit=None)


# ------------------------------ read --------------------------------------- #
@router.get("")
def list_recipes(
    q: str = "",
    category: str | None = None,
    owner_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Recipe)
    if q:
        query = query.filter(Recipe.name.ilike(f"%{q}%"))
    if category:
        query = query.filter(Recipe.category == category)
    if owner_id is not None:
        query = query.filter(Recipe.owner_id == owner_id)
    recipes = query.order_by(Recipe.name).offset(offset).limit(limit).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "category": r.category,
            "servings": r.servings,
            "owner_id": r.owner_id,
            "component_count": len(r.components),
        }
        for r in recipes
    ]


@router.get("/{recipe_id}")
def get_recipe(recipe_id: str, db: Session = Depends(get_db)):
    return recipe_out(get_recipe_or_404(db, recipe_id))


@router.get("/{recipe_id}/tree")
def get_tree(recipe_id: str, db: Session = Depends(get_db)):
    get_recipe_or_404(db, recipe_id)
    try:
        return services.build_tree(db, recipe_id)
    except services.CircularDependencyError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/{recipe_id}/ingredients")
def get_total_ingredients(
    recipe_id: str,
    servings: int | None = Query(None, gt=0, description="Scale the result to this many servings"),
    db: Session = Depends(get_db),
):
    recipe = get_recipe_or_404(db, recipe_id)
    try:
        items = services.total_ingredients(db, recipe_id, servings)
    except services.CircularDependencyError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {
        "recipe_id": recipe.id,
        "recipe_name": recipe.name,
        "servings": servings or recipe.servings,
        "ingredients": items,
    }


@router.get("/{recipe_id}/used-by")
def get_used_by(recipe_id: str, db: Session = Depends(get_db)):
    get_recipe_or_404(db, recipe_id)
    return [{"id": r.id, "name": r.name} for r in services.recipes_using(db, recipe_id)]


# ------------------------------ write -------------------------------------- #
@router.post("", status_code=201)
def create_recipe(data: RecipeCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    recipe = Recipe(
        id=f"recipe_{uuid.uuid4().hex[:8]}",
        owner_id=user.id,
        name=data.name.strip(),
        category=data.category,
        description=data.description,
        servings=data.servings,
    )
    # A brand-new recipe can't already be inside anything, so a cycle is impossible here,
    # but build_component still validates that every ingredient / recipe id exists.
    recipe.components = [build_component(db, recipe.id, c) for c in data.components]
    db.add(recipe)
    db.commit()
    db.refresh(recipe)
    return recipe_out(recipe)


@router.put("/{recipe_id}")
def update_recipe(
    recipe_id: str, data: RecipeUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    recipe = get_recipe_or_404(db, recipe_id)
    require_owner(recipe, user)
    for field, value in data.model_dump(exclude_unset=True).items():
        if field in ("name", "servings") and value is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(recipe, field, value.strip() if field == "name" else value)
    db.commit()
    db.refresh(recipe)
    return recipe_out(recipe)


@router.delete("/{recipe_id}", status_code=204)
def delete_recipe(recipe_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    recipe = get_recipe_or_404(db, recipe_id)
    require_owner(recipe, user)
    users = services.recipes_using(db, recipe_id)
    if users:  # design decision: block deletion of a recipe that other recipes depend on
        raise HTTPException(
            status_code=400,
            detail="Cannot delete: used by " + ", ".join(f"'{r.name}'" for r in users),
        )
    db.delete(recipe)
    db.commit()


@router.post("/{recipe_id}/duplicate", status_code=201)
def duplicate_recipe(recipe_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    original = get_recipe_or_404(db, recipe_id)
    copy = Recipe(
        id=f"recipe_{uuid.uuid4().hex[:8]}",
        owner_id=user.id,
        name=f"{original.name} (copy)",
        category=original.category,
        description=original.description,
        servings=original.servings,
    )
    copy.components = [
        RecipeComponent(
            ingredient_id=c.ingredient_id,
            child_recipe_id=c.child_recipe_id,
            quantity=c.quantity,
            unit=c.unit,
        )
        for c in original.components
    ]
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return recipe_out(copy)


# ------------------------------ components --------------------------------- #
@router.post("/{recipe_id}/components", status_code=201)
def add_component(
    recipe_id: str, data: ComponentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    recipe = get_recipe_or_404(db, recipe_id)
    require_owner(recipe, user)
    component = build_component(db, recipe.id, data)
    db.add(component)
    db.commit()
    db.refresh(component)
    return component_out(component)


def _get_component(db: Session, recipe_id: str, component_id: int) -> RecipeComponent:
    component = db.get(RecipeComponent, component_id)
    if component is None or component.recipe_id != recipe_id:
        raise HTTPException(status_code=404, detail="Component not found in this recipe")
    return component


@router.put("/{recipe_id}/components/{component_id}")
def update_component(
    recipe_id: str,
    component_id: int,
    data: ComponentUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    recipe = get_recipe_or_404(db, recipe_id)
    require_owner(recipe, user)
    component = _get_component(db, recipe_id, component_id)
    if data.quantity is not None:
        component.quantity = data.quantity
    if data.unit is not None and component.ingredient_id is not None:  # recipe lines have no unit
        component.unit = data.unit
    db.commit()
    db.refresh(component)
    return component_out(component)


@router.delete("/{recipe_id}/components/{component_id}", status_code=204)
def delete_component(
    recipe_id: str, component_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    recipe = get_recipe_or_404(db, recipe_id)
    require_owner(recipe, user)
    component = _get_component(db, recipe_id, component_id)
    db.delete(component)
    db.commit()
