'use strict';

const api = 'https://pokeapi.co/api/v2';
const first = 1;
const last = 151;
const games = ['red', 'blue', 'yellow'];
const query = (selector) => document.querySelector(selector);
const number = (id) => String(id).padStart(3, '0');
const title = (name) => name.replaceAll('-', ' ').replace(/\b[a-z]/g, (letter) => letter.toUpperCase());

const screen = query('#screen');
const scannerState = query('#scanner-state');
const screenMessage = query('#screen-message');
const retry = query('#retry');
const sprite = query('#sprite');
const index = query('.index');
const previous = query('.up');
const next = query('.down');
const form = query('.search');
const input = query('#number-input');
const searchError = query('#search-error');
const readout = query('#readout');
const tabs = [...document.querySelectorAll('[role="tab"]')];

const requests = new Map();
const rows = new Map();
let catalogStarted = false;
let activeTab = 'entry';
let selection;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function getJSON(url) {
  if (!requests.has(url)) {
    const request = fetch(url, { signal: AbortSignal.timeout(10000) }).then((response) => {
      if (!response.ok) throw new Error('PokéAPI request failed');
      return response.json();
    }).catch((error) => {
      requests.delete(url);
      throw error;
    });
    requests.set(url, request);
  }
  return requests.get(url);
}

function getPokemon(id) {
  return getJSON(`${api}/pokemon/${id}/`).then((pokemon) => {
    const row = rows.get(id);
    if (!row.name.textContent) row.name.textContent = title(pokemon.name);
    return pokemon;
  });
}

function warmCatalog() {
  if (catalogStarted) return;
  catalogStarted = true;
  let cursor = first;
  async function worker() {
    while (cursor <= last) {
      const id = cursor++;
      try {
        await getPokemon(id);
      } catch {
        // The numbered index still lets a user open this record and retry it.
      }
    }
  }
  for (let slot = 0; slot < 6; slot++) void worker();
}

function buildIndex() {
  const fragment = document.createDocumentFragment();
  for (let id = first; id <= last; id++) {
    const item = element('li');
    const button = element('button');
    button.type = 'button';
    button.dataset.id = id;
    const name = element('span');
    button.append(element('span', `#${number(id)}`), name);
    item.append(button);
    fragment.append(item);
    rows.set(id, { button, name });
  }
  index.append(fragment);
}

function setScreen(state, status, message = '') {
  screen.dataset.state = state;
  scannerState.textContent = status;
  screenMessage.textContent = message;
  screenMessage.hidden = !message;
  retry.hidden = state !== 'error';
}

function renderPortrait(record) {
  const { pokemon, species, id } = record;
  const displayName = species?.names?.find(({ language }) => language.name === 'en')?.name;
  const name = displayName || title(pokemon.name);
  rows.get(id).name.textContent = name;
  query('#pokemon-name').textContent = name;
  query('#identity').hidden = false;

  const originalTypes = pokemon.past_types?.find(({ generation }) => generation.name === 'generation-i');
  const types = [...(originalTypes?.types ?? pokemon.types)].sort((a, b) => a.slot - b.slot);
  query('#types').replaceChildren(...types.map(({ type }) => element('span', title(type.name), 'type')));

  const url = pokemon.sprites?.versions?.['generation-iii']?.emerald?.front_default;
  setScreen('ready', 'EMERALD SPRITE', url ? '' : 'Emerald sprite unavailable.');
  if (!url) return;
  sprite.alt = `${name} Emerald sprite`;
  sprite.onload = () => {
    if (selection !== record) return;
    sprite.hidden = false;
    sprite.classList.add('arrive');
  };
  sprite.onerror = () => {
    if (selection !== record) return;
    sprite.hidden = true;
    setScreen('error', 'SPRITE OFFLINE', 'Could not load the Emerald sprite.');
  };
  sprite.src = url;
}

function renderEntry(record) {
  if (!record.species) {
    showReadoutStatus(record, record.speciesError,
      'Loading Pokédex entry…', 'Could not load the Pokédex entry from PokéAPI.');
    return;
  }

  const entries = record.species.flavor_text_entries.filter(({ language, version }) =>
    language.name === 'en' && games.includes(version.name));
  const available = games.filter((game) => entries.some(({ version }) => version.name === game));
  if (!available.length) {
    readout.append(element('p', 'No English Red, Blue or Yellow entry is available.', 'readout-message'));
    return;
  }
  record.game ??= available[0];

  const versions = element('div', '', 'versions');
  const flavor = element('p');
  function choose(game) {
    record.game = game;
    for (const button of versions.children) {
      button.setAttribute('aria-pressed', button.dataset.game === game);
    }
    flavor.textContent = entries.find(({ version }) => version.name === game)
      .flavor_text.replace(/\s+/g, ' ').trim();
  }
  for (const game of available) {
    const button = element('button', title(game));
    button.type = 'button';
    button.dataset.game = game;
    button.addEventListener('click', () => choose(game));
    versions.append(button);
  }
  choose(record.game);
  readout.append(versions, flavor);
}

function renderStats(record) {
  if (!record.pokemon) {
    showReadoutStatus(record, record.pokemonError,
      'Loading base stats…', 'Could not load base stats from PokéAPI.');
    return;
  }
  const { stats, past_stats: history } = record.pokemon;
  const original = history?.find(({ generation }) => generation.name === 'generation-i');
  const values = new Map(stats.map(({ stat, base_stat }) => [stat.name, base_stat]));
  for (const { stat, base_stat } of original?.stats ?? []) values.set(stat.name, base_stat);
  if (values.has('special')) {
    values.delete('special-attack');
    values.delete('special-defense');
  }
  const labels = { hp: 'HP', 'special-attack': 'Sp. Attack', 'special-defense': 'Sp. Defense' };
  const list = element('dl', '', 'stats');
  for (const [name, value] of values) {
    const row = element('div');
    const label = element('dt', labels[name] || title(name));
    const bar = element('meter');
    bar.max = 255;
    bar.value = value;
    bar.setAttribute('aria-hidden', 'true');
    row.append(label, bar, element('dd', String(value)));
    list.append(row);
  }
  readout.append(list);
}

function renderEvolutions(record) {
  if (!record.chain) {
    showReadoutStatus(record, record.speciesError || record.chainError,
      'Loading evolution data…', 'Could not load evolution data from PokéAPI.');
    return;
  }

  function appendFamily(list, node) {
    const id = Number(new URL(node.species.url).pathname.split('/').filter(Boolean).at(-1));
    if (id < first || id > last || !Number.isInteger(id)) {
      node.evolves_to.forEach((child) => appendFamily(list, child));
      return;
    }
    const item = element('li');
    const name = rows.get(id).name.textContent || title(node.species.name);
    const button = element('button', `#${number(id)} ${name}`);
    button.type = 'button';
    if (id === record.id) button.setAttribute('aria-current', 'true');
    button.addEventListener('click', () => openPokemon(id));
    item.append(button);
    const descendants = element('ul');
    node.evolves_to.forEach((child) => appendFamily(descendants, child));
    if (descendants.childElementCount) item.append(descendants);
    list.append(item);
  }

  const list = element('ul', '', 'evolutions');
  appendFamily(list, record.chain);
  if (list.querySelectorAll('button').length === 1) {
    readout.append(element('p', 'No other evolutions in the original 151.', 'readout-message'));
  }
  readout.append(list);
}

function showReadoutStatus(record, failed, loading, error) {
  const message = element('p', failed ? error : loading, 'readout-message');
  if (failed) message.setAttribute('role', 'alert');
  readout.append(message);
  if (failed) {
    const button = element('button', 'Retry');
    button.type = 'button';
    const actions = element('div', '', 'versions');
    button.addEventListener('click', () => openPokemon(record.id));
    actions.append(button);
    readout.append(actions);
  }
}

const panels = { entry: renderEntry, stats: renderStats, evolution: renderEvolutions };

function renderReadout(record, tab) {
  if (selection !== record || (tab && activeTab !== tab)) return;
  readout.replaceChildren();
  readout.scrollTop = 0;
  panels[activeTab](record);
}

function selectTab(button) {
  activeTab = button.id.slice(4);
  for (const tab of tabs) {
    tab.setAttribute('aria-selected', tab === button);
    tab.tabIndex = tab === button ? 0 : -1;
  }
  readout.setAttribute('aria-labelledby', button.id);
  renderReadout(selection);
}

async function loadPokemon(record) {
  try {
    record.pokemon = await getPokemon(record.id);
  } catch {
    record.pokemonError = true;
    if (selection === record) setScreen('error', 'OFFLINE', 'Could not reach PokéAPI.');
    renderReadout(record, 'stats');
    return;
  }
  warmCatalog();
  if (selection === record) renderPortrait(record);
  renderReadout(record, 'stats');
}

async function loadSpecies(record) {
  try {
    record.species = await getJSON(`${api}/pokemon-species/${record.id}/`);
  } catch {
    record.speciesError = true;
    renderReadout(record, 'entry');
    renderReadout(record, 'evolution');
    return;
  }
  const englishName = record.species.names?.find(({ language }) => language.name === 'en')?.name;
  if (englishName) {
    rows.get(record.id).name.textContent = englishName;
    if (selection === record && record.pokemon) {
      query('#pokemon-name').textContent = englishName;
      if (sprite.hasAttribute('src')) sprite.alt = `${englishName} Emerald sprite`;
    }
  }
  renderReadout(record, 'entry');
  try {
    const url = record.species.evolution_chain?.url;
    if (!url) {
      record.chainError = true;
    } else {
      record.chain = (await getJSON(url)).chain;
    }
  } catch {
    record.chainError = true;
  }
  renderReadout(record, 'evolution');
}

function openPokemon(id) {
  if (id < first || id > last || !Number.isInteger(id)) return;
  if (selection) rows.get(selection.id).button.removeAttribute('aria-current');
  const record = { id };
  selection = record;
  const { button } = rows.get(id);
  button.setAttribute('aria-current', 'true');

  // Keep the current record in view without moving the page itself.
  const top = button.parentElement.offsetTop - index.offsetTop - index.clientTop;
  const bottom = top + button.offsetHeight;
  if (top < index.scrollTop) index.scrollTop = top;
  if (bottom > index.scrollTop + index.clientHeight) index.scrollTop = bottom - index.clientHeight;

  query('#screen-number').textContent = `NO. ${number(id)}`;
  query('#position').textContent = number(id);
  previous.disabled = id === first;
  next.disabled = id === last;
  query('#identity').hidden = true;
  sprite.onload = null;
  sprite.onerror = null;
  sprite.hidden = true;
  sprite.classList.remove('arrive');
  sprite.removeAttribute('src');
  setScreen('loading', 'CONNECTING', 'Connecting to PokéAPI…');
  renderReadout(record);
  void loadPokemon(record);
  void loadSpecies(record);
}

function clearSearchError() {
  input.removeAttribute('aria-invalid');
  searchError.hidden = true;
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  const value = input.value.trim();
  const id = Number(value);
  if (!/^\d+$/.test(value) || id < first || id > last) {
    input.setAttribute('aria-invalid', 'true');
    searchError.hidden = false;
    input.focus();
    return;
  }
  clearSearchError();
  input.value = number(id);
  openPokemon(id);
});
input.addEventListener('input', clearSearchError);

index.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-id]');
  if (button) openPokemon(Number(button.dataset.id));
});
previous.addEventListener('click', () => openPokemon(selection.id - 1));
next.addEventListener('click', () => openPokemon(selection.id + 1));
retry.addEventListener('click', () => openPokemon(selection.id));

for (const tab of tabs) tab.addEventListener('click', () => selectTab(tab));
query('.tabs').addEventListener('keydown', (event) => {
  const current = tabs.indexOf(event.target);
  if (current === -1 || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const targets = {
    ArrowLeft: (current + tabs.length - 1) % tabs.length,
    ArrowRight: (current + 1) % tabs.length,
    Home: 0,
    End: tabs.length - 1,
  };
  const button = tabs[targets[event.key]];
  selectTab(button);
  button.focus();
});

document.addEventListener('keydown', (event) => {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.target.closest?.('input, [role="tablist"], #readout')) return;
  const direction = { ArrowUp: -1, ArrowDown: 1 }[event.key];
  if (!direction) return;
  event.preventDefault();
  const id = selection.id + direction;
  if (id < first || id > last) return;
  const focused = index.contains(document.activeElement);
  openPokemon(id);
  if (focused) rows.get(id).button.focus({ preventScroll: true });
});

buildIndex();
openPokemon(first);
