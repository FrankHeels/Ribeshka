// Run: node --test tests/js/delivery-map.test.cjs
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { resolve } = require("node:path");
const { gunzipSync } = require("node:zlib");
const { test } = require("node:test");

const directory = JSON.parse(gunzipSync(readFileSync(resolve(__dirname, "../../static/data/delivery-addresses.json.gzip"))));

const { zones } = directory;

test("nested fills exclude the inner zone and preserve lower tariffs on the edges", async () => {
  const { zoneAt, zoneBounds, zoneRings } = await import("../../static/js/delivery-zones.js");
  assert.deepEqual(zones.map(zone => zone.id), ["kaliningrad", "suburbs", "region"]);
  const [[west, south], [east, north]] = zoneBounds(zones);
  for (const [i, zone] of zones.entries()) {
    assert.deepEqual(zone.ring.at(-1), zone.ring[0]);
    const snapshot = structuredClone(zones);
    const rings = zoneRings(zones, i);
    assert.deepEqual(rings[0], zone.ring);
    assert.equal(rings.length, i === 0 ? 1 : 2);
    if (i) assert.deepEqual(rings[1], [...zones[i - 1].ring].reverse());
    assert.deepEqual(zones, snapshot);
    assert.equal(zoneAt(zones, zone.label), zone);
    const [[ax, ay], [bx, by]] = zone.ring;
    assert.equal(zoneAt(zones, [(ax + bx) / 2, (ay + by) / 2]), zone);
    for (const [lon, lat] of zone.ring) {
      assert.ok(lon >= west && lon <= east && lat >= south && lat <= north);
      assert.equal(zoneAt(zones, [lon, lat])?.id, zone.id);
    }
  }
  for (const point of [[20.18, 54.64], [20.05, 54.59], [21.22, 54.69], [20.95, 55.06]]) {
    assert.equal(zoneAt(zones, point), null, String(point));
  }
});

test("all 24 settlement links select the same tariff and point as the address directory", async () => {
  const { zoneAt } = await import("../../static/js/delivery-zones.js");
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  const expected = {
    kaliningrad: ["Калининград", "Орловка", "Дорожный", "Гурьевск", "Родники"],
    suburbs: ["Храброво", "Матросово", "Петрово", "Холмогоровка", "Константиновка", "Комсомольск", "Луговое", "Лесное", "Шоссейное"],
    region: ["Светлый", "Балтийск", "Приморск", "Янтарный", "Светлогорск", "Пионерский", "Зеленоградск", "Полесск", "Гвардейск", "Ладушкин"],
  };
  for (const { id, landmarks } of zones) {
    assert.deepEqual(landmarks.map(([name]) => name), expected[id]);
    for (const [name, x, y] of landmarks) {
      assert.equal(zoneAt(zones, [x, y])?.id, id, name);
      assert.ok(findAddresses(directory, name).some(row => row.coordinates[0] === x && row.coordinates[1] === y), name);
    }
  }
  const homonyms = findAddresses(directory, "пос. Родники");
  assert.equal(new Set(homonyms.map(row => row.label)).size, 3);
  assert.deepEqual(homonyms.map(row => zoneAt(zones, row.coordinates)?.id ?? null).sort(), ["kaliningrad", null, "region"]);
});

test("the western route through Svetly and Primorsk stays in the outer tariff", async () => {
  const { zoneAt } = await import("../../static/js/delivery-zones.js");
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  for (const name of [
    "Взморье", "Волочаевское", "Ижевское", "Боброво", "Кремнёво", "Подорожное", "Прохладное",
    "Кострово", "Дорожное", "Серегино", "Крыловка", "Черёмухино", "Приморск", "Лунино", "Береговое",
  ]) {
    // Дорожное and Лунино also have namesakes east of the route.
    const western = findAddresses(directory, name).filter(row => row.coordinates[0] < 20.3);
    assert.equal(western.length, 1, name);
    assert.equal(zoneAt(zones, western[0].coordinates)?.id, "region", name);
  }
});

test("the Baltiysk tariff stops at the strait even for postal addresses in the same city", async () => {
  const { zoneAt } = await import("../../static/js/delivery-zones.js");
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  for (const [street, expected] of [
    ["Морской бульвар, 3", "region"],
    ["Нижнее шоссе, 17", "region"],
    ["Морская набережная, 17", null],
    ["Школьная, 2", null],
    ["Рыбачья, 41", null],
  ]) {
    const matches = findAddresses(directory, `Балтийск, ${street}`);
    assert.equal(matches.length, 1, street);
    assert.equal(zoneAt(zones, matches[0].coordinates)?.id ?? null, expected, street);
  }
});

test("a chosen locality or address can be searched again with its location hint", async () => {
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  for (const query of ["Родники", "Родники, Бархатная улица, 2"]) {
    const rows = findAddresses(directory, query);
    assert.ok(rows.length, query);
    for (const row of rows) assert.deepEqual(findAddresses(directory, row.label), [row]);
  }
});

test("street forms, house letters, city and street numbers match actual addresses", async () => {
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  const { zoneAt } = await import("../../static/js/delivery-zones.js");
  for (const [query, expected] of [
    ["  г. Калининград, пл. Победы, д. 1  ", "kaliningrad"],
    ["Ленинский пр-т 10", "kaliningrad"],
    ["Ленинский пр-т 10, г. Калининград", "kaliningrad"],
    ["Калининград, ул. А. Невского, 1", "kaliningrad"],
    ["Гурьевск, Каштановая, д. 1 Б", "kaliningrad"],
    ["Калининград, 9 Апреля, 2", "kaliningrad"],
    ["Калининград, ул. Горького 150", "kaliningrad"],
    ["Гурьевск, Каштановая, 1б", "kaliningrad"],
    ["Храброво, Гвардейская, 1", "suburbs"],
    ["Петрово, Красная, 1", "suburbs"],
    ["Шоссейное, Вишнёвая, 1", "suburbs"],
    ["пос. Взморье, Березовая, 1", "region"],
    ["Волочаевское, Кооперативная, 1", "region"],
    ["Ижевское, Балтийская ул., 1", "region"],
    ["Кремнево д. 116", "region"],
    ["Кострово, Советская, 1", "region"],
    ["г. Приморск, Железнодорожная, 10", "region"],
    ["Лунино 1", "region"],
    ["Светлый, Коммунистическая, 1", "region"],
    ["Балтийск, Артиллерийская, 1", "region"],
    ["Калининградская, 1, Балтийск", "region"],
    ["Зеленоградск, 1-я Фабричная, 1", "region"],
    ["Светлогорск, Аптечная, 1", "region"],
    ["Гвардейск, Вокзальная, 1", "region"],
    ["Ладушкин, Жемчужная, 1", "region"],
    ["Полесск, Вокзальная, 1", "region"],
    ["Мамоново", null],
    ["Черняховск", null],
  ]) {
    const matches = findAddresses(directory, query);
    assert.equal(matches.length, 1, query);
    assert.equal(zoneAt(zones, matches[0].coordinates)?.id ?? null, expected, query);
  }
});

test("ambiguous addresses offer choices, invalid houses never default to a street or another number", async () => {
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  const sameStreet = findAddresses(directory, "Калининградская 1");
  assert.ok(sameStreet.some(item => item.label.startsWith("Светлый,")));
  assert.ok(sameStreet.some(item => item.label.startsWith("Балтийск,")));
  const options = findAddresses(directory, "Калининград Победы 1");
  assert.ok(options.some(item => item.label.includes("площадь Победы, 1")));
  assert.ok(options.some(item => item.label.includes("проспект Победы, 1")));
  assert.equal(new Set(options.map(item => item.label)).size, options.length);
  for (const text of ["", "ул.", "1", "Калининград 10", "Ленинский проспект 998877", "Гурьевск Каштановая 1Я", "НетТакогоАдреса"]) {
    assert.deepEqual(findAddresses(directory, text), [], text);
  }
});

test("numbered queries keep all matches even when one is a named landmark", async () => {
  const { findAddresses } = await import("../../static/js/delivery-search.js");
  const landmarks = [...directory.landmarks, ["Каштановая, 1Б", 20.608287, 54.764501]];
  const matches = findAddresses({ ...directory, landmarks }, "Каштановая, 1Б");
  assert.ok(matches.length > 1);
  assert.ok(matches.some(item => item.label.startsWith("Гурьевск,")));
  const homonyms = findAddresses(directory, "Невское");
  assert.equal(new Set(homonyms.map(item => item.label)).size, homonyms.length);
  const island = { label: "Остров Канта", coordinates: [20.51149, 54.70644] };
  assert.deepEqual(findAddresses(directory, "остров канта"), [island]);
});

test("directory works with raw gzip and browser-decoded JSON", async () => {
  const { loadDirectory } = await import("../../static/js/delivery-search.js");
  const bytes = readFileSync(resolve(__dirname, "../../static/data/delivery-addresses.json.gzip"));
  for (const body of [bytes, gunzipSync(bytes)]) {
    const file = URL.createObjectURL(new Blob([body]));
    try {
      const loaded = await loadDirectory(file);
      assert.equal(loaded.streets.length, directory.streets.length);
      assert.deepEqual(loaded.places, directory.places);
    } finally {
      URL.revokeObjectURL(file);
    }
  }
});
