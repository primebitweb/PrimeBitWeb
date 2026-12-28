"""Reading public web pages safely for the Sales Researcher (Phase 9.3).

Only the website already saved on a lead is read: no search engine, no API key, no new package.

Safety rules (every one is tested):
- http/https on the standard ports only; no user/password in the address.
- The host name is resolved first and every address must be public. Loopback, private networks
  (10/8, 172.16/12, 192.168/16), link-local (169.254/16 — cloud metadata), carrier-grade NAT,
  multicast and reserved ranges are refused. The connection is then made **to the checked IP**
  (the Host header and TLS name stay the site's), so a second DNS answer cannot point it elsewhere.
- Redirects are followed by hand (at most 3) and each new address is checked again.
- robots.txt is read and respected for our user agent.
- At most `max_pages` pages from the same site, 1.5 MB and 10 seconds each; HTML only.
- Nothing is sent but a GET with our user agent: no cookies, no forms, no scripts run.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import time
import urllib.parse
import urllib.robotparser
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

USER_AGENT = "PrimeBitWebResearch/1.0 (business website review; respects robots.txt)"
MAX_BYTES = 1_500_000
TIMEOUT = 10
MAX_REDIRECTS = 3
TEXT_PER_PAGE = 2500
# pages worth a look after the home page, by words in the link or its path (English and Arabic)
INTERESTING = ("about", "من-نحن", "من نحن", "contact", "اتصل", "تواصل", "shop", "store", "متجر", "products", "منتجات",
               "services", "خدمات", "pricing", "الأسعار", "cart", "السلة")


class BlockedAddress(ValueError):
    """The address is not a public web address we may read."""


@dataclass
class Page:
    url: str
    status: int | None = None
    ms: int | None = None
    title: str = ""
    description: str = ""
    lang: str = ""
    headings: list[str] = field(default_factory=list)
    text: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)  # (absolute url, link text)
    generator: str = ""
    viewport: bool = False
    raw_signals: set[str] = field(default_factory=set)
    error: str | None = None


def _public_ip(ip: str, allow_private: bool) -> bool:
    a = ipaddress.ip_address(ip)
    if allow_private:
        return True
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_global and not (a.is_multicast or a.is_reserved or a.is_loopback or a.is_link_local or a.is_private)


def check_url(url: str, allow_private: bool = False) -> tuple[urllib.parse.SplitResult, str]:
    """Validate an address and return it with the public IP to connect to. Raises BlockedAddress."""
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise BlockedAddress("only http and https web addresses")
    if u.username or u.password:
        raise BlockedAddress("addresses with a user name or password are not read")
    port = u.port or (443 if u.scheme == "https" else 80)
    if port not in (80, 443) and not allow_private:
        raise BlockedAddress("only the standard web ports")
    try:
        infos = socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise BlockedAddress(f"the site name does not resolve ({e.strerror})") from None
    ips = [i[4][0] for i in infos]
    if not ips or not all(_public_ip(ip, allow_private) for ip in ips):
        raise BlockedAddress("the site points to a private or reserved network address")
    return u, ips[0]


class _Pinned(http.client.HTTPSConnection):
    """HTTPS to a checked IP, with the real host name for SNI and certificate checks."""

    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


def fetch(url: str, allow_private: bool = False, accept_html_only: bool = True) -> tuple[str, int, bytes, str]:
    """GET one address safely. Returns (final url, status, body, content type)."""
    for _ in range(MAX_REDIRECTS + 1):
        u, ip = check_url(url, allow_private)
        port = u.port or (443 if u.scheme == "https" else 80)
        conn_cls = _Pinned if u.scheme == "https" else _PinnedHTTP
        conn = conn_cls(u.hostname, ip, port, TIMEOUT)
        try:
            path = urllib.parse.urlunsplit(("", "", u.path or "/", u.query, ""))
            conn.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.8",
                                               "Accept-Language": "ar,en;q=0.8", "Connection": "close"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urllib.parse.urljoin(url, r.getheader("Location"))
                continue
            ctype = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
            if accept_html_only and r.status == 200 and ctype not in ("text/html", "application/xhtml+xml"):
                return url, r.status, b"", ctype
            body = r.read(MAX_BYTES + 1)[:MAX_BYTES]
            return url, r.status, body, ctype
        finally:
            conn.close()
    raise BlockedAddress("too many redirects")


class _Extract(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe"}

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.p = base, Page(url=base)
        self._skip = 0
        self._in = ""
        self._link: str | None = None
        self._link_text: list[str] = []
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag in self.SKIP:
            self._skip += 1
        if tag == "html" and a.get("lang"):
            self.p.lang = a["lang"][:10]
        if tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name in ("description", "og:description") and not self.p.description:
                self.p.description = a.get("content", "")[:300]
            elif name == "generator":
                self.p.generator = a.get("content", "")[:80]
            elif name == "viewport":
                self.p.viewport = True
        for attr in ("src", "href"):
            v = a.get(attr, "").lower()
            for sig, marks in SIGNALS.items():
                if any(m in v for m in marks):
                    self.p.raw_signals.add(sig)
        if tag in ("title", "h1", "h2"):
            self._in = tag
        if tag == "a" and a.get("href"):
            self._link = urllib.parse.urljoin(self.base, a["href"])
            self._link_text = []

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == self._in:
            self._in = ""
        if tag == "a" and self._link:
            self.p.links.append((self._link, " ".join(self._link_text).strip()[:80]))
            self._link = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        d = " ".join(data.split())
        if not d:
            return
        if self._in == "title":
            self.p.title = (self.p.title + " " + d).strip()[:200]
        elif self._in in ("h1", "h2") and len(self.p.headings) < 12:
            self.p.headings.append(d[:150])
        if self._link is not None:
            self._link_text.append(d)
        self._text.append(d)


# what a page's code says about how the site is built (asset paths and generator tags)
SIGNALS = {
    "wordpress": ("/wp-content/", "/wp-includes/", "wp-json"),
    "woocommerce": ("woocommerce", "/wc-", "wc-ajax"),
    "shopify": ("cdn.shopify.com", "myshopify.com"),
    "salla": ("salla.sa", "cdn.salla", "salla.network"),
    "zid": ("zid.store", "zid.sa"),
    "wix": ("wixstatic.com", "wix.com"),
    "squarespace": ("squarespace.com", "sqspcdn"),
    "whatsapp_link": ("wa.me/", "api.whatsapp.com", "whatsapp://"),
    "google_analytics": ("googletagmanager.com", "google-analytics.com"),
    "meta_pixel": ("connect.facebook.net",),
}
SOCIAL = ("facebook.com", "instagram.com", "tiktok.com", "x.com", "twitter.com", "linkedin.com", "youtube.com", "snapchat.com")


def parse(url: str, body: bytes) -> Page:
    html = body.decode("utf-8", errors="replace")
    x = _Extract(url)
    try:
        x.feed(html)
        x.close()
    except Exception:  # noqa: BLE001 — a broken page still gives what was read so far
        pass
    p = x.p
    p.text = " ".join(x._text)[:TEXT_PER_PAGE]
    if p.generator:
        g = p.generator.lower()
        for sig in ("wordpress", "woocommerce", "wix", "shopify"):
            if sig in g:
                p.raw_signals.add(sig)
    return p


def _same_site(a: str, b: str) -> bool:
    ha, hb = urllib.parse.urlsplit(a).hostname or "", urllib.parse.urlsplit(b).hostname or ""
    strip = lambda h: h[4:] if h.startswith("www.") else h  # noqa: E731
    return strip(ha) == strip(hb)


def _robots(root: str, allow_private: bool) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    try:
        _, status, body, _ = fetch(urllib.parse.urljoin(root, "/robots.txt"), allow_private, accept_html_only=False)
    except (BlockedAddress, OSError, http.client.HTTPException):
        return None  # no robots.txt we can read → the usual web convention is that pages may be read
    if status >= 400:
        return None
    rp.parse(body.decode("utf-8", errors="replace").splitlines())
    return rp


def check_site(url: str, *, max_pages: int = 4, allow_private: bool = False) -> dict[str, Any]:
    """Read a business website (home page + a few interesting pages) and describe it with sources."""
    if not re.match(r"^https?://", url.strip(), re.I):
        url = "https://" + url.strip()
    out: dict[str, Any] = {"site": url, "pages": [], "blocked_by_robots": [], "errors": []}
    try:
        check_url(url, allow_private)
    except BlockedAddress as e:
        out["errors"].append({"url": url, "error": str(e)})
        return out
    robots = _robots(url, allow_private)
    queue, seen, pages = [url], set(), []
    while queue and len(pages) < max_pages:
        target = queue.pop(0)
        key = target.split("#")[0].rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        if robots is not None and not robots.can_fetch(USER_AGENT, target):
            out["blocked_by_robots"].append(target)
            continue
        start = time.monotonic()
        try:
            final, status, body, ctype = fetch(target, allow_private)
        except (BlockedAddress, OSError, http.client.HTTPException, ssl.SSLError) as e:
            out["errors"].append({"url": target, "error": str(e)[:200]})
            if not pages and target == url and url.startswith("https://"):
                queue.insert(0, "http://" + url[len("https://"):])  # some small sites still have no HTTPS
            continue
        p = parse(final, body) if body else Page(url=final)
        p.status, p.ms = status, int((time.monotonic() - start) * 1000)
        pages.append(p)
        if len(pages) == 1:
            out["final_url"] = final
            for link, text in p.links:
                hay = (link + " " + text).lower()
                if _same_site(final, link) and any(w in hay for w in INTERESTING) and link.split("#")[0].rstrip("/") not in seen:
                    queue.append(link.split("#")[0])
            queue = list(dict.fromkeys(queue))[: max_pages + 4]
    signals = set().union(*(p.raw_signals for p in pages)) if pages else set()
    socials = sorted({d for p in pages for link, _ in p.links for d in SOCIAL if d in (urllib.parse.urlsplit(link).hostname or "")})
    home = pages[0] if pages else None
    out.update({
        "https": bool(home and home.url.startswith("https://")),
        "mobile_viewport": bool(home and home.viewport),
        "platform": sorted(s for s in signals if s in ("wordpress", "woocommerce", "shopify", "salla", "zid", "wix", "squarespace")),
        "has_whatsapp_link": "whatsapp_link" in signals,
        "analytics": sorted(s for s in signals if s in ("google_analytics", "meta_pixel")),
        "social": socials,
        "pages": [{"url": p.url, "status": p.status, "ms": p.ms, "title": p.title, "description": p.description, "lang": p.lang,
                   "headings": p.headings, "text": p.text} for p in pages],
    })
    return out
