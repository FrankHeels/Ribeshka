// The same public file serves all queries. Never put the input in a request.
export async function loadDirectory(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(15000) });
  if (!response.ok) throw new Error("Address directory unavailable");
  // Handle the original gzip archive and any transparent HTTP decoding.
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Response(stream).json();
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}

const abbreviations = new Map([
  ["ул", "улица"], ["пр-т", "проспект"], ["просп", "проспект"], ["пр", "проспект"],
  ["пл", "площадь"], ["пер", "переулок"], ["наб", "набережная"], ["б-р", "бульвар"],
  ["ш", "шоссе"], ["пр-д", "проезд"],
]);
const ignore = new Set(["г", "город", "пос", "поселок", "п", "д", "дом", "россия"]);
const streetTypes = new Set(abbreviations.values());

function words(text) {
  return text.toLowerCase().replaceAll("ё", "е")
    .replace(/калининградская\s+(?:область|обл)/gu, "")
    .replace(/(^|[\s,])[а-я]\.(?=\s*[а-я])/gu, "$1")
    .replace(/(\d+)-го(?=\s)/g, "$1")
    .replace(/(\d[а-я]?)\s*(?:корпус|корп|к)\.?\s*(\d+)/gu, "$1к$2")
    .replace(/(\d)\s+([а-я])$/u, "$1$2")
    .split(/[^а-яa-z0-9/-]+/u)
    .filter(part => part && !ignore.has(part))
    .map(part => abbreviations.get(part) || part);
}

export function findAddresses(directory, text) {
  // The chosen label stays in the input. Preserve its locality on resubmission.
  const hint = text.match(/\(ориентир — [^()]+\)/iu)?.[0];
  if (!hint) return search(directory, words(text));
  const matches = search(directory, words(text.replace(hint, "")));
  return matches.filter(row => row.label.toLowerCase().includes(hint.toLowerCase()));
}

function search(directory, tokens) {
  if (!tokens.length) return [];
  const query = tokens.join(" ");
  const places = directory.places.filter(([name]) => words(name).join(" ") === query);
  if (places.length) {
    return places.map(([name, coordinates]) => {
      const label = places.length === 1 ? name : `${name} (ориентир — ${nearestPlace(directory.places, name, coordinates)})`;
      return { label, coordinates, approximate: true };
    });
  }

  // Both "Калининград, Мира, 1" and "Мира, 1, Калининград" are common.
  const numberIndex = tokens.findLastIndex(token => /^\d/.test(token));
  const suffix = tokens.slice(numberIndex + 1).join(" ");
  const hasNumber = numberIndex >= 0 && (!suffix || directory.places.some(([name]) => words(name).join(" ") === suffix));
  const number = hasNumber ? tokens.splice(numberIndex, 1)[0].toUpperCase() : null;
  if (!number) {
    const poi = directory.landmarks.find(([name]) => words(name).join(" ") === query);
    if (poi) return [{ label: poi[0], coordinates: poi.slice(1) }];
  }
  const names = tokens.filter(token => !streetTypes.has(token));
  if (!names.length) return [];

  const results = [];
  const priorityOrder = directory.zones.flatMap(zone => zone.landmarks.map(([name]) => name));
  for (const [town, street, houses, center] of directory.streets) {
    // Some small settlements number houses without street names.
    const streetWords = words(street);
    const noStreet = street === "Нет улицы";
    if (!noStreet && !names.some(token => streetWords.includes(token))) continue;
    const townWords = words(town);
    const address = noStreet ? townWords : [...townWords, ...streetWords];
    if (!tokens.every(token => address.includes(token))) continue;

    let coordinates;
    if (number) {
      // Only a matching house is a valid result for a numbered query.
      const key = Object.keys(houses).find(n => n.replaceAll(" ", "") === number);
      if (!key) continue;
      coordinates = houses[key];
    } else {
      const points = Object.values(houses);
      coordinates = points[Math.floor(points.length / 2)];
    }
    const namedStreet = !noStreet && streetWords.join(" ") !== townWords.join(" ");
    const locality = center ? `${town} (ориентир — ${nearestPlace(directory.places, town, center)})` : town;
    const label = [locality, namedStreet && street, number].filter(Boolean).join(", ");
    const rank = priorityOrder.indexOf(town);
    const priority = rank < 0 ? priorityOrder.length : rank;
    results.push({ label, coordinates, priority, approximate: !number });
  }
  return results.sort((a, b) => a.priority - b.priority || a.label.localeCompare(b.label, "ru"));
}

function nearestPlace(places, name, [lon, lat]) {
  // Distinguish identically named settlements without inferring any house locations.
  const distance = ([, [x, y]]) => ((x - lon) * Math.cos(lat * Math.PI / 180)) ** 2 + (y - lat) ** 2;
  return places.filter(([other]) => other !== name).sort((a, b) => distance(a) - distance(b))[0][0];
}
