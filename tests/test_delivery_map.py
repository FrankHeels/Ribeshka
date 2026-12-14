# Запуск этого файла: `.venv/bin/python manage.py test tests.test_delivery_map --settings=fishsite.settings_test --noinput`.
# Django test runner применяет миграции к отдельной БД `test_fishsite`, запускает тесты и удаляет её.
# `settings_test` использует изолированный PostgreSQL на 127.0.0.1:15432; обычная БД и её настройки не используются.
# Каждый метод наследует Django `TestCase`: запросы выполняются встроенным тестовым клиентом, а изменения БД откатываются.
# Ключ карты задаётся локально через `override_settings`; ответы проверяются по HTML и assertions, без браузера и внешнего API.
"""Delivery map configuration and progressive-enhancement contract."""
import gzip
import json
import re

from django.contrib.staticfiles import finders
from django.test import TestCase, override_settings

from content.models import ContentPage


class DeliveryMapTests(TestCase):
    # Без API-ключа страница доставки сохраняет резервное сообщение, ссылку на Карты и noscript-подсказку,
    # но не подключает JS карты и не выводит JSON-элемент с ключом.
    @override_settings(YANDEX_MAPS_API_KEY="")
    def test_missing_key_keeps_fallback_and_link_without_loading_api(self):
        response = self.client.get("/delivery/")
        self.assertContains(response, "Интерактивная карта сейчас недоступна")
        self.assertContains(response, "Открыть в Картах")
        self.assertContains(response, "Для интерактивной карты включите JavaScript")
        self.assertNotContains(response, "js/delivery-map.js")
        self.assertNotContains(response, 'id="yandex-maps-api-key"')
        self.assertNotContains(response, "data-map-search")

    @override_settings(YANDEX_MAPS_API_KEY="")
    def test_legend_names_prices_and_landmarks_survive_without_javascript(self):
        response = self.client.get("/delivery/")
        html = response.content.decode()
        self.assertEqual(re.findall(r'data-zone="([^"]+)"', html), ["kaliningrad", "suburbs", "region"])
        for key, name, price, count, examples in (
            ("kaliningrad", "Калининград", "300 ₽", 5, ("Орловка", "Гурьевск", "Родники")),
            ("suburbs", "Пригороды", "500 ₽", 9, ("Храброво", "Холмогоровка", "Шоссейное")),
            ("region", "Область", "700 ₽", 10, ("Светлый", "Балтийск", "Зеленоградск", "Полесск", "Ладушкин")),
        ):
            with self.subTest(zone=name):
                row = html.split(f'data-zone="{key}">', 1)[1].split("</li>", 1)[0]
                self.assertIn(f">{name}</strong>", row)
                self.assertIn(f">{price}</strong>", row)
                self.assertEqual(row.count("data-landmark="), count)
                for place in examples:
                    self.assertIn(f"disabled>{place}</button>", row)
        self.assertContains(response, "Границы зон показаны ориентировочно")

    @override_settings(YANDEX_MAPS_API_KEY="")
    def test_credit_license_and_download_are_available_without_map_or_scripts(self):
        html = self.client.get("/delivery/").content.decode()
        credit = html.split('class="delivery-map-credit">', 1)[1].split("</p>", 1)[0]
        self.assertIn('href="https://www.openstreetmap.org/copyright"', credit)
        self.assertIn("© участники OpenStreetMap", credit)
        self.assertIn('href="https://opendatacommons.org/licenses/odbl/1-0/"', credit)
        self.assertIn("ODbL 1.0", credit)
        self.assertIn('download="delivery-addresses.json.gz"', credit)
        self.assertIn("Скачать справочник адресов и зон", credit)
        self.assertLess(html.index('id="delivery-map"'), html.index(credit))
        self.assertLess(html.index(credit), html.index('class="delivery-prices"'))

    @override_settings(YANDEX_MAPS_API_KEY="test-key")
    def test_public_download_contains_all_geodata_used_by_the_map_without_prices(self):
        html = self.client.get("/delivery/").content.decode()
        filename = re.search(r'data-directory href="[^"]*/static/([^"?]+)', html).group(1)
        with gzip.open(finders.find(filename), "rt", encoding="utf-8") as archive:
            directory = json.load(archive)
        self.assertEqual(directory["license"], "https://opendatacommons.org/licenses/odbl/1-0/")
        self.assertIn("https://www.openstreetmap.org/copyright", directory["source"])
        self.assertTrue(directory["streets"])
        data = re.search(r'<script id="delivery-zones" type="application/json">(.*?)</script>', html).group(1)
        zones = json.loads(data)
        prices = {zone["name"]: zone.pop("price") for zone in zones}
        self.assertEqual(prices, {"Калининград": 300, "Пригороды": 500, "Область": 700})
        self.assertEqual(zones, directory["zones"])

    @override_settings(YANDEX_MAPS_API_KEY="test-key")
    def test_search_is_hidden_until_the_map_loads_and_does_not_submit_the_query(self):
        html = self.client.get("/delivery/").content.decode()
        self.assertRegex(html, r"<form [^>]*data-map-search[^>]*hidden")
        self.assertIn('for="delivery-map-address"', html)
        field = re.search(r'<input [^>]*id="delivery-map-address"[^>]*>', html).group()
        self.assertNotIn("name=", field)
        self.assertEqual(html.count("data-directory "), 1)
        self.assertIn('role="status" data-map-answer', html)
        self.assertEqual(len(re.findall(r'data-landmark="(?:19|20|21)\.\d+,54\.\d+"', html)), 24)

    # При заданном синтетическом ключе подключается JS карты, ключ безопасно сериализуется как JSON,
    # а его содержимое с закрывающим script-тегом и HTML не превращается в исполняемый script.
    @override_settings(YANDEX_MAPS_API_KEY='test-key</script><script>alert("x")</script>&')
    def test_browser_key_is_serialized_safely(self):
        response = self.client.get("/delivery/")
        self.assertContains(response, "js/delivery-map.js")
        html = response.content.decode()
        data = re.search(r'<script id="yandex-maps-api-key" type="application/json">(.*?)</script>', html).group(1)
        self.assertEqual(json.loads(data), 'test-key</script><script>alert("x")</script>&')
        self.assertNotIn('<script>alert("x")</script>', html)

    # На главной, страницах «О компании», политики, корзины и оптовой заявки (каждый путь — subTest)
    # ответ имеет статус 200 и не содержит синтетический ключ, JS карты или маркер блока карты.
    @override_settings(YANDEX_MAPS_API_KEY="synthetic-map-key")
    def test_other_pages_do_not_receive_map_or_key(self):
        for path in ("/", "/about/", "/privacy/", "/cart/", "/wholesale/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "synthetic-map-key")
                self.assertNotContains(response, "js/delivery-map.js")
                self.assertNotContains(response, "data-delivery-map")

    # Карта следует за единым редактируемым текстом страницы доставки.
    def test_map_follows_all_delivery_materials(self):
        page = ContentPage.objects.get(key=ContentPage.Key.DELIVERY)
        page.body = "Последний материал доставки"
        page.save(update_fields=["body"])
        html = self.client.get("/delivery/").content.decode()
        self.assertLess(html.index("Последний материал доставки"), html.index("data-delivery-map"))
