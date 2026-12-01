"""Offline tests for the /duckduckgo/* request schemas: accepted forms,
rejected forms, and the message a caller reads.

    python -m pytest duckduckgo/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from duckduckgo import refs, schemas  # noqa: E402

ALL = [schemas.WebSearchSchema, schemas.ImagesSearchSchema, schemas.VideosSearchSchema,
       schemas.NewsSearchSchema, schemas.PlacesSearchSchema, schemas.SuggestionsSchema]


def errors(schema, params):
    with pytest.raises(ValidationError) as raised:
        schema().load(params)
    return raised.value.messages


@pytest.mark.parametrize("schema", ALL)
def test_every_schema_needs_a_query_and_refuses_unknown_params(schema):
    assert "query" in errors(schema, {})
    assert "query" in errors(schema, {"query": "   "})
    assert "query" in errors(schema, {"query": "x" * (schemas.MAX_QUERY + 1)})
    assert "q" in errors(schema, {"query": "coffee", "q": "coffee"})


@pytest.mark.parametrize("schema", ALL)
def test_every_field_is_described(schema):
    for name, field in schema().fields.items():
        assert field.metadata.get("description"), f"{schema.__name__}.{name}"


def test_web_defaults():
    assert schemas.WebSearchSchema().load({"query": "  coffee   beans "}) == {
        "query": "coffee beans", "page": 1, "region": "us-en", "safe_search": "moderate", "time": None}


def test_web_accepts():
    loaded = schemas.WebSearchSchema().load({"query": "site:example.com \"exact phrase\"", "page": "3", "region": "DE-de",
                                             "safe_search": "Strict", "time": "WEEK"})
    assert loaded == {"query": "site:example.com \"exact phrase\"", "page": 3, "region": "de-de", "safe_search": "strict",
                      "time": "week"}
    assert schemas.WebSearchSchema().load({"query": "x", "time": "2024-01-01..2024-03-31"})["time"] == "2024-01-01..2024-03-31"
    assert schemas.WebSearchSchema().load({"query": "x", "region": "", "safe_search": "", "time": ""}) == {
        "query": "x", "page": 1, "region": "us-en", "safe_search": "moderate", "time": None}
    assert schemas.WebSearchSchema().load({"query": "x", "page": str(schemas.WEB_MAX_PAGE)})["page"] == 100


@pytest.mark.parametrize("params, field", [
    ({"page": "0"}, "page"), ({"page": "101"}, "page"), ({"page": "two"}, "page"),
    ({"region": "wt-wt"}, "region"), ({"region": "xx-xx"}, "region"), ({"region": "us"}, "region"),
    ({"safe_search": "on"}, "safe_search"), ({"time": "decade"}, "time"), ({"time": "2024-03-31..2024-01-01"}, "time"),
    ({"limit": "5"}, "limit"), ({"size": "large"}, "size"),
])
def test_web_rejects(params, field):
    assert field in errors(schemas.WebSearchSchema, {"query": "coffee", **params})


def test_messages_name_the_choices():
    assert errors(schemas.WebSearchSchema, {"query": "x", "safe_search": "on"})["safe_search"] == [
        "Must be one of: strict, moderate, off."]
    assert "2024-01-01..2024-03-31" in errors(schemas.WebSearchSchema, {"query": "x", "time": "soon"})["time"][0]
    assert errors(schemas.WebSearchSchema, {"query": "x", "region": "wt-wt"})["region"][0].startswith("Must be one of: ar-es")


def test_images_defaults_and_filters():
    assert schemas.ImagesSearchSchema().load({"query": "lake"}) == {
        "query": "lake", "page": 1, "region": "us-en", "safe_search": "on", "size": None, "color": None, "type": None,
        "layout": None, "license": None, "time": None}
    loaded = schemas.ImagesSearchSchema().load({"query": "lake", "size": "Large", "color": "BLUE", "type": "line_drawing",
                                                "layout": "tall", "license": "share_commercially", "time": "year",
                                                "safe_search": "off", "page": "2"})
    assert loaded["size"] == "large" and loaded["color"] == "blue" and loaded["type"] == "line_drawing"
    assert loaded["layout"] == "tall" and loaded["license"] == "share_commercially" and loaded["time"] == "year"
    assert loaded["safe_search"] == "off" and loaded["page"] == 2


@pytest.mark.parametrize("name, values", [
    ("size", refs.IMAGE_SIZES), ("color", refs.IMAGE_COLORS), ("type", refs.IMAGE_TYPES), ("layout", refs.IMAGE_LAYOUTS),
    ("license", refs.IMAGE_LICENSES), ("time", refs.IMAGE_TIMES), ("safe_search", refs.IMAGE_SAFE_SEARCH),
])
def test_every_image_filter_value_is_accepted(name, values):
    for value in values:
        assert schemas.ImagesSearchSchema().load({"query": "lake", name: value})[name] == value
    assert name in errors(schemas.ImagesSearchSchema, {"query": "lake", name: "bogus"})


@pytest.mark.parametrize("params, field", [
    ({"safe_search": "moderate"}, "safe_search"), ({"page": "11"}, "page"), ({"color": "magenta"}, "color"),
    ({"license": "free"}, "license"), ({"duration": "short"}, "duration"),
])
def test_images_rejects(params, field):
    assert field in errors(schemas.ImagesSearchSchema, {"query": "lake", **params})


def test_videos():
    assert schemas.VideosSearchSchema().load({"query": "guitar"}) == {
        "query": "guitar", "page": 1, "region": "us-en", "safe_search": "moderate", "duration": None, "time": None}
    for value in refs.VIDEO_DURATIONS:
        assert schemas.VideosSearchSchema().load({"query": "guitar", "duration": value})["duration"] == value
    for value in refs.VIDEO_TIMES:
        assert schemas.VideosSearchSchema().load({"query": "guitar", "time": value})["time"] == value
    assert "time" in errors(schemas.VideosSearchSchema, {"query": "guitar", "time": "year"})
    assert "duration" in errors(schemas.VideosSearchSchema, {"query": "guitar", "duration": "tiny"})
    assert "page" in errors(schemas.VideosSearchSchema, {"query": "guitar", "page": "11"})


def test_news():
    assert schemas.NewsSearchSchema().load({"query": "election", "time": "Day", "region": "uk-en"}) == {
        "query": "election", "page": 1, "region": "uk-en", "safe_search": "moderate", "time": "day"}
    assert "time" in errors(schemas.NewsSearchSchema, {"query": "election", "time": "year"})
    assert "time" in errors(schemas.NewsSearchSchema, {"query": "election", "time": "2024-01-01..2024-03-31"})


def test_places():
    assert schemas.PlacesSearchSchema().load({"query": "pizza in new york"}) == {
        "query": "pizza in new york", "latitude": None, "longitude": None}
    loaded = schemas.PlacesSearchSchema().load({"query": "dentist", "latitude": "51.5074", "longitude": "-0.1278"})
    assert loaded == {"query": "dentist", "latitude": 51.5074, "longitude": -0.1278}
    assert schemas.PlacesSearchSchema().load({"query": "dentist", "latitude": "", "longitude": ""})["latitude"] is None
    assert schemas.PlacesSearchSchema().load({"query": "x", "latitude": "0", "longitude": "0"})["latitude"] == 0.0


@pytest.mark.parametrize("params, field", [
    ({"latitude": "51.5"}, "longitude"), ({"longitude": "-0.12"}, "latitude"), ({"latitude": "91", "longitude": "0"}, "latitude"),
    ({"latitude": "10", "longitude": "181"}, "longitude"), ({"latitude": "north", "longitude": "0"}, "latitude"),
    ({"region": "us-en"}, "region"), ({"page": "2"}, "page"),
])
def test_places_rejects(params, field):
    assert field in errors(schemas.PlacesSearchSchema, {"query": "dentist", **params})


def test_places_message_for_half_a_point():
    assert errors(schemas.PlacesSearchSchema, {"query": "dentist", "latitude": "51.5"})["longitude"] == [
        "latitude and longitude go together: longitude is missing."]


def test_suggestions():
    assert schemas.SuggestionsSchema().load({"query": "coffee ma"}) == {"query": "coffee ma", "region": "us-en", "type": "web"}
    for value in refs.SUGGESTION_TYPES:
        assert schemas.SuggestionsSchema().load({"query": "c", "type": value})["type"] == value
    assert "type" in errors(schemas.SuggestionsSchema, {"query": "c", "type": "news"})
    assert "region" in errors(schemas.SuggestionsSchema, {"query": "c", "region": "zz-zz"})
