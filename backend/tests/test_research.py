import json
import httpx
import pytest
from app.research.sources import ResearchSources
from app.database.models import ResearchSession


@pytest.mark.asyncio
async def test_real_adapter_parsing_and_source_failure(settings):
    def transport(request):
        if request.url.host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "title": ["Fixture research metadata"],
                                "DOI": "10.1234/fixture",
                                "abstract": "<jats:p>Available evidence.</jats:p>",
                                "published": {"date-parts": [[2024]]},
                                "author": [{"given": "A", "family": "Researcher"}],
                            }
                        ]
                    }
                },
            )
        if request.url.host == "export.arxiv.org":
            return httpx.Response(
                200,
                content=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2401.00001</id><title>Fixture arxiv paper</title><summary>Abstract evidence</summary><published>2024-01-01</published><author><name>Test Author</name></author></entry></feed>',
            )
        return httpx.Response(403)

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
    sources = ResearchSources(settings, client)
    result = await sources.search("memory efficient PDF", limit=2)
    assert len(result["papers"]) == 2
    assert result["papers"][0]["url"] == "https://doi.org/10.1234/fixture"
    assert result["papers"][1]["authors"] == ["Test Author"]
    assert result["source_errors"]["openalex"] == "HTTPStatusError"
    assert result["evidence_level"] == "metadata_and_available_abstracts"
    await client.aclose()


@pytest.mark.asyncio
async def test_source_allowlist_and_xml_entity_defense(settings):
    malicious = b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><feed>&xxe;</feed>'
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=malicious))
    )
    sources = ResearchSources(settings, client)
    result = await sources.search("query", sources=["arxiv"])
    assert not result["papers"] and result["source_errors"]["arxiv"] == "EntitiesForbidden"
    with pytest.raises(ValueError):
        await sources.search("query", sources=["http://127.0.0.1"])
    await client.aclose()


@pytest.mark.asyncio
async def test_report_rejects_invented_citation(client, account, app, provider):
    _, user_id = account
    task, _ = app.state.manager.create(user_id, "Research question", "research-fixture-key", kind="research")
    with app.state.db.session() as session:
        research = ResearchSession(user_id=user_id, task_id=task.id, objective="Question")
        session.add(research)
        session.flush()
        session_id = research.id
    provider.responses = [
        {
            "role": "assistant",
            "content": json.dumps(
                {
                    "findings": [
                        {"statement": "An invented finding", "paper_ids": ["invented"], "limitation": "None"}
                    ],
                    "hypotheses": [],
                    "contradictions": [],
                    "limitations": [],
                }
            ),
        }
    ]
    discovery = {
        "session_id": session_id,
        "papers": [
            {
                "id": "actual",
                "title": "Actual retrieved fixture",
                "url": "https://doi.org/10.1234/fixture",
                "abstract": "Evidence",
            }
        ],
        "limitations": "Fixture only",
        "source_errors": {},
    }
    with pytest.raises(ValueError, match="unknown paper"):
        await app.state.research.synthesize(user_id, task.id, discovery, "Question")


@pytest.mark.asyncio
async def test_empty_evidence_does_not_call_model(client, account, app, provider):
    _, user_id = account
    task, _ = app.state.manager.create(user_id, "Empty research", "empty-research-fixture", kind="research")
    with app.state.db.session() as session:
        research = ResearchSession(user_id=user_id, task_id=task.id, objective="Question")
        session.add(research)
        session.flush()
        session_id = research.id
    result = await app.state.research.synthesize(
        user_id,
        task.id,
        {"session_id": session_id, "papers": [], "source_errors": {"arxiv": "HTTPStatusError"}},
        "Question",
    )
    assert "insufficient" in result and not provider.calls
