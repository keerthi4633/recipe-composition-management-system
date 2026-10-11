"""Pydantic schemas = the shape and validation rules of JSON coming IN to the API."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UserCreate(BaseModel):
    email: str = Field(pattern=EMAIL_PATTERN)
    password: str = Field(min_length=6, max_length=128)


class IngredientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    unit: Literal["g", "ml", "piece"] = "g"


class ComponentIn(BaseModel):
    type: Literal["ingredient", "recipe"]
    ingredient_id: str | None = None
    recipe_id: str | None = None
    quantity: float = Field(gt=0, description="ingredient: amount; recipe: number of batches")
    unit: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def check_matching_fields(self):
        if self.type == "ingredient":
            if not self.ingredient_id:
                raise ValueError("ingredient_id is required when type is 'ingredient'")
            if self.recipe_id:
                raise ValueError("recipe_id must not be set when type is 'ingredient'")
        else:
            if not self.recipe_id:
                raise ValueError("recipe_id is required when type is 'recipe'")
            if self.ingredient_id:
                raise ValueError("ingredient_id must not be set when type is 'recipe'")
        return self


class ComponentUpdate(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=20)


class RecipeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    servings: int = Field(gt=0, le=1000)
    category: str | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=2000)
    components: list[ComponentIn] = []


class RecipeUpdate(BaseModel):
    """All optional: send only the fields you want to change."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    servings: int | None = Field(default=None, gt=0, le=1000)
    category: str | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=2000)
