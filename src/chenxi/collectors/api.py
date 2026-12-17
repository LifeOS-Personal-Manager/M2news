"""Public biomedical APIs. All network access goes through the shared client."""

from datetime import datetime
from urllib.parse import urljoin

from ..models import CollectedItem, Source, item
from .web import Client


def pubmed(
    source: Source, client: Client, terms: list[str], since: datetime, until: datetime
) -> list[CollectedItem]:
    """Search by publication date and resolve PMIDs with ESummary."""
    params = {
        "db": "pubmed",
        "retmode": "json",
        "term": " OR ".join(f'"{t}"' for t in terms),
        "datetype": "pdat",
        "mindate": since.strftime("%Y/%m/%d"),
        "maxdate": until.strftime("%Y/%m/%d"),
        "retmax": 100,
        "sort": "pub date",
    }
    data = client.request(
        source.url, params=params, check_robots=False, timeout=30
    ).json()
    ids = data["esearchresult"]["idlist"]
    if not ids:
        return []
    data = client.request(
        urljoin(source.url, "esummary.fcgi"),
        params={"db": "pubmed", "retmode": "json", "id": ",".join(ids)},
        check_robots=False,
        timeout=30,
    ).json()["result"]
    rows = []
    for uid in ids:
        record = data.get(uid) or {}
        if record.get("title"):
            rows.append(
                item(
                    source,
                    record["title"],
                    f"https://pubmed.ncbi.nlm.nih.gov/{uid}/",
                    record.get("pubdate") or record.get("epubdate"),
                    record.get("fulljournalname") or "",
                )
            )
    return rows


def trials(
    source: Source, client: Client, terms: list[str], since: datetime, until: datetime
) -> list[CollectedItem]:
    """Use the last posted update as the trial record's publication time."""
    params = {
        "query.term": " OR ".join(f'"{t}"' for t in terms),
        "filter.advanced": (
            f"AREA[LastUpdatePostDate]RANGE[{since.date()}, {until.date()}]"
        ),
        "sort": "LastUpdatePostDate:desc",
        "pageSize": 100,
    }
    rows = []
    for study in client.request(
        source.url, params=params, check_robots=False, timeout=30
    ).json()["studies"]:
        protocol = study.get("protocolSection") or {}
        info = protocol.get("identificationModule") or {}
        status = protocol.get("statusModule") or {}
        update = status.get("lastUpdatePostDateStruct") or {}
        description = protocol.get("descriptionModule") or {}
        title = info.get("briefTitle") or info.get("officialTitle")
        uid = info.get("nctId")
        if uid and title:
            rows.append(
                item(
                    source,
                    title,
                    f"https://clinicaltrials.gov/study/{uid}",
                    update.get("date"),
                    description.get("briefSummary") or "",
                )
            )
    return rows


def preprints(
    source: Source, client: Client, terms: list[str], since: datetime, until: datetime
) -> list[CollectedItem]:
    """Page through details records, then match titles and abstracts locally."""
    prefix = f"{source.url}/{since.date()}/{until.date()}"
    cursor = 0
    rows = []
    while True:
        page = client.request(
            f"{prefix}/{cursor}", check_robots=False, timeout=30
        ).json()
        entries = page["collection"]
        for record in entries:
            title = record.get("title")
            doi = record.get("doi")
            abstract = record.get("abstract") or ""
            if not title or not doi:
                continue
            text = f"{title} {abstract}".casefold()
            if any(term.casefold() in text for term in terms):
                rows.append(
                    item(
                        source,
                        title,
                        f"https://doi.org/{doi}",
                        record.get("date"),
                        abstract,
                    )
                )
        cursor += len(entries)
        message = (page.get("messages") or [{}])[0]
        if not entries or cursor >= int(message.get("total", cursor)):
            return rows


APIS = {
    "pubmed": pubmed,
    "trials": trials,
    "medrxiv": preprints,
    "biorxiv": preprints,
}
