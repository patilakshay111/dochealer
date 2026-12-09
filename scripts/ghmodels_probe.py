import json
import subprocess
import urllib.request

tok = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
print("token prefix:", tok[:4] + "..." + tok[-4:], "len:", len(tok))

for model in ("openai/gpt-4o-mini", "gpt-4o-mini"):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Say OK"}],
        "max_tokens": 5,
    }).encode()
    req = urllib.request.Request(
        "https://models.github.ai/inference/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(model, "-> HTTP", r.status, r.read()[:200])
    except Exception as e:
        try:
            print(model, "-> FAILED:", e.read()[:500] if hasattr(e, "read") else str(e)[:500])
        except Exception:
            print(model, "-> FAILED:", str(e)[:500])
