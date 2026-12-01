"""Raw duckduckgo answers -> clean dicts for every /duckduckgo/* endpoint.
Pure functions, no I/O. Fixtures (fixtures/, captured 2026-12-01 through
proxy exits, as the site sent them):

  page_web_tesla.html                the result page: the search token (vqd) and the link of its result script
  web_tesla.d.js                     a result script: ads, 10 results with sitelinks, news, knowledge panel, AI answer
  web_nike_running_shoes.d.js.gz     ads with sitelinks / callouts / promotions, product ads, news
  web_coffee_page_2.d.js             a "More results" page: 15 results, rich snippets
  web_python_tutorial_page_8.d.js    video results (duration, views, author)
  web_python_tutorial_page_14.d.js   a deep page: the site's own list in its thin form (no site names)
  web_no_result.d.js                 a search with no result
  web_past_end.d.js                  an offset past the end of the list
  web_block_page.d.js                the site's block page in place of results
  web_thin_answer.d.js               the thinner list the site gives a client it distrusts
  challenge_more_results.js,
  challenge_first_call.js            the script the site answers in place of a list (challenge.py)
  images_mountain_lake_day.json      9 images, no next page; _week: 30 images
  videos_guitar_lesson_day.json      7 videos; _week: 60 videos with a next page
  news_voyager_day.json              5 articles; _week: 30 articles with a next page
  *_no_result.json                   each tab's answer for a nonsense query
  places_pizza_new_york.json         20 Yelp rows; places_hotels_paris.json: Tripadvisor rows;
  places_dentist_london.json         Apple Maps rows (no rating); places_eiffel_tower.json: one place
  places_no_result.json,
  places_no_place_in_query.json      a place the site does not know; a query that names none (both asked around
                                     api.NEUTRAL_POINT and written back out from the decoded JSON)
  suggestions_coffee_ma.json         8 suggestions; suggestions_no_result.json: none
  refused_botnet_challenge.json      the refusal a JSON call gets with HTTP 202
  refused_wrong_token.txt            the 403 body of a call whose token is not the query's

A result script (links.duckduckgo.com/d.js) is JavaScript: a list of
DDG.<name>(<JSON arguments>) calls. script_calls() reads the JSON
arguments of every call; the parsers below pick theirs by name.
"""
import json
import re
from urllib.parse import parse_qs, urlparse

from scraper_utils.dates import epoch_utc, iso_day, iso_utc
from scraper_utils.text import clean, plain
from scraper_utils.values import as_dict, as_list, first_float, first_int, g, number, to_int

from duckduckgo import refs

# ---- the result page -------------------------------------------------------------------

_VQD_RE = re.compile(r'vqd="([\d-]+)"')
_RESULTS_LINK_RE = re.compile(r'id="deep_preload_link"[^>]*href="([^"]+)"')
_RESULTS_LINK_FALLBACK_RE = re.compile(r"(https://links\.duckduckgo\.com/d\.js\?[^\"']+)")


def page_token(html):
    """The search token (`vqd`) a result page carries for its query, or None."""
    match = _VQD_RE.search(html or "")
    return match.group(1) if match else None


def page_results_link(html):
    """The link of the page's result script (links.duckduckgo.com/d.js?...),
    or None for a page without one (the block page)."""
    match = _RESULTS_LINK_RE.search(html or "") or _RESULTS_LINK_FALLBACK_RE.search(html or "")
    return match.group(1).replace("&amp;", "&") if match else None


# ---- the result script -----------------------------------------------------------------

_CALL_RE = re.compile(r"(DDG\.[A-Za-z_.]+)\s*(\(|=\s*)")
_DECODER = json.JSONDecoder()


def script_calls(text):
    """{call name: [arguments of each call]} for every DDG.x.y(<JSON>, ...)
    call and DDG.x.y = <JSON> assignment in a result script. A call's
    arguments are a list (one argument: the argument itself); arguments
    that are not JSON or quoted text end the call's list."""
    out = {}
    text = text or ""
    for match in _CALL_RE.finditer(text):
        name, pos, args = match.group(1), match.end(), []
        while pos < len(text):
            char = text[pos]
            if char in " ,\n":
                pos += 1
                continue
            if char == "'":
                end = text.find("'", pos + 1)
                if end < 0:
                    break
                args.append(text[pos + 1:end])
                pos = end + 1
                continue
            try:
                value, pos = _DECODER.raw_decode(text, pos)
            except ValueError:
                break
            args.append(value)
            if match.group(2) != "(":
                break
        if args:
            out.setdefault(name, []).append(args if len(args) > 1 else args[0])
    return out


def is_block_page(text):
    """True when the site answered its block page (the picture puzzle) in
    place of a result script or a result page."""
    return "anomalyDetectionBlock" in (text or "")


def _loaded(calls, name):
    """The rows of DDG.pageLayout.load('<name>', [rows])."""
    for args in as_list(calls.get("DDG.pageLayout.load")):
        if isinstance(args, list) and len(args) > 1 and args[0] == name:
            return [row for row in as_list(args[1]) if isinstance(row, dict)]
    return []


def _module(calls, name):
    """The payload of a result module (DDG.duckbar.load / loadModule
    '<name>', {...}): news, videos, images, products, related_searches."""
    for call in ("DDG.duckbar.load", "DDG.duckbar.loadModule"):
        for args in as_list(calls.get(call)):
            if isinstance(args, list) and len(args) > 1 and args[0] == name and isinstance(args[1], dict):
                return args[1]
    return {}


_NO_RESULT_TITLES = ("DEEP_SIMPLE_NO_RESULTS", "DEEP_ERROR", "EOF", "EOP")


def _organic_rows(calls):
    return [row for row in _loaded(calls, "d")
            if row.get("u") and "n" not in row and str(row.get("t") or "") not in _NO_RESULT_TITLES]


def is_thin_answer(text):
    """True for a result list in the site's thin form: rows without the site
    name (`sn`) and the `k` key. On a FIRST page that is what the site
    serves a client it does not trust (seen with a Chrome TLS profile). On
    a deep page (from about the 14th on) it is how the site's own list
    comes for everyone, so the caller judges only a first page by it."""
    rows = _organic_rows(script_calls(text))
    return len(rows) >= 3 and not any("sn" in row or "k" in row for row in rows)


# ---- web results -----------------------------------------------------------------------

def _texts(items):
    """The text of a rich-snippet segment: its items' texts, joined."""
    return clean("".join(str(item.get("text") or "") for item in as_list(items) if isinstance(item, dict)))


def _paragraphs(content):
    lines = [_texts(as_dict(segment).get("items")) for segment in as_list(content)]
    return "\n".join(line for line in lines if line and not line.startswith("Read more on")) or None


def _rich_sections(caption):
    """The sections of a result's rich snippet: Wikipedia sections, a
    site's question-and-answer blocks, a list of the site's popular pages."""
    kind = str(caption.get("_type") or "")
    sections = []
    if kind.endswith("WikipediaAnswer"):
        header = as_dict(caption.get("headerSection"))
        if header:
            sections.append({"title": None, "text": _paragraphs(header.get("content")), "image": g(header, "image", "url"),
                             "link": None, "items": []})
        for section in as_list(caption.get("sections")):
            sections.append({"title": clean(section.get("name")), "text": _paragraphs(section.get("content")),
                             "image": g(section, "image", "url"), "link": None, "items": []})
    elif kind.endswith("SectionData"):
        for section in as_list(caption.get("sections")):
            lines = [_texts(as_dict(item).get("items")) for block in as_list(section.get("listData"))
                     for item in as_list(as_dict(block).get("listItems"))]
            sections.append({"title": clean(section.get("name")), "text": "\n".join(line for line in lines if line) or None,
                             "image": None, "link": section.get("seeMoreUrl") or None, "items": []})
    elif kind.endswith("ListData"):
        items = []
        for entry in as_list(caption.get("listItems")):
            parts = [part for part in as_list(as_dict(entry).get("items")) if isinstance(part, dict)]
            linked = next((part for part in parts if part.get("url")), {})
            image = next((g(part, "image", "thumbnail", "url") or g(part, "image", "url") or g(part, "image", "thumbnailUrl")
                          for part in parts if part.get("image")), None)
            title = clean(linked.get("text")) or next((clean(part.get("text")) for part in parts if part.get("text")), None)
            if title or linked.get("url") or image:
                items.append({"title": title, "link": linked.get("url") or None, "image": image})
        sections.append({"title": clean(caption.get("header")), "text": None, "image": None, "link": None, "items": items})
    return [section for section in sections if section["text"] or section["items"]]


def _facts(rows):
    """A result's fact line ("Author", "Views", "Category") -> [{name, value}]."""
    out = []
    for row in as_list(rows):
        name = clean(g(row, "label", "text"))
        value = ", ".join(text for text in (clean(item.get("text")) for item in as_list(as_dict(row).get("items"))
                                             if isinstance(item, dict)) if text)
        if name and value:
            out.append({"name": name, "value": value})
    return out


def _sitelinks(rows):
    return [{"title": clean(row.get("text")), "link": row.get("targetUrl") or None, "description": clean(row.get("snippet"))}
            for row in as_list(rows) if isinstance(row, dict) and (row.get("text") or row.get("targetUrl"))]


def _video_facts(video):
    video = as_dict(video)
    if not video:
        return None
    template = video.get("thumbnail_url_template")
    return {
        "duration": clean(video.get("duration")),
        "views": to_int(g(video, "statistics", "view_count")),
        "thumbnail": template.replace("{width}", "480").replace("{height}", "270") if isinstance(template, str) else None,
    }


def _rating(rows):
    rating = as_dict(g(as_list(rows), 0, "aggregateRating", default=None))
    if not rating:
        return None
    return {"value": number(rating.get("ratingValue")), "best": number(rating.get("bestRating")),
            "review_count": to_int(rating.get("reviewCount"))}


def parse_result(row, rank):
    """One organic result row of a result script."""
    return {
        "rank": rank,
        "title": plain(row.get("t")),
        "link": row.get("u") or row.get("c"),
        "domain": clean(row.get("i")),
        "site_name": clean(row.get("sn")),
        "displayed_link": plain(row.get("d")),
        "description": plain(row.get("a")),
        "date": iso_day(row.get("e")),
        "thumbnail": row.get("thumbnail_url") or None,
        "rating": _rating(row.get("ar")),
        "sitelinks": _sitelinks(row.get("l")),
        "facts": _facts(row.get("rf")),
        "video": _video_facts(row.get("video")),
        "rich_snippet": _rich_sections(as_dict(row.get("richCaption"))),
    }


def _ad_domain(link):
    """The advertiser's domain an ad's click link names (`ad_domain=`)."""
    try:
        return (parse_qs(urlparse(link or "").query).get("ad_domain") or [None])[0]
    except ValueError:
        return None


def _price(text):
    """'$52.00' -> (52, 'USD'); a price in another notation keeps its amount
    and leaves the currency None."""
    text = clean(text)
    amount = first_float(text)
    if amount is None:
        return None, None
    amount = int(amount) if float(amount).is_integer() else round(amount, 2)
    currency = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY"}.get((text or " ")[0])
    return amount, currency


def parse_ad(row, rank):
    """One text ad of a result script. Its links are the site's own click
    links (the advertiser's page is behind them); `domain` is the
    advertiser's site."""
    ext = as_dict(row.get("adext"))
    link = row.get("c") or row.get("u")
    prices = []
    for item in as_list(g(ext, "price", "price_items", default=None)):
        amount, currency = _price(item.get("price"))
        prices.append({"title": clean(item.get("text")), "description": clean(item.get("description")), "price": amount,
                       "currency": currency, "link": item.get("url") or None})
    promotion = as_dict(ext.get("promotion"))
    return {
        "rank": rank,
        "title": plain(row.get("t")),
        "link": link,
        "domain": _ad_domain(link) or clean(row.get("d")),
        "displayed_link": plain(row.get("displayUrl")),
        "description": plain(row.get("a")),
        "advertiser": clean(g(ext, "logo", "businessName")),
        "logo": g(ext, "logo", "image") or None,
        "position": clean(row.get("position")),
        "sitelinks": _sitelinks(g(ext, "sitelinks", "l", default=None)),
        "callouts": [text for text in (clean(part) for part in str(plain(g(ext, "callout", "text")) or "").split("·")) if text],
        "highlight": plain(g(ext, "smart", "text")),
        "prices": prices,
        "promotion": {"text": clean(promotion.get("text")), "code": clean(promotion.get("code")),
                      "occasion": clean(promotion.get("occasion")), "expiration": clean(promotion.get("expiration")),
                      "link": promotion.get("url") or None} if promotion else None,
    }


def parse_product_ad(row):
    """One product ad of the shopping strip above or inside the results."""
    amount, currency = _price(row.get("price"))
    low_amount, _ = _price(row.get("low_price"))
    extensions = as_dict(row.get("extensions"))
    rated = as_dict(extensions.get("product_rating"))
    promotion = as_dict(extensions.get("merchant_promotion"))
    return {
        "title": plain(row.get("heading")),
        "link": row.get("url") or None,
        "seller": clean(row.get("brand")),
        "price": amount,
        "low_price": low_amount,
        "currency": currency,
        "description": plain(row.get("abstract")),
        "image": row.get("img") or None,
        "rating": number(rated.get("rating")) if rated else None,
        "review_count": first_int(rated.get("num_reviews")) if rated else None,
        "has_free_shipping": bool(extensions.get("free_shipping"))
                             or g(extensions, "label_annotation", "type") == "FreeShipping",
        "promotion": {"text": clean(promotion.get("promotional_text") or promotion.get("text")),
                      "code": clean(promotion.get("redemption_code"))} if promotion else None,
    }


_PROFILE_LINKS = {
    "twitter_profile": "https://twitter.com/{}", "instagram_profile": "https://www.instagram.com/{}",
    "facebook_profile": "https://www.facebook.com/{}", "github_profile": "https://github.com/{}",
    "youtube_channel": "https://www.youtube.com/channel/{}", "linkedin_id": "https://www.linkedin.com/company/{}",
    "imdb_id": "https://www.imdb.com/title/{}", "spotify_artist_id": "https://open.spotify.com/artist/{}",
    "soundcloud_id": "https://soundcloud.com/{}", "tiktok_username": "https://www.tiktok.com/@{}",
}
_INTERNAL_INFOBOX_TYPES = ("wd_description", "wikidata_label", "official_website")


def _panel_image(path):
    if not isinstance(path, str) or not path:
        return None
    return refs.SITE + path if path.startswith("/") else path


def _related_topics(rows, category=None):
    out = []
    for row in as_list(rows):
        if not isinstance(row, dict):
            continue
        if row.get("Topics"):
            out += _related_topics(row.get("Topics"), clean(row.get("Name")))
        elif row.get("Text") or row.get("FirstURL"):
            out.append({"text": clean(row.get("Text")), "link": row.get("FirstURL") or None, "category": category,
                        "icon": _panel_image(g(row, "Icon", "URL"))})
    return out


def parse_knowledge_panel(data):
    """The "About" panel beside the results (the site's instant answer for
    the topic: a Wikipedia abstract with its infobox), or None."""
    data = as_dict(data)
    if not (data.get("Heading") or data.get("AbstractText") or data.get("Answer")):
        return None
    attributes, profiles, wikidata_id, aliases, subtitle = [], [], None, [], None
    for row in as_list(g(data, "Infobox", "content", default=None)):
        if not isinstance(row, dict):
            continue
        kind, value = str(row.get("data_type") or ""), row.get("value")
        if kind == "string":
            name, text = clean(row.get("label")), clean(value)
            if name and text:
                attributes.append({"name": name, "value": text})
        elif kind == "wikidata_id":
            wikidata_id = clean(value)
        elif kind == "wikidata_aliases":
            aliases = [text for text in (clean(item) for item in as_list(value)) if text]
        elif kind == "wd_description":
            subtitle = clean(value)
        elif kind in _INTERNAL_INFOBOX_TYPES or kind.startswith("instance"):
            continue
        elif isinstance(value, str) and value.strip():
            template = _PROFILE_LINKS.get(kind)
            profiles.append({"name": re.sub(r"_(profile|channel|id|username)$", "", kind), "id": value.strip(),
                             "link": template.format(value.strip()) if template else None})
    return {
        "title": clean(data.get("Heading")),
        "type": clean(data.get("Entity")),
        "subtitle": subtitle,
        "description": clean(data.get("AbstractText")),
        "answer": plain(data.get("Answer")) if isinstance(data.get("Answer"), str) else None,
        "definition": clean(data.get("Definition")),
        "source": clean(data.get("AbstractSource")),
        "source_link": data.get("AbstractURL") or None,
        "image": _panel_image(data.get("Image")),
        "official_website": data.get("OfficialWebsite") or None,
        "wikidata_id": wikidata_id,
        "aliases": aliases,
        "attributes": attributes,
        "profiles": profiles,
        "related_topics": _related_topics(data.get("RelatedTopics")),
    }


def _plain_markdown(text):
    """An answer written with markdown emphasis -> the same text without the ** marks."""
    text = clean(text)
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text) if text else None


def parse_ai_answer(payload):
    """The site's AI answer above the results, when the answer came with the
    result script (the site keeps one for common queries), else None."""
    for answer in as_list(as_dict(payload).get("instantAnswers")):
        data = as_dict(as_dict(answer).get("data"))
        if not data.get("answer"):
            continue
        sources = [{"title": clean(g(source, "article", "text")), "site": clean(g(source, "article", "site")),
                    "link": g(source, "article", "link") or None} for source in as_list(data.get("sources"))]
        expanded = data.get("expanded_answer")
        return {
            "text": _plain_markdown(data.get("answer")),
            "details_markdown": expanded.strip() if isinstance(expanded, str) and expanded.strip() else None,
            "language": clean(data.get("answer_language")),
            "generated_at": epoch_utc(data.get("timestamp")),
            "sources": [source for source in sources if source["link"]],
            "follow_up_questions": [text for text in (clean(q) for q in as_list(g(data, "more_questions", "more_questions")))
                                    if text],
        }
    return None


def parse_web(text, page=1):
    """A result script -> the web search answer: results, ads, product ads,
    news, videos and images strips, the knowledge panel, the AI answer,
    related searches, and whether a next page exists."""
    return parse_web_calls(script_calls(text), page)


def parse_web_calls(calls, page=1):
    """parse_web(), from the calls of a result script already read (script_calls)."""
    offset = refs.web_offset(page)
    rows = _organic_rows(calls)
    panel = None
    for added in as_list(calls.get("DDG.duckbar.add")):
        added = added[0] if isinstance(added, list) and added else added
        panel = panel or parse_knowledge_panel(as_dict(added).get("data"))
    deep = calls.get("DDG.deep.deepPayload")
    deep = deep[0] if isinstance(deep, list) and deep else deep
    products = [parse_product_ad(row) for name in ("products", "products_middle")
                for row in as_list(_module(calls, name).get("results")) if isinstance(row, dict)]
    return {
        "results": [parse_result(row, offset + index) for index, row in enumerate(rows, 1)],
        "ads": [parse_ad(row, index) for index, row in enumerate(_loaded(calls, "a"), 1)],
        "product_ads": products,
        "knowledge_panel": panel,
        "ai_answer": parse_ai_answer(deep),
        "news": [parse_news_row(row) for row in as_list(_module(calls, "news").get("results")) if isinstance(row, dict)],
        "videos": [parse_video_row(row) for row in as_list(_module(calls, "videos").get("results")) if isinstance(row, dict)],
        "images": [parse_image_row(row) for row in as_list(_module(calls, "images").get("results")) if isinstance(row, dict)],
        "related_searches": [{"query": text} for text in (clean(row.get("text")) for row in
                                                         as_list(_module(calls, "related_searches").get("results"))
                                                         if isinstance(row, dict)) if text],
        "pagination": {
            "page": page,
            "items_per_page": refs.WEB_FIRST_PAGE if page <= 1 else refs.WEB_NEXT_PAGE,
            "total_pages": None,
            "total_count": None,
            "has_next": bool(rows) and any("n" in row for row in _loaded(calls, "d")),
        },
    }


# ---- images, videos, news --------------------------------------------------------------

def _paged(payload, page, per_page, rows):
    return {"page": page, "items_per_page": per_page, "total_pages": None, "total_count": None,
            "has_next": bool(rows) and bool(as_dict(payload).get("next"))}


def parse_image_row(row):
    return {
        "title": plain(row.get("title")),
        "image": row.get("image") or None,
        "thumbnail": row.get("thumbnail") or None,
        "link": row.get("url") or None,
        "width": to_int(row.get("width")),
        "height": to_int(row.get("height")),
        "format": clean(row.get("encoding_format")),
        "discovered_at": iso_utc(row.get("discovery_date")),
    }


def parse_images(payload, page=1):
    """An i.js answer -> one page of images and the refinements the site
    suggests for the query."""
    payload = as_dict(payload)
    rows = [row for row in as_list(payload.get("results")) if isinstance(row, dict)]
    related = [{"query": clean(row.get("text")), "label": clean(row.get("displayText")),
                "thumbnail": g(row, "thumbnail", "thumbnailUrl") or None}
               for row in as_list(payload.get("query_expansions")) if isinstance(row, dict) and row.get("text")]
    return {
        "images": [parse_image_row(row) for row in rows],
        "related_searches": related,
        "pagination": _paged(payload, page, refs.IMAGES_PAGE, rows),
    }


def duration_seconds(text):
    """'27:47' -> 1667, '12:00:00' -> 43200; None for anything else."""
    parts = str(text or "").split(":")
    if not (1 < len(parts) <= 3) or not all(part.isdigit() for part in parts):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds


def parse_video_row(row):
    images = as_dict(row.get("images"))
    return {
        "title": plain(row.get("title")),
        "link": row.get("content") or None,
        "description": plain(row.get("description")),
        "duration": clean(row.get("duration")),
        "duration_seconds": duration_seconds(row.get("duration")),
        "publisher": clean(row.get("publisher")),
        "uploader": clean(row.get("uploader")),
        "published_at": iso_utc(row.get("published")),
        "views": to_int(g(row, "statistics", "viewCount")),
        "embed_link": row.get("embed_url") or None,
        "thumbnails": {
            "small": images.get("small") or None,
            "medium": images.get("medium") or None,
            "large": images.get("large") or None,
            "motion": images.get("motion") or None,
            "width": to_int(row.get("thumbnail_width")),
            "height": to_int(row.get("thumbnail_height")),
        },
    }


def parse_videos(payload, page=1):
    """A v.js answer -> one page of videos."""
    payload = as_dict(payload)
    rows = [row for row in as_list(payload.get("results")) if isinstance(row, dict)]
    return {"videos": [parse_video_row(row) for row in rows], "pagination": _paged(payload, page, refs.VIDEOS_PAGE, rows)}


def parse_news_row(row):
    return {
        "title": plain(row.get("title")),
        "link": row.get("url") or None,
        "source": plain(row.get("source")),
        "excerpt": plain(row.get("excerpt")),
        "published_at": epoch_utc(row.get("date")),
        "published_ago": clean(row.get("relative_time")),
        "image": row.get("image") or None,
        "preview_video": row.get("motion_thumbnail") or None,
    }


def parse_news(payload, page=1):
    """A news.js answer -> one page of articles."""
    payload = as_dict(payload)
    rows = [row for row in as_list(payload.get("results")) if isinstance(row, dict)]
    return {"articles": [parse_news_row(row) for row in rows], "pagination": _paged(payload, page, refs.NEWS_PAGE, rows)}


# ---- places ----------------------------------------------------------------------------

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_DAY_NAMES = dict(zip(_DAYS, ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")))
_SOCIAL_LINKS = {"facebook_id": "https://www.facebook.com/{}", "instagram_id": "https://www.instagram.com/{}",
                 "twitter_id": "https://twitter.com/{}"}


def _flag(value):
    """The site's 0 / 1 / false / true -> a bool; None when it says nothing."""
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    return None


def _hours(hours):
    """{"Mon": "09:00:00–19:00:00", ..., "is_open": 0} -> the week, a line
    per day the place is open ("09:00-19:00"), and whether it is open now."""
    hours = as_dict(hours)
    week = []
    for day in _DAYS:
        text = hours.get(day)
        if isinstance(text, str) and text.strip():
            spans = re.sub(r"(\d{2}:\d{2}):\d{2}", r"\1", text).replace("–", "-")
            week.append({"day": _DAY_NAMES[day], "hours": clean(spans)})
    if not week and _flag(hours.get("is_open")) is None:
        return None
    return {
        "is_open_now": _flag(hours.get("is_open")),
        "is_closing_soon": _flag(hours.get("closes_soon")),
        "is_opening_soon": _flag(hours.get("opens_soon")),
        "next_change_at": clean(hours.get("state_switch_time")),
        "week": week,
    }


def _social(row):
    out = {}
    for key, template in _SOCIAL_LINKS.items():
        value = row.get(key)
        out[key[:-3]] = template.format(value.strip()) if isinstance(value, str) and value.strip() else None
    return out


def _place_review(review):
    review = as_dict(review)
    return {
        "id": str(review["id"]) if review.get("id") not in (None, "") else None,
        "rating": number(review.get("rating")),
        "text": clean(review.get("excerpt")),
        "published_at": epoch_utc(review.get("time_created")),
        "author": {"id": clean(g(review, "user", "id")), "name": clean(g(review, "user", "name")),
                   "image": g(review, "user", "image_url") or None},
    }


def _providers(meta):
    """Where the site read a row from, each with the row's id there:
    {"yelp": {"name": "Yelp", "place_id": ...}} -> [{name, place_id}]."""
    out = []
    for record in as_dict(meta).values():
        name, place_id = clean(g(record, "name")), g(record, "place_id")
        if name and place_id not in (None, ""):
            out.append({"name": name, "place_id": str(place_id)})
    return out


def _neighborhood(value):
    if isinstance(value, list):
        return ", ".join(text for text in (clean(item) for item in value) if text) or None
    return clean(value)


def parse_place(row, with_distance=False):
    """One place of a local.js answer. The site reads its rows from Yelp,
    Tripadvisor and Apple Maps (`source`); an Apple Maps row has no rating,
    reviews or photos. `distance_meters` is measured from the coordinates
    the caller gave, and is None without them."""
    amenities = sorted(name for name, value in as_dict(row.get("amenities")).items() if _flag(value))
    price = to_int(row.get("price"))
    categories = [text for text in (clean(g(pair, 0)) for pair in as_list(row.get("returned_categories"))) if text]
    return {
        "id": str(row["id"]) if row.get("id") not in (None, "") else None,
        "name": clean(row.get("name")),
        "link": row.get("url") or None,
        "source": clean(row.get("engine")),
        "category": clean(row.get("ddg_category")),
        "categories": categories,
        "rating": number(row.get("rating")),
        "review_count": to_int(row.get("reviews")),
        "price_level": price if price else None,
        "is_closed": _flag(row.get("closed")),
        "address": clean(row.get("address")),
        "full_address": clean(row.get("mapkit_address")),
        "address_lines": [text for text in (clean(line) for line in as_list(row.get("address_lines"))) if text],
        "neighborhood": _neighborhood(row.get("neighborhood")),
        "city": clean(row.get("city")),
        "country_code": clean(row.get("country_code")),
        "coordinates": {"latitude": number(g(row, "coordinates", "latitude")),
                        "longitude": number(g(row, "coordinates", "longitude"))},
        "distance_meters": to_int(row.get("distance_to_user_meters")) if with_distance else None,
        "timezone": clean(row.get("timezone")),
        "phone": clean(row.get("phone")),
        "display_phone": clean(row.get("display_phone")),
        "website": row.get("website") or None,
        "social": _social(row),
        "hours": _hours(row.get("hours")),
        "amenities": amenities,
        "image": row.get("image") or None,
        "photos": [link for link in as_list(row.get("thumbnails")) if isinstance(link, str) and link],
        "photos_link": row.get("photoURL") or None,
        "menu_link": row.get("menu") or None,
        "order_link": row.get("order_url") or None,
        "hotel_id": clean(row.get("hotel_id")),
        "yelp_id": clean(row.get("yelp_business_id")),
        "listed_by": clean(row.get("provider")),
        "providers": _providers(row.get("provider_meta")),
        "reviews": [_place_review(review) for review in as_list(row.get("review_detail"))],
    }


def parse_places(payload, with_distance=False):
    """A local.js answer -> the places, how the site read the query (what /
    where), and the provider's own search page for more."""
    payload = as_dict(payload)
    rows = [row for row in as_list(payload.get("results")) if isinstance(row, dict)]
    return {
        "what": clean(g(payload, "parsed_query", "what")),
        "where": clean(g(payload, "parsed_query", "where")),
        "more_link": payload.get("more_at") or None,
        "more_source": clean(payload.get("more_at_engine")),
        "places": [parse_place(row, with_distance) for row in rows],
    }


def requester_location(payload):
    """(latitude, longitude) the site guessed for the address that asked
    (`geoip_lat` / `geoip_lon`), or (None, None)."""
    payload = as_dict(payload)
    return number(payload.get("geoip_lat")), number(payload.get("geoip_lon"))


# ---- suggestions -----------------------------------------------------------------------

def parse_suggestions(payload):
    """An /ac/ answer ([{"phrase": ...}]) -> the phrases, in the site's order."""
    out = []
    for row in as_list(payload):
        phrase = clean(row.get("phrase")) if isinstance(row, dict) else None
        if phrase and phrase not in out:
            out.append(phrase)
    return out
