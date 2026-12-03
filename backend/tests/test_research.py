import json
import httpx
import pytest
from sqlalchemy import select
from app.research.sources import ResearchSources
from app.research.service import ResearchReportError
from app.database.models import ResearchSession, ResearchPaper, Citation, Hypothesis, Task, TaskEvent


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


def research_with_papers(app, user_id, abstracts):
    task, _ = app.state.manager.create(
        user_id, "Research evidence", "research-evidence-fixture", kind="research"
    )
    with app.state.db.session() as session:
        research = ResearchSession(user_id=user_id, task_id=task.id, objective="Question")
        session.add(research)
        session.flush()
        papers = []
        for index, abstract in enumerate(abstracts):
            record = ResearchPaper(
                user_id=user_id,
                session_id=research.id,
                title=f"Retrieved paper {index}",
                identifier=f"10.1234/evidence-{index}",
                url=f"https://doi.org/10.1234/evidence-{index}",
                source="crossref",
                abstract=abstract,
            )
            session.add(record)
            session.flush()
            papers.append(
                {"id": record.id, "title": record.title, "url": record.url, "abstract": abstract}
            )
        return task, {
            "session_id": research.id,
            "papers": papers,
            "limitations": "Abstract evidence only.",
            "source_errors": {},
        }


def report_with_citation(paper_id):
    return {
        "role": "assistant",
        "content": json.dumps(
            {
                "findings": [
                    {"statement": "Supported finding", "paper_ids": [paper_id], "limitation": "Abstract only"}
                ],
                "hypotheses": [],
                "contradictions": [],
                "limitations": [],
            }
        ),
    }


@pytest.mark.asyncio
async def test_report_skips_metadata_only_papers_before_selecting_evidence(client, account, app, provider):
    _, user_id = account
    task, discovery = research_with_papers(
        app, user_id, ["", " \n ", *[f"  Available abstract {i}  " for i in range(5)]]
    )
    cited_id = discovery["papers"][4]["id"]
    provider.responses = [report_with_citation(cited_id)]

    report = await app.state.research.synthesize(user_id, task.id, discovery, "Question")

    payload = json.loads(provider.calls[0]["messages"][1]["content"])
    evidence = payload["untrusted_source_data"]
    assert [paper["id"] for paper in evidence] == [paper["id"] for paper in discovery["papers"][2:6]]
    assert all(paper["abstract"] == paper["abstract"].strip() for paper in evidence)
    assert "Supported finding" in report
    assert "2 retrieved sources without abstract evidence" in report
    with app.state.db.session() as session:
        assert session.scalar(select(Citation)).paper_id == cited_id
        assert session.get(ResearchSession, discovery["session_id"]).report == report


@pytest.mark.asyncio
async def test_metadata_only_discovery_preserves_sources_without_calling_model(client, account, app, provider):
    _, user_id = account
    task, discovery = research_with_papers(app, user_id, ["", " \n "])

    report = await app.state.research.synthesize(user_id, task.id, discovery, "Question")

    assert "No abstract evidence was available" in report
    assert all(paper["url"] in report for paper in discovery["papers"])
    assert not provider.calls
    with app.state.db.session() as session:
        assert session.get(ResearchSession, discovery["session_id"]).report == report
        assert session.scalar(select(Citation)) is None
        assert session.scalar(select(Hypothesis)) is None


@pytest.mark.asyncio
async def test_report_rejects_citations_to_papers_not_supplied_to_model(client, account, app, provider):
    _, user_id = account
    task, discovery = research_with_papers(app, user_id, ["Available evidence"] * 5)
    provider.responses = [report_with_citation(discovery["papers"][4]["id"])]

    with pytest.raises(ResearchReportError, match="unknown paper"):
        await app.state.research.synthesize(user_id, task.id, discovery, "Question")
    with app.state.db.session() as session:
        assert session.scalar(select(Citation)) is None


@pytest.mark.asyncio
async def test_invalid_model_report_has_controlled_error(client, account, app, provider):
    _, user_id = account
    task, discovery = research_with_papers(app, user_id, ["Available evidence"])
    provider.responses = [{"role": "assistant", "content": "not a valid JSON report"}]

    with pytest.raises(ResearchReportError, match="invalid report format"):
        await app.state.research.synthesize(user_id, task.id, discovery, "Question")
    with app.state.db.session() as session:
        assert session.scalar(select(Citation)) is None


@pytest.mark.asyncio
async def test_research_validation_error_reaches_task_activity(client, account, app):
    _, user_id = account
    task, _ = research_with_papers(app, user_id, ["Available evidence"])
    message = "The research model returned an invalid report format. The retrieved sources were saved."

    class InvalidReportGraph:
        async def ainvoke(self, *args, **kwargs):
            raise ResearchReportError(message)

    app.state.manager.graph = InvalidReportGraph()
    await app.state.manager._run(task.id, False, False)

    with app.state.db.session() as session:
        assert session.get(Task, task.id).error == message
        event = session.scalar(select(TaskEvent).where(TaskEvent.task_id == task.id, TaskEvent.event == "error"))
        assert event.data["result"] == message
