"""
Этап 1 — Разведка API
Запуск: python scout.py
Нужны заполненные переменные в .env
"""

import os
import json
import hashlib
from datetime import datetime, timedelta

import requests
from dotenv import load_dotenv

load_dotenv()

SBIS_OAUTH_URL = "https://online.sbis.ru/oauth/service/"
SBIS_RPC_URL   = "https://online.sbis.ru/service/?srv=1"

IIKO_SERVER    = os.getenv("IIKO_SERVER", "").rstrip("/")
IIKO_BASE_URL  = f"https://{IIKO_SERVER}/resto/api"


# ─────────────────────────────────────────────
# СБИС
# ─────────────────────────────────────────────

def sbis_auth() -> str:
    """Получить токен СБИС через OAuth."""
    payload = {
        "app_client_id": os.environ["SBIS_APP_CLIENT_ID"],
        "app_secret":    os.environ["SBIS_APP_SECRET"],
        "secret_key":    os.environ["SBIS_SECRET_KEY"],
    }
    r = requests.post(SBIS_OAUTH_URL, json=payload, timeout=15)
    r.raise_for_status()
    data = r.json()
    token = data.get("access_token") or data.get("token") or data.get("sid")
    if not token:
        raise RuntimeError(f"СБИС: токен не получен. Ответ: {data}")
    return token


def sbis_call(token: str, method: str, params: dict) -> dict:
    """JSON-RPC вызов СБИС."""
    headers = {"X-SBISAccessToken": token, "Content-Type": "application/json"}
    body = {
        "jsonrpc": "2.0",
        "method":  method,
        "params":  params,
        "id":      1,
    }
    r = requests.post(SBIS_RPC_URL, json=body, headers=headers, timeout=30)
    r.raise_for_status()
    resp = r.json()
    if "error" in resp:
        raise RuntimeError(f"СБИС RPC ошибка [{method}]: {resp['error']}")
    return resp.get("result", {})


def explore_sbis(token: str) -> dict:
    """Изучить входящие накладные СБИС за 7 дней."""
    date_from = (datetime.now() - timedelta(days=7)).strftime("%d.%m.%Y")
    date_to   = datetime.now().strftime("%d.%m.%Y")

    # Список входящих документов
    result = sbis_call(token, "СБИС.СписокДокументов", {
        "Фильтр": {
            "ДатаС":    date_from,
            "ДатаПо":   date_to,
            "Тип":      "ДокументРеализации",   # входящие накладные
            "Направление": "Входящий",
        },
        "Навигация": {"РазмерСтраницы": 100, "НомерСтраницы": 0},
    })

    docs = result.get("Документ", []) if isinstance(result, dict) else []

    suppliers = {}
    sample_doc = None

    for doc in docs:
        inn = (doc.get("Контрагент") or {}).get("ИНН", "")
        name = (doc.get("Контрагент") or {}).get("Название", "?")
        if inn:
            suppliers[inn] = name
        if sample_doc is None:
            # Получить детали первого документа
            doc_id = doc.get("Идентификатор") or doc.get("id")
            if doc_id:
                try:
                    detail = sbis_call(token, "СБИС.ПрочитатьДокумент", {"Идентификатор": doc_id})
                    sample_doc = detail
                except Exception as e:
                    sample_doc = {"error": str(e)}

    return {
        "total_docs":  len(docs),
        "suppliers":   suppliers,
        "sample_doc":  sample_doc,
        "raw_first":   docs[0] if docs else None,
    }


# ─────────────────────────────────────────────
# iiko
# ─────────────────────────────────────────────

def iiko_auth() -> str:
    """Получить токен iiko (MD5-пароль)."""
    password_md5 = hashlib.md5(os.environ["IIKO_PASSWORD"].encode()).hexdigest()
    r = requests.get(
        f"{IIKO_BASE_URL}/auth",
        params={"login": os.environ["IIKO_LOGIN"], "pass": password_md5},
        timeout=15,
    )
    r.raise_for_status()
    token = r.text.strip()
    if not token:
        raise RuntimeError("iiko: токен не получен")
    return token


def iiko_get(token: str, path: str, params: dict | None = None) -> any:
    """GET-запрос к iiko API."""
    p = {"key": token}
    if params:
        p.update(params)
    r = requests.get(f"{IIKO_BASE_URL}/{path}", params=p, timeout=30)
    r.raise_for_status()
    return r.json()


def explore_iiko(token: str) -> dict:
    """Изучить номенклатуру, поставщиков и склады iiko."""
    org_id = os.getenv("IIKO_ORG_ID", "")

    # Номенклатура
    nomen_data = iiko_get(token, "nomenclature", {"organizationId": org_id})
    products = nomen_data if isinstance(nomen_data, list) else nomen_data.get("products", [])

    # Поставщики (контрагенты)
    suppliers_data = iiko_get(token, "suppliers", {"organizationId": org_id})
    suppliers = suppliers_data if isinstance(suppliers_data, list) else suppliers_data.get("suppliers", [])

    # Склады
    stores_data = iiko_get(token, "corporation/stores", {"organizationId": org_id})
    stores = stores_data if isinstance(stores_data, list) else stores_data.get("stores", [])

    # Индекс поставщиков по ИНН
    suppliers_by_inn = {}
    for s in suppliers:
        inn = s.get("inn") or s.get("INN") or s.get("taxpayerIdNumber", "")
        if inn:
            suppliers_by_inn[inn] = s.get("name", "?")

    return {
        "products_count":   len(products),
        "suppliers":        suppliers_by_inn,
        "stores":           [{"id": s.get("id"), "name": s.get("name")} for s in stores],
        "sample_product":   products[0] if products else None,
        "sample_supplier":  suppliers[0] if suppliers else None,
    }


# ─────────────────────────────────────────────
# Сопоставление
# ─────────────────────────────────────────────

def match_suppliers(sbis_suppliers: dict, iiko_suppliers: dict) -> dict:
    matched = {}
    only_sbis = {}
    only_iiko = dict(iiko_suppliers)

    for inn, name in sbis_suppliers.items():
        if inn in iiko_suppliers:
            matched[inn] = {"sbis": name, "iiko": iiko_suppliers[inn]}
            only_iiko.pop(inn, None)
        else:
            only_sbis[inn] = name

    return {"matched": matched, "only_sbis": only_sbis, "only_iiko": only_iiko}


# ─────────────────────────────────────────────
# Отчёт
# ─────────────────────────────────────────────

def print_report(sbis_data: dict, iiko_data: dict, matches: dict):
    print("\n" + "=" * 60)
    print("=== СБИС ===")
    print(f"Входящих документов за 7 дней: {sbis_data['total_docs']}")
    print(f"Поставщиков: {len(sbis_data['suppliers'])}")
    for inn, name in sbis_data["suppliers"].items():
        print(f"  {inn}  {name}")

    if sbis_data["sample_doc"]:
        print("\nПример накладной (структура):")
        print(json.dumps(sbis_data["sample_doc"], ensure_ascii=False, indent=2)[:2000])
    elif sbis_data["raw_first"]:
        print("\nПервый документ из списка:")
        print(json.dumps(sbis_data["raw_first"], ensure_ascii=False, indent=2)[:2000])

    print("\n" + "=" * 60)
    print("=== iiko ===")
    print(f"Номенклатура: {iiko_data['products_count']} позиций")
    print(f"Поставщиков:  {len(iiko_data['suppliers'])}")
    print(f"Складов:      {len(iiko_data['stores'])}")
    for s in iiko_data["stores"]:
        print(f"  [{s['id']}] {s['name']}")

    if iiko_data["sample_product"]:
        print("\nПример номенклатуры:")
        print(json.dumps(iiko_data["sample_product"], ensure_ascii=False, indent=2)[:1000])

    print("\n" + "=" * 60)
    print("=== Совпадения ===")
    print(f"Поставщики совпали по ИНН: {len(matches['matched'])}")
    for inn, names in matches["matched"].items():
        print(f"  {inn}  СБИС: {names['sbis']}  /  iiko: {names['iiko']}")

    print(f"\nТолько в СБИС: {len(matches['only_sbis'])}")
    for inn, name in matches["only_sbis"].items():
        print(f"  {inn}  {name}")

    print(f"\nТолько в iiko: {len(matches['only_iiko'])}")
    for inn, name in matches["only_iiko"].items():
        print(f"  {inn}  {name}")

    print("=" * 60 + "\n")


# ─────────────────────────────────────────────
# Точка входа
# ─────────────────────────────────────────────

def main():
    print("[ 1/4 ] Авторизация в СБИС...")
    sbis_token = sbis_auth()
    print("        OK")

    print("[ 2/4 ] Авторизация в iiko...")
    iiko_token = iiko_auth()
    print("        OK")

    print("[ 3/4 ] Запрос данных СБИС...")
    sbis_data = explore_sbis(sbis_token)
    print(f"        Найдено документов: {sbis_data['total_docs']}")

    print("[ 4/4 ] Запрос данных iiko...")
    iiko_data = explore_iiko(iiko_token)
    print(f"        Номенклатура: {iiko_data['products_count']} поз., складов: {len(iiko_data['stores'])}")

    matches = match_suppliers(sbis_data["suppliers"], iiko_data["suppliers"])

    print_report(sbis_data, iiko_data, matches)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nПрервано.")
    except Exception as e:
        print(f"\n[ОШИБКА] {e}")
        raise
