"""
Odoo CRM → WordPress синхронизация пользователей
================================================
Логика:
1. Подключается к Odoo и находит задачи из нужного action
2. Для каждой задачи проверяет, заполнен ли логин у клиента
3. Если логин пустой — извлекает данные клиента
4. Проверяет наличие пользователя в WordPress по email
5. Если нет — создаёт пользователя с ролью "клиент MemberLux"
6. Записывает ссылку на профиль WP в поле логина в Odoo
"""

import xmlrpc.client
import requests
import json
import logging
import os
from dotenv import load_dotenv

# Загружаем переменные из .env
load_dotenv()

# ──────────────────────────────────────────────
# Настройки (берутся из .env файла)
# ──────────────────────────────────────────────

# Odoo
ODOO_URL      = os.getenv("ODOO_URL", "https://crm.smart-leo.kz")
ODOO_DB       = os.getenv("ODOO_DB", "")          # имя базы данных Odoo
ODOO_USER     = os.getenv("ODOO_USER", "")         # email для входа
ODOO_PASSWORD = os.getenv("ODOO_PASSWORD", "")     # пароль или API-ключ

# WordPress
WP_URL        = os.getenv("WP_URL", "https://metodika-lyssenko.ru")
WP_USER       = os.getenv("WP_USER", "")           # логин WP-admin
WP_APP_PASS   = os.getenv("WP_APP_PASS", "")       # Application Password

# Odoo: ID источника задач (action-649 → нужно уточнить ID представления/фильтра)
# Обычно это ID записи ir.actions.act_window
ODOO_ACTION_ID = int(os.getenv("ODOO_ACTION_ID", "649"))

# WordPress: роль новых пользователей
WP_USER_ROLE = "memberlux_client"  # уточните slug роли MemberLux у разработчика плагина

# ──────────────────────────────────────────────
# Технические имена полей Odoo (res.partner)
# ──────────────────────────────────────────────

FIELD_LOGIN    = "x_studio_char_field_3u4_1ipemfs0d_0"   # логин / ссылка на WP
FIELD_POSITION = "x_studio_many2one_field_8vg_1j82p2egq_0"  # должность (many2one)
FIELD_PHONE    = "phone"                                  # телефон
FIELD_EMAIL    = "email"                                  # основной email
FIELD_EMAIL2   = "x_studio_email_2_0"                    # дополнительный email

# Поля для извлечения из res.partner
PARTNER_FIELDS = [
    "id", "name", "email", FIELD_EMAIL2,
    "phone", "street", "city", "zip",
    FIELD_LOGIN, FIELD_POSITION,
]

# ──────────────────────────────────────────────
# Логирование
# ──────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("sync.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)


# ══════════════════════════════════════════════
# Odoo
# ══════════════════════════════════════════════

def odoo_connect():
    """Подключение к Odoo XML-RPC, возвращает (uid, models_proxy)."""
    common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common")
    uid = common.authenticate(ODOO_DB, ODOO_USER, ODOO_PASSWORD, {})
    if not uid:
        raise ConnectionError("Odoo: неверный логин или пароль")
    log.info(f"Odoo: авторизован как uid={uid}")
    models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
    return uid, models


def get_tasks_without_login(uid, models):
    """
    Получаем задачи (project.task) из нужного action,
    где у связанного партнёра пустое поле логина.
    """
    # Ищем задачи, у которых есть партнёр и партнёр без логина
    task_ids = models.execute_kw(
        ODOO_DB, uid, ODOO_PASSWORD,
        "project.task", "search",
        [[
            ["partner_id", "!=", False],                  # есть клиент
            ["partner_id." + FIELD_LOGIN, "in", [False, ""]],  # логин пустой
        ]],
        {"limit": 200},
    )
    log.info(f"Odoo: найдено {len(task_ids)} задач без логина")
    return task_ids


def get_task_partners(uid, models, task_ids):
    """Получаем данные партнёров для списка задач."""
    tasks = models.execute_kw(
        ODOO_DB, uid, ODOO_PASSWORD,
        "project.task", "read",
        [task_ids],
        {"fields": ["id", "name", "partner_id"]},
    )

    partner_ids = list({t["partner_id"][0] for t in tasks if t["partner_id"]})
    if not partner_ids:
        return []

    partners = models.execute_kw(
        ODOO_DB, uid, ODOO_PASSWORD,
        "res.partner", "read",
        [partner_ids],
        {"fields": PARTNER_FIELDS},
    )
    return partners


def get_email(partner: dict) -> str:
    """Возвращает email партнёра: сначала основной, потом дополнительный."""
    return (partner.get(FIELD_EMAIL) or partner.get(FIELD_EMAIL2) or "").strip()


def get_position_name(uid, models, partner: dict) -> str:
    """Получаем название должности (many2one → берём display name)."""
    pos = partner.get(FIELD_POSITION)
    if not pos:
        return ""
    if isinstance(pos, list):
        return pos[1]   # [id, name]
    return str(pos)


def write_login_to_odoo(uid, models, partner_id: int, wp_profile_url: str):
    """Записываем ссылку на WP-профиль в поле логина."""
    result = models.execute_kw(
        ODOO_DB, uid, ODOO_PASSWORD,
        "res.partner", "write",
        [[partner_id], {FIELD_LOGIN: wp_profile_url}],
    )
    if result:
        log.info(f"  Odoo: логин записан для partner_id={partner_id} → {wp_profile_url}")
    else:
        log.warning(f"  Odoo: не удалось записать логин для partner_id={partner_id}")


# ══════════════════════════════════════════════
# WordPress REST API
# ══════════════════════════════════════════════

def wp_auth():
    """Возвращает объект auth для requests."""
    return requests.auth.HTTPBasicAuth(WP_USER, WP_APP_PASS)


def wp_find_user_by_email(email: str) -> dict | None:
    """Ищет пользователя WordPress по email. Возвращает dict или None."""
    resp = requests.get(
        f"{WP_URL}/wp-json/wp/v2/users",
        params={"search": email, "per_page": 5},
        auth=wp_auth(),
    )
    if resp.status_code != 200:
        log.error(f"  WP: ошибка поиска пользователя: {resp.status_code} {resp.text[:200]}")
        return None

    users = resp.json()
    for u in users:
        if u.get("email", "").lower() == email.lower():
            return u
    return None


def wp_create_user(partner: dict, email: str, position: str) -> dict | None:
    """Создаёт нового пользователя WordPress. Возвращает dict с данными или None."""
    name_parts = (partner.get("name") or "").split()
    first_name = name_parts[0] if name_parts else ""
    last_name   = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""

    # username: транслит или просто часть email до @
    username = email.split("@")[0]

    # Генерируем случайный пароль (пользователь получит письмо от WP)
    import secrets, string
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    password = "".join(secrets.choice(alphabet) for _ in range(16))

    payload = {
        "username":   username,
        "email":      email,
        "password":   password,
        "first_name": first_name,
        "last_name":  last_name,
        "roles":      [WP_USER_ROLE],
        "meta": {
            "phone":    partner.get("phone") or "",
            "address":  partner.get("street") or "",
            "city":     partner.get("city") or "",
            "position": position,
        },
    }

    resp = requests.post(
        f"{WP_URL}/wp-json/wp/v2/users",
        json=payload,
        auth=wp_auth(),
    )

    if resp.status_code in (200, 201):
        user = resp.json()
        log.info(f"  WP: создан пользователь id={user['id']} email={email}")
        return user
    else:
        log.error(f"  WP: ошибка создания пользователя: {resp.status_code} {resp.text[:300]}")
        return None


def wp_profile_url(wp_user_id: int) -> str:
    """Возвращает ссылку на страницу редактирования пользователя в WP-admin."""
    return f"{WP_URL}/wp-admin/user-edit.php?user_id={wp_user_id}"


# ══════════════════════════════════════════════
# Основной процесс
# ══════════════════════════════════════════════

def run():
    log.info("═" * 50)
    log.info("Запуск синхронизации Odoo → WordPress")
    log.info("═" * 50)

    # 1. Подключаемся к Odoo
    uid, models = odoo_connect()

    # 2. Получаем задачи без логина
    task_ids = get_tasks_without_login(uid, models)
    if not task_ids:
        log.info("Нет задач для обработки. Выход.")
        return

    # 3. Получаем партнёров
    partners = get_task_partners(uid, models, task_ids)
    log.info(f"Обрабатываем {len(partners)} уникальных клиентов")

    stats = {"skipped": 0, "already_exists": 0, "created": 0, "errors": 0}

    for partner in partners:
        pid   = partner["id"]
        name  = partner.get("name", "—")
        email = get_email(partner)

        log.info(f"\n▶ Клиент: {name} (partner_id={pid})")

        # Пропускаем если нет email
        if not email:
            log.warning(f"  Нет email — пропускаем")
            stats["skipped"] += 1
            continue

        log.info(f"  Email: {email}")

        # 4. Проверяем наличие в WordPress
        existing = wp_find_user_by_email(email)

        if existing:
            log.info(f"  WP: пользователь уже существует (id={existing['id']})")
            # Всё равно записываем ссылку в Odoo если её ещё нет
            url = wp_profile_url(existing["id"])
            write_login_to_odoo(uid, models, pid, url)
            stats["already_exists"] += 1
            continue

        # 5. Создаём пользователя в WordPress
        position = get_position_name(uid, models, partner)
        wp_user  = wp_create_user(partner, email, position)

        if not wp_user:
            stats["errors"] += 1
            continue

        # 6. Записываем ссылку в Odoo
        url = wp_profile_url(wp_user["id"])
        write_login_to_odoo(uid, models, pid, url)
        stats["created"] += 1

    # Итог
    log.info("\n" + "═" * 50)
    log.info(f"Готово! Создано: {stats['created']} | "
             f"Уже были: {stats['already_exists']} | "
             f"Без email: {stats['skipped']} | "
             f"Ошибки: {stats['errors']}")
    log.info("═" * 50)


if __name__ == "__main__":
    run()
