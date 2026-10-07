# Recipe Composition & Management System

Name:keerthi
Roll No: 25CS10107
Submission: Inter IIT Tech Meet 15.0, Developers Selection Task

## 1. Features implemented

**Core**
- Create, edit and delete recipes; set servings, category and description.
- Add and remove ingredients; add an existing recipe as a component; modify quantities.
- Unlimited recipe nesting (tested on the dataset's 7-level "Grand Feast" recipe).
- Recipe Explorer: collapsible tree, ingredients and recipes visually distinct, quantities and units shown, click a sub-recipe to navigate into it.
- Recipe expansion: consolidated "Total ingredients" list, with scaling to any number of servings.
- Circular dependency prevention (A to B to C to A is rejected with a readable message).
- Authentication (JWT); users can edit and delete only their own recipes.
- Input validation on every write endpoint.
- Dataset loader (`seed.py`) for the provided ingredients and recipes.
- Docker setup (`docker compose up`) 

**Bonus**
- Search by name, filter by category, "only my recipes" filter.
- Recipe duplication.
- "Used by" view (which recipes use this recipe).
- Shopping-list copy button.
- Health-check endpoint (`/health`).
- Automated test (`pytest`).

## 2. Technology stack

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI |
| Database | SQLite, accessed through the SQLAlchemy ORM |
| Validation | Pydantic (built into FastAPI) |
| Authentication | JWT (PyJWT), PBKDF2-SHA256 password hashing (Python standard library) |
| Frontend | Plain HTML, CSS and JavaScript (no framework), served by FastAPI |
| Testing | pytest + FastAPI TestClient |
| Containers | Docker, Docker Compose |

## 3. Project structure

```
recipe-app/
├── app/
│   ├── main.py            # creates the app, registers routers, serves the frontend
│   ├── database.py        # engine, session factory, Base, get_db dependency
│   ├── models.py          # database tables (SQLAlchemy)
│   ├── schemas.py         # request validation (Pydantic)
│   ├── auth.py            # register, login, JWT, current-user dependency
│   ├── services.py        # recursion: tree, expansion, cycle detection
│   └── routers/
│       ├── recipes.py     # recipe + component endpoints
│       └── ingredients.py # ingredient + category endpoints
├── static/                # frontend: index.html, style.css, app.js
├── data/                  # provided dataset (ingredients.json, recipes.json)
├── tests/test_api.py
├── seed.py                # loads the dataset into the database
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## 4. Setup instructions

**Run locally**
```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
python seed.py                      # loads 70 ingredients + 55 recipes
export SECRET_KEY="a-long-random-string"   # Windows PowerShell: $env:SECRET_KEY="..."
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/ (app) or http://127.0.0.1:8000/docs (interactive API docs).

A seeded demo account is created: `admin@example.com` / `admin123`. It owns all seeded recipes. Anyone can also register a new account.

**Run with Docker**
```bash
docker compose up --build
```
The app is at http://localhost:8000/. The database is stored in a Docker volume and the dataset is loaded automatically on first start.

**Run the tests**
```bash
pytest -q
```

## 5. Environment variables

See `.env.example`.

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Signs login tokens. **Set a long random value in any real deployment.** | development-only value |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Login token lifetime | 720 |
| `DATABASE_URL` | Database location | `sqlite:///./recipes.db` |
| `SEED_USER_EMAIL` / `SEED_USER_PASSWORD` | Demo account created by `seed.py` | admin@example.com / admin123 |

## 6. API documentation

Interactive docs: `/docs`. Reading is public; writing requires a `Authorization: Bearer <token>` header.

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | no | Create an account |
| POST | `/auth/login` | no | Get a token (form fields `username` = email, `password`) |
| GET | `/auth/me` | yes | Current user |
| GET | `/recipes` | no | List recipes. Query: `q`, `category`, `owner_id`, `limit`, `offset` |
| GET | `/recipes/{id}` | no | One recipe with its direct components |
| GET | `/recipes/{id}/tree` | no | Full nested tree (recursive) |
| GET | `/recipes/{id}/ingredients?servings=N` | no | Consolidated ingredient totals, optionally scaled |
| GET | `/recipes/{id}/used-by` | no | Recipes that directly use this one |
| POST | `/recipes` | yes | Create a recipe (can include components) |
| PUT | `/recipes/{id}` | owner | Update name, servings, category, description |
| DELETE | `/recipes/{id}` | owner | Delete (blocked if used by other recipes) |
| POST | `/recipes/{id}/duplicate` | yes | Copy a recipe |
| POST | `/recipes/{id}/components` | owner | Add an ingredient or recipe component |
| PUT | `/recipes/{id}/components/{componentId}` | owner | Change quantity / unit |
| DELETE | `/recipes/{id}/components/{componentId}` | owner | Remove a component |
| GET / POST | `/ingredients` | read: no / create: yes | List or add ingredients |
| GET | `/categories` | no | Distinct recipe categories |
| GET | `/health` | no | Health check |

**Status codes:** 200/201/204 success; 400 invalid operation (circular dependency, deleting a recipe in use); 401 not logged in; 403 not the owner; 404 not found; 409 conflict (duplicate email/ingredient); 422 invalid input.

**Component example**
```json
{ "type": "ingredient", "ingredient_id": "ing_flour", "quantity": 200, "unit": "g" }
{ "type": "recipe", "recipe_id": "recipe_tomato_sauce", "quantity": 1 }
```

## 7. Database design

SQLite with four tables.

```
users               ingredients            recipes
-----               -----------            -------
id (PK)             id (PK)                id (PK)
email (unique)      name (unique)          owner_id  -> users.id
password_hash       unit                   name, category, description
                                           servings

recipe_components
-----------------
id (PK)
recipe_id        -> recipes.id      (the parent: which recipe owns this line)
ingredient_id    -> ingredients.id  (set if the line is a raw ingredient)
child_recipe_id  -> recipes.id      (set if the line is another recipe)
quantity, unit
CHECK: exactly one of ingredient_id / child_recipe_id is set
CHECK: quantity > 0
```

`recipe_components` is the key table. Every line of a recipe is one row that points to either an ingredient or another recipe. A recipe pointing to a recipe pointing to a recipe is just rows linking to rows, so nesting depth is not fixed anywhere in the schema or the code. The `CHECK` constraint makes it impossible to store a line that is both or neither. Foreign keys are switched on explicitly for SQLite (they are off by default).

## 8. Important design decisions

1. **Recursion in one place.** `app/services.py` holds the tree builder, the ingredient expansion and the cycle check. Each is a recursive function: an ingredient is the base case and a sub-recipe is the recursive case.
2. **Cycle prevention.** Before adding recipe B as a component of recipe A, the system walks down from B through its sub-recipes. If A is reachable, adding B would create a loop and the request is rejected with a 400 error showing the loop (e.g. `A -> B -> C -> A`). A `visited` set stops the walk from repeating work or looping forever. The tree and expansion functions also carry a `path` and raise an error if they ever meet the same recipe twice, as a second layer of protection against bad data.
3. **Meaning of `quantity` on a recipe component.** The dataset gives every recipe component `quantity: 1`. I treat it as **the number of batches** of the sub-recipe. The expansion multiplies the sub-recipe's ingredients by this number (and by parent batches, so nesting multiplies correctly).
4. **Servings scaling.** `?servings=N` scales the whole result by N / (the recipe's own servings).
5. **Units.** Totals are keyed by (ingredient, unit), so the same ingredient in different units is never added together by mistake. There is no unit conversion.
6. **Deleting a recipe that is used elsewhere is blocked** with an error naming the recipes that use it, so no other recipe is silently broken.
7. **Ownership.** Anyone can read; only the owner can edit or delete a recipe. Any recipe, including another user's, may be reused as a component of your own.
8. **Passwords** are stored as salted PBKDF2-SHA256 hashes (standard library), never as plain text.
9. **Schemas vs models.** Pydantic schemas validate incoming JSON; SQLAlchemy models define the tables. They are kept separate.
10. **Plain JavaScript frontend** to keep the project small and dependency-free. The tree is rendered by a recursive function that mirrors the backend recursion.

## 9. Assumptions and limitations

- Recipe components use "batches" as described above.
- Seeded recipes belong to the demo admin account.
- No unit conversion (e.g. g to kg).
- Tokens cannot be revoked before they expire.
- SQLite is used for simplicity; a production deployment would use PostgreSQL and a managed secret.
- Deployment: [NOT DEPLOYED / add link if you deploy].
- Docker setup: [state whether you tested it].
- Possible future work: unit conversion, recipe versioning, nutrition and cost totals, dependency graph visualization.

## 10. Architecture

```
Browser (HTML/CSS/JS)  --HTTP/JSON-->  FastAPI routers  -->  services.py (recursion)
                                              |                      |
                                         auth.py (JWT)               v
                                              |               SQLAlchemy ORM
                                              +--------------------> SQLite (recipes.db)
```