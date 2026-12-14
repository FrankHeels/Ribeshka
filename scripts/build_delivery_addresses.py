# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.4.0", "shapely==2.2.0"]
# ///
"""Build the on-demand, browser-only address directory from Geofabrik's Kaliningrad extract.

Run with uv run scripts/build_delivery_addresses.py path/to/kaliningrad.osm.pbf.
The output is a separate ODbL database. See docs/frontend/delivery-map.md.
"""
import gzip
import json
from collections import defaultdict
from pathlib import Path
from sys import argv

import osmium
from shapely import Point, STRtree, from_wkb

from delivery_regions import build_zones


ROOT = Path(__file__).resolve().parents[1]
# Use .gzip so static servers serve the file as an archive, without silently
# decoding it as Content-Encoding: gzip while leaving .gz in the download name.
OUTPUT = ROOT / "static/data/delivery-addresses.json.gzip"
MAP_DATA = ROOT / "content/delivery-geodata.json"
SETTLEMENTS = {"city", "town", "village", "hamlet"}


# Retain the original landmark searches as well as the new settlement buttons.
POINTS_OF_INTEREST = [
    ("Площадь Победы", 20.50089, 54.71981), ("Остров Канта", 20.51149, 54.70644),
    ("Зоопарк", 20.48765, 54.72278), ("Дворец культуры", 20.13044, 54.67358),
    ("Городская библиотека", 20.13695, 54.67563), ("Дом спорта", 20.14188, 54.67791),
    ("Балтийский маяк", 19.89333, 54.63881), ("Парк Головко", 19.89362, 54.65277),
    ("Вокзал Балтийск", 19.89602, 54.64473),
]


def nearby(lon, lat):
    # Include a margin beyond every tariff for out-of-zone lookups.
    return 19.80 <= lon <= 21.23 and 54.50 <= lat <= 55.02


def build(source):
    reader = osmium.FileProcessor(source).with_areas()
    factory = osmium.geom.WKBFactory()
    boundaries, houses, places = [], [], []
    for obj in reader:
        if not (obj.is_node() or obj.is_area()) or not obj.tags:
            continue
        place = obj.tags.get("place")
        name = obj.tags.get("name") if place in SETTLEMENTS else None
        number = obj.tags.get("addr:housenumber")
        street = obj.tags.get("addr:street") or obj.tags.get("addr:place")
        if not name and not (number and street):
            continue
        if obj.is_area():
            polygon = from_wkb(factory.create_multipolygon(obj))
            if name:
                boundaries.append((name, polygon))
            lon, lat = polygon.representative_point().coords[0]
        else:
            lon, lat = obj.location.lon, obj.location.lat
            if name and (nearby(lon, lat) or place in {"city", "town"}):
                places.append([name, [round(lon, 5), round(lat, 5)]])
        if number and street and nearby(lon, lat):
            houses.append((lon, lat, street.strip(), number, obj.tags.get("addr:city"), obj.is_area()))

    # Fall back to the actual settlement when the postal town is missing or
    # clearly inconsistent with the point (farther than 20 km, e.g. a distant resort).
    local_centers = defaultdict(list)
    for name, point in places:
        if nearby(*point):
            local_centers[name].append(tuple(point))
    tree = STRtree([polygon for _, polygon in boundaries])
    streets = defaultdict(dict)
    for lon, lat, street, numbers, city, is_building in houses:
        def distance_squared(center):
            return ((center[0] - lon) * 64.5) ** 2 + ((center[1] - lat) * 111.3) ** 2

        if city in local_centers and any(distance_squared(p) <= 20**2 for p in local_centers[city]):
            town = city
        else:
            matches = tree.query(Point(lon, lat), predicate="within")
            if not len(matches):
                continue
            town, _ = min((boundaries[i] for i in matches), key=lambda item: item[1].area)
        # Prefer an explicitly addressed building over a duplicate shop/entrance.
        priority = (town == city, is_building)
        # Keep identical street/house pairs in different settlements separate.
        centers = local_centers[town]
        center = min(centers, key=distance_squared) if len(centers) > 1 else ()
        houses_by_number = streets[town, street, center]
        for value in numbers.split(";"):
            number = value.strip().upper()
            if not number or (number in houses_by_number and houses_by_number[number][0] >= priority):
                continue
            houses_by_number[number] = (priority, [round(lon, 5), round(lat, 5)])

    return {
        "source": "© OpenStreetMap contributors https://www.openstreetmap.org/copyright",
        "license": "https://opendatacommons.org/licenses/odbl/1-0/",
        "timestamp": reader.header.get("osmosis_replication_timestamp"),
        "zones": build_zones(places),
        "landmarks": POINTS_OF_INTEREST,
        "places": sorted(places),
        "streets": [
            [town, street, {n: point for n, (_, point) in sorted(numbers.items())}, center or None]
            for (town, street, center), numbers in sorted(streets.items()) if numbers
        ],
    }


if __name__ == "__main__":
    data = build(argv[1])
    count = sum(len(row[2]) for row in data["streets"])
    print(data["timestamp"], count, "addresses,", len(data["places"]), "places")
    if not count or not data["places"]:
        raise SystemExit("Empty directory. Check the region of the input file.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    # The small subset embedded in the delivery page comes from the same
    # downloadable ODbL database. Only an address query needs the full street list.
    subset = {key: data[key] for key in ("source", "license", "timestamp", "zones")}
    MAP_DATA.write_text(json.dumps(subset, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    OUTPUT.write_bytes(gzip.compress(raw, mtime=0))
