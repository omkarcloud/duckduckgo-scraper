"""The /duckduckgo/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, keyed on the validated params:

  duckduckgo.web        one web result page
  duckduckgo.images,
  duckduckgo.videos,
  duckduckgo.news       one page each
  duckduckgo.next_page  whether a page of images or news has a next one.
                        Past its last page the site answers a page of
                        unrelated rows for those two lists, so page N is
                        asked only when page N-1 said there is one; every
                        page read stores its own answer to that, and a walk
                        costs one upstream call per page
  duckduckgo.suggestions

places/search is cached by the route's website-contacts wrapper
(contact_client.with_website_contacts), not here.
"""
from cache import cached_call
from duckduckgo import cache_config as ttl
from duckduckgo import parsers, refs
from duckduckgo.fetch import fetch_images, fetch_news, fetch_places, fetch_suggestions, fetch_videos, fetch_web
from duckduckgo.schemas import IMAGES_MAX_PAGE, NEWS_MAX_PAGE, VIDEOS_MAX_PAGE, WEB_MAX_PAGE

# Where a places search is centred when the caller names no point: the
# spot of the ocean farthest from any land (48°52.6'S 123°23.6'W). The
# site searches around the point it is given, else around the address that
# asks, and near either one it prefers a business NAMED like the place over
# the place ("pizza in new york" asked from Virginia answered pizzerias in
# Virginia called "New York"). With nothing near the point, the place in
# the query is what it searches, the same from every address (2026-12-01).
NEUTRAL_POINT = (-48.8767, -123.3933)


def _empty_page(page, per_page):
    return {"page": page, "items_per_page": per_page, "total_pages": None, "total_count": None, "has_next": False}


def _last_page_capped(parsed, max_page):
    """`parsed`, naming no next page on the last page the schema takes: the
    site may have one, but its link here would answer 400."""
    pagination = parsed["pagination"]
    if pagination["has_next"] and pagination["page"] >= max_page:
        return {**parsed, "pagination": {**pagination, "has_next": False}}
    return parsed


# ---- web -------------------------------------------------------------------------------

def _web_page(query, page, region, safe_search, time):
    text = fetch_web(query, page, region, refs.WEB_SAFE_SEARCH[safe_search], refs.web_time_token(time))
    return _last_page_capped(parsers.parse_web(text, page), WEB_MAX_PAGE)


def _web(data):
    key = {name: data.get(name) for name in ("query", "page", "region", "safe_search", "time")}
    parsed = cached_call("duckduckgo.web", key, _web_page, ttl.WEB_CACHE)
    return {"query": key["query"], "region": key["region"], "safe_search": key["safe_search"], "time": key["time"], **parsed}


def web_search(**data):
    """One page of web results with everything the result page shows
    around them: ads, product ads, news, videos and images strips, the
    knowledge panel, the AI answer, related searches."""
    return _web(data)


# ---- images, videos, news --------------------------------------------------------------

def _has_next(kind, key, fetch_previous):
    """Did the page before `key`'s say there is a next one? Read from the
    cache when that page was served, else by asking that page."""
    previous = {**key, "page": key["page"] - 1}
    row = cached_call("duckduckgo.next_page", {"list": kind, **previous},
                      lambda **_: {"has_next": bool(fetch_previous(previous).get("next"))}, ttl.NEXT_PAGE_CACHE)
    return bool(row.get("has_next"))


def _remember_next(kind, key, has_next):
    cached_call("duckduckgo.next_page", {"list": kind, **key}, lambda **_: {"has_next": has_next}, ttl.NEXT_PAGE_CACHE,
                refresh=True)


def _image_filters(key):
    return refs.image_filters(
        size=refs.IMAGE_SIZES.get(key["size"]), color=refs.IMAGE_COLORS.get(key["color"]),
        type=refs.IMAGE_TYPES.get(key["type"]), layout=refs.IMAGE_LAYOUTS.get(key["layout"]),
        license=refs.IMAGE_LICENSES.get(key["license"]), time=refs.IMAGE_TIMES.get(key["time"]))


def _fetch_images(key):
    return fetch_images(key["query"], key["page"], key["region"], refs.IMAGE_SAFE_SEARCH[key["safe_search"]], _image_filters(key))


def _images_page(**key):
    if key["page"] > 1 and not _has_next("images", key, _fetch_images):
        return {"images": [], "related_searches": [], "pagination": _empty_page(key["page"], refs.IMAGES_PAGE)}
    payload = _fetch_images(key)
    _remember_next("images", key, bool(payload.get("next")))
    return _last_page_capped(parsers.parse_images(payload, key["page"]), IMAGES_MAX_PAGE)


_IMAGE_FILTERS = ("size", "color", "type", "layout", "license", "time")


def images_search(**data):
    """One page of image results (about 100), with the site's filters."""
    key = {name: data.get(name) for name in ("query", "page", "region", "safe_search", *_IMAGE_FILTERS)}
    parsed = cached_call("duckduckgo.images", key, _images_page, ttl.IMAGES_CACHE)
    return {"query": key["query"], "region": key["region"], "safe_search": key["safe_search"],
            "filters": {name: key[name] for name in _IMAGE_FILTERS}, **parsed}


def _videos_page(query, page, region, safe_search, duration, time):
    filters = refs.video_filters(duration=refs.VIDEO_DURATIONS.get(duration), time=refs.VIDEO_TIMES.get(time))
    parsed = parsers.parse_videos(fetch_videos(query, page, region, refs.VIDEO_SAFE_SEARCH[safe_search], filters), page)
    return _last_page_capped(parsed, VIDEOS_MAX_PAGE)


def videos_search(**data):
    """One page of video results (60)."""
    key = {name: data.get(name) for name in ("query", "page", "region", "safe_search", "duration", "time")}
    parsed = cached_call("duckduckgo.videos", key, _videos_page, ttl.VIDEOS_CACHE)
    return {"query": key["query"], "region": key["region"], "safe_search": key["safe_search"],
            "duration": key["duration"], "time": key["time"], **parsed}


def _fetch_news(key):
    return fetch_news(key["query"], key["page"], key["region"], refs.NEWS_SAFE_SEARCH[key["safe_search"]],
                      refs.NEWS_TIMES.get(key["time"]))


def _news_page(**key):
    if key["page"] > 1 and not _has_next("news", key, _fetch_news):
        return {"articles": [], "pagination": _empty_page(key["page"], refs.NEWS_PAGE)}
    payload = _fetch_news(key)
    _remember_next("news", key, bool(payload.get("next")))
    return _last_page_capped(parsers.parse_news(payload, key["page"]), NEWS_MAX_PAGE)


def news_search(**data):
    """One page of news articles (up to 30), newest and most relevant first."""
    key = {name: data.get(name) for name in ("query", "page", "region", "safe_search", "time")}
    parsed = cached_call("duckduckgo.news", key, _news_page, ttl.NEWS_CACHE)
    return {"query": key["query"], "region": key["region"], "safe_search": key["safe_search"], "time": key["time"], **parsed}


# ---- places ----------------------------------------------------------------------------

def places_search(query, latitude=None, longitude=None):
    """Up to 20 places for "what in where" (Yelp, Tripadvisor and Apple
    Maps rows, each with its own website), or around a point. Not cached
    here: the route's website-contacts wrapper caches this answer."""
    has_point = latitude is not None and longitude is not None
    point = (latitude, longitude) if has_point else NEUTRAL_POINT
    parsed = parsers.parse_places(fetch_places(query, *point), with_distance=has_point)
    if not has_point and not parsed["where"]:
        raise ValueError("query: the site read no place in it. Name one (\"dentist in london\") or pass latitude and longitude.")
    return {
        "query": query,
        "what": parsed["what"],
        "where": parsed["where"],
        "latitude": latitude,
        "longitude": longitude,
        "count": len(parsed["places"]),
        "places": parsed["places"],
        "more_link": parsed["more_link"],
        "more_source": parsed["more_source"],
    }


# ---- suggestions -----------------------------------------------------------------------

def _suggestions(query, region, type):
    return parsers.parse_suggestions(fetch_suggestions(query, region, refs.SUGGESTION_TYPES[type]))


def search_suggestions(query, region=refs.DEFAULT_REGION, type="web"):
    """What the search box suggests for a text typed so far (up to 8)."""
    phrases = cached_call("duckduckgo.suggestions", {"query": query, "region": region, "type": type}, _suggestions,
                          ttl.SUGGESTIONS_CACHE)
    return {"query": query, "region": region, "type": type, "count": len(phrases), "suggestions": phrases}
