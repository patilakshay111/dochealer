import json
import subprocess
import urllib.request

tok = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
payload = {
    "model": "openai/gpt-4o-mini",
    "messages": [{"role": "user", "content": "Reply with the word BANANA and nothing else"}],
    "max_tokens": 10,
}
body = json.dumps(payload).encode()
req = urllib.request.Request(
    "https://models.github.ai/inference/chat/completions",
    data=body,
    headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
)
try:
    r = urllib.request.urlopen(req, timeout=30)
    print("STATUS:", r.status)
    print("HEADERS:", dict(r.headers))
    print("BODY:", r.read()[:800])
except Exception as e:
    print("ERR:", str(e)[:300])
    try:
        print("BODY:", e.read()[:800])
    except Exception:
        pass
