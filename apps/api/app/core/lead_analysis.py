"""Website analysis for a lead (Phase 11b.2): measured facts only, no AI and no tokens.

The lead's public website is read with the same safe reader as the Sales Researcher and the WordPress Developer
(app/ai/webcheck.py: public addresses only, robots.txt respected, a few pages, size and time limits; nothing is
posted and no hidden paths are probed). What was measured becomes *verified* findings, each with the page it was
measured on. A suggested score is built from those facts with fixed, documented rules (docs/lead-scoring.md); a
person accepts or changes it. Opinions stay out of here: Omar's assessment is saved separately and labelled.
"""

from __future__ import annotations

import urllib.parse
from datetime import datetime, timezone
from typing import Any

from app.ai.siteaudit import SECURITY_HEADERS, _page_view, _wordpress
from app.ai.webcheck import SOCIAL, crawl, fetch

PAGES = 3
SLOW_MS = 2000            # home page answer slower than this counts as slow
HEAVY_KB = 500            # home page HTML larger than this counts as heavy
OLD_YEARS = 2             # "© 2022" seen in 2025 or later: the site may not be looked after

AR = {
    "unreachable": "الموقع ما فتحش وقت الفحص: {error}",
    "robots": "ملف robots.txt بتاع الموقع مانع القراءة، فما اتقراش غير {pages} صفحة",
    "https_no": "الموقع مش شغال بـ HTTPS (الزوار بيشوفوا «غير آمن»)",
    "https_yes": "الموقع شغال بـ HTTPS",
    "redirect_no": "العنوان اللي بيبدأ بـ http:// ما بيحوّلش لـ https://",
    "wp": "معمول بووردبريس{version}",
    "wc": "فيه متجر ووكومرس{version}",
    "platform": "معمول على {platform}",
    "platform_unknown": "ما قدرناش نعرف الموقع معمول بإيه من الصفحات اللي اتقرت",
    "plugins": "إضافات ووردبريس ظاهرة: {count} ({names})",
    "speed": "الصفحة الرئيسية ردّت في {ms} مللي ثانية، وحجم الـ HTML {kb} ك.ب",
    "slow": "الصفحة الرئيسية بطيئة: ردّت في {ms} مللي ثانية (أكتر من {limit})",
    "heavy": "الـ HTML بتاع الصفحة الرئيسية تقيل: {kb} ك.ب",
    "blocking": "{count} سكريبت بيأخروا ظهور الصفحة (في الـ head من غير async/defer)",
    "lazy": "{count} صورة ما بتتحملش متأخر (lazy) في الصفحة الرئيسية",
    "viewport_no": "مفيش meta viewport: الموقع غالبًا مش مظبوط على الموبايل",
    "viewport_yes": "فيه meta viewport للموبايل",
    "seo": "ناقص في الصفحة الرئيسية: {items}",
    "seo_ok": "أساسيات SEO موجودة في الصفحة الرئيسية (العنوان، الوصف، H1 واحد، canonical، Open Graph)",
    "alt": "{count} من {total} صورة من غير نص بديل (alt)",
    "mixed": "{count} ملف بيتحمل بـ http:// جوه صفحة https (محتوى مختلط)",
    "headers": "ناقص {count} من رؤوس الأمان الأساسية ({names})",
    "powered": "السيرفر بيعلن نسخته: {value}",
    "year": "تذييل الموقع مكتوب فيه © {year}",
    "contact": "طرق تواصل عامة ظاهرة على الموقع: {items}",
    "contact_none": "ما لقيناش على الموقع إيميل ولا تليفون ولا واتساب ولا حسابات سوشيال",
    "analytics": "أدوات قياس موجودة: {items}",
    "analytics_none": "ما لقيناش Google Analytics ولا Meta Pixel",
    "cart": "فيه صفحات متجر/سلة: {items}",
}
EN = {
    "unreachable": "The website did not open during the check: {error}",
    "robots": "The site's robots.txt blocks reading, so only {pages} page(s) were read",
    "https_no": "The site does not use HTTPS (visitors see “Not secure”)",
    "https_yes": "The site uses HTTPS",
    "redirect_no": "The http:// address does not redirect to https://",
    "wp": "Built with WordPress{version}",
    "wc": "Has a WooCommerce store{version}",
    "platform": "Built on {platform}",
    "platform_unknown": "Could not tell what the site is built with from the pages read",
    "plugins": "WordPress plugins visible: {count} ({names})",
    "speed": "Home page answered in {ms} ms; its HTML is {kb} KB",
    "slow": "Home page is slow: answered in {ms} ms (over {limit})",
    "heavy": "Home page HTML is heavy: {kb} KB",
    "blocking": "{count} scripts delay the page from showing (in <head> without async/defer)",
    "lazy": "{count} images on the home page are not lazy-loaded",
    "viewport_no": "No meta viewport: the site is probably not set up for phones",
    "viewport_yes": "Has a meta viewport for phones",
    "seo": "Missing on the home page: {items}",
    "seo_ok": "SEO basics present on the home page (title, description, one H1, canonical, Open Graph)",
    "alt": "{count} of {total} images have no alt text",
    "mixed": "{count} files load over http:// inside an https page (mixed content)",
    "headers": "Missing {count} of the basic security headers ({names})",
    "powered": "The server announces its version: {value}",
    "year": "The site footer says © {year}",
    "contact": "Public contact channels on the site: {items}",
    "contact_none": "No email, phone, WhatsApp or social accounts found on the site",
    "analytics": "Measurement tools present: {items}",
    "analytics_none": "No Google Analytics or Meta Pixel found",
    "cart": "Has shop/cart pages: {items}",
}
SEO_AR = {"title": "عنوان الصفحة", "description": "الوصف (meta description)", "h1": "H1 واحد", "canonical": "canonical", "open_graph": "Open Graph"}
SEO_EN = {"title": "page title", "description": "meta description", "h1": "one H1", "canonical": "canonical", "open_graph": "Open Graph"}
PLATFORM_NAMES = {"shopify": "Shopify", "salla": "سلة (Salla)", "zid": "زد (Zid)", "wix": "Wix", "squarespace": "Squarespace"}


def _f(findings: list[dict], key: str, area: str, text: str, source: str) -> None:
    findings.append({"check_key": key, "area": area, "basis": "verified", "statement": text, "source_url": source})


def _reason(reasons: list[dict], factor: str, points: int, note: str) -> None:
    reasons.append({"factor": factor, "points": points, "basis": "verified", "note": note})


def analyze(url: str, *, lang: str = "ar", allow_private: bool = False, now: datetime | None = None) -> dict[str, Any]:
    """Read the site and return {"summary", "findings", "suggested"}. Findings are verified facts with their page."""
    T = AR if lang == "ar" else EN
    now = now or datetime.now(timezone.utc)
    out, pages = crawl(url, max_pages=PAGES, allow_private=allow_private)
    findings: list[dict] = []
    reasons: list[dict] = []
    site = out.get("final_url") or out.get("site") or url
    if not pages:
        err = "; ".join(e["error"] for e in out.get("errors", [])[:2]) or ("robots.txt" if out.get("blocked_by_robots") else "—")
        _f(findings, "site.reachable", "technical", T["unreachable"].format(error=err), out.get("site") or url)
        return {"summary": {"reachable": False, "errors": out.get("errors", []), "analyzed_at": now.isoformat()},
                "findings": findings, "suggested": {"reasons": [], "score": None}}

    home = pages[0]
    hv = _page_view(home)
    wp = _wordpress(pages)
    signals = set().union(*(p.raw_signals for p in pages))
    links = [link for p in pages for link, _ in p.links]
    if out.get("blocked_by_robots"):
        _f(findings, "site.robots", "technical", T["robots"].format(pages=len(pages)), site)

    # --- security / HTTPS
    https = home.url.startswith("https://")
    redirects = None
    if https:
        try:
            final, _, _, _ = fetch("http://" + home.url[len("https://"):], allow_private)
            redirects = final.startswith("https://")
        except Exception:  # noqa: BLE001 — not answering on plain http is fine
            redirects = None
    _f(findings, "site.https", "technical", T["https_yes"] if https else T["https_no"], home.url)
    if https and redirects is False:
        _f(findings, "site.redirect", "technical", T["redirect_no"], "http://" + home.url[len("https://"):])
    if not https or redirects is False:
        _reason(reasons, "HTTPS" if lang != "ar" else "HTTPS ناقص", 10, T["https_no"] if not https else T["redirect_no"])
    missing_headers = [name for key, name in SECURITY_HEADERS.items() if key not in home.headers]
    if len(missing_headers) >= 3:
        _f(findings, "site.headers", "technical", T["headers"].format(count=len(missing_headers), names=", ".join(missing_headers)), home.url)
    powered = home.headers.get("x-powered-by")
    if powered:
        _f(findings, "site.powered", "technical", T["powered"].format(value=powered[:60]), home.url)

    # --- platform
    if wp["detected"]:
        _f(findings, "site.wordpress", "wordpress", T["wp"].format(version=f" {wp['version']}" if wp["version"] else ""), home.url)
        if wp["plugins"]:
            names = ", ".join(p["name"] for p in wp["plugins"][:8])
            _f(findings, "site.plugins", "wordpress", T["plugins"].format(count=len(wp["plugins"]), names=names), home.url)
    if wp["woocommerce"] or "woocommerce" in signals:
        v = wp.get("woocommerce_version")
        _f(findings, "site.woocommerce", "ecommerce", T["wc"].format(version=f" {v}" if v else ""), home.url)
        _reason(reasons, "متجر ووكومرس" if lang == "ar" else "WooCommerce store", 25, T["wc"].format(version=""))
    elif wp["detected"]:
        _reason(reasons, "موقع ووردبريس" if lang == "ar" else "WordPress site", 20, T["wp"].format(version=""))
    others = [PLATFORM_NAMES[s] for s in ("shopify", "salla", "zid", "wix", "squarespace") if s in signals]
    if others and not wp["detected"]:
        _f(findings, "site.platform", "ecommerce" if set(others) & {"Shopify", "سلة (Salla)", "زد (Zid)"} else "design",
           T["platform"].format(platform=", ".join(others)), home.url)
        _reason(reasons, "منصة تانية (فرصة نقل)" if lang == "ar" else "Other platform (move opportunity)", 10, ", ".join(others))
    if not wp["detected"] and not others:
        _f(findings, "site.platform", "technical", T["platform_unknown"], home.url)
    carts = sorted({urllib.parse.urlsplit(l).path for l in links
                    if any(w in l.lower() for w in ("/cart", "/checkout", "/shop", "/product", "/basket", "/السلة", "/متجر"))})[:4]
    if carts:
        _f(findings, "site.cart", "ecommerce", T["cart"].format(items=", ".join(carts)), home.url)

    # --- speed
    _f(findings, "site.speed", "speed", T["speed"].format(ms=hv["ms"], kb=hv["size_kb"]), home.url)
    slow = hv["ms"] is not None and hv["ms"] > SLOW_MS
    heavy = hv["size_kb"] > HEAVY_KB
    if slow:
        _f(findings, "site.slow", "speed", T["slow"].format(ms=hv["ms"], limit=SLOW_MS), home.url)
    if heavy:
        _f(findings, "site.heavy", "speed", T["heavy"].format(kb=hv["size_kb"]), home.url)
    if hv["render_blocking_scripts"] >= 5:
        _f(findings, "site.blocking", "speed", T["blocking"].format(count=hv["render_blocking_scripts"]), home.url)
    if hv["images_not_lazy"] >= 5:
        _f(findings, "site.lazy", "speed", T["lazy"].format(count=hv["images_not_lazy"]), home.url)
    if slow or heavy or hv["render_blocking_scripts"] >= 5:
        _reason(reasons, "بطء في الموقع" if lang == "ar" else "Slow site", 10,
                T["slow"].format(ms=hv["ms"], limit=SLOW_MS) if slow else T["heavy"].format(kb=hv["size_kb"]) if heavy
                else T["blocking"].format(count=hv["render_blocking_scripts"]))

    # --- mobile
    _f(findings, "site.viewport", "mobile", T["viewport_yes"] if home.viewport else T["viewport_no"], home.url)
    if not home.viewport:
        _reason(reasons, "مش مظبوط على الموبايل" if lang == "ar" else "Not set up for phones", 15, T["viewport_no"])

    # --- SEO basics and images
    names = SEO_AR if lang == "ar" else SEO_EN
    missing = [names[k] for k, ok in (("title", bool(home.title)), ("description", hv["description"]), ("h1", hv["h1_count"] == 1),
                                      ("canonical", hv["canonical"]), ("open_graph", hv["open_graph"])) if not ok]
    _f(findings, "site.seo", "technical", T["seo"].format(items=", ".join(missing)) if missing else T["seo_ok"], home.url)
    if len(missing) >= 2:
        _reason(reasons, "أساسيات SEO ناقصة" if lang == "ar" else "SEO basics missing", 10, ", ".join(missing))
    if hv["images"] and hv["images_without_alt"] >= 3:
        _f(findings, "site.alt", "design", T["alt"].format(count=hv["images_without_alt"], total=hv["images"]), home.url)
    if hv["mixed_content"]:
        _f(findings, "site.mixed", "technical", T["mixed"].format(count=hv["mixed_content"]), home.url)

    # --- maintenance
    year = max((p.copyright_year for p in pages if p.copyright_year), default=None)
    if year:
        _f(findings, "site.year", "maintenance", T["year"].format(year=year), home.url)
        if now.year - year >= OLD_YEARS:
            _reason(reasons, "الموقع شكله مش متابَع" if lang == "ar" else "Site looks unmaintained", 10, T["year"].format(year=year))

    # --- contact and measurement
    contact = []
    if any(l.lower().startswith("mailto:") for l in links):
        contact.append("email" if lang != "ar" else "إيميل")
    if any(l.lower().startswith("tel:") for l in links):
        contact.append("phone" if lang != "ar" else "تليفون")
    if "whatsapp_link" in signals:
        contact.append("WhatsApp" if lang != "ar" else "واتساب")
    socials = sorted({d.split(".")[0] for l in links for d in SOCIAL if d in (urllib.parse.urlsplit(l).hostname or "")})
    contact += socials
    _f(findings, "site.contact", "contact", T["contact"].format(items=", ".join(contact)) if contact else T["contact_none"], home.url)
    if contact:
        _reason(reasons, "يتوصل له بطرق عامة" if lang == "ar" else "Reachable through public channels", 10, ", ".join(contact))
    analytics = [n for s, n in (("google_analytics", "Google Analytics/Tag Manager"), ("meta_pixel", "Meta Pixel")) if s in signals]
    _f(findings, "site.analytics", "conversion", T["analytics"].format(items=", ".join(analytics)) if analytics else T["analytics_none"], home.url)

    total = min(100, sum(r["points"] for r in reasons))
    summary = {
        "reachable": True, "final_url": home.url, "pages_read": [p.url for p in pages], "analyzed_at": now.isoformat(),
        "https": https, "http_redirects_to_https": redirects, "wordpress": wp["detected"], "wordpress_version": wp["version"],
        "woocommerce": bool(wp["woocommerce"] or "woocommerce" in signals), "platforms": others, "home_ms": hv["ms"],
        "home_kb": hv["size_kb"], "viewport": home.viewport, "seo_missing": missing, "copyright_year": year,
        "contact": contact, "analytics": analytics, "blocked_by_robots": out.get("blocked_by_robots", []),
    }
    return {"summary": summary, "findings": findings, "suggested": {"reasons": reasons, "score": total if reasons else None}}
