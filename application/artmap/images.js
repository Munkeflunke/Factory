const endpoint = "https://en.wikipedia.org/w/api.php";

async function query(properties) {
  const params = new URLSearchParams({
    action: "query", format: "json", formatversion: "2", origin: "*", ...properties,
  });
  const response = await fetch(`${endpoint}?${params}`, { signal: AbortSignal.timeout(12000) });
  if (!response.ok) throw new Error("Wikipedia request failed");
  const data = await response.json();
  if (!Array.isArray(data.query?.pages)) throw new Error("Wikipedia returned no pages");
  return data.query;
}

const fileKey = name => name.replaceAll("_", " ").normalize("NFC");

export async function loadImages(articles, showThumbnails) {
  const images = await query({
    redirects: "1", prop: "pageimages", piprop: "name|thumbnail", pithumbsize: "1000", pilimit: "50",
    titles: articles.join("|"),
  });
  const aliases = new Map([...(images.normalized ?? []), ...(images.redirects ?? [])].map(({ from, to }) => [from, to]));
  const pages = new Map(images.pages.map(page => [page.title, page]));
  const records = new Map();
  const files = new Set();
  for (const article of articles) {
    let title = article;
    const visited = new Set();
    while (aliases.has(title) && !visited.has(title)) {
      visited.add(title);
      title = aliases.get(title);
    }
    const page = pages.get(title);
    if (page?.thumbnail?.source && page.pageimage) {
      const file = `File:${page.pageimage}`;
      records.set(article, { thumbnail: page.thumbnail.source, file });
      files.add(file);
    }
  }
  showThumbnails(records);
  if (!files.size) return records;
  const metadata = await query({
    prop: "imageinfo", iiprop: "url|extmetadata", iiextmetadatafilter: "LicenseShortName",
    titles: [...files].join("|"),
  });
  const credits = new Map(metadata.pages.map(page => [fileKey(page.title), page.imageinfo?.[0]]));
  return new Map([...records].map(([article, record]) => {
    const credit = credits.get(fileKey(record.file));
    return [article, {
      ...record, source: credit?.descriptionurl, licence: credit?.extmetadata?.LicenseShortName?.value,
    }];
  }));
}
