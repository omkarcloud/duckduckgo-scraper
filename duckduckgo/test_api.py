"""Offline tests for the /duckduckgo/* endpoint functions: what each one
asks upstream, the shape it answers, and the rules that sit in api.py (a
page past the end of images / news, a places query without a place).

    python -m pytest duckduckgo/test_api.py -q
"""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from duckduckgo import api, schemas  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def text(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return handle.read()


def load(name):
    return json.loads(text(name))


@pytest.fixture(autouse=True)
def cache(monkeypatch):
    """cached_call over a dict, as the service's cache behaves."""
    rows = {}

    def cached_call(namespace, data, fn, ttl, cache=True, refresh=False):
        key = (namespace, json.dumps(data, sort_keys=True))
        if key not in rows or refresh:
            rows[key] = copy.deepcopy(fn(**data))
        return copy.deepcopy(rows[key])
    monkeypatch.setattr(api, "cached_call", cached_call)
    return rows


def params(schema, **given):
    return schema().load({name: str(value) for name, value in given.items()})


# ---- web -------------------------------------------------------------------------------

def test_web_search(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_web", lambda *args: asked.append(args) or text("web_tesla.d.js"))
    answer = api.web_search(**params(schemas.WebSearchSchema, query="tesla", time="week", safe_search="strict"))
    assert asked == [("tesla", 1, "us-en", "1", "w")]
    assert list(answer)[:4] == ["query", "region", "safe_search", "time"]
    assert answer["query"] == "tesla" and answer["time"] == "week" and answer["safe_search"] == "strict"
    assert len(answer["results"]) == 10 and answer["pagination"]["has_next"] is True
    api.web_search(**params(schemas.WebSearchSchema, query="tesla", time="week", safe_search="strict"))
    assert len(asked) == 1                                                # the second call was served from the cache


# ---- images and news: a page past the end ----------------------------------------------

def test_images_search_maps_the_filters(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_images", lambda *args: asked.append(args) or load("images_mountain_lake_day.json"))
    answer = api.images_search(**params(schemas.ImagesSearchSchema, query="mountain lake", size="large", color="blue",
                                        type="line_drawing", license="public_domain", time="week", safe_search="off",
                                        region="de-de"))
    assert asked == [("mountain lake", 1, "de-de", "-1", "time:Week,size:Large,color:Blue,type:line,license:Public")]
    assert answer["filters"] == {"size": "large", "color": "blue", "type": "line_drawing", "layout": None,
                                 "license": "public_domain", "time": "week"}
    assert answer["safe_search"] == "off" and len(answer["images"]) == 9


def _pages(pages):
    """A fake list of N real pages: past the last one the site answers unrelated rows and no `next`."""
    real = load("images_mountain_lake_day.json")

    def fetch(query, page, *rest):
        payload = dict(real)
        payload["next"] = "i.js?s=100" if page < pages else None
        if page > pages:
            payload["results"] = [{"title": "unrelated"}]
        return payload
    return fetch


def test_images_page_past_the_end_is_empty(monkeypatch):
    asked = []
    fake = _pages(2)
    monkeypatch.setattr(api, "fetch_images", lambda *args: asked.append(args[1]) or fake(*args))
    page = lambda number: api.images_search(**params(schemas.ImagesSearchSchema, query="lake", page=number))     # noqa: E731
    assert len(page(1)["images"]) == 9 and page(1)["pagination"]["has_next"] is True
    assert len(page(2)["images"]) == 9 and page(2)["pagination"]["has_next"] is False
    assert asked == [1, 2]                                                # a walk costs one call per page
    third = page(3)
    assert third["images"] == [] and third["pagination"] == {"page": 3, "items_per_page": 100, "total_pages": None,
                                                              "total_count": None, "has_next": False}
    assert asked == [1, 2]                                                # page 2 had said there is no next: nothing was asked


def test_a_cold_jump_past_the_end_asks_the_page_before(monkeypatch):
    asked = []
    fake = _pages(2)
    monkeypatch.setattr(api, "fetch_images", lambda *args: asked.append(args[1]) or fake(*args))
    answer = api.images_search(**params(schemas.ImagesSearchSchema, query="lake", page=9))
    assert answer["images"] == [] and asked == [8]
    asked.clear()
    assert len(api.images_search(**params(schemas.ImagesSearchSchema, query="lake", page=2))["images"]) == 9
    assert asked == [1, 2]                                                # a cold page 2: the page before it, then itself


def test_news_search_and_its_page_past_the_end(monkeypatch):
    asked = []

    def fake(query, page, region, safe_search, time):
        asked.append((page, region, safe_search, time))
        payload = dict(load("news_voyager_day.json"))
        payload["next"] = None
        return payload
    monkeypatch.setattr(api, "fetch_news", fake)
    first = api.news_search(**params(schemas.NewsSearchSchema, query="voyager", time="day", region="uk-en"))
    assert asked == [(1, "uk-en", "-1", "d")] and len(first["articles"]) == 5 and first["time"] == "day"
    second = api.news_search(**params(schemas.NewsSearchSchema, query="voyager", time="day", region="uk-en", page=2))
    assert second["articles"] == [] and second["pagination"]["has_next"] is False and len(asked) == 1


def test_videos_search(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_videos", lambda *args: asked.append(args) or load("videos_guitar_lesson_day.json"))
    answer = api.videos_search(**params(schemas.VideosSearchSchema, query="guitar lesson", duration="short", time="month",
                                        page=2))
    assert asked == [("guitar lesson", 2, "us-en", "-1", "publishedAfter:m,videoDuration:short")]
    assert answer["duration"] == "short" and answer["time"] == "month" and len(answer["videos"]) == 7


def test_the_last_page_the_schema_takes_names_no_next_page(monkeypatch):
    """The site may have a page past it; a `next` link to that page would answer 400."""
    monkeypatch.setattr(api, "fetch_web", lambda *args: text("web_coffee_page_2.d.js"))
    has_next = lambda schema, call, page: call(**params(schema, query="coffee", page=page))["pagination"]["has_next"]  # noqa: E731
    assert has_next(schemas.WebSearchSchema, api.web_search, schemas.WEB_MAX_PAGE - 1) is True
    assert has_next(schemas.WebSearchSchema, api.web_search, schemas.WEB_MAX_PAGE) is False
    monkeypatch.setattr(api, "fetch_videos", lambda *args: load("videos_guitar_lesson_week.json"))
    assert has_next(schemas.VideosSearchSchema, api.videos_search, schemas.VIDEOS_MAX_PAGE - 1) is True
    assert has_next(schemas.VideosSearchSchema, api.videos_search, schemas.VIDEOS_MAX_PAGE) is False
    monkeypatch.setattr(api, "fetch_images", lambda *args: load("images_mountain_lake_week.json"))
    assert has_next(schemas.ImagesSearchSchema, api.images_search, schemas.IMAGES_MAX_PAGE - 1) is True
    assert has_next(schemas.ImagesSearchSchema, api.images_search, schemas.IMAGES_MAX_PAGE) is False
    monkeypatch.setattr(api, "fetch_news", lambda *args: load("news_voyager_week.json"))
    assert has_next(schemas.NewsSearchSchema, api.news_search, schemas.NEWS_MAX_PAGE - 1) is True
    assert has_next(schemas.NewsSearchSchema, api.news_search, schemas.NEWS_MAX_PAGE) is False


# ---- places ----------------------------------------------------------------------------

def test_places_search_without_a_point_is_centred_far_from_everything(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_places", lambda *args: asked.append(args) or load("places_pizza_new_york.json"))
    answer = api.places_search(**params(schemas.PlacesSearchSchema, query="pizza in new york"))
    assert asked == [("pizza in new york", *api.NEUTRAL_POINT)]
    assert list(answer) == ["query", "what", "where", "latitude", "longitude", "count", "places", "more_link", "more_source"]
    assert answer["count"] == 20 and answer["where"] == "New York" and answer["latitude"] is None
    assert all(place["distance_meters"] is None for place in answer["places"])


def test_places_search_around_a_point(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_places", lambda *args: asked.append(args) or load("places_dentist_london.json"))
    answer = api.places_search(**params(schemas.PlacesSearchSchema, query="dentist", latitude=51.5074, longitude=-0.1278))
    assert asked == [("dentist", 51.5074, -0.1278)] and answer["count"] == 20 and answer["where"] is None
    assert answer["places"][0]["distance_meters"] == 1172


def test_places_search_needs_a_place_or_a_point(monkeypatch):
    monkeypatch.setattr(api, "fetch_places", lambda *args: load("places_no_place_in_query.json"))
    with pytest.raises(ValueError, match="latitude and longitude"):
        api.places_search(**params(schemas.PlacesSearchSchema, query="starbucks"))


def test_places_search_with_no_result(monkeypatch):
    monkeypatch.setattr(api, "fetch_places", lambda *args: load("places_no_result.json"))
    answer = api.places_search(**params(schemas.PlacesSearchSchema, query="qzxvkjwpfhg in zzqqxxjjkkww"))
    assert answer["count"] == 0 and answer["places"] == []


# ---- suggestions -----------------------------------------------------------------------

def test_search_suggestions(monkeypatch):
    asked = []
    monkeypatch.setattr(api, "fetch_suggestions", lambda *args: asked.append(args) or load("suggestions_coffee_ma.json"))
    answer = api.search_suggestions(**params(schemas.SuggestionsSchema, query="coffee ma", type="images"))
    assert asked == [("coffee ma", "us-en", "images")]
    assert answer == {"query": "coffee ma", "region": "us-en", "type": "images", "count": 8, "suggestions": [
        "coffee machine", "coffee manga", "coffee machine price", "coffee manga apk", "coffee machine for home",
        "coffee mate", "coffee machine cad block", "coffee market london"]}
    api.search_suggestions(**params(schemas.SuggestionsSchema, query="coffee ma"))
    assert asked[-1] == ("coffee ma", "us-en", None)
