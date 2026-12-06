import hashlib, time, requests
from . import config as C
def _sig(params):
    s = "&".join(f"{k}={params[k]}" for k in sorted(params))
    return hashlib.sha1((s + C.get("CLOUDINARY_API_SECRET")).encode()).hexdigest()
def upload(data: bytes, filename: str, mime: str):
    params = {"folder": C.get("CLOUDINARY_FOLDER"), "timestamp": str(int(time.time()))}
    r = requests.post(f"https://api.cloudinary.com/v1_1/{C.get('CLOUDINARY_CLOUD_NAME')}/auto/upload",
                      data={**params, "api_key": C.get("CLOUDINARY_API_KEY"), "signature": _sig(params)},
                      files={"file": (filename, data, mime)}, timeout=60)
    r.raise_for_status(); j = r.json()
    return j["secure_url"], j["public_id"], j["bytes"]
def ping():
    r = requests.get(f"https://api.cloudinary.com/v1_1/{C.get('CLOUDINARY_CLOUD_NAME')}/ping",
                     auth=(C.get("CLOUDINARY_API_KEY"), C.get("CLOUDINARY_API_SECRET")), timeout=20)
    return r.status_code == 200, r.status_code
