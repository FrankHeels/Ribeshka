"""Indicative delivery prices, independent of checkout and of the open geodata."""
import json
from pathlib import Path


PRICES = {"kaliningrad": 300, "suburbs": 500, "region": 700}
GEODATA = json.loads(Path(__file__).with_name("delivery-geodata.json").read_text(encoding="utf-8"))
DELIVERY_LEGEND = tuple({**zone, "price": PRICES[zone["id"]]} for zone in GEODATA["zones"])
