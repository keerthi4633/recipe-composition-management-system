'use strict';
/* Recipe Composer frontend: plain JavaScript, no framework.
   Sections: helpers -> api -> auth -> sidebar -> views (home, recipe, tree, total, used-by, editor, create) -> router */

// ============================ state & helpers ============================ //
const state = {
  token: localStorage.getItem('token'),
  user: null,
  recipes: [],       // filtered list shown in the sidebar
  allRecipes: [],    // unfiltered list, used by the "add existing recipe" picker
  ingredients: [],
  categories: [],
  filters: { q: '', category: '', mine: false },
  currentId: null,
  renderToken: 0,    // guards against slow responses overwriting a newer page
};

const $ = (sel) => document.querySelector(sel);
const fmt = (n) => String(Math.round(Number(n) * 100) / 100);

/** Tiny DOM builder: h('div', {class:'x', onclick: fn}, child, 'text', ...). Never uses innerHTML (safe from XSS). */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'class') el.className = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, '');
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

let toastTimer;
function toast(message, isError = false) {
  const t = $('#toast');
  t.textContent = message;
  t.className = 'toast' + (isError ? ' err' : '');
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 3500);
}

// ================================= api =================================== //
function formatError(data, status) {
  if (data && typeof data.detail === 'string') return data.detail;
  if (data && Array.isArray(data.detail)) {   // FastAPI validation errors (422)
    return data.detail.map((e) => `${(e.loc || []).slice(1).join('.')}: ${e.msg}`).join('; ');
  }
  return `Request failed (${status})`;
}

async function api(path, { method = 'GET', body, form } = {}) {
  const headers = {};
  if (state.token) headers.Authorization = 'Bearer ' + state.token;
  let payload;
  if (form) payload = new URLSearchParams(form);
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }

  const res = await fetch(path, { method, headers, body: payload });
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { /* no JSON body */ }
  if (!res.ok) {
    if (res.status === 401 && state.token && !path.startsWith('/auth/login')) {
      logout(); toast('Session expired, please log in again', true);
    }
    throw new Error(formatError(data, res.status));
  }
  return data;
}

// ================================= auth ================================== //
function updateHeader() {
  const box = $('#userbox');
  box.replaceChildren();
  if (state.user) {
    box.append(h('span', { class: 'muted small' }, state.user.email),
      h('button', { class: 'btn small', onclick: logout }, 'Log out'));
  } else {
    box.append(h('button', { class: 'btn small', onclick: () => openAuth('login') }, 'Log in'),
      h('button', { class: 'btn small primary', onclick: () => openAuth('register') }, 'Register'));
  }
  $('#mine-label').hidden = !state.user;
}

function openAuth(mode) {
  const body = $('#auth-body');
  const email = h('input', { type: 'email', required: true, autocomplete: 'email' });
  const password = h('input', { type: 'password', required: true, minlength: '6', autocomplete: mode === 'login' ? 'current-password' : 'new-password' });
  const err = h('p', { class: 'error' });
  const form = h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      err.textContent = '';
      try {
        if (mode === 'register') {
          await api('/auth/register', { method: 'POST', body: { email: email.value, password: password.value } });
        }
        const tok = await api('/auth/login', { method: 'POST', form: { username: email.value, password: password.value } });
        state.token = tok.access_token;
        localStorage.setItem('token', state.token);
        state.user = await api('/auth/me');
        $('#auth-dialog').close();
        updateHeader();
        await loadRecipes();
        route();
        toast(mode === 'register' ? 'Account created, you are logged in' : 'Logged in');
      } catch (ex) { err.textContent = ex.message; }
    },
  },
    h('h2', {}, mode === 'login' ? 'Log in' : 'Create account'),
    h('div', { class: 'row' }, h('label', {}, 'Email'), email),
    h('div', { class: 'row' }, h('label', {}, 'Password' + (mode === 'register' ? ' (min 6 characters)' : '')), password),
    err,
    h('div', { class: 'row-btns' },
      h('button', { type: 'button', class: 'btn', onclick: () => openAuth(mode === 'login' ? 'register' : 'login') },
        mode === 'login' ? 'Need an account?' : 'Have an account?'),
      h('button', { type: 'button', class: 'btn', onclick: () => $('#auth-dialog').close() }, 'Cancel'),
      h('button', { type: 'submit', class: 'btn primary' }, mode === 'login' ? 'Log in' : 'Register')));
  body.replaceChildren(form);
  if (!$('#auth-dialog').open) $('#auth-dialog').showModal();
  email.focus();
}

function logout() {
  state.token = null; state.user = null;
  localStorage.removeItem('token');
  state.filters.mine = false; $('#mine').checked = false;
  updateHeader(); loadRecipes(); route();
}

// =============================== sidebar ================================= //
async function loadRecipes() {
  const p = new URLSearchParams({ limit: '500' });
  if (state.filters.q) p.set('q', state.filters.q);
  if (state.filters.category) p.set('category', state.filters.category);
  if (state.filters.mine && state.user) p.set('owner_id', state.user.id);
  try { state.recipes = await api('/recipes?' + p); } catch (e) { toast(e.message, true); }
  renderList();
}

async function loadReference() {
  try {
    [state.ingredients, state.categories, state.allRecipes] = await Promise.all([
      api('/ingredients'), api('/categories'), api('/recipes?limit=500'),
    ]);
  } catch (e) { toast(e.message, true); }
  const sel = $('#category-filter');
  sel.replaceChildren(h('option', { value: '' }, 'All categories'),
    ...state.categories.map((c) => h('option', { value: c }, c)));
  sel.value = state.filters.category;
}

function renderList() {
  $('#list-count').textContent = `${state.recipes.length} recipe${state.recipes.length === 1 ? '' : 's'}`;
  $('#recipe-list').replaceChildren(...state.recipes.map((r) =>
    h('li', {}, h('a', { href: '#/recipe/' + r.id, class: r.id === state.currentId ? 'active' : '' },
      h('div', { class: 'rname' }, r.name, state.user && r.owner_id === state.user.id ? ' ★' : ''),
      h('div', { class: 'rmeta' }, [r.category, `serves ${r.servings}`, `${r.component_count} items`].filter(Boolean).join(' · '))))));
}

function setupSidebar() {
  let timer;
  $('#search').addEventListener('input', (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => { state.filters.q = e.target.value.trim(); loadRecipes(); }, 250);
  });
  $('#category-filter').addEventListener('change', (e) => { state.filters.category = e.target.value; loadRecipes(); });
  $('#mine').addEventListener('change', (e) => { state.filters.mine = e.target.checked; loadRecipes(); });
  $('#new-btn').addEventListener('click', () => {
    if (!state.user) { openAuth('login'); toast('Please log in to create recipes'); return; }
    location.hash = '#/new';
  });
}

/** Reload everything after a change, then re-render the current recipe page. */
async function refreshAll(recipeId, tab) {
  await Promise.all([loadReference(), loadRecipes()]);
  if (recipeId) await showRecipe(recipeId, tab);
}

// ============================== small widgets ============================ //
const errorBox = (msg) => h('div', { class: 'callout' }, h('p', { class: 'error' }, msg));

/** Picker used by both the create form and the editor: choose ingredient OR existing recipe + quantity. */
function componentAdder({ excludeId, onAdd }) {
  const typeSel = h('select', {},
    h('option', { value: 'ingredient' }, 'Ingredient'), h('option', { value: 'recipe' }, 'Existing recipe'));
  const targetSel = h('select', {});
  const qty = h('input', { type: 'number', step: 'any', min: '0' });
  const unit = h('input', { maxlength: '20' });
  const err = h('p', { class: 'error' });

  function fillTargets() {
    targetSel.replaceChildren();
    if (typeSel.value === 'ingredient') {
      for (const i of state.ingredients) targetSel.append(h('option', { value: i.id, 'data-name': i.name, 'data-unit': i.unit }, `${i.name} (${i.unit})`));
      unit.disabled = false; unit.placeholder = 'unit'; qty.placeholder = 'Amount';
      unit.value = state.ingredients[0] ? state.ingredients[0].unit : '';
    } else {
      const options = state.allRecipes.filter((r) => r.id !== excludeId);
      for (const r of options) targetSel.append(h('option', { value: r.id, 'data-name': r.name }, `${r.name} (serves ${r.servings})`));
      unit.disabled = true; unit.value = ''; unit.placeholder = 'batches'; qty.placeholder = 'Batches';
    }
  }
  typeSel.addEventListener('change', fillTargets);
  targetSel.addEventListener('change', () => {
    if (typeSel.value === 'ingredient') unit.value = targetSel.selectedOptions[0].dataset.unit;
  });
  fillTargets();

  const addBtn = h('button', {
    type: 'button', class: 'btn primary',
    onclick: async () => {
      const quantity = parseFloat(qty.value);
      if (!(quantity > 0)) { err.textContent = 'Enter a quantity greater than 0'; return; }
      if (!targetSel.value) { err.textContent = 'Nothing selected'; return; }
      const type = typeSel.value;
      const item = {
        type, id: targetSel.value, name: targetSel.selectedOptions[0].dataset.name, quantity,
        unit: type === 'ingredient' ? unit.value.trim() || null : null,
      };
      addBtn.disabled = true;
      try { await onAdd(item); qty.value = ''; err.textContent = ''; }
      catch (e) { err.textContent = e.message; }
      finally { addBtn.disabled = false; }
    },
  }, 'Add');

  return h('div', {}, h('div', { class: 'adder' }, typeSel, targetSel, qty, unit, addBtn), err);
}

function toApiComponent(item) {
  return item.type === 'ingredient'
    ? { type: 'ingredient', ingredient_id: item.id, quantity: item.quantity, unit: item.unit }
    : { type: 'recipe', recipe_id: item.id, quantity: item.quantity };
}

// ================================= views ================================= //
function showHome() {
  state.currentId = null; renderList();
  $('#main').replaceChildren(
    h('div', { class: 'empty' },
      h('h2', {}, 'Welcome 👋'),
      h('p', {}, 'Pick a recipe on the left to explore how it is built from ingredients and other recipes.'),
      h('p', {}, state.user ? 'Use “+ New recipe” to create your own.' : 'Log in to create and edit your own recipes.')));
}

async function showRecipe(id, tab = 'tree') {
  state.currentId = id; renderList();
  const main = $('#main');
  const my = ++state.renderToken;
  main.replaceChildren(h('p', { class: 'muted' }, 'Loading…'));

  let recipe;
  try { recipe = await api('/recipes/' + encodeURIComponent(id)); }
  catch (e) {
    if (my === state.renderToken) main.replaceChildren(h('div', { class: 'empty' }, h('h2', {}, 'Recipe not found'), h('p', {}, e.message)));
    return;
  }
  if (my !== state.renderToken) return;

  const isOwner = !!state.user && state.user.id === recipe.owner_id;
  if (tab === 'edit' && !isOwner) tab = 'tree';

  const tabs = [['tree', 'Explorer'], ['total', 'Total ingredients'], ['usedby', 'Used by']];
  if (isOwner) tabs.push(['edit', 'Edit']);

  const actions = h('div', { class: 'actions' });
  if (state.user) actions.append(h('button', { class: 'btn small', onclick: () => duplicate(recipe) }, 'Duplicate'));
  if (isOwner) actions.append(h('button', { class: 'btn small danger', onclick: () => removeRecipe(recipe) }, 'Delete'));

  const body = h('div', { class: 'tab-body' });
  main.replaceChildren(
    h('div', { class: 'page-head' }, h('h1', {}, recipe.name), actions),
    h('div', { class: 'meta' },
      recipe.category && h('span', { class: 'pill' }, recipe.category),
      h('span', { class: 'pill' }, `Serves ${recipe.servings}`),
      h('span', { class: 'pill' }, `${recipe.components.length} direct component${recipe.components.length === 1 ? '' : 's'}`),
      isOwner && h('span', { class: 'pill' }, '★ yours')),
    recipe.description && h('p', { class: 'muted' }, recipe.description),
    h('nav', { class: 'tabs' }, tabs.map(([key, label]) =>
      h('a', { href: `#/recipe/${id}/${key}`, class: key === tab ? 'active' : '' }, label))),
    body);

  const renderers = { tree: renderTree, total: renderTotal, usedby: renderUsedBy, edit: renderEditor };
  await renderers[tab](body, recipe);
}

async function duplicate(recipe) {
  try {
    const copy = await api(`/recipes/${recipe.id}/duplicate`, { method: 'POST' });
    await Promise.all([loadReference(), loadRecipes()]);
    toast('Duplicated. You can now edit your copy.');
    location.hash = `#/recipe/${copy.id}/edit`;
  } catch (e) { toast(e.message, true); }
}

async function removeRecipe(recipe) {
  if (!confirm(`Delete “${recipe.name}”? This cannot be undone.`)) return;
  try {
    await api('/recipes/' + recipe.id, { method: 'DELETE' });
    await Promise.all([loadReference(), loadRecipes()]);
    toast('Recipe deleted');
    location.hash = '#/';
  } catch (e) { toast(e.message, true); }  // e.g. "Cannot delete: used by ..."
}

// ------------------------------- explorer --------------------------------- //
/** Recursive: a recipe node renders its children by calling treeNode again. Ingredients are the base case. */
function treeNode(node, depth) {
  if (node.type === 'ingredient') {
    return h('li', { class: 'node ingredient' },
      h('span', { class: 'badge ing' }, 'Ingredient'),
      h('span', { class: 'name' }, node.name),
      h('span', { class: 'qty' }, `${fmt(node.quantity)} ${node.unit || ''}`));
  }
  const kids = node.children.map((c) => treeNode(c, depth + 1));     // <-- recursion
  const title = depth === 0
    ? h('span', { class: 'rec-name' }, node.name)
    : h('a', { class: 'rec-name', href: '#/recipe/' + node.id, title: 'Open this recipe' }, node.name);
  return h('li', { class: 'node recipe' },
    h('details', { open: depth < 2 },
      h('summary', {},
        h('span', { class: 'badge rec' }, 'Recipe'), title,
        depth > 0 && h('span', { class: 'qty' }, `× ${fmt(node.quantity)} batch${node.quantity === 1 ? '' : 'es'}`),
        h('span', { class: 'qty' }, `(serves ${node.servings}${node.category ? ' · ' + node.category : ''})`)),
      kids.length ? h('ul', {}, kids) : h('div', { class: 'empty-note' }, 'No components yet')));
}

function treeStats(node) {
  if (node.type === 'ingredient') return { levels: 0, recipes: 0, ingredients: 1 };
  const s = { levels: 1, recipes: 1, ingredients: 0 };
  for (const c of node.children) {
    const t = treeStats(c);
    s.levels = Math.max(s.levels, 1 + t.levels); s.recipes += t.recipes; s.ingredients += t.ingredients;
  }
  return s;
}

async function renderTree(body, recipe) {
  body.replaceChildren(h('p', { class: 'muted' }, 'Loading tree…'));
  let tree;
  try { tree = await api(`/recipes/${recipe.id}/tree`); } catch (e) { body.replaceChildren(errorBox(e.message)); return; }
  const stats = treeStats(tree);
  const root = h('ul', { class: 'tree' }, treeNode(tree, 0));
  const setAll = (open) => root.querySelectorAll('details').forEach((d) => (d.open = open));
  body.replaceChildren(
    h('div', { class: 'toolbar' },
      h('button', { class: 'btn small', onclick: () => setAll(true) }, 'Expand all'),
      h('button', { class: 'btn small', onclick: () => setAll(false) }, 'Collapse all'),
      h('span', { class: 'grow' }),
      h('span', { class: 'legend' }, h('span', {}, h('span', { class: 'badge rec' }, 'Recipe'), ' click name to open'),
        h('span', {}, h('span', { class: 'badge ing' }, 'Ingredient')))),
    h('div', { class: 'tree-wrap' }, root),
    h('p', { class: 'muted small' },
      `${stats.levels} level${stats.levels === 1 ? '' : 's'} of nesting · ${stats.recipes} recipe node${stats.recipes === 1 ? '' : 's'} · ${stats.ingredients} ingredient line${stats.ingredients === 1 ? '' : 's'} (a recipe used twice is counted twice)`));
}

// ------------------------------ total ingredients ------------------------- //
async function renderTotal(body, recipe) {
  const servingsIn = h('input', { type: 'number', min: '1', value: String(recipe.servings) });
  const result = h('div', {});
  async function load() {
    const s = parseInt(servingsIn.value, 10);
    if (!(s > 0)) { result.replaceChildren(errorBox('Servings must be at least 1')); return; }
    result.replaceChildren(h('p', { class: 'muted' }, 'Calculating…'));
    try {
      const data = await api(`/recipes/${recipe.id}/ingredients?servings=${s}`);
      const list = data.ingredients;
      result.replaceChildren(
        h('table', {},
          h('thead', {}, h('tr', {}, h('th', {}, 'Ingredient'), h('th', { class: 'num' }, 'Quantity'), h('th', {}, 'Unit'))),
          h('tbody', {}, list.map((i) => h('tr', {}, h('td', {}, i.name), h('td', { class: 'num' }, fmt(i.quantity)), h('td', {}, i.unit || ''))))),
        h('div', { class: 'toolbar', style: 'margin-top:.8rem' },
          h('span', { class: 'muted small' }, `${list.length} distinct ingredients for ${data.servings} servings`),
          h('span', { class: 'grow' }),
          h('button', { class: 'btn small', onclick: async () => {
            const text = list.map((i) => `${i.name}: ${fmt(i.quantity)} ${i.unit || ''}`.trim()).join('\n');
            try { await navigator.clipboard.writeText(text); toast('Shopping list copied'); } catch { toast('Could not copy', true); }
          } }, 'Copy as shopping list')));
    } catch (e) { result.replaceChildren(errorBox(e.message)); }
  }
  body.replaceChildren(
    h('div', { class: 'callout small' }, 'Every ingredient from every nested sub-recipe, added together. Same ingredient in different units is kept on separate lines.'),
    h('div', { class: 'inline-form' },
      h('div', {}, h('label', {}, 'Servings wanted'), servingsIn),
      h('button', { class: 'btn primary', onclick: load }, 'Calculate')),
    h('div', { style: 'margin-top:1rem' }, result));
  servingsIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') load(); });
  await load();
}

// --------------------------------- used by -------------------------------- //
async function renderUsedBy(body, recipe) {
  try {
    const list = await api(`/recipes/${recipe.id}/used-by`);
    body.replaceChildren(list.length
      ? h('div', {}, h('p', {}, `${list.length} recipe${list.length === 1 ? '' : 's'} use “${recipe.name}” directly as a component:`),
          h('ul', {}, list.map((r) => h('li', {}, h('a', { href: '#/recipe/' + r.id }, r.name)))),
          h('p', { class: 'muted small' }, 'A recipe that is in use cannot be deleted.'))
      : h('p', { class: 'muted' }, 'No other recipe uses this one yet.'));
  } catch (e) { body.replaceChildren(errorBox(e.message)); }
}

// ---------------------------------- editor -------------------------------- //
function categoryInput(value) {
  const dl = h('datalist', { id: 'cat-list' }, state.categories.map((c) => h('option', { value: c })));
  const input = h('input', { list: 'cat-list', value: value || '', maxlength: '50', placeholder: 'e.g. Sauces' });
  return { input, datalist: dl };
}

async function renderEditor(body, recipe) {
  const name = h('input', { value: recipe.name, maxlength: '150' });
  const servings = h('input', { type: 'number', min: '1', value: String(recipe.servings) });
  const cat = categoryInput(recipe.category);
  const desc = h('textarea', {}, recipe.description || '');
  const msg = h('p', { class: 'error' });

  const save = h('button', { class: 'btn primary', onclick: async () => {
    msg.textContent = '';
    try {
      await api('/recipes/' + recipe.id, { method: 'PUT', body: {
        name: name.value.trim(), servings: parseInt(servings.value, 10),
        category: cat.input.value.trim() || null, description: desc.value.trim() || null } });
      toast('Saved');
      await refreshAll(recipe.id, 'edit');
    } catch (e) { msg.textContent = e.message; }
  } }, 'Save details');

  const rows = recipe.components.map((c) => {
    const qty = h('input', { class: 'qty-in', type: 'number', step: 'any', min: '0', value: String(c.quantity) });
    const unit = c.type === 'ingredient' ? h('input', { class: 'unit-in', value: c.unit || '' }) : h('span', { class: 'muted' }, 'batches');
    return h('tr', {},
      h('td', {}, h('span', { class: 'badge ' + (c.type === 'recipe' ? 'rec' : 'ing') }, c.type === 'recipe' ? 'Recipe' : 'Ingredient')),
      h('td', {}, c.type === 'recipe' ? h('a', { href: '#/recipe/' + c.recipe_id }, c.name) : c.name),
      h('td', {}, qty), h('td', {}, unit),
      h('td', {}, h('button', { class: 'btn small', onclick: async () => {
        try {
          const payload = { quantity: parseFloat(qty.value) };
          if (c.type === 'ingredient' && unit.value.trim()) payload.unit = unit.value.trim();
          await api(`/recipes/${recipe.id}/components/${c.id}`, { method: 'PUT', body: payload });
          toast('Updated'); await refreshAll(recipe.id, 'edit');
        } catch (e) { toast(e.message, true); }
      } }, 'Save'), ' ',
      h('button', { class: 'btn small danger', onclick: async () => {
        try { await api(`/recipes/${recipe.id}/components/${c.id}`, { method: 'DELETE' }); toast('Removed'); await refreshAll(recipe.id, 'edit'); }
        catch (e) { toast(e.message, true); }
      } }, 'Remove')));
  });

  body.replaceChildren(
    h('div', { class: 'form-grid' },
      h('div', {}, h('label', {}, 'Name'), name),
      h('div', {}, h('label', {}, 'Servings'), servings),
      h('div', {}, h('label', {}, 'Category'), cat.input, cat.datalist)),
    h('div', {}, h('label', {}, 'Description'), desc),
    h('div', { style: 'margin-top:.8rem' }, save), msg,
    h('div', { class: 'section' },
      h('h3', {}, 'Components'),
      rows.length
        ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Type'), h('th', {}, 'Name'), h('th', {}, 'Quantity'), h('th', {}, 'Unit'), h('th', {}, ''))), h('tbody', {}, rows))
        : h('p', { class: 'muted' }, 'No components yet. Add some below.'),
      h('h3', { style: 'margin-top:1.2rem' }, 'Add a component'),
      h('p', { class: 'muted small' }, 'For an existing recipe, the quantity is the number of batches of it (1 = one full batch). Circular references are rejected.'),
      componentAdder({
        excludeId: recipe.id,
        onAdd: async (item) => {
          await api(`/recipes/${recipe.id}/components`, { method: 'POST', body: toApiComponent(item) });
          toast(`Added ${item.name}`);
          await refreshAll(recipe.id, 'edit');
        },
      })));
}

// ---------------------------------- create -------------------------------- //
function showCreate() {
  if (!state.user) { location.hash = '#/'; openAuth('login'); return; }
  state.currentId = null; renderList();
  ++state.renderToken;
  const pending = [];

  const name = h('input', { maxlength: '150', placeholder: 'e.g. Chocolate Cake' });
  const servings = h('input', { type: 'number', min: '1', value: '4' });
  const cat = categoryInput('');
  const desc = h('textarea', {});
  const msg = h('p', { class: 'error' });
  const listBox = h('div', {});

  function renderPending() {
    listBox.replaceChildren(pending.length
      ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Type'), h('th', {}, 'Name'), h('th', { class: 'num' }, 'Quantity'), h('th', {}, ''))),
          h('tbody', {}, pending.map((p, idx) => h('tr', {},
            h('td', {}, h('span', { class: 'badge ' + (p.type === 'recipe' ? 'rec' : 'ing') }, p.type === 'recipe' ? 'Recipe' : 'Ingredient')),
            h('td', {}, p.name),
            h('td', { class: 'num' }, p.type === 'recipe' ? `${fmt(p.quantity)} batch(es)` : `${fmt(p.quantity)} ${p.unit || ''}`),
            h('td', {}, h('button', { class: 'btn small danger', onclick: () => { pending.splice(idx, 1); renderPending(); } }, 'Remove'))))))
      : h('p', { class: 'muted' }, 'No components added yet.'));
  }
  renderPending();

  const create = h('button', { class: 'btn primary', onclick: async () => {
    msg.textContent = '';
    create.disabled = true;
    try {
      const made = await api('/recipes', { method: 'POST', body: {
        name: name.value.trim(), servings: parseInt(servings.value, 10),
        category: cat.input.value.trim() || null, description: desc.value.trim() || null,
        components: pending.map(toApiComponent) } });
      toast('Recipe created');
      await Promise.all([loadReference(), loadRecipes()]);
      location.hash = '#/recipe/' + made.id;
    } catch (e) { msg.textContent = e.message; }
    finally { create.disabled = false; }
  } }, 'Create recipe');

  $('#main').replaceChildren(
    h('h1', {}, 'New recipe'),
    h('div', { class: 'form-grid' },
      h('div', {}, h('label', {}, 'Name'), name),
      h('div', {}, h('label', {}, 'Servings'), servings),
      h('div', {}, h('label', {}, 'Category'), cat.input, cat.datalist)),
    h('div', {}, h('label', {}, 'Description'), desc),
    h('div', { class: 'section' },
      h('h3', {}, 'Components'),
      listBox,
      h('h3', { style: 'margin-top:1.2rem' }, 'Add ingredients or existing recipes'),
      componentAdder({ excludeId: null, onAdd: async (item) => { pending.push(item); renderPending(); } })),
    h('div', { class: 'section' }, create, ' ', h('a', { class: 'btn', href: '#/' }, 'Cancel'), msg));
  name.focus();
}

// ================================= router ================================ //
function route() {
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  if (parts[0] === 'new') return showCreate();
  if (parts[0] === 'recipe' && parts[1]) return showRecipe(decodeURIComponent(parts[1]), parts[2] || 'tree');
  return showHome();
}

async function init() {
  setupSidebar();
  if (state.token) {
    try { state.user = await api('/auth/me'); }
    catch { state.token = null; localStorage.removeItem('token'); }
  }
  updateHeader();
  await Promise.all([loadReference(), loadRecipes()]);
  window.addEventListener('hashchange', route);
  route();
}

init();
