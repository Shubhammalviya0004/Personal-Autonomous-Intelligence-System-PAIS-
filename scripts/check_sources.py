"""Opt-in live discovery smoke check; no LLM synthesis or invented citations."""

import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings  # noqa: E402
from app.research.sources import ResearchSources  # noqa: E402


async def main():
    settings = Settings()
    adapter = ResearchSources(settings)
    try:
        result = await adapter.search("Python PDF generation memory usage", limit=2)
        destination = settings.storage_dir / "validation" / "live-sources.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, indent=2))
        print(
            json.dumps(
                {
                    "papers": [
                        {"title": p["title"], "url": p["url"], "source": p["source"]}
                        for p in result["papers"]
                    ],
                    "source_errors": result["source_errors"],
                    "artifact": str(destination),
                },
                indent=2,
            )
        )
    finally:
        await adapter.close()


if __name__ == "__main__":
    asyncio.run(main())
