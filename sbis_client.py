import requests
import logging
from datetime import datetime, timedelta
from config import SBIS_AUTH_URL, SBIS_API_URL, SBIS_LOGIN, SBIS_PASSWORD, SYNC_DAYS_BACK

logger = logging.getLogger(__name__)

AUTH_M = "\u0421\u0411\u0418\u0421.\u0410\u0443\u0442\u0435\u043d\u0442\u0438\u0444\u0438\u0446\u0438\u0440\u043e\u0432\u0430\u0442\u044c"
LIST_M = "\u0421\u0411\u0418\u0421.\u0421\u043f\u0438\u0441\u043e\u043a\u0414\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u043e\u0432"
READ_M = "\u0421\u0411\u0418\u0421.\u041f\u0440\u043e\u0447\u0438\u0442\u0430\u0442\u044c\u0414\u043e\u043a\u0443\u043c\u0435\u043d\u0442"
LOGOUT_M = "\u0421\u0411\u0418\u0421.\u0412\u044b\u0445\u043e\u0434"
K_LOGIN = "\u041b\u043e\u0433\u0438\u043d"
K_PASS = "\u041f\u0430\u0440\u043e\u043b\u044c"
K_PARAM = "\u041f\u0430\u0440\u0430\u043c\u0435\u0442\u0440"
K_DOC = "\u0414\u043e\u043a\u0443\u043c\u0435\u043d\u0442"
K_DOCS = "\u0414\u043e\u043a\u0443\u043c\u0435\u043d\u0442"
K_ID = "\u0418\u0434\u0435\u043d\u0442\u0438\u0444\u0438\u043a\u0430\u0442\u043e\u0440"
K_NUM = "\u041d\u043e\u043c\u0435\u0440"
K_DATE = "\u0414\u0430\u0442\u0430"
K_TABLE = "\u0422\u0430\u0431\u043b\u0438\u0446\u0430"
K_NOM = "\u041d\u043e\u043c\u0435\u043d\u043a\u043b\u0430\u0442\u0443\u0440\u0430"
K_NAME = "\u041d\u0430\u0438\u043c\u0435\u043d\u043e\u0432\u0430\u043d\u0438\u0435"
K_CODE = "\u041a\u043e\u0434"
K_QTY = "\u041a\u043e\u043b\u0438\u0447\u0435\u0441\u0442\u0432\u043e"
K_PRICE = "\u0426\u0435\u043d\u0430"
K_SUM = "\u0421\u0443\u043c\u043c\u0430"
K_CP = "\u041a\u043e\u043d\u0442\u0440\u0430\u0433\u0435\u043d\u0442"
K_INN = "\u0418\u041d\u041d"
K_FILTER = "\u0424\u0438\u043b\u044c\u0442\u0440"
K_DATEFROM = "\u0414\u0430\u0442\u0430\u0421"
K_DATETO = "\u0414\u0430\u0442\u0430\u041f\u043e"
K_TYPE = "\u0422\u0438\u043f"
K_TYPE_VAL = "\u0414\u043e\u043a\u041f\u0440\u0438\u0445\u043e\u0434"
K_NAV = "\u041d\u0430\u0432\u0438\u0433\u0430\u0446\u0438\u044f"
K_PAGE_SIZE = "\u0420\u0430\u0437\u043c\u0435\u0440\u0421\u0442\u0440\u0430\u043d\u0438\u0446\u044b"
K_PAGE = "\u0421\u0442\u0440\u0430\u043d\u0438\u0446\u0430"


class SbisClient:
    def __init__(self):
        self.session_id = None
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json; charset=UTF-8"})

    def authenticate(self):
        p = {"jsonrpc": "2.0", "method": AUTH_M, "params": {K_PARAM: {K_LOGIN: SBIS_LOGIN, K_PASS: SBIS_PASSWORD}}, "id": 1}
        try:
            r = self.session.post(SBIS_AUTH_URL, json=p, timeout=30)
            r.raise_for_status()
            d = r.json()
            if "result" in d:
                self.session_id = d["result"]
                self.session.headers.update({"X-SBISSessionID": self.session_id})
                return True
            return False
        except Exception as e:
            logger.error("SBIS auth: %s", e)
            return False

    def _call(self, method, params):
        if not self.session_id:
            if not self.authenticate():
                return None
        p = {"jsonrpc": "2.0", "protocol": 7, "method": method, "params": params, "id": 1}
        try:
            r = self.session.post(SBIS_API_URL, json=p, timeout=60)
            r.raise_for_status()
            d = r.json()
            if "error" in d:
                if d["error"].get("code") in (401, -1):
                    self.session_id = None
                    if self.authenticate():
                        return self._call(method, params)
                return None
            return d.get("result")
        except Exception as e:
            logger.error("SBIS call: %s", e)
            return None

    def get_invoices(self, days_back=None):
        if days_back is None:
            days_back = SYNC_DAYS_BACK
        df = (datetime.now() - timedelta(days=days_back)).strftime("%d.%m.%Y")
        dt = datetime.now().strftime("%d.%m.%Y")
        res = self._call(LIST_M, {K_FILTER: {K_DATEFROM: df, K_DATETO: dt, K_TYPE: K_TYPE_VAL}, K_NAV: {K_PAGE_SIZE: 100, K_PAGE: 0}})
        if not res:
            return []
        invs = []
        for doc in res.get(K_DOCS, []):
            did = doc.get(K_ID)
            if not did:
                continue
            fd = self._call(READ_M, {K_DOC: {K_ID: did}})
            if fd:
                invs.append(self._parse(fd))
        return invs

    def _parse(self, doc):
        items = []
        for row in doc.get(K_TABLE, []):
            n = row.get(K_NOM, {})
            items.append({"name": n.get(K_NAME, ""), "code": n.get(K_CODE, ""), "quantity": float(row.get(K_QTY, 0) or 0), "price": float(row.get(K_PRICE, 0) or 0), "amount": float(row.get(K_SUM, 0) or 0), "vat": 0})
        cp = doc.get(K_CP, {})
        return {"id": doc.get(K_ID, ""), "number": doc.get(K_NUM, ""), "date": doc.get(K_DATE, ""), "supplier": cp.get(K_NAME, "Unknown"), "supplier_inn": cp.get(K_INN, ""), "total": 0, "items": items}

    def logout(self):
        if self.session_id:
            self._call(LOGOUT_M, {})
            self.session_id = None