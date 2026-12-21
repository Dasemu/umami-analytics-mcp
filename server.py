import os
import threading
from datetime import datetime, timezone

import httpx
from mcp.server.mcpserver import MCPServer

UMAMI_HOST = os.environ["UMAMI_HOST"].rstrip("/")
UMAMI_USERNAME = os.environ["UMAMI_USERNAME"]
UMAMI_PASSWORD = os.environ["UMAMI_PASSWORD"]
# remote-mcp-manager injects HOST/PORT; BIND_HOST/BIND_PORT remain for standalone runs.
BIND_HOST = os.environ.get("HOST") or os.environ.get("BIND_HOST", "127.0.0.1")
BIND_PORT = int(os.environ.get("PORT") or os.environ.get("BIND_PORT", "8083"))

# Umami 3 metric types. Umami 2 used "url" for what is now "path": both are accepted and
# the server falls back to the other name if the instance rejects one.
METRIC_TYPES = {
    "path", "url", "fullPath", "entry", "exit", "referrer", "domain", "title", "query", "event",
    "tag", "hostname", "utmSource", "utmMedium", "utmCampaign", "utmContent", "utmTerm",
    "browser", "os", "device", "screen", "language", "country", "city", "region", "channel",
}
_LEGACY_TYPE = {"path": "url", "url": "path"}

# Filters Umami accepts on stats/pageviews/metrics/events (Umami 3 names).
FILTER_KEYS = {
    "path", "referrer", "title", "query", "os", "browser", "device", "country", "region", "city",
    "tag", "hostname", "language", "event", "utmSource", "utmMedium", "utmCampaign", "utmContent",
    "utmTerm",
}

mcp = MCPServer("umami")

_token_lock = threading.Lock()
_token: str | None = None


def _login() -> str:
    global _token
    with httpx.Client(timeout=30.0) as c:
        r = c.post(f"{UMAMI_HOST}/api/auth/login",
                   json={"username": UMAMI_USERNAME, "password": UMAMI_PASSWORD})
        r.raise_for_status()
        _token = r.json()["token"]
        return _token


def _request(method: str, path: str, **kwargs) -> httpx.Response:
    global _token
    with _token_lock:
        if _token is None:
            _login()
    with httpx.Client(timeout=30.0) as c:
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {_token}"
        r = c.request(method, f"{UMAMI_HOST}/api{path}", headers=headers, **kwargs)
        if r.status_code == 401:
            with _token_lock:
                _login()
            headers["Authorization"] = f"Bearer {_token}"
            r = c.request(method, f"{UMAMI_HOST}/api{path}", headers=headers, **kwargs)
        if r.status_code >= 400:
            # Umami explains bad parameters in the body; keep it in the error.
            raise httpx.HTTPStatusError(
                f"Umami {method} {path} -> {r.status_code}: {r.text[:300]}", request=r.request, response=r)
        return r


def _filter_params(filters: dict | None) -> dict:
    """Validate and pass through Umami filters, e.g. {"utmCampaign": "mentoria"}.
    Values are exact matches; prefix a value with "c." for "contains"."""
    if not filters:
        return {}
    unknown = set(filters) - FILTER_KEYS
    if unknown:
        raise ValueError(f"Unknown filter(s) {sorted(unknown)}; use {sorted(FILTER_KEYS)}")
    return {k: str(v) for k, v in filters.items() if v not in (None, "")}


def _range(start_at: str | None, end_at: str | None, days: int | None = None) -> dict:
    """startAt/endAt in ms from ISO dates or epochs; or the last `days` days up to now."""
    if start_at and end_at:
        return {"startAt": _to_ms(start_at), "endAt": _to_ms(end_at)}
    if days:
        now = int(datetime.now(timezone.utc).timestamp() * 1000)
        return {"startAt": now - days * 86_400_000, "endAt": now}
    raise ValueError("Pass start_at and end_at, or days")


def _to_ms(value: str) -> int:
    """Accept an ISO date/datetime string (e.g. '2026-08-01' or '2026-08-01T00:00:00Z')
    or a raw millisecond epoch string, and return milliseconds since epoch."""
    value = value.strip()
    if value.isdigit():
        return int(value)
    text = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


@mcp.tool()
def list_websites() -> list[dict]:
    """List all Umami websites visible to this account, including websites owned by
    teams/organizations this account owns. Use list_teams + list_team_websites to also
    see websites in teams this account is only a member (not owner) of."""
    r = _request("GET", "/websites", params={"pageSize": 100, "includeTeams": "true"})
    data = r.json().get("data", [])
    return [{"id": w.get("id"), "name": w.get("name"), "domain": w.get("domain"),
              "created_at": w.get("createdAt")} for w in data]


@mcp.tool()
def list_teams() -> list[dict]:
    """List Umami teams/organizations this account belongs to."""
    r = _request("GET", "/teams", params={"pageSize": 100})
    data = r.json().get("data", [])
    return [{"id": t.get("id"), "name": t.get("name")} for t in data]


@mcp.tool()
def list_team_websites(team_id: str) -> list[dict]:
    """List all websites belonging to a specific Umami team/organization (use list_teams
    to find team ids)."""
    r = _request("GET", f"/teams/{team_id}/websites", params={"pageSize": 100})
    data = r.json().get("data", [])
    return [{"id": w.get("id"), "name": w.get("name"), "domain": w.get("domain"),
              "created_at": w.get("createdAt")} for w in data]


@mcp.tool()
def get_website_stats(website_id: str, start_at: str | None = None, end_at: str | None = None,
                      filters: dict | None = None, days: int | None = None) -> dict:
    """Get summary stats (pageviews, visitors, visits, bounces, total time) for a
    website between start_at and end_at (ISO date/datetime strings, e.g. '2026-08-01'),
    or over the last `days` days. Umami 3 also returns `comparison` with the previous
    period. filters narrows the data, e.g. {"utmCampaign": "mentoria"} or
    {"path": "/cursos"}; see get_metrics for the filter names."""
    r = _request("GET", f"/websites/{website_id}/stats",
                 params={**_range(start_at, end_at, days), **_filter_params(filters)})
    return r.json()


@mcp.tool()
def get_pageviews(website_id: str, start_at: str | None = None, end_at: str | None = None,
                  unit: str = "day", timezone_name: str = "UTC", filters: dict | None = None,
                  days: int | None = None) -> dict:
    """Get pageview and session timeseries for a website between start_at and end_at
    (or the last `days` days). unit: 'hour'|'day'|'month'. timezone_name: IANA timezone,
    e.g. 'Europe/Madrid'. filters as in get_website_stats."""
    r = _request("GET", f"/websites/{website_id}/pageviews",
                 params={**_range(start_at, end_at, days), "unit": unit, "timezone": timezone_name,
                         **_filter_params(filters)})
    return r.json()


def _metrics(website_id: str, metric_type: str, rng: dict, limit: int, filters: dict) -> list[dict]:
    params = {**rng, "type": metric_type, "limit": limit, **filters}
    try:
        return _request("GET", f"/websites/{website_id}/metrics", params=params).json()
    except httpx.HTTPStatusError as exc:
        legacy = _LEGACY_TYPE.get(metric_type)
        if exc.response.status_code != 400 or not legacy:
            raise
        return _request("GET", f"/websites/{website_id}/metrics", params={**params, "type": legacy}).json()


@mcp.tool()
def get_metrics(website_id: str, metric_type: str, start_at: str | None = None,
                end_at: str | None = None, limit: int = 20, filters: dict | None = None,
                days: int | None = None) -> list[dict]:
    """Get a breakdown of a metric for a website between start_at and end_at (or the
    last `days` days). metric_type: path (pages; 'url' on Umami 2), entry, exit, title,
    referrer, domain, query, event (custom events), tag, hostname, channel (traffic
    channels: direct, organic, paid social...), utmSource, utmMedium, utmCampaign,
    utmContent, utmTerm, browser, os, device, screen, language, country, region, city.
    filters (dict) narrows the data, e.g. {"utmSource": "instagram"}; keys: path,
    referrer, title, query, os, browser, device, country, region, city, tag, hostname,
    language, event, utmSource, utmMedium, utmCampaign, utmContent, utmTerm. Values are
    exact; prefix with "c." for contains (e.g. {"path": "c./cursos"})."""
    if metric_type not in METRIC_TYPES:
        raise ValueError(f"metric_type must be one of {sorted(METRIC_TYPES)}")
    return _metrics(website_id, metric_type, _range(start_at, end_at, days), limit, _filter_params(filters))


@mcp.tool()
def get_utm_breakdown(website_id: str, start_at: str | None = None, end_at: str | None = None,
                      days: int | None = 7, limit: int = 20, filters: dict | None = None) -> dict:
    """Visitors by UTM source, medium, campaign and content in one call, to see which
    posts, ads or emails bring traffic (tag links with ?utm_source=instagram&
    utm_medium=social&utm_campaign=...). Defaults to the last 7 days."""
    rng = _range(start_at, end_at, days)
    f = _filter_params(filters)
    return {t: _metrics(website_id, t, rng, limit, f)
            for t in ("utmSource", "utmMedium", "utmCampaign", "utmContent")}


@mcp.tool()
def get_event_series(website_id: str, start_at: str | None = None, end_at: str | None = None,
                     unit: str = "day", timezone_name: str = "UTC", filters: dict | None = None,
                     days: int | None = None) -> list[dict]:
    """Custom events over time (e.g. signups, 'click-mentoria', form submissions) between
    start_at and end_at or over the last `days` days. Filter one event with
    {"event": "signup"}."""
    r = _request("GET", f"/websites/{website_id}/events/series",
                 params={**_range(start_at, end_at, days), "unit": unit, "timezone": timezone_name,
                         **_filter_params(filters)})
    return r.json()


@mcp.tool()
def get_event_data(website_id: str, start_at: str | None = None, end_at: str | None = None,
                   event: str | None = None, days: int | None = None) -> list[dict]:
    """Properties sent with custom events (umami.track('event', {plan: 'pro'})): for each
    event, its property names and values with counts. Pass event to limit to one."""
    params = _range(start_at, end_at, days)
    if event:
        params["event"] = event
    r = _request("GET", f"/websites/{website_id}/event-data/events", params=params)
    return r.json()


@mcp.tool()
def get_traffic_report(website_id: str, days: int = 7, start_at: str | None = None,
                       end_at: str | None = None, limit: int = 10) -> dict:
    """One-call marketing report for a period (default last 7 days): summary stats with
    the previous period for comparison, top pages, entry pages, referrers, traffic
    channels, UTM sources and campaigns, custom events, countries and devices. Sections
    the instance does not support are reported under `errors` instead of failing."""
    rng = _range(start_at, end_at, days)
    report: dict = {"range": rng, "errors": {}}
    try:
        report["stats"] = _request("GET", f"/websites/{website_id}/stats", params=rng).json()
    except httpx.HTTPError as exc:
        report["errors"]["stats"] = str(exc)
    sections = {"pages": "path", "entry_pages": "entry", "referrers": "referrer", "channels": "channel",
                "utm_sources": "utmSource", "utm_campaigns": "utmCampaign", "events": "event",
                "countries": "country", "devices": "device"}
    for key, mtype in sections.items():
        try:
            report[key] = _metrics(website_id, mtype, rng, limit, {})
        except httpx.HTTPError as exc:
            report["errors"][key] = str(exc)
    if not report["errors"]:
        del report["errors"]
    return report


@mcp.tool()
def get_active_visitors(website_id: str) -> int:
    """Get the number of currently active (real-time) visitors on a website."""
    r = _request("GET", f"/websites/{website_id}/active")
    data = r.json()
    if isinstance(data, list):
        return len(data)
    return data.get("visitors", data)


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host=BIND_HOST, port=BIND_PORT)
