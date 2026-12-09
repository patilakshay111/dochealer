import subprocess
import urllib.request

tok = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()

for name, url, auth in [
    ("models-root", "https://models.github.ai/", True),
    ("models-catalog", "https://models.github.ai/catalog/models", True),
    ("api-zen", "https://api.github.com/zen", True),
    ("api-user", "https://api.github.com/user", True),
]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"} if auth else {})
    try:
        r = urllib.request.urlopen(req, timeout=20)
        print(name, "->", r.status, dict(r.headers).get("Content-Type"), r.read()[:150])
    except Exception as e:
        print(name, "-> ERR", str(e)[:200])
        try:
            print("   body:", e.read()[:200])
        except Exception:
            pass
