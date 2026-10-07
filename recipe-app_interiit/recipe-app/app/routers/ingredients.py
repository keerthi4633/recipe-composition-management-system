import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Ingredient, Recipe, User
from app.schemas import IngredientCreate

router = APIRouter(tags=["ingredients"])


@router.get("/ingredients")
def list_ingredients(q: str = "", db: Session = Depends(get_db)):
    query = db.query(Ingredient)
    if q:
        query = query.filter(Ingredient.name.ilike(f"%{q}%"))
    return [{"id": i.id, "name": i.name, "unit": i.unit} for i in query.order_by(Ingredient.name)]


@router.post("/ingredients", status_code=201)
def create_ingredient(
    data: IngredientCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    name = data.name.strip()
    if db.query(Ingredient).filter(Ingredient.name.ilike(name)).first():
        raise HTTPException(status_code=409, detail="Ingredient already exists")
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or uuid.uuid4().hex[:6]
    ingredient = Ingredient(id=f"ing_{slug}", name=name, unit=data.unit)
    if db.get(Ingredient, ingredient.id):
        ingredient.id = f"ing_{slug}_{uuid.uuid4().hex[:4]}"
    db.add(ingredient)
    db.commit()
    return {"id": ingredient.id, "name": ingredient.name, "unit": ingredient.unit}


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    rows = db.query(Recipe.category).filter(Recipe.category.isnot(None)).distinct().all()
    return sorted(r[0] for r in rows)
