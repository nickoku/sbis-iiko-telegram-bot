import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
ALLOWED_USERS = list(map(int, os.getenv("ALLOWED_USERS", "").split(","))) if os.getenv("ALLOWED_USERS") else []

SBIS_LOGIN = os.getenv("SBIS_LOGIN")
SBIS_PASSWORD = os.getenv("SBIS_PASSWORD")
SBIS_AUTH_URL = "https://online.sbis.ru/auth/service/"
SBIS_API_URL = "https://online.sbis.ru/service/?srv=1"

IIKO_SERVER_URL = os.getenv("IIKO_SERVER_URL")
IIKO_API_LOGIN = os.getenv("IIKO_API_LOGIN")

SYNC_DAYS_BACK = int(os.getenv("SYNC_DAYS_BACK", "1"))
SYNC_SCHEDULE_HOUR = int(os.getenv("SYNC_SCHEDULE_HOUR", "8"))
SYNC_SCHEDULE_MINUTE = int(os.getenv("SYNC_SCHEDULE_MINUTE", "0"))
