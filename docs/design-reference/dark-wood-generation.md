# Генерация фонов тёмного дерева

Фоны созданы 27.09.2026 встроенным `image_gen`: оригинальные текстуры без изображений конкурентов, брендов, еды или товарных обещаний. Исходные PNG хранятся рядом с production WebP; изменено только кодирование. Размер обоих файлов — 1536 × 1024, качество исходных WebP — 86.

| Вариант | Файл сайта | Исходник |
|---|---|---|
| Дымчатый орех | `static/img/backgrounds/smoked-walnut.webp` | `static/img/backgrounds/smoked-walnut-source.png` |
| Тёплый дуб | `static/img/backgrounds/roasted-oak.webp` | `static/img/backgrounds/roasted-oak-source.png` |

Для фона страницы используется облегчённый вариант дымчатого ореха с теми же размерами.
Сборка из корня проекта —
`cwebp -m 6 -q 57 -metadata icc static/img/backgrounds/smoked-walnut-source.png -o static/img/backgrounds/smoked-walnut.webp`.
PNG-исходник сохраняется. Копия с качеством 86 доступна в истории Git.

## Промпт 1 — smoked walnut

Generate a premium photorealistic material background for a luxury seafood website. LANDSCAPE 3:2 composition, texture ONLY, straight orthographic overhead view of very dark antique smoked walnut timber planks running horizontally. Rich espresso brown, deep black-brown recesses, subtle warm caramel highlights showing exquisite organic wood grain, gently worn natural matte finish. Beautiful tactile dense grain and discreet knots, broad boards, no heavy rustic cracks. Cinematic soft grazing light evenly over the surface, dark corners with subtle falloff, centre only slightly lighter, overall stays dark enough for ivory typography. Sharp detailed wood texture, sophisticated old fine restaurant table, lush and real rather than black flat noise. No food, no objects, no utensils, no lettering, no logos, no frame, no mockup, no UI, no decorative pattern. Full bleed texture fills entire frame.

## Промпт 2 — roasted oak

Generate a second premium photorealistic material background for a luxury seafood website. LANDSCAPE 3:2 composition, texture ONLY, straight overhead view of deep roasted oak / walnut timber with horizontal wide planks. Distinct but subtle reddish tobacco-brown grain, black espresso shadows, warm amber veins in the grain, refined antique gastronomic table finish, natural matte. Low-key cinematic side illumination, sensual tactile dimensional grain, full bleed across entire frame, harmonious dark backdrop suitable for pale cream heading text. A little warmer than smoked walnut but still dark, no overbright centre. No food, no products, no objects, no props, no ropes, no utensils, no lettering, no logos, no frame, no mockup, no UI. High-quality realistic natural wood photograph.

При перегенерации сохраняйте полный промпт и исходник PNG вместе с новым production-файлом. После замены проверяйте читаемость текста и обрезку на широком и мобильном экранах.
