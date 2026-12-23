# edu_training — обучение сотрудников (Odoo 19 Community)

Курсы, заявки на участие, оценки и сертификаты. Роли: Сотрудник, Преподаватель, Менеджер.

## Запуск
    docker compose up -d
Откройте http://localhost:8069, создайте базу `training_lab` (без демо-данных).
Включите режим разработчика → Apps → Update Apps List → «Обучение сотрудников» → Activate.

## Установка / обновление из командной строки
    docker compose stop odoo
    docker compose run --rm odoo odoo -d training_lab -i edu_training --stop-after-init --no-http
    docker compose run --rm odoo odoo -d training_lab -u edu_training --stop-after-init --no-http
    docker compose up -d odoo

## Тесты (отдельная база)
    docker compose stop odoo
    docker compose run --rm odoo odoo -d training_test -i edu_training --test-enable --test-tags /edu_training --stop-after-init --no-http
    docker compose up -d odoo

## Пользователи
Settings → Users & Companies → Users: создайте пользователей и назначьте им группу «Обучение: …».
Администратор уже входит в группу «Обучение: Менеджер».
