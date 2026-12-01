"""DuckDuckGo transport: plain curl_cffi with Safari TLS on the calls the
site's own result page makes. No browser, no cookie, no login. One session
per request thread on the exit config.DUCKDUCKGO_EXIT names (the server's
own IP in production); a retryable failure drops the session, so the retry
rides a fresh connection, and the last try of a call rides
config.DUCKDUCKGO_FALLBACK_EXIT: the site can put one address behind its
block page for a while (it did so to a laptop after about 1,100 requests
in three hours), and a call should not fail for that.

The profile is Safari on purpose: with a Chrome TLS profile the site
answers the image / video / news calls with a "botnet_challenge" and the
first web page with a thinner list (no site names, no ad slot); Safari
gets what a real browser gets (2026-12-01). The thin form is not a
refusal on a deep page: from about the 14th page on, the site's own list
comes in that form for every client, so only a first page is judged by it.

The surfaces (each passed from the service's own address on 2026-12-01):

  the result page   https://duckduckgo.com/?q=<query>&ia=<tab>[&kl=<region>&kp=<safe search>&df=<time>]
                    HTML. It carries the query's search token (vqd="4-...")
                    and, for the web tab, the link of its result script.
  the result script https://links.duckduckgo.com/d.js?q=...&s=<offset>&vqd=...&dp=...
                    JavaScript: the web results as DDG.x(<JSON>) calls
                    (parsers.script_calls). It is loaded by a <script> tag,
                    and the site looks at that: without
                    `sec-fetch-mode: no-cors` it answers a challenge.
                    Offsets: 0 (10 results), then 10, 25, 40, ... (15 each);
                    any offset can be asked directly by rewriting `s` in
                    the page's link. For an offset past 0 (and now and then
                    for 0) the answer is HTTP 202 with a small script, a
                    challenge: challenge.solve() runs it and gives the link
                    to ask next, which answers the list.
  the tab calls     https://duckduckgo.com/i.js | v.js | news.js | local.js
                    JSON: images, videos, news, places. Each needs the
                    token of ITS query (another query's token is HTTP 403).
  suggestions       https://duckduckgo.com/ac/?q=<text>&kl=<region>[&vertical=<tab>]
                    JSON, no token.

The search token belongs to the query, not to the address or the session:
the same query gave the same token from six countries, the site issued a
new one around the hour mark, and a 45-minute-old one still worked. So a
token is kept per query for config.DUCKDUCKGO_TOKEN_TTL_S and shared by
every thread; a call the site refuses with 403 forgets it and asks again.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  DuckDuckGoUpstreamError  transport failure / 5xx / unexpected body / unsolved challenge  retryable
  DuckDuckGoBlocked        403 / 429 / the block page / "botnet_challenge" / a thin first page  retryable
  DuckDuckGoBadRequest     the site rejected the parameters                                never retried
"""
import threading
import time
from collections import OrderedDict

import config
import egress
from scraper_errors import BadRequest, Blocked, UpstreamError
from scraper_utils import memo, retry, sessions
from scraper_utils.links import with_params

from duckduckgo import challenge, parsers, refs

IMPERSONATE = "safari260"       # exits.md: the profile every surface passed with; `chrome` is refused or thinned
PAGE_TIMEOUT = 25
CALL_TIMEOUT = 25
TOKEN_MEMO_CAP = 5000           # queries whose token is kept in this process

# The result page is a navigation: the session's own headers (the Safari
# profile's navigation set) are sent as they are, nothing is added.

# d.js is loaded by a <script> element of the result page (another host of
# the same site): what Safari sends for that load.
SCRIPT_HEADERS = {
    "accept": "*/*",
    "referer": refs.SITE + "/",
    "sec-fetch-dest": "script",
    "sec-fetch-mode": "no-cors",
    "sec-fetch-site": "same-site",
}

# i.js / v.js / news.js / local.js / ac are fetch() calls of the result page to its own host.
CALL_HEADERS = {
    "accept": "*/*",
    "referer": refs.SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}

# the page link's tab params, as the site's own tabs write them
TAB_PARAMS = {
    "web": {"ia": "web"},
    "images": {"ia": "images", "iax": "images"},
    "videos": {"ia": "videos", "iax": "videos"},
    "news": {"ia": "news", "iar": "news"},
    "maps": {"ia": "maps", "iaxm": "maps"},
}


class DuckDuckGoUpstreamError(UpstreamError):
    """Transport failure, 5xx, an unexpected payload or an unsolved challenge — retryable."""


class DuckDuckGoBlocked(DuckDuckGoUpstreamError, Blocked):
    """403 / 429, the block page, a "botnet_challenge" or the thin result list — retryable."""


class DuckDuckGoBadRequest(BadRequest):
    """The site rejected the parameters — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls carry no cookie: the session holds nothing
# but its connection.
_local = threading.local()


def _exit():
    """The exit of the session being built: the fallback on a call's last try."""
    if getattr(_local, "fallback", False) and config.DUCKDUCKGO_FALLBACK_EXIT:
        return config.DUCKDUCKGO_FALLBACK_EXIT
    return config.DUCKDUCKGO_EXIT


def _session():
    def build():
        _local.on_fallback = _exit() != config.DUCKDUCKGO_EXIT
        return egress.exit_session(_exit(), impersonate=IMPERSONATE)
    return sessions.thread_session(_local, build)


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only DuckDuckGoUpstreamError
    (Blocked included) is retried, the last try on the fallback exit;
    BadRequest surfaces at once."""
    try:
        return retry.run_flagged(fn, config, DuckDuckGoUpstreamError, lambda e: _drop_session(), _local,
                                 flag="fallback")
    finally:
        if getattr(_local, "on_fallback", False):       # the fallback serves one call, not the thread
            _drop_session()
            _local.on_fallback = False


def _get(url, label, headers=None, params=None, timeout=CALL_TIMEOUT):
    try:
        return _session().get(url, params=params, headers=headers, timeout=timeout)
    except Exception as e:
        raise DuckDuckGoUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")


# ---- the result page and the search token ----------------------------------------------

# {query: token}, shared by every request thread.
_tokens = OrderedDict()
_tokens_lock = threading.Lock()


def _page(query, tab, region=None, safe_search=None, time=None):
    """One result page -> its HTML. The block page raises DuckDuckGoBlocked."""
    params = {"q": query, **TAB_PARAMS[tab]}
    if region:
        params["kl"] = region
    if safe_search:
        params["kp"] = safe_search
    if time:
        params["df"] = time
    label = f"the {tab} page of {query!r}"
    resp = _get(refs.SITE + "/", label, params=params, timeout=PAGE_TIMEOUT)
    if resp.status_code in (403, 429) or parsers.is_block_page(resp.text):
        raise DuckDuckGoBlocked(f"HTTP {resp.status_code} (blocked) for {label}")
    if resp.status_code not in (200, 202):
        raise DuckDuckGoUpstreamError(f"HTTP {resp.status_code} for {label}")
    token = parsers.page_token(resp.text)
    if not token:
        raise DuckDuckGoUpstreamError(f"{label} carries no search token: {resp.text[:120]!r}")
    _keep_token(query, token)
    return resp.text


def _keep_token(query, token):
    """Every page read refreshes its query's token (the entry memoized() keeps: (when, value))."""
    with _tokens_lock:
        _tokens[query] = (time.monotonic(), token)
        _tokens.move_to_end(query)
        while len(_tokens) > TOKEN_MEMO_CAP:
            _tokens.popitem(last=False)


def _token(query, tab):
    """The query's search token: the kept one, else read from its result page."""
    return memo.memoized(_tokens, _tokens_lock, TOKEN_MEMO_CAP, query,
                         lambda: parsers.page_token(_page(query, tab)), config.DUCKDUCKGO_TOKEN_TTL_S)


def _forget_token(query):
    with _tokens_lock:
        _tokens.pop(query, None)


# ---- web results -----------------------------------------------------------------------

def _script(link, label):
    """One d.js call -> its text. The challenge script comes back as it is
    (the caller solves it); a refusal raises."""
    resp = _get(link, label, headers=SCRIPT_HEADERS)
    text = resp.text
    if parsers.is_block_page(text) or resp.status_code in (403, 429):
        raise DuckDuckGoBlocked(f"HTTP {resp.status_code} (blocked) for {label}")
    if resp.status_code == 202 and challenge.is_challenge(text):
        return text
    if resp.status_code != 200:
        raise DuckDuckGoUpstreamError(f"HTTP {resp.status_code} for {label}: {text[:120]!r}")
    return text


def fetch_web(query, page=1, region=None, safe_search=None, time=None):
    """The result script of one web result page (page is 1-based). Two
    requests for the first page, three for a later one (the challenge)."""
    label = f"web results of {query!r}, page {page}"

    def once():
        link = parsers.page_results_link(_page(query, "web", region, safe_search, time))
        if not link:
            raise DuckDuckGoUpstreamError(f"the result page of {query!r} names no result script")
        if page > 1:
            link = with_params(link, s=refs.web_offset(page))
        text = _script(link, label)
        if challenge.is_challenge(text):
            try:
                solved = challenge.solve(text)
            except challenge.ChallengeError as e:
                raise DuckDuckGoUpstreamError(f"{label}: {e}")
            text = _script(refs.LINKS_SITE + solved, label)
            if challenge.is_challenge(text):
                raise DuckDuckGoBlocked(f"{label}: the challenge answer was refused")
        if "DDG." not in text:
            raise DuckDuckGoUpstreamError(f"{label}: not a result script: {text[:120]!r}")
        if page == 1 and parsers.is_thin_answer(text):
            raise DuckDuckGoBlocked(f"{label}: the site answered its thin result list")
        return text
    return _retrying(once)


# ---- the tab calls (JSON, with the query's token) --------------------------------------

def _call(path, params, query, tab, label, kind):
    """One JSON call of a result tab -> the decoded answer. `kind` is the
    `response_type` a real answer of this call carries."""
    def once():
        token = _token(query, tab)
        resp = _get(refs.SITE + path, label, headers=CALL_HEADERS, params={**params, "vqd": token})
        if resp.status_code == 403:
            _forget_token(query)        # the token was not (or no longer) this query's: read a new one
            raise DuckDuckGoBlocked(f"HTTP 403 for {label}: {resp.text[:80]!r}")
        if resp.status_code == 429:
            raise DuckDuckGoBlocked(f"HTTP 429 for {label}")
        if resp.status_code not in (200, 202):
            raise DuckDuckGoUpstreamError(f"HTTP {resp.status_code} for {label}")
        try:
            payload = resp.json()
        except Exception:
            raise DuckDuckGoBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
        answered = payload.get("response_type") if isinstance(payload, dict) else None
        if answered == "botnet_challenge":
            raise DuckDuckGoBlocked(f"{label}: the site answered its bot challenge")
        if answered != kind:
            raise DuckDuckGoUpstreamError(f"unexpected answer for {label}: {resp.text[:120]!r}")
        return payload
    return _retrying(once)


def _offset(page, size):
    return {"s": (page - 1) * size} if page > 1 else {}


def fetch_images(query, page=1, region=refs.DEFAULT_REGION, safe_search="1", filters=None):
    """One page of images (about 100). `filters` is the site's `f` value."""
    params = {"o": "json", "q": query, "l": region, "p": safe_search, **_offset(page, refs.IMAGES_PAGE)}
    if page > 1:
        params["u"] = "bing"        # as the answer's own `next` link writes a later page
    if filters:
        params["f"] = filters
    return _call("/i.js", params, query, "images", f"images of {query!r}, page {page}", "images")


def fetch_videos(query, page=1, region=refs.DEFAULT_REGION, safe_search="-1", filters=None):
    """One page of videos (60). `filters` is the site's `f` value."""
    params = {"q": query, "o": "json", "l": region, "p": safe_search, **_offset(page, refs.VIDEOS_PAGE)}
    if filters:
        params["f"] = filters
    return _call("/v.js", params, query, "videos", f"videos of {query!r}, page {page}", "videos")


def fetch_news(query, page=1, region=refs.DEFAULT_REGION, safe_search="-1", time=None):
    """One page of news articles (up to 30)."""
    params = {"o": "json", "q": query, "l": region, "p": safe_search, "noamp": "1"}
    if page > 1:
        params.update({"s": (page - 1) * refs.NEWS_PAGE, "u": "bing"})
    else:
        params.update({"m": str(refs.NEWS_PAGE), "nml": "0", "u": "bing", "uf": "0"})
    if time:
        params["df"] = time
    return _call("/news.js", params, query, "news", f"news of {query!r}, page {page}", "news")


def fetch_places(query, latitude, longitude):
    """The places of a query (up to 20), searched around a point. The site
    reads the point only with location_type=geoip; without a point it
    searches around the address that asks, so one is always sent."""
    params = {"tg": "maps_places", "rt": "D", "mkexp": "b", "wiki_info": "1", "q": query, "is_requery": "1",
              "latitude": latitude, "longitude": longitude, "location_type": "geoip"}
    return _call("/local.js", params, query, "maps", f"places of {query!r}", "places")


def fetch_suggestions(query, region=refs.DEFAULT_REGION, tab=None):
    """The search box's suggestions for a text -> the decoded list."""
    params = {"q": query, "kl": region}
    if tab:
        params["vertical"] = tab
    label = f"suggestions of {query!r}"

    def once():
        resp = _get(refs.SITE + "/ac/", label, headers=CALL_HEADERS, params=params)
        if resp.status_code in (403, 429):
            raise DuckDuckGoBlocked(f"HTTP {resp.status_code} for {label}")
        if resp.status_code != 200:
            raise DuckDuckGoUpstreamError(f"HTTP {resp.status_code} for {label}")
        try:
            payload = resp.json()
        except Exception:
            raise DuckDuckGoBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
        if not isinstance(payload, list):
            raise DuckDuckGoUpstreamError(f"unexpected answer for {label}: {resp.text[:120]!r}")
        return payload
    return _retrying(once)
