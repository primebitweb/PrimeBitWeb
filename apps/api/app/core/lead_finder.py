"""Finding new leads in public data (Phase 13.1).

Three goals, three kinds of lead:
- no_website: businesses without a website of their own (a new website);
- improve_website: businesses with one (each new lead's site is then read by the website analysis of Phase 11b.2,
  and its score follows what was measured: a weaker site is a bigger opportunity);
- partners: agencies, software and design companies to work with (subcontracting, white-label, referrals).

Source: Overture Maps Foundation, places theme (open data, CDLA Permissive 2.0 / Apache 2.0; it holds businesses, not
people's personal data). A campaign is one city (a box of coordinates), some industries, filters and limits.

- The city's places are read once per Overture release with DuckDB, only the rows inside the box (Overture's files
  are public on S3), and kept in data/overture/<release>/ as a small Parquet file; later steps read that file.
- Scan: how many places per industry, how many have no website of their own, how many can be reached.
- Preview: the places an import would add now (already known ones, do-not-contact ones and the limits applied).
- Import: adds them as new leads (source "public_data"), with a score from fixed rules. Nothing contacts anyone.

Rules only, no AI, no tokens. One job runs at a time, in the background.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import ROOT_DIR, Settings
from app.core.leadkeys import SHARED_HOSTS, domain_of, dnc_matches, duplicates, email_key
from app.core.phone import InvalidPhone, normalize_phone
from app.models import Lead, LeadCampaign, User

logger = logging.getLogger("app.lead_finder")

STAC_CATALOG = "https://stac.overturemaps.org/catalog.json"
S3_PLACES = "s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
LICENSE = "Overture Maps Foundation, places (CDLA Permissive 2.0)"
JOB_STALE = timedelta(minutes=30)
PREVIEW_ROWS = 200

# City presets: country, names, and a box (west, south, east, north) around the city.
CITIES: dict[str, dict[str, Any]] = {
    "mansoura": {"country": "EG", "name": "Mansoura", "name_ar": "المنصورة", "box": (31.33, 31.00, 31.43, 31.08)},
    "cairo": {"country": "EG", "name": "Cairo", "name_ar": "القاهرة", "box": (31.15, 29.95, 31.55, 30.18)},
    "giza": {"country": "EG", "name": "Giza", "name_ar": "الجيزة", "box": (30.90, 29.95, 31.25, 30.10)},
    "alexandria": {"country": "EG", "name": "Alexandria", "name_ar": "الإسكندرية", "box": (29.80, 31.10, 30.10, 31.33)},
    "tanta": {"country": "EG", "name": "Tanta", "name_ar": "طنطا", "box": (30.96, 30.76, 31.04, 30.82)},
    "zagazig": {"country": "EG", "name": "Zagazig", "name_ar": "الزقازيق", "box": (31.47, 30.55, 31.54, 30.61)},
    "riyadh": {"country": "SA", "name": "Riyadh", "name_ar": "الرياض", "box": (46.55, 24.50, 46.90, 24.95)},
    "jeddah": {"country": "SA", "name": "Jeddah", "name_ar": "جدة", "box": (39.08, 21.35, 39.30, 21.75)},
    "dammam": {"country": "SA", "name": "Dammam & Khobar", "name_ar": "الدمام والخبر", "box": (49.95, 26.25, 50.25, 26.50)},
    "mecca": {"country": "SA", "name": "Mecca", "name_ar": "مكة", "box": (39.75, 21.33, 39.95, 21.50)},
}
COUNTRIES = {"EG": ("Egypt", "مصر", "EGP"), "SA": ("Saudi Arabia", "السعودية", "SAR")}

# Industries: words looked for in Overture's category labels (basic_category, taxonomy). The first match wins.
INDUSTRIES: dict[str, dict[str, str]] = {
    "restaurants": {"name": "Restaurants & cafés", "name_ar": "مطاعم وكافيهات",
                    "words": r"restaurant|cafe|coffee|bakery|eatery|fast_food|juice|dessert|pizza|burger|sweet|food_"},
    "medical": {"name": "Clinics & dentists", "name_ar": "عيادات وأطباء أسنان",
                "words": r"dentist|dental|clinic|doctor|medical|physiotherap|optician|laborator|dermatolog|pediatric"},
    "beauty": {"name": "Beauty salons & spas", "name_ar": "صالونات تجميل وسبا",
               "words": r"beauty|salon|barber|spa\b|nail|hair|cosmetic|makeup"},
    "fitness": {"name": "Gyms & sports", "name_ar": "جيم ورياضة", "words": r"gym|fitness|yoga|martial|sports_club|sport_club|swimming"},
    "fashion": {"name": "Clothing & fashion shops", "name_ar": "محلات ملابس وموضة",
                "words": r"clothing|fashion|shoe|boutique|apparel|jewel|accessor|bridal|tailor"},
    "real_estate": {"name": "Real estate", "name_ar": "عقارات", "words": r"real_estate|property|realtor|apartment|construction|contractor"},
    "hotels": {"name": "Hotels & stays", "name_ar": "فنادق وإقامة", "words": r"hotel|lodging|resort|hostel|motel|guest_house"},
    "education": {"name": "Schools & training", "name_ar": "مدارس ومراكز تدريب",
                  "words": r"school|education|training|academy|tutor|language|kindergarten|nursery|college|course"},
    "automotive": {"name": "Car services", "name_ar": "خدمات السيارات",
                   "words": r"car_|auto|automotive|garage|tire|tyre|mechanic|vehicle"},
    "furniture": {"name": "Furniture & décor", "name_ar": "أثاث وديكور",
                  "words": r"furniture|decor|interior|kitchen|home_improvement|carpet|lighting|curtain"},
}
# Partner companies (goal "partners"): businesses PrimeBitWeb can work with rather than sell to.
PARTNERS: dict[str, dict[str, str]] = {
    "agencies": {"name": "Marketing & advertising agencies", "name_ar": "وكالات تسويق وإعلان",
                 "words": r"marketing|advertising|public_relations|media_agency|branding|social_media_agency|agency"},
    "software": {"name": "Software & IT companies", "name_ar": "شركات برمجة وتقنية",
                 "words": r"software|it_service|information_technology|computer|web_design|web_develop|app_develop|technology"},
    "creative": {"name": "Design, print & photo studios", "name_ar": "تصميم وطباعة وتصوير",
                 "words": r"graphic_design|printing|print_shop|signage|photograph|video_production|studio"},
}
GOALS = {"no_website": INDUSTRIES, "improve_website": INDUSTRIES, "partners": PARTNERS}
_RX = {k: re.compile(v["words"]) for k, v in INDUSTRIES.items()}
_PRX = {k: re.compile(v["words"]) for k, v in PARTNERS.items()}
CLOSED = {"permanently_closed", "closed", "temporarily_closed"}


class FinderError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


# ---------- reading the places ----------

def latest_release(timeout: int = 20) -> str:
    try:
        with urllib.request.urlopen(STAC_CATALOG, timeout=timeout) as r:   # noqa: S310 — fixed https URL
            latest = json.loads(r.read().decode("utf-8")).get("latest")
    except Exception as e:  # noqa: BLE001
        raise FinderError("overture_unreachable", f"Could not read Overture's release list: {type(e).__name__}") from None
    if not isinstance(latest, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]+", latest):
        raise FinderError("overture_unreachable", "Overture's release list did not name a release")
    return latest


def _data_dir(settings: Settings) -> Path:
    return Path(settings.leads_data_dir) if settings.leads_data_dir else ROOT_DIR / "data" / "overture"


def _box(c: LeadCampaign) -> tuple[float, float, float, float]:
    return float(c.min_lon), float(c.min_lat), float(c.max_lon), float(c.max_lat)


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


COLUMNS = """
    id, names.primary AS name, basic_category AS category, taxonomy.primary AS category2,
    array_to_string(taxonomy.hierarchy, ' ') AS hierarchy, confidence, operating_status,
    websites, socials, emails, phones, addresses[1].freeform AS address, addresses[1].locality AS locality,
    bbox.xmin AS lon, bbox.ymin AS lat
"""


def area_file(settings: Settings, c: LeadCampaign) -> tuple[str, Path]:
    """The city's places as a local Parquet file (read from Overture the first time). Returns (release, file)."""
    import duckdb

    local = settings.overture_places_path
    release = "local" if local else (settings.overture_release or latest_release())
    w, s, e, n = _box(c)
    key = hashlib.sha1(f"{w:.5f},{s:.5f},{e:.5f},{n:.5f}".encode()).hexdigest()[:10]
    out = _data_dir(settings) / release / f"{c.city}-{key}.parquet"
    if out.exists() and not local:
        return release, out
    out.parent.mkdir(parents=True, exist_ok=True)
    src = local or S3_PLACES.format(release=release)
    con = duckdb.connect()
    try:
        con.execute("SET memory_limit='1GB'; SET threads=4;")
        if not local:
            con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
        tmp = out.with_suffix(".tmp")
        con.execute(f"""COPY (SELECT {COLUMNS} FROM read_parquet({_q(src)})
                         WHERE bbox.xmin BETWEEN {w} AND {e} AND bbox.ymin BETWEEN {s} AND {n})
                        TO {_q(str(tmp))} (FORMAT parquet)""")
        tmp.replace(out)
    except FinderError:
        raise
    except Exception as e2:  # noqa: BLE001
        logger.exception("Reading Overture places failed")
        raise FinderError("overture_read_failed", f"Could not read the places: {str(e2)[:300]}") from None
    finally:
        con.close()
    return release, out


def read_rows(path: Path) -> list[dict[str, Any]]:
    import duckdb

    con = duckdb.connect()
    try:
        cur = con.execute(f"SELECT * FROM read_parquet({_q(str(path))})")
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


# ---------- deciding about one place ----------

def industry_of(row: dict[str, Any], goal: str = "no_website") -> str | None:
    text = " ".join(str(row.get(k) or "") for k in ("category", "category2", "hierarchy")).lower()
    rxs = _PRX if goal == "partners" else _RX
    return next((k for k, rx in rxs.items() if rx.search(text)), None)


def _own_site(urls: list[str] | None) -> str | None:
    for u in urls or []:
        d = domain_of(u)
        if d and d.split("/")[0] not in SHARED_HOSTS:
            return u[:255]
    return None


def _phone(values: list[str] | None, country: str) -> str | None:
    for v in values or []:
        try:
            return normalize_phone(str(v), country)
        except InvalidPhone:
            continue
    return None


def _email(values: list[str] | None) -> str | None:
    for v in values or []:
        if isinstance(v, str) and re.fullmatch(r"[^@\s]{1,64}@[^@\s]+\.[a-zA-Z]{2,}", v.strip()):
            return email_key(v)[:254]
    return None


def _reason(factor: str, points: int, note: str = "Overture Maps places data") -> dict[str, Any]:
    return {"factor": factor, "points": points, "basis": "verified", "note": note}


def place(row: dict[str, Any], country: str, goal: str = "no_website") -> dict[str, Any]:
    """What a campaign needs from one Overture row, and its score (fixed rules, per goal; see docs/lead-scoring.md)."""
    site = _own_site(row.get("websites"))
    social = next((u for u in (row.get("socials") or []) + (row.get("websites") or []) if u and not _own_site([u])), None)
    phone, email = _phone(row.get("phones"), country), _email(row.get("emails"))
    reasons = []
    if goal == "partners":
        reasons.append(_reason("Possible partner company", 30, "Overture category"))
        if site:
            reasons.append(_reason("Has its own website (established)", 15))
    elif goal == "improve_website":
        if site:
            reasons.append(_reason("Has a website to check and improve", 10))
    elif not site:
        reasons.append(_reason("No website of its own" + (" (social page only)" if social else ""), 35 if social else 40))
    if phone:
        reasons.append(_reason("Phone listed", 15))
    if social:
        reasons.append(_reason("Social media page", 10 if goal != "improve_website" else 5))
    if email:
        reasons.append(_reason("Email listed", 10))
    if goal != "partners":
        reasons.append(_reason("Business in a target industry", 10, "Overture category"))
    score = min(100, sum(r["points"] for r in reasons))
    return {
        "ref": f"overture:{row['id']}", "name": (row.get("name") or "").strip()[:200], "industry": industry_of(row, goal),
        "category": row.get("category") or row.get("category2"), "website": site, "social": (social or None) and social[:255],
        "phone": phone, "email": email, "address": (row.get("address") or None) and str(row["address"])[:300],
        "locality": row.get("locality"), "confidence": round(float(row.get("confidence") or 0), 2),
        "lat": row.get("lat"), "lon": row.get("lon"), "score": score, "reasons": reasons,
        "priority": "high" if score >= 60 else "normal" if score >= 40 else "low",
    }


def _open(row: dict[str, Any]) -> bool:
    return (row.get("operating_status") or "open") not in CLOSED and float(row.get("confidence") or 0) > 0 and bool(row.get("name"))


def scan(rows: list[dict[str, Any]], c: LeadCampaign) -> dict[str, Any]:
    """Counts per industry (businesses to sell to) and per partner type, with and without their own website."""
    def blank() -> dict[str, int]:
        return {"total": 0, "without_website": 0, "with_website": 0, "reachable": 0}

    counts = {k: blank() for k in INDUSTRIES}
    partners = {k: blank() for k in PARTNERS}
    other: dict[str, int] = {}
    total = 0
    for r in rows:
        if not _open(r):
            continue
        total += 1
        k, pk = industry_of(r), industry_of(r, "partners")
        if k is None and pk is None:
            label = r.get("category") or r.get("category2") or "unknown"
            other[label] = other.get(label, 0) + 1
            continue
        p = place(r, c.country)
        for bucket, key in ((counts, k), (partners, pk)):
            if key is None:
                continue
            bucket[key]["total"] += 1
            bucket[key]["with_website" if p["website"] else "without_website"] += 1
            bucket[key]["reachable"] += 1 if (p["phone"] or p["email"] or p["social"]) else 0
    return {"places": total, "industries": counts, "partners": partners,
            "other_categories": sorted(({"category": k, "count": v} for k, v in other.items()), key=lambda x: -x["count"])[:15]}


def eligible(rows: list[dict[str, Any]], c: LeadCampaign) -> list[dict[str, Any]]:
    groups = GOALS[c.goal]
    wanted = set(k for k in (c.industries or []) if k in groups) or set(groups)
    out = []
    for r in rows:
        if not _open(r) or float(r.get("confidence") or 0) < float(c.min_confidence):
            continue
        k = industry_of(r, c.goal)
        if k not in wanted:
            continue
        p = place(r, c.country, c.goal)
        if c.goal == "no_website" and p["website"]:
            continue
        if c.goal == "improve_website" and not p["website"]:
            continue
        if c.require_contact and not (p["phone"] or p["email"] or p["social"]):
            continue
        out.append(p)
    out.sort(key=lambda p: (-p["score"], -p["confidence"], p["name"]))
    return out


def imported_today(db: Session, settings: Settings) -> int:
    start = datetime.now(settings.company_tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(Lead).where(Lead.campaign_id.is_not(None), Lead.created_at >= start)) or 0


def room(db: Session, settings: Settings, c: LeadCampaign) -> dict[str, int]:
    left_total = max(0, c.total_limit - c.imported_count)
    left_today = max(0, settings.leads_daily_import_limit - imported_today(db, settings))
    return {"run": min(c.per_run_limit, left_total, left_today), "campaign_left": left_total, "today_left": left_today}


def pick(db: Session, settings: Settings, c: LeadCampaign, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The places an import would add now, and why others are left out."""
    cands = eligible(rows, c)
    lim = room(db, settings, c)
    refs = {p["ref"] for p in cands}
    known_refs = set(db.scalars(select(Lead.external_ref).where(Lead.external_ref.in_(refs)))) if refs else set()
    chosen, skipped = [], {"known": 0, "duplicate": 0, "do_not_contact": 0}
    seen: set[str] = set()
    for p in cands:
        if len(chosen) >= lim["run"]:
            break
        if p["ref"] in known_refs:
            skipped["known"] += 1
            continue
        dom = domain_of(p["website"] or p["social"])
        keys = {x for x in (p["phone"], p["email"], dom) if x}
        if keys & seen or duplicates(db, email=p["email"], phone=p["phone"], domain=dom, limit=1):
            skipped["duplicate"] += 1
            continue
        if dnc_matches(db, email=p["email"], phone=p["phone"], domain=dom):
            skipped["do_not_contact"] += 1
            continue
        seen |= keys
        chosen.append(p)
    return {"eligible": len(cands), "places": chosen, "skipped": skipped, "limits": lim}


SERVICE = {"no_website": "New website", "improve_website": "Website improvement", "partners": "Partnership (subcontracting / white-label)"}
NEXT = {"no_website": "Check their social page, then prepare a website offer",
        "improve_website": "Review the website analysis, then prepare an improvement offer",
        "partners": "Check their work, then propose a partnership"}


def analyze_leads(db: Session, settings: Settings, lead_ids: list[str], user: User | None) -> int:
    """Read each new lead's website (Phase 11b.2 analysis, no AI) and score it from what was measured: the analysis'
    reasons plus the campaign's contact reasons. A site that does not open keeps the campaign's score."""
    from app.api.v1.lead_research import save_analysis
    from app.core.lead_analysis import analyze

    done = 0
    for lid in lead_ids:
        lead = db.get(Lead, lid)
        if lead is None or not lead.website:
            continue
        now = datetime.now(timezone.utc)
        try:
            result = analyze(lead.website, lang=user.preferred_language if user else "ar",
                             allow_private=settings.research_allow_private_hosts, now=now)
        except Exception:  # noqa: BLE001 — one site must not stop the others
            logger.exception("Website analysis failed for %s", lead.website)
            continue
        save_analysis(db, lead, result, user=user, now=now)
        sug = result["suggested"]
        if sug.get("score") is not None:
            keep = [x for x in (lead.score_reasons or []) if x["factor"] in ("Phone listed", "Email listed",
                                                                             "Business in a target industry")]
            lead.score_reasons = sug["reasons"] + keep
            lead.score = min(100, sum(x["points"] for x in lead.score_reasons))
            lead.scored_at, lead.scored_by = now, "website analysis + campaign rules"
            lead.priority = "high" if lead.score >= 60 else "normal" if lead.score >= 40 else "low"
        db.commit()
        done += 1
    return done


def import_places(db: Session, settings: Settings, c: LeadCampaign, rows: list[dict[str, Any]], user: User | None,
                  release: str) -> dict[str, Any]:
    r = pick(db, settings, c, rows)
    country, _, currency = COUNTRIES[c.country]
    city = CITIES.get(c.city, {}).get("name") or c.city
    now = datetime.now(timezone.utc)
    added = []
    for p in r["places"]:
        notes = "\n".join(x for x in (
            f"Found by {c.code} in {LICENSE}, release {release}.",
            f"Category: {p['category']}" if p["category"] else None,
            f"Address: {p['address']}" if p["address"] else None,
            f"Location: {p['lat']:.5f}, {p['lon']:.5f}" if p["lat"] is not None else None,
        ) if x)
        site = p["website"] or p["social"]
        lead = Lead(name=p["name"], phone=p["phone"], email=p["email"], website=site, domain=domain_of(site), country=country,
                    city=city, industry=GOALS[c.goal][p["industry"]]["name"], service=SERVICE[c.goal], source="public_data",
                    stage="new", currency=currency, next_action=NEXT[c.goal],
                    notes=notes, score=p["score"], score_reasons=p["reasons"], scored_at=now, scored_by=f"{c.code} (rules)",
                    priority=p["priority"], found_at=now, campaign_id=c.id, external_ref=p["ref"],
                    created_by_user_id=user.id if user else None)
        db.add(lead)
        db.flush()
        added.append({"id": str(lead.id), "name": lead.name, "score": lead.score})
    c.imported_count += len(added)
    analyzed = 0
    if c.goal == "improve_website" and c.analyze_websites and added:
        db.commit()   # the leads are kept even if reading a website fails later
        analyzed = analyze_leads(db, settings, [a["id"] for a in added], user)
    result = {"added": len(added), "leads": added[:50], "eligible": r["eligible"], "skipped": r["skipped"], "limits": r["limits"],
              "release": release, "analyzed": analyzed}
    audit.record(db, "lead_campaign.imported", user=user, entity_type="lead_campaign", entity_id=c.id,
                 details={"code": c.code, "added": len(added), "skipped": r["skipped"], "release": release})
    return result


# ---------- the background job ----------

_job_lock = threading.Lock()


def busy(db: Session) -> LeadCampaign | None:
    """The campaign whose job is running (a job older than JOB_STALE is treated as stopped)."""
    since = datetime.now(timezone.utc) - JOB_STALE
    return db.scalar(select(LeadCampaign).where(LeadCampaign.job.in_(("scanning", "previewing", "importing")),
                                                 LeadCampaign.job_started_at >= since).limit(1))


def run_job(engine: Engine, settings: Settings, campaign_id, kind: str, user_id) -> None:
    """Scan, preview or import one campaign (called in a thread). Never raises: failures are saved on the campaign."""
    from app.core.approvals import get_controls
    from app.core.notify import notify

    with _job_lock, Session(engine) as db:
        c = db.get(LeadCampaign, campaign_id)
        user = db.get(User, user_id) if user_id else None
        if c is None:
            return
        try:
            release, path = area_file(settings, c)
            rows = read_rows(path)
            now = datetime.now(timezone.utc)
            c.release = release
            if kind == "scan":
                c.scan, c.scanned_at = {**scan(rows, c), "release": release}, now
                msg = f"{c.code}: {c.scan['places']} places scanned"
            elif kind == "preview":
                r = pick(db, settings, c, rows)
                c.preview = {**r, "places": r["places"][:PREVIEW_ROWS], "release": release}
                c.previewed_at = now
                msg = f"{c.code}: {len(r['places'])} places would be added"
            else:
                if get_controls(db).emergency_stop:
                    raise FinderError("emergency_stop", "The emergency stop is on")
                c.last_import, c.last_import_at = import_places(db, settings, c, rows, user, release), now
                c.preview = None
                msg = f"{c.code}: {c.last_import['added']} new leads added"
            c.job, c.job_error = "idle", None
            if user is not None and kind != "preview":
                notify(db, [user], "leads.campaign_done", title=msg,
                       params={"code": c.code, "name": c.name, "kind": kind,
                               "n": c.scan["places"] if kind == "scan" else c.last_import["added"]},
                       link=f"/leads/campaigns/{c.id}", entity=("lead_campaign", c.id))
            db.commit()
        except Exception as e:  # noqa: BLE001
            db.rollback()
            c = db.get(LeadCampaign, campaign_id)
            if c is None:
                return
            code, message = (e.code, e.message) if isinstance(e, FinderError) else ("internal_error", "Something went wrong")
            if not isinstance(e, FinderError):
                logger.exception("Lead campaign job failed")
            c.job, c.job_error = "failed", f"{code}: {message}"[:500]
            db.commit()


def start_job(engine: Engine, settings: Settings, campaign_id, kind: str, user_id) -> threading.Thread:
    t = threading.Thread(target=run_job, args=(engine, settings, campaign_id, kind, user_id), name=f"lead-campaign-{kind}", daemon=True)
    t.start()
    return t
