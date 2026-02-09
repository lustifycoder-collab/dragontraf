import os
import time

API_ID = int(os.getenv("API_ID", 32547469))
API_HASH = os.getenv("API_HASH", "0dc818f0186f243ce3ca4bc3d5af96e3")
BOT_TOKEN = os.getenv("BOT_TOKEN", "8593368369:AAFB5KtQ_ZFfFc9niFS6QxX9nMZoBrSs2tg")

ADMIN_IDS = [993643134, 2083057195] 
ADMIN_ID = ADMIN_IDS[0]

WEB_PORT = int(os.getenv("PORT", 8000)) 
WEB_HOST = "0.0.0.0" 
DB_NAME = "dragon_core_v7.db"

# Admin credentials
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "secretdurovs")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VAULT_DIR = os.getenv("VAULT_DIR", os.path.join(BASE_DIR, "users_vault"))
AVATARS_DIR = os.getenv("AVATARS_DIR", os.path.join(BASE_DIR, "avatars"))
TEMPLATES_DIR = os.getenv("TEMPLATES_DIR", os.path.join(BASE_DIR, "templates"))
STATIC_DIR = os.getenv("STATIC_DIR", os.path.join(BASE_DIR, "static"))

USER_FILES = {
    "msg": "raskid.txt",
    "com": "comments.txt",
    "fld": "folders.txt",
    "trg": "channelstarget.txt",
    "warm": "warmup_lines.txt",
    "prs": "parsed_users.txt"
}

START_TIME = time.time()
MIN_DELAY = 25
MAX_DELAY = 45 

REACTIONS = ['👍', '🔥', '❤️', '👏', '🤩', '🤔', '😎', '🤣', '🙌', '⚡️', '🤝', '💯', '😇', '🎉']
SPONSOR_TRIGGERS = ["подписаться", "подпишись", "спонсор", "sponsor", "join", "link", "archive", "проверка"]

for directory in [VAULT_DIR, AVATARS_DIR, TEMPLATES_DIR, STATIC_DIR]:
    if not os.path.exists(directory):
        try:
            os.makedirs(directory)
        except OSError:
            pass
