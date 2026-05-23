import requests
import logging
import os
from datetime import datetime

logger = logging.getLogger(__name__)

IIKO_CLOUD_URL = "https://api-ru.iiko.services"

class IikoClient:
    def __init__(self):
        self.api_key = os.getenv("IIKO_API_KEY", "")
        self.token = None
        self.org_id = None
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})

    def authenticate(self):
        try:
            r = self.session.post(f"{IIKO_CLOUD_URL}/api/1/access_token",
                json={"apiLogin": self.api_key}, timeout=30)
            r.raise_for_status()
            d = r.json()
            self.token = d.get("token")
            self.session.headers.update({"Authorization": f"Bearer {self.token}"})
            logger.info("iiko cloud: auth ok")
            return True
        except Exception as e:
            logger.error("iiko cloud auth error: %s", e)
            return False

    def get_org_id(self):
        if self.org_id:
            return self.org_id
        try:
            r = self.session.post(f"{IIKO_CLOUD_URL}/api/1/organizations",
                json={"returnAdditionalInfo": False}, timeout=30)
            r.raise_for_status()
            orgs = r.json().get("organizations", [])
            if orgs:
                self.org_id = orgs[0]["id"]
                logger.info("iiko org: %s %s", self.org_id, orgs[0].get("name"))
                return self.org_id
        except Exception as e:
            logger.error("iiko get org error: %s", e)
        return None

    def _ensure_auth(self):
        if not self.token:
            return self.authenticate()
        return True

    def get_suppliers(self):
        if not self._ensure_auth():
            return []
        org_id = self.get_org_id()
        if not org_id:
            return []
        try:
            r = self.session.post(f"{IIKO_CLOUD_URL}/api/1/suppliers",
                json={"organizationId": org_id}, timeout=30)
            r.raise_for_status()
            return r.json().get("suppliers", [])
        except Exception as e:
            logger.error("iiko get suppliers: %s", e)
            return []

    def get_products(self):
        if not self._ensure_auth():
            return []
        org_id = self.get_org_id()
        if not org_id:
            return []
        try:
            r = self.session.post(f"{IIKO_CLOUD_URL}/api/1/nomenclature",
                json={"organizationId": org_id}, timeout=60)
            r.raise_for_status()
            d = r.json()
            return d.get("products", [])
        except Exception as e:
            logger.error("iiko get products: %s", e)
            return []

    def find_supplier_id(self, supplier_name, supplier_inn=""):
        suppliers = self.get_suppliers()
        if supplier_inn:
            for s in suppliers:
                if s.get("taxpayerIdNumber") == supplier_inn:
                    return s["id"]
        name_lower = supplier_name.lower()
        for s in suppliers:
            if name_lower in (s.get("name", "") or "").lower():
                return s["id"]
        return None

    def find_product_id(self, name, code=""):
        products = self.get_products()
        if code:
            for p in products:
                if p.get("code") == code:
                    return p["id"]
        name_lower = name.lower()
        for p in products:
            if name_lower in (p.get("name", "") or "").lower():
                return p["id"]
        return None

    def create_invoice(self, invoice):
        if not self._ensure_auth():
            return False, "iiko auth failed"
        org_id = self.get_org_id()
        if not org_id:
            return False, "iiko org not found"

        try:
            date_str = invoice.get("date", "")
            dt = datetime.strptime(date_str[:10], "%d.%m.%Y") if date_str else datetime.now()
            iiko_date = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            iiko_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        supplier_id = self.find_supplier_id(invoice.get("supplier", ""), invoice.get("supplier_inn", ""))
        items = []
        unmatched = []
        for item in invoice.get("items", []):
            product_id = self.find_product_id(item["name"], item.get("code", ""))
            if not product_id:
                unmatched.append(item["name"])
                continue
            items.append({
                "productId": product_id,
                "price": item["price"],
                "amount": item["quantity"],
                "sum": item["amount"],
                "vatPercent": item.get("vat", 0)
            })

        if not items:
            return False, f"No items matched in iiko. Not found: {', '.join(unmatched[:5])}"

        doc = {
            "organizationId": org_id,
            "dateIncoming": iiko_date,
            "comment": f"SBIS import. Invoice {invoice.get('number')} from {invoice.get('date')}",
            "supplierId": supplier_id,
            "items": items
        }

        try:
            r = self.session.post(f"{IIKO_CLOUD_URL}/api/1/documents/import/incoming_invoice",
                json=doc, timeout=60)
            r.raise_for_status()
            msg = f"Invoice {invoice.get('number')} from {invoice.get('date')}\nSupplier: {invoice.get('supplier')}\nItems: {len(items)}"
            if unmatched:
                msg += f"\nNot found: {', '.join(unmatched[:5])}"
            return True, msg
        except Exception as e:
            return False, f"Error creating invoice: {e}"

    def logout(self):
        pass