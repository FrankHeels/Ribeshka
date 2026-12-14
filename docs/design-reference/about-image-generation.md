# Тематическое изображение страницы «О компании»

Создано 26.10.2026 встроенным инструментом `image_gen` (навык imagegen).
Изображение — тематический натюрморт, а не документальная фотография продукции,
производства или помещений компании. Используется в `templates/content/about.html`
и общем верхнем фотоблоке `templates/partials/hero-photo.html`.

- Публичный ассет: `static/img/about/seafood-table.webp` (1536 × 1024).
- PNG-оригинал сессии генерации: `/Users/frankheels/.codex/generated_images/01a17553-f140-7530-be36-15bdb6f5d357/exec-12f6c615-b634-4229-ac55-751be4e9c4db.png`; вне репозитория, доступность зависит от окружения.
- Экспорт: Pillow, WebP quality=86, method=6; размер 354 094 байта.
- Все уменьшенные варианты собраны из того же PNG без кадрирования.
  На экранах до 480 CSS-пикселей включительно `partials/hero-photo.html`
  ограничивает затемнённый фон вариантами 672 и 828 px при любом DPR.
  Для остальных экранов и обычных иллюстраций доступны все размеры.

| Размер WebP | Байт |
|---|---:|
| 672 × 448 | 62 660 |
| 828 × 552 | 69 574 |
| 960 × 640 | 112 736 |
| 1200 × 800 | 158 784 |
| 1320 × 880 | 181 550 |

Для пересборки из корня проекта укажите путь к исходному PNG в переменной `PNG`.

```sh
for WIDTH in 672 960 1200 1320; do
  cwebp -m 6 -q 80 -metadata icc -resize "$WIDTH" 0 "$PNG" -o "static/img/about/seafood-table-$WIDTH.webp"
done
cwebp -m 6 -q 72 -metadata icc -resize 828 0 "$PNG" -o static/img/about/seafood-table-828.webp
```

## Полный промпт

```text
Use case: photorealistic-natural. Asset type: thematic editorial image for the About page of Калининградская рыбёшка, a Kaliningrad fish retailer. Create a warm appetizing premium food photograph, landscape 1536x1024, overhead three-quarter view of a modest wooden serving board with naturally golden smoked mackerel (one whole fish and a few neat cuts), several slices of lightly salted salmon with fresh dill and a lemon wedge, on a dark walnut table with a subtle natural linen cloth. Authentic natural fish skin texture and edible food styling, no exaggerated shine, soft warm window light, restrained cream and brass highlights that fit a dark wooden website. Subject central and crop-safe for a 3:2 image. This is a generic thematic still life, not a depiction of a real company's production or premises. No people, no text, no letters, no logo, no watermark, no packaging. Render photographic detail, not an illustration.
```
