"""Settings, read from the environment or a local .env file."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))

env = lambda name, default="": os.environ.get(name) or default
API_KEY = env("GEMINI_API_KEY")
MODEL = env("GEMINI_MODEL", "gemini-3.5-flash-lite")
BACKUP = env("GEMINI_BACKUP_MODEL", "gemini-3.8-flash")
STAFF_PASSWORDS = env("STAFF_PASSWORDS")
AGENT_EMAIL, AGENT_PASSWORD = env("AGENT_EMAIL"), env("AGENT_EMAIL_PASSWORD").replace(" ", "")
IMAP_HOST = env("AGENT_IMAP_HOST", "imap.gmail.com")
DEMO_TOOLS = env("DEMO_TOOLS", "on") != "off"      # samples and reset
TIMEZONE = env("TIMEZONE", "Asia/Kolkata")            # dates and times on the screens and in the log
HOSTED = bool(env("RENDER"))                       # set automatically by the Render hosting service
RUNTIME = Path(env("RUNTIME_DIR", str(ROOT / "runtime")))
DATA, SAMPLES, EXAMPLES = ROOT / "data", ROOT / "samples", ROOT / "examples"
MAX_BYTES, MAX_PAGES = 10 * 1024 * 1024, 20
