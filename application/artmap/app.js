import { museums } from "./catalogue.js";
import { createMap } from "./map.js";
import { loadImages } from "./images.js";

const get = id => document.getElementById(id);
const place = museum => `${museum.city}, ${museum.country}`;
const entries = museums.flatMap(museum => museum.works.map(work => ({ museum, work })));
const panel = get("museum-panel");
const dialog = get("artwork");
const map = createMap(museums, museum => showMuseum(museum, true));
let currentWork;
let navigation = 0;
let records = new Map();
let loading = false;
let failure = false;
const brokenImages = new Set();

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function button(text, action, className) {
  const node = element("button", text, className);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function arrow() {
  const node = element("span", "↗", "arrow");
  node.setAttribute("aria-hidden", "true");
  return node;
}

function museumDirectory(restoreFocus) {
  panel.replaceChildren(
    element("p", `${museums.length} museums · ${entries.length} artworks`, "eyebrow"),
    element("h2", "The museums"),
  );
  const list = element("ul", undefined, "side-list");
  museums.forEach((museum, index) => {
    const row = element("li");
    const link = button("", () => showMuseum(museum, false));
    const number = element("span", index + 1, "number");
    number.setAttribute("aria-hidden", "true");
    const info = element("span");
    info.append(element("strong", museum.name), element("small", place(museum)));
    link.append(number, info, arrow());
    row.append(link);
    list.append(row);
    if (museum === restoreFocus) requestAnimationFrame(() => link.focus());
  });
  panel.append(list);
}
museumDirectory();

function showMuseum(museum, reveal) {
  navigation++;
  map.select(museum);
  panel.replaceChildren(
    button("← All museums", () => museumDirectory(museum), "back"),
    element("h2", museum.name),
    element("p", place(museum), "panel-location"),
    element("h3", "Art stored here"),
  );
  const list = element("ul", undefined, "side-list");
  for (const work of museum.works) {
    const row = element("li");
    const link = button("", () => openArtwork({ museum, work }, false));
    const info = element("span");
    info.style.gridColumn = "span 2";
    info.append(element("strong", work.title), element("small", work.artist));
    link.append(info, arrow());
    row.append(link);
    list.append(row);
  }
  panel.append(list);
  if (reveal) revealMuseum();
}

function revealMuseum() {
  if (matchMedia("(max-width: 670px)").matches) {
    panel.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "nearest" });
  }
}

function retryButton() {
  return button("Retry", refreshImages, "retry");
}

function paintArtwork() {
  if (!dialog.open || !currentWork) return;
  const work = currentWork.work;
  const record = records.get(work.article);
  const visual = get("art-visual");
  const credit = get("art-credit");
  if (record && !brokenImages.has(work.article)) {
    if (visual.querySelector("img")?.src !== record.thumbnail) {
      const image = element("img");
      image.alt = work.title;
      image.addEventListener("error", () => {
        if (!visual.contains(image)) return;
        brokenImages.add(work.article);
        paintArtwork();
      });
      image.src = record.thumbnail;
      visual.replaceChildren(image);
    }
  } else {
    const waiting = loading && !brokenImages.has(work.article);
    const message = element("div", undefined, "visual-message");
    message.setAttribute("role", "status");
    message.append(element("p", waiting ? "Loading artwork image…" : "This artwork image could not be loaded."));
    if (!waiting) message.append(retryButton());
    visual.replaceChildren(message);
  }

  credit.replaceChildren();
  if (record?.source && record.licence) {
    const sourceLink = element("a", "Image source ↗");
    sourceLink.href = record.source;
    sourceLink.target = "_blank";
    sourceLink.rel = "noopener noreferrer";
    credit.append(element("p", `Licence: ${record.licence}`), sourceLink);
  } else if (record) {
    credit.append(element("div", loading ? "Loading image credits…" : "Image licence and source could not be loaded."));
    if (!loading) credit.append(retryButton());
  }
}

function updateImageStatus() {
  const status = get("image-status");
  status.hidden = !failure;
  status.replaceChildren();
  if (failure) status.append("Wikipedia images or credits could not be loaded. ", retryButton());
  paintArtwork();
}

async function refreshImages() {
  if (loading) return;
  loading = true;
  failure = false;
  brokenImages.clear();
  updateImageStatus();
  try {
    records = await loadImages(entries.map(({ work }) => work.article), thumbnails => {
      records = thumbnails;
      paintArtwork();
    });
    failure = !records.size;
  } catch {
    failure = true;
  } finally {
    loading = false;
    updateImageStatus();
  }
}

async function openArtwork(entry, fly) {
  if (fly) showMuseum(entry.museum, false);
  const target = ++navigation;
  if (fly) await map.flyTo(entry.museum);
  if (target !== navigation) return;
  currentWork = entry;
  get("art-title").textContent = entry.work.title;
  get("art-byline").textContent = entry.work.artist;
  get("art-year").textContent = entry.work.year;
  get("art-museum").textContent = entry.museum.name;
  get("art-location").textContent = place(entry.museum);
  dialog.showModal();
  paintArtwork();
}
get("close-art").addEventListener("click", () => dialog.close());
dialog.addEventListener("click", event => {
  if (event.target !== dialog) return;
  const bounds = dialog.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
});
get("surprise").addEventListener("click", () => {
  const options = entries.filter(entry => entry !== currentWork);
  openArtwork(options[Math.floor(Math.random() * options.length)], true);
});
refreshImages();

const search = get("search");
const results = get("results");
const status = get("search-status");
const fold = value => value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const searchIndex = [
  ...museums.map(museum => ({ museum, keywords: fold(`${museum.name} ${place(museum)}`) })),
  ...entries.map(({ museum, work }) => ({
    museum, work, keywords: fold(`${work.title} ${work.artist}`),
  })),
];
let matching = [];
let active = -1;

function closeSearch() {
  results.hidden = true;
  search.setAttribute("aria-expanded", "false");
  search.removeAttribute("aria-activedescendant");
  active = -1;
}

function selectResult(entry) {
  search.value = "";
  closeSearch();
  if (entry.work) {
    openArtwork(entry, true);
  } else {
    showMuseum(entry.museum, false);
    const target = navigation;
    map.flyTo(entry.museum).then(() => {
      if (target === navigation) revealMuseum();
    });
  }
}

function renderSearch() {
  const query = fold(search.value.trim());
  if (!query) {
    closeSearch();
    status.textContent = "";
    return;
  }
  const terms = query.split(/\s+/);
  matching = searchIndex.filter(({ keywords }) => terms.every(term => keywords.includes(term)));
  active = -1;
  search.removeAttribute("aria-activedescendant");
  results.replaceChildren();
  matching.forEach((entry, index) => {
    const result = element("li", entry.work?.title ?? entry.museum.name);
    result.id = `result-${index}`;
    result.setAttribute("role", "option");
    result.setAttribute("aria-selected", "false");
    result.append(element("small", entry.work ? `${entry.work.artist} · ${entry.museum.name}` : place(entry.museum)));
    result.addEventListener("click", () => selectResult(entry));
    results.append(result);
  });
  if (!matching.length) results.append(element("li", "No matches"));
  status.textContent = matching.length ? `${matching.length} search results` : "No matches";
  results.hidden = false;
  search.setAttribute("aria-expanded", "true");
}
search.addEventListener("input", renderSearch);
search.addEventListener("focus", renderSearch);
search.addEventListener("keydown", event => {
  if (event.key === "Escape") closeSearch();
  if (results.hidden || !matching.length) return;
  if (event.key === "Enter") {
    event.preventDefault();
    selectResult(matching[Math.max(0, active)]);
  }
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    if (active >= 0) results.children[active].setAttribute("aria-selected", "false");
    const direction = event.key === "ArrowDown" ? 1 : -1;
    active = active === -1 && direction === -1 ? matching.length - 1 : (active + direction + matching.length) % matching.length;
    const option = results.children[active];
    option.setAttribute("aria-selected", "true");
    search.setAttribute("aria-activedescendant", option.id);
    option.scrollIntoView({ block: "nearest" });
  }
});
document.addEventListener("pointerdown", event => {
  if (!event.target.closest(".search")) closeSearch();
});
document.addEventListener("focusin", event => {
  if (!event.target.closest(".search")) closeSearch();
});
