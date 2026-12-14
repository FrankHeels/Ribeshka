# Карта публичных страниц

Открывайте этот документ, чтобы найти владельца поведения страницы. UI-контракт и контекст шаблонов описаны в [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md); детали карт — в [`../frontend/delivery-map.md`](../frontend/delivery-map.md).

| Маршрут | Текущее поведение | Где менять требования |
|---|---|---|
| `/` | Главная: hero, открытые категории, подборка «Хиты продаж», информация о компании, шаги заявки, получение и контакты | [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md), `content.views.home`, `templates/home.html` |
| `/kak-vybrat-rybu/` | Как выбрать копчёную и вяленую рыбу. Ссылки на опубликованные примеры с ценами за кг | [Индексация](seo.md), `content.fish_guide`, `templates/content/fish-guide.html` |
| `/catalog/categories/<slug>/` | Открытая категория, до 12 товаров на странице. «Копчёная рыба» включает горячее и холодное копчение и ведёт на их отдельные страницы | `catalog.public_categories`, `catalog.views.category`, `templates/catalog/category.html` |
| `/catalog/products/<slug>/` | Карточка опубликованного товара и выбор желаемого веса | [`cart.md`](cart.md), `catalog.views.product`, `templates/catalog/product.html` |
| `/cart/` | Сессионная корзина и розничная форма заявки; страница закрыта для индексации и кэширования | [`cart.md`](cart.md), [`public-forms.md`](public-forms.md), [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md) |
| `/checkout/` | GET перенаправляет к форме в корзине; POST — совместимый путь отправки розничной заявки | [`public-forms.md`](public-forms.md), `orders.views.checkout` |
| `/wholesale/` | Условия сотрудничества, пояснение о личном ответе с прайс-листом и отдельная контактная форма | [`public-forms.md`](public-forms.md), [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md), `inquiries.views.wholesale` |
| `/about/` | Текст об ассортименте, качестве и сервисе, тематическое изображение, переходы в ассортимент и опт; редактируемый текст страницы сохраняется во вступлении | [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md), `content.views.about`, `templates/content/about.html` |
| `/delivery/` | Условия доставки и самовывоза, поиск адреса и выбор точки на карте, легенда с ориентирами и примерными ценами, скачивание справочника | [`../frontend/delivery-map.md`](../frontend/delivery-map.md), [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md) |
| `/contacts/` | Контактные данные и карта с текстовым запасным вариантом | [`../frontend/delivery-map.md`](../frontend/delivery-map.md), [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md) |
| `/privacy/`, `/personal-data-consent/`, `/personal-data-consent/revisions/<revision_id>/`, `/yandex-metrica-consent/` | Юридические тексты; архивный маршрут показывает выбранную редакцию согласия | [`../frontend/frontend-contract.md`](../frontend/frontend-contract.md), [`public-forms.md`](public-forms.md), [`../legal/personal-data-policy.md`](../legal/personal-data-policy.md), [`../legal/personal-data-consent.md`](../legal/personal-data-consent.md), [`../legal/yandex-metrica-consent.md`](../legal/yandex-metrica-consent.md) |
| `/checkout/success/<uuid>/`, `/wholesale/success/<uuid>/` | Общие страницы результата без номера или персональных данных; запрещены к индексации и кэшированию | [`public-forms.md`](public-forms.md), `orders.views.success`, `inquiries.views.success` |

Отдельной публичной страницы `/catalog/` нет. `templates/catalog/index.html` не привязан к маршруту и не подтверждает работающий сценарий. Список категорий и товаров формируется на маршрутах категорий и товаров.

В sitemap входят главная, советы по выбору рыбы, оптовая форма, about/delivery/contacts, категории с доступными товарами, «Копчёная рыба» при наличии товаров в любом из её разделов и опубликованные товары с фотографиями. Юридические страницы и страницы результата исключены. Маршруты и фильтры заданы в [`fishsite/urls.py`](../../fishsite/urls.py), [`catalog/urls.py`](../../catalog/urls.py), [`content/urls.py`](../../content/urls.py), [`orders/urls.py`](../../orders/urls.py), [`inquiries/urls.py`](../../inquiries/urls.py); состав sitemap — в [`content/views.py`](../../content/views.py).

`/robots.txt` доступен через GET/HEAD как UTF-8 `text/plain`: разрешает обход сайта и указывает абсолютный адрес `/sitemap.xml`. Ограничения индексации корзины, юридических страниц и результатов заявок задаются их `noindex`, а не запретом обхода.

`/llms.txt` отдаёт по GET/HEAD текстовый справочник с абсолютными ссылками на основные страницы, карту сайта и публичные категории. Пустые и скрытые разделы в него не попадают.

Правила canonical и метаданных — в [контракте frontend](../frontend/frontend-contract.md#shared-page-shell).
