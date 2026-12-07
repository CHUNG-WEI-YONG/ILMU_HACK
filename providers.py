"""Merchant and payment sandbox contracts. Prices use integer Malaysian sen."""
import json
import os
import urllib.request
import urllib.parse

CATALOG = {
    "grab": [
        ("g1", "Hainanese chicken rice", 1250, "food chicken rice mild lunch dinner nasi ayam 鸡饭 不辣"),
        ("g2", "Vegetable mee hoon", 950, "food noodles vegetarian mild breakfast bihun 素 米粉"),
        ("g3", "Spicy nasi lemak", 1150, "food rice spicy lunch sambal 辣 椰浆饭")
    ],
    "airasia": [
        ("a3", "Sibu → Johor Bahru", 11900, "flight SBW JHB Sibu Senai Johor Bahru"),
        ("a1", "Johor Bahru → Kuala Lumpur", 8900, "flight JHB KUL Kuala Lumpur KL 吉隆坡"),
        ("a2", "Johor Bahru → Penang", 10900, "flight JHB PEN Penang 槟城")
    ],
    "shopee": [
        ("s1", "Canvas tote bag", 1890, "shopping bag tote travel 袋 包"),
        ("s2", "USB-C charging cable", 1290, "shopping charger cable 充电线"),
        ("s3", "Insulated water bottle", 2490, "shopping bottle flask 水瓶")
    ]
}
CATALOG["ride"] = [
    ("r1", "Standard car", 1800, "4 seats"),
    ("r2", "Six-seater", 2700, "6 seats")
]
NAMES = {"grab":"GrabFood", "ride":"Grab rides", "airasia":"AirAsia", "shopee":"Shopee", "payment":"Payment"}
def base(key):
    return os.environ.get("KAWAN_" + key.upper() + "_URL", "").rstrip("/")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def remote(key, path, payload=None, operation=None):
    url = base(key)
    if not url.startswith("https://") and not url.startswith(("http://127.0.0.1:", "http://localhost:")):
        raise ValueError("Adapter URL must use HTTPS or loopback HTTP")
    headers = {"Accept":"application/json"}
    token = os.environ.get("KAWAN_" + key.upper() + "_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    if operation:
        headers["Idempotency-Key"] = operation
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url + path, data=data, headers=headers)
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=int(os.getenv("KAWAN_MODEL_TIMEOUT","30")) if key=="model" else 12) as response:
        return json.loads(response.read(512000))

def offers(key):
    rows = remote(key, "/catalog")["items"] if base(key) else [
        dict(id=i, title=t, amount=a, tags=g) for i,t,a,g in CATALOG[key]]
    for row in rows:
        if type(row["amount"]) is not int or row["amount"] <= 0 or not isinstance(row["id"], str):
            raise ValueError("Invalid provider offer")
    return [dict(provider=key, id=r["id"], title=str(r["title"]), amount=r["amount"], tags=str(r.get("tags",""))) for r in rows]

