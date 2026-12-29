"""Technical review of a client's public WordPress / WooCommerce website (Phase 9.4, WordPress Developer).

Built on app/ai/webcheck.py, so every safety rule there applies (public addresses only, robots.txt,
limits). It only reads what any visitor's browser receives: the pages, their headers and the files they
reference. It never logs in, never posts, and never probes hidden paths (wp-login, xmlrpc, readme, REST
user lists...): looking for weaknesses on purpose is not a review.
"""

from __future__ import annotations

import http.client
import re
import ssl
import urllib.parse
from typing import Any

from app.ai.webcheck import BlockedAddress, Page, crawl, fetch

SECURITY_HEADERS = {
    "strict-transport-security": "hsts",
    "content-security-policy": "csp",
    "x-frame-options": "x_frame_options",
    "x-content-type-options": "x_content_type_options",
    "referrer-policy": "referrer_policy",
    "permissions-policy": "permissions_policy",
}
THEME_RE = re.compile(r"/wp-content/themes/([a-z0-9_.-]+)/", re.I)
PLUGIN_RE = re.compile(r"/wp-content/plugins/([a-z0-9_.-]+)/", re.I)


def _ver(url: str) -> str | None:
    v = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("ver", [None])[0]
    return v[:20] if v and re.fullmatch(r"[0-9][0-9a-z.\-]*", v) else None


def _wordpress(pages: list[Page]) -> dict[str, Any]:
    assets = [s for p in pages for s, _, _ in p.scripts if s != "inline"] + [s for p in pages for s in p.styles]
    gens = [p.generator for p in pages if p.generator]
    wp_version = next((m.group(1) for g in gens if (m := re.search(r"WordPress\s+([0-9.]+)", g))), None)
    wc_version = next((m.group(1) for g in gens if (m := re.search(r"WooCommerce\s+([0-9.]+)", g))), None)
    themes = list(dict.fromkeys(m.group(1) for a in assets if (m := THEME_RE.search(a))))
    plugins: dict[str, str | None] = {}
    for a in assets:
        m = PLUGIN_RE.search(a)
        if m:
            name = m.group(1)
            v = _ver(a)
            if name not in plugins or (v and not plugins[name]):
                plugins[name] = v
    detected = bool(themes or plugins or wp_version or any("/wp-content/" in a or "/wp-includes/" in a for a in assets))
    return {
        "detected": detected, "version": wp_version, "themes": themes[:3],
        "child_theme": len(themes) > 1,  # a child theme loads its parent's files too
        "plugins": [{"name": n, "version": v} for n, v in sorted(plugins.items())][:40],
        "woocommerce": "woocommerce" in plugins or wc_version is not None, "woocommerce_version": wc_version or plugins.get("woocommerce"),
    }


def _page_view(p: Page) -> dict[str, Any]:
    https = p.url.startswith("https://")
    return {
        "url": p.url, "status": p.status, "ms": p.ms, "size_kb": round(p.size / 1024, 1), "title": p.title,
        "scripts": len(p.scripts), "inline_scripts": sum(1 for s, _, _ in p.scripts if s == "inline"),
        "render_blocking_scripts": sum(1 for s, head, deferred in p.scripts if s != "inline" and head and not deferred),
        "styles": len(p.styles), "images": len(p.images),
        "images_without_alt": sum(1 for _, alt, _ in p.images if not alt),
        "images_not_lazy": sum(1 for _, _, lazy in p.images[1:] if not lazy),  # the first image is usually above the fold
        "mixed_content": sum(1 for s in [s for s, _, _ in p.scripts] + p.styles + [i for i, _, _ in p.images] if https and s.startswith("http://")),
        "h1_count": p.h1_count, "description": bool(p.description), "canonical": bool(p.canonical),
        "open_graph": p.open_graph, "robots_meta": p.robots_meta or None, "lang": p.lang or None,
    }


def audit_site(url: str, *, max_pages: int = 3, allow_private: bool = False) -> dict[str, Any]:
    out, pages = crawl(url, max_pages=max_pages, allow_private=allow_private)
    if not pages:
        return out
    home = pages[0]
    h = home.headers
    https = home.url.startswith("https://")
    redirects = None
    if https:
        # does the plain http:// address send visitors to https://? (one more request for the home page)
        plain = "http://" + home.url[len("https://"):]
        try:
            final, _, _, _ = fetch(plain, allow_private)
            redirects = final.startswith("https://")
        except (BlockedAddress, OSError, http.client.HTTPException, ssl.SSLError):
            redirects = None
    out.update({
        "final_url": home.url,
        "wordpress": _wordpress(pages),
        "security": {
            "https": https, "http_redirects_to_https": redirects,
            "headers": {name: (key in h) for key, name in SECURITY_HEADERS.items()},
            "server": h.get("server"), "x_powered_by": h.get("x-powered-by"),  # e.g. "PHP/7.4.33" tells everyone the PHP version
        },
        "pages": [_page_view(p) for p in pages],
        "home_text": home.text[:1200],
    })
    return out
