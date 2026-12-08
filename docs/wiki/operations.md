# Эксплуатация

Загружай эту страницу как указатель к рабочей процедуре. Для каждой задачи открывай только
соответствующий документ.

| Задача | Документ |
|---|---|
| Локальная Ubuntu VM на Docker Compose | [Compose](../operations/deployment-compose.md) |
| Показ страниц на локальном компьютере | [Локальная демонстрация](../development/local-demo-commands.md) |
| Публичный VPS и ручной bootstrap | [Целевая спецификация](../operations/public-deployment-spec.md), [порядок bootstrap](../../deploy/production/README.md) |
| PR, CI, GHCR, автоматический выпуск и revert | [CI/CD](../operations/ci-cd.md) |
| Фактический запуск VPS и смена домена | [Приёмка 23–24 октября](../operations/deployment-2026-10-23.md), [перенос 25 октября](../operations/domain-migration-2026-10-25.md) |
| Согласованный backup/restore PostgreSQL и media | [Контракт копий и восстановления](../operations/backup-restore.md) |
| Outbox, SMTP и worker | [Уведомления](notifications.md); ручная проверка реальной отправки — [Mail.ru](../operations/mailru-smtp-practical-test.md) |
| Изолированная PostgreSQL для автотестов | [Тестовое окружение](../development/test-environment.md) |
| Панель владельца и роли | [Руководство кабинета](../product/backoffice.md) |
| МойСклад | [Эксплуатация интеграции](../moysklad/moysklad-operations.md) |

Локальный Compose предназначен для частной VM; production-конфигурация находится в
`deploy/production/`. Фактический статус и версию проверяй в целевом окружении.

Параметры окружения смотри в шаблонах [локальной разработки](../../.env.example) и
[Compose](../../.env.compose.example). Секреты храни только в локальном .env с закрытыми правами
или в окружении/secret store сервера.

[Индекс проекта](INDEX.md)
