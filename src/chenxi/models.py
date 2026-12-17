"""Shared source metadata and collected records."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from src.models import make_url_hash, normalize_url, utc_now_iso

BEIJING = timezone(timedelta(hours=8))
LEVELS = ("一手", "权威", "二手")


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    layer: str
    type: str
    url: str
    boards: list[str]
    level: str
    region: str
    enabled: bool
    verified: bool
    notes: str

    def __post_init__(self) -> None:
        if not (
            all(isinstance(v, str) and v.strip() for v in (self.id, self.name))
            and isinstance(self.notes, str)
            and isinstance(self.enabled, bool)
            and isinstance(self.verified, bool)
            and self.layer in ("L1", "L2", "L3")
            and self.type in ("rss", "html", "api", "search", "hotlist")
            and self.level in LEVELS
            and self.region in ("domestic", "international")
            and isinstance(self.boards, list)
            and self.boards
            and all(isinstance(b, str) and b.isdigit() for b in self.boards)
            and valid_url(self.url)
        ):
            raise ValueError(f"Invalid source: {self.id}")


def valid_url(value: object) -> bool:
    """Accept absolute HTTP(S) links only."""
    if not isinstance(value, str):
        return False
    try:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def parse_date(value: object) -> datetime | None:
    """Read ISO, RFC 2822 and PubMed dates, assuming Beijing for naive times."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    for parse in (
        datetime.fromisoformat,
        parsedate_to_datetime,
        lambda s: datetime.strptime(s, "%Y %b %d"),
        lambda s: datetime.strptime(s, "%Y/%m/%d %H:%M"),
    ):
        try:
            dt = parse(value)
            return dt if dt.tzinfo else dt.replace(tzinfo=BEIJING)
        except (TypeError, ValueError, IndexError, OverflowError):
            continue
    return None


@dataclass
class CollectedItem:
    title: str
    url: str
    source_id: str
    source_name: str
    layer: str
    level: str
    boards: list[str]
    region: str
    raw_type: str
    published_at: str | None = None
    summary: str = ""
    fetched_at: str = field(default_factory=utc_now_iso)
    also_reported_by: list[str] = field(default_factory=list)
    item_id: str = field(init=False)
    date_unknown: bool = field(init=False)

    def __post_init__(self) -> None:
        self.url = normalize_url(self.url)
        self.item_id = make_url_hash(self.url)[:12]
        self.summary = self.summary.strip()[:500]
        dt = parse_date(self.published_at)
        self.published_at = dt.isoformat() if dt else None
        self.date_unknown = dt is None


def item(
    source: Source, title: str, url: str, published: str | None, summary: str = ""
) -> CollectedItem:
    """Attach configured provenance to one record."""
    return CollectedItem(
        title.strip(),
        url,
        source.id,
        source.name,
        source.layer,
        source.level,
        source.boards.copy(),
        source.region,
        source.type,
        published,
        summary,
    )
