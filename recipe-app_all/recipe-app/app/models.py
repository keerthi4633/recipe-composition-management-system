"""Database tables (SQLAlchemy). The API's JSON shapes live in schemas.py, NOT here."""
from sqlalchemy import CheckConstraint, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String)

    recipes: Mapped[list["Recipe"]] = relationship(back_populates="owner")


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # e.g. "ing_flour"
    name: Mapped[str] = mapped_column(String, unique=True, index=True)
    unit: Mapped[str] = mapped_column(String)  # default unit: g / ml / piece


class Recipe(Base):
    __tablename__ = "recipes"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # e.g. "recipe_tomato_sauce"
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String, index=True)
    category: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    servings: Mapped[int] = mapped_column()

    owner: Mapped["User"] = relationship(back_populates="recipes")
    # The lines that BELONG to this recipe (rows where recipe_id == this recipe).
    components: Mapped[list["RecipeComponent"]] = relationship(
        back_populates="recipe",
        foreign_keys="RecipeComponent.recipe_id",
        cascade="all, delete-orphan",
        order_by="RecipeComponent.id",
    )


class RecipeComponent(Base):
    """One line of a recipe: either an ingredient OR another recipe.

    recipe_id        -> the recipe that OWNS this line (the parent)
    ingredient_id    -> set when the line is a raw ingredient
    child_recipe_id  -> set when the line is another recipe (recipe-to-recipe link)
    quantity         -> ingredient: amount in `unit`. Recipe: number of batches of the child.
    unit             -> only for ingredients (None for recipe lines)
    """

    __tablename__ = "recipe_components"
    __table_args__ = (
        CheckConstraint(
            "(ingredient_id IS NOT NULL AND child_recipe_id IS NULL) OR "
            "(ingredient_id IS NULL AND child_recipe_id IS NOT NULL)",
            name="exactly_one_component_type",
        ),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[str] = mapped_column(ForeignKey("recipes.id"), index=True)
    ingredient_id: Mapped[str | None] = mapped_column(ForeignKey("ingredients.id"), nullable=True)
    child_recipe_id: Mapped[str | None] = mapped_column(
        ForeignKey("recipes.id"), nullable=True, index=True
    )
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String, nullable=True)

    recipe: Mapped["Recipe"] = relationship(back_populates="components", foreign_keys=[recipe_id])
    ingredient: Mapped["Ingredient | None"] = relationship()
    child_recipe: Mapped["Recipe | None"] = relationship(foreign_keys=[child_recipe_id])
