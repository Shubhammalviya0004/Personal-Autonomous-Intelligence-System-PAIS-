"""Create local configuration with fresh secrets. Never overwrites an existing .env."""

from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
destination = root / ".env"
if destination.exists():
    print("Existing .env preserved")
else:
    text = (root / ".env.example").read_text()
    text = text.replace("replace-with-at-least-32-random-characters", secrets.token_urlsafe(48))
    text = text.replace("PAIS_NEO4J_PASSWORD=\n", "PAIS_NEO4J_PASSWORD=" + secrets.token_urlsafe(32) + "\n")
    with destination.open("x", encoding="utf-8", newline="") as stream:
        stream.write(text)
    print("Created .env with fresh local secrets. Set PAIS_DEEPSEEK_API_KEY to enable model generation.")
