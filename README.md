# Odoo CRM → WordPress синхронизация

Скрипт автоматически находит клиентов в Odoo без логина и создаёт для них аккаунты в WordPress.

## Установка

```bash
# 1. Перейдите в папку проекта
cd odoo_wp_sync

# 2. Установите зависимости
pip install -r requirements.txt

# 3. Скопируйте шаблон настроек
cp .env.example .env

# 4. Заполните .env своими данными (см. ниже)
```

## Настройка .env

| Переменная | Описание |
|---|---|
| `ODOO_URL` | URL вашего Odoo (уже заполнен) |
| `ODOO_DB` | Имя БД Odoo (см. Настройки → Общие) |
| `ODOO_USER` | Email для входа в Odoo |
| `ODOO_PASSWORD` | Пароль или API-ключ Odoo |
| `WP_URL` | URL WordPress (уже заполнен) |
| `WP_USER` | Логин WP-администратора |
| `WP_APP_PASS` | Application Password из профиля WP |

### Как получить Odoo API-ключ
1. Войдите в CRM → кликните аватар → **Мой профиль**
2. Вкладка **Account Security** → **API Keys** → **New API Key**
3. Скопируйте ключ в `ODOO_PASSWORD`

### Как получить WordPress Application Password
1. WP-Admin → **Пользователи** → **Ваш профиль**
2. Прокрутите вниз → **Application Passwords**
3. Введите название `odoo-sync` → **Add New Application Password**
4. Скопируйте в `WP_APP_PASS`

## Запуск

```bash
python sync.py
```

Лог пишется в `sync.log` и выводится в консоль.

## Что делает скрипт

1. Подключается к Odoo через XML-RPC API
2. Ищет задачи, у клиентов которых пустое поле логина (`x_studio_char_field_3u4_1ipemfs0d_0`)
3. Для каждого клиента проверяет наличие в WordPress по email
4. Если пользователь не найден — создаёт с ролью **клиент MemberLux**
5. Записывает ссылку на WP-профиль в поле логина Odoo

## Автозапуск (cron, Linux/Mac)

```bash
# Открыть crontab
crontab -e

# Запускать каждый день в 9:00
0 9 * * * /usr/bin/python3 /path/to/odoo_wp_sync/sync.py >> /path/to/odoo_wp_sync/cron.log 2>&1
```

## Уточнения

- **Роль WordPress**: slug роли указан как `memberlux_client` — уточните точный slug у разработчика плагина MemberLux
- **Пароль пользователя**: генерируется случайно при создании. Пользователь может сбросить пароль через стандартную форму WP
- **Email**: используется основной `email`, при его отсутствии — `x_studio_email_2_0`
