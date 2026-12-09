"""UK Parliament APIs: written ministerial statements, bills, committee publications."""
from __future__ import annotations

from .common import iso, parse_dt, strip_html
from .models import Item

WS_API = "https://questions-statements-api.parliament.uk/api/writtenstatements/statements"
BILLS_API = "https://bills-api.parliament.uk/api/v1/Bills"
COMMITTEE_PUBS_API = "https://committees-api.parliament.uk/api/Publications"


def _iso(value):
    dt = parse_dt(value)
    return iso(dt) if dt else None


def fetch_written_statements(source: dict, ctx) -> list[Item]:
    data = ctx.http.get(WS_API, params=source.get("params", {})).json()
    items = []
    for r in data.get("results", []):
        v = r.get("value", r)
        date = (v.get("dateMade") or "")[:10]
        uin = v.get("uin", "")
        url = f"https://questions-statements.parliament.uk/written-statements/detail/{date}/{uin}"
        pub = _iso(v.get("dateMade"))
        items.append(Item.build(
            source, title=f"Written statement ({v.get('answeringBodyName', '')}): {v.get('title', '')}",
            url=url, published_at=pub, fetched_at=ctx.now_iso, excerpt=strip_html(v.get("text")),
            version=uin, extra={"uin": uin, "house": v.get("house"), "member_role": v.get("memberRole")},
        ))
    return items


def fetch_bills(source: dict, ctx) -> list[Item]:
    """One item per bill *stage* (a new stage = new item; routine metadata updates are ignored)."""
    data = ctx.http.get(BILLS_API, params=source.get("params", {})).json()
    items = []
    for b in data.get("items", []):
        stage = b.get("currentStage") or {}
        stage_desc = f"{stage.get('description', 'unknown stage')} ({stage.get('house', b.get('currentHouse', ''))})"
        sittings = [s.get("date") for s in stage.get("stageSittings", []) if s.get("date")]
        items.append(Item.build(
            source, title=f"Bill: {b.get('shortTitle', '')} – {stage_desc}",
            url=f"https://bills.parliament.uk/bills/{b.get('billId')}",
            published_at=_iso(b.get("lastUpdate")), fetched_at=ctx.now_iso,
            excerpt=f"Current stage: {stage_desc}. Sitting dates: {', '.join(d[:10] for d in sittings) or 'n/a'}. "
                    f"Act: {b.get('isAct')}. Withdrawn: {b.get('billWithdrawn')}.",
            version=str(stage.get("id", "")),
            extra={"bill_id": b.get("billId"), "stage": stage.get("description"), "is_act": b.get("isAct")},
        ))
    return items


def fetch_committee_publications(source: dict, ctx) -> list[Item]:
    data = ctx.http.get(COMMITTEE_PUBS_API, params=source.get("params", {})).json()
    items = []
    for p in data.get("items", []):
        committee = (p.get("committee") or {}).get("name", "")
        ptype = (p.get("type") or {}).get("name", "")
        url = p.get("additionalContentUrl") or f"https://committees.parliament.uk/publications/{p.get('id')}/"
        items.append(Item.build(
            source, title=f"{committee}: {p.get('description', '')}", url=url,
            published_at=_iso(p.get("publicationStartDate")), fetched_at=ctx.now_iso,
            excerpt=f"{ptype} published by {committee}.", version=str(p.get("id", "")),
            extra={"publication_id": p.get("id"), "type": ptype, "committee": committee},
        ))
    return items
