"""Fixed-origin scholarly APIs: no arbitrary URL fetches or document-provided instructions."""

import asyncio
import re
import time
from dataclasses import dataclass, asdict
from defusedxml import ElementTree
import httpx


@dataclass
class Paper:
    title: str
    source: str
    identifier: str
    url: str
    abstract: str = ""
    authors: list[str] | None = None
    year: int | None = None


class ResearchSources:
    def __init__(self, settings, client=None):
        self.settings = settings
        self.client = client or httpx.AsyncClient(
            timeout=20,
            follow_redirects=False,
            headers={"User-Agent": f"PAIS/0.1 ({settings.research_contact})"},
        )
        self.locks = {name: asyncio.Lock() for name in ["crossref", "arxiv", "openalex", "pubmed"]}
        self.last_request = {}
        self.cache = {}

    async def request(self, source, url, params):
        async with self.locks[source]:
            delay = (3.1 if source == "arxiv" else 1.1) - (
                time.monotonic() - self.last_request.get(source, 0)
            )
            if delay > 0:
                await asyncio.sleep(delay)
            self.last_request[source] = time.monotonic()
            for attempt in range(3):
                response = await self.client.get(url, params=params)
                if response.status_code in {429, 503} and attempt < 2:
                    await asyncio.sleep(2 ** (attempt + 1))
                    continue
                response.raise_for_status()
                if len(response.content) > 3_000_000:
                    raise ValueError("Source response exceeds size limit")
                return response
        raise RuntimeError("Research source unavailable")

    async def crossref(self, query, limit):
        response = await self.request(
            "crossref", "https://api.crossref.org/works", {"query.bibliographic": query, "rows": limit}
        )
        papers = []
        for item in response.json()["message"]["items"]:
            doi = item.get("DOI")
            title = " ".join(item.get("title", []))
            if not doi or not title:
                continue
            date = item.get("published", {}).get("date-parts", [[]])[0]
            abstract = re.sub("<[^>]+>", " ", item.get("abstract", ""))[:4000]
            papers.append(
                Paper(
                    title,
                    "crossref",
                    doi,
                    "https://doi.org/" + doi,
                    abstract,
                    [
                        " ".join([a.get("given", ""), a.get("family", "")]).strip()
                        for a in item.get("author", [])
                    ][:15],
                    date[0] if date else None,
                )
            )
        return papers

    async def arxiv(self, query, limit):
        response = await self.request(
            "arxiv",
            "https://export.arxiv.org/api/query",
            {
                "search_query": "all:" + re.sub(r"[^\w -]", " ", query),
                "max_results": limit,
                "sortBy": "relevance",
            },
        )
        root = ElementTree.fromstring(response.content)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        result = []
        for entry in root.findall("a:entry", ns):
            identifier = entry.findtext("a:id", "", ns)
            if "/abs/" not in identifier:
                continue
            result.append(
                Paper(
                    " ".join(entry.findtext("a:title", "", ns).split()),
                    "arxiv",
                    identifier.rsplit("/", 1)[-1],
                    identifier.replace("http://", "https://"),
                    entry.findtext("a:summary", "", ns)[:4000],
                    [a.findtext("a:name", "", ns) for a in entry.findall("a:author", ns)],
                    int(entry.findtext("a:published", "0000", ns)[:4]) or None,
                )
            )
        return result

    async def openalex(self, query, limit):
        params = {"search": query, "per-page": limit}
        if self.settings.openalex_api_key.get_secret_value():
            params["api_key"] = self.settings.openalex_api_key.get_secret_value()
        response = await self.request("openalex", "https://api.openalex.org/works", params)
        papers = []
        for item in response.json().get("results", []):
            index = item.get("abstract_inverted_index") or {}
            words = {
                position: word
                for word, positions in index.items()
                for position in positions
                if position < 1000
            }
            abstract = " ".join(words[p] for p in sorted(words))[:4000]
            papers.append(
                Paper(
                    item["display_name"],
                    "openalex",
                    item["id"],
                    item.get("doi") or item["id"],
                    abstract,
                    [a["author"]["display_name"] for a in item.get("authorships", [])][:15],
                    item.get("publication_year"),
                )
            )
        return papers

    async def pubmed(self, query, limit):
        base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
        response = await self.request(
            "pubmed",
            base + "esearch.fcgi",
            {"db": "pubmed", "term": query, "retmode": "json", "retmax": limit},
        )
        ids = response.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        response = await self.request(
            "pubmed", base + "efetch.fcgi", {"db": "pubmed", "id": ",".join(ids), "retmode": "xml"}
        )
        papers = []
        for item in ElementTree.fromstring(response.content).findall(".//PubmedArticle"):
            pmid = item.findtext(".//PMID")
            title = "".join(item.find(".//ArticleTitle").itertext())
            abstract = " ".join("".join(a.itertext()) for a in item.findall(".//AbstractText"))
            papers.append(
                Paper(
                    title,
                    "pubmed",
                    pmid,
                    "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/",
                    abstract[:4000],
                    [],
                )
            )
        return papers

    async def search(self, query, sources=None, limit=3):
        sources = sources or ["crossref", "arxiv", "openalex"]
        if not set(sources) <= set(self.locks):
            raise ValueError("Unknown research source")
        key = (query, tuple(sources), limit)
        cached = self.cache.get(key)
        if cached and time.monotonic() - cached[0] < 300:
            return cached[1]
        results = await asyncio.gather(
            *(getattr(self, name)(query, limit) for name in sources), return_exceptions=True
        )
        papers, errors, seen = [], {}, set()
        for name, result in zip(sources, results):
            if isinstance(result, Exception):
                errors[name] = type(result).__name__
                continue
            for paper in result:
                identifier = paper.identifier.casefold()
                normalized_title = re.sub(r"\W+", "", paper.title.casefold())
                if identifier not in seen and normalized_title not in seen:
                    papers.append(asdict(paper))
                    seen.update([identifier, normalized_title])
        output = {
            "papers": papers,
            "source_errors": errors,
            "evidence_level": "metadata_and_available_abstracts",
            "limitations": "Discovery does not verify full-text claims, source quality or scientific novelty.",
        }
        if len(self.cache) >= 100:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = (time.monotonic(), output)
        return output

    async def close(self):
        await self.client.aclose()
