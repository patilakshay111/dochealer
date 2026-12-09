import subprocess
import traceback

import sys
sys.path.insert(0, "src")
sys.path.insert(0, ".")

from repair_engine import RepairEngine

tok = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
eng = RepairEngine(api_key=tok, base_url="https://models.github.ai/inference",
                   model="openai/gpt-4o-mini")
print("provider:", eng.provider, "model:", eng.model, "base:", eng.base_url)
try:
    out = eng._chat("Say OK", temperature=0, json_mode=True)
    print("CHAT OK:", out[:200])
except Exception:
    traceback.print_exc()
