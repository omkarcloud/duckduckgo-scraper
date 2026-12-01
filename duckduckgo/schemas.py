"""Marshmallow request schemas for every /duckduckgo/* route.

Every search takes `query`, the text a visitor types into duckduckgo's
search box (its operators work: site:example.com, "an exact phrase",
filetype:pdf). `region` is one of the site's own region codes (us-en,
de-de, ...); it is always sent, since without one the site answers for
the country of the address that asks.

A filter value the site does not have is a 400 here: the site itself
ignores it and answers unfiltered. Each schema hands the endpoint the
public values (week, large, strict); duckduckgo/api.py maps them to the
site's tokens (duckduckgo/refs.py).
"""
from marshmallow import ValidationError, fields, validates_schema

from schema_fields import BaseSchema, ChoiceField, PageField, QueryField, StrippedString
from duckduckgo import refs

MAX_QUERY = 400             # the site's search box takes 500 characters
WEB_MAX_PAGE = 100          # offset 1,480: results were still served at 1,600 and none at 2,000 (2026-12-01)
IMAGES_MAX_PAGE = 10        # the deepest list measured ended on page 6 (499 images); a page past the end is empty
VIDEOS_MAX_PAGE = 10        # ended on page 4 (193 videos)
NEWS_MAX_PAGE = 10          # ended on page 4 (69 articles)


class Choice(ChoiceField):
    """A choice whose empty value means its default, as a missing one does
    (StrippedString hands back None for `?region=`)."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None and isinstance(self.load_default, str):
            return self.load_default
        return value


class WebTimeField(StrippedString):
    """day / week / month / year, or a range of dates 2024-01-01..2024-03-31."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        try:
            refs.web_time_token(value)
        except ValueError as e:
            raise ValidationError(str(e))
        return value.lower()


class Coordinate(fields.Float):
    """A latitude or longitude in degrees; empty means not given."""

    def __init__(self, limit, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)
        self.limit = limit

    def _deserialize(self, value, attr, data, **kwargs):
        if isinstance(value, str) and not value.strip():
            return None
        number = super()._deserialize(value, attr, data, **kwargs)
        if not -self.limit <= number <= self.limit:
            raise ValidationError(f"Must be between -{self.limit} and {self.limit}.")
        return number


def _query():
    return QueryField(max_length=MAX_QUERY, metadata={
        "description": "what to search for, as typed into duckduckgo's search box (its operators work: site:example.com, \"exact phrase\")"})


def _region():
    return Choice(list(refs.REGIONS), load_default=refs.DEFAULT_REGION, metadata={
        "description": "the region whose results to return, as a duckduckgo region code: us-en (default), uk-en, de-de, fr-fr, in-en, jp-jp, ..."})


def _page(max_page, size):
    return PageField(max_page=max_page, metadata={"description": f"the result page, from 1 ({size} per page); a page past the end is empty"})


def _safe_search(default="moderate"):
    return Choice(["strict", "moderate", "off"], load_default=default, metadata={
        "description": "the adult-content filter: strict, moderate (default) or off"})


class WebSearchSchema(BaseSchema):
    query = _query()
    page = _page(WEB_MAX_PAGE, "10 results on the first page, 15 on every later one")
    region = _region()
    safe_search = _safe_search()
    time = WebTimeField(metadata={
        "description": "only results from the past day, week, month or year, or between two dates written 2024-01-01..2024-03-31"})


class ImagesSearchSchema(BaseSchema):
    query = _query()
    page = _page(IMAGES_MAX_PAGE, "about 100 images")
    region = _region()
    safe_search = Choice(["on", "off"], load_default="on", metadata={
        "description": "the adult-content filter: on (default) or off (the image search has these two levels)"})
    size = Choice(list(refs.IMAGE_SIZES), metadata={"description": "image size: small, medium, large or wallpaper"})
    color = Choice(list(refs.IMAGE_COLORS), metadata={
        "description": "color (any color photo), monochrome, or a dominant color: red, orange, yellow, green, blue, purple, pink, brown, black, gray, teal, white"})
    type = Choice(list(refs.IMAGE_TYPES), metadata={"description": "kind of image: photo, clipart, gif, transparent or line_drawing"})
    layout = Choice(list(refs.IMAGE_LAYOUTS), metadata={"description": "shape: square, tall or wide"})
    license = Choice(list(refs.IMAGE_LICENSES), metadata={
        "description": "usage rights: any (all Creative Commons), public_domain, share, share_commercially, modify or modify_commercially"})
    time = Choice(list(refs.IMAGE_TIMES), metadata={"description": "only images found in the past day, week, month or year"})


class VideosSearchSchema(BaseSchema):
    query = _query()
    page = _page(VIDEOS_MAX_PAGE, "60 videos")
    region = _region()
    safe_search = _safe_search()
    duration = Choice(list(refs.VIDEO_DURATIONS), metadata={
        "description": "video length: short (under about 5 minutes), medium (5 to 20 minutes) or long (over 20 minutes)"})
    time = Choice(list(refs.VIDEO_TIMES), metadata={"description": "only videos published in the past day, week or month"})


class NewsSearchSchema(BaseSchema):
    query = _query()
    page = _page(NEWS_MAX_PAGE, "up to 30 articles")
    region = _region()
    safe_search = _safe_search()
    time = Choice(list(refs.NEWS_TIMES), metadata={"description": "only articles of the past day, week or month"})


class PlacesSearchSchema(BaseSchema):
    query = QueryField(max_length=MAX_QUERY, metadata={
        "description": "what to find and where: \"pizza in new york\", \"hotels in paris france\", \"eiffel tower\"; with latitude and longitude the place can be left out (\"dentist\")"})
    latitude = Coordinate(90, metadata={"description": "search around this point (with longitude): its latitude in degrees, e.g. 51.5074"})
    longitude = Coordinate(180, metadata={"description": "search around this point (with latitude): its longitude in degrees, e.g. -0.1278"})

    @validates_schema
    def _a_whole_point(self, data, **kwargs):
        if (data.get("latitude") is None) != (data.get("longitude") is None):
            missing = "longitude" if data.get("longitude") is None else "latitude"
            raise ValidationError(f"latitude and longitude go together: {missing} is missing.", missing)


class SuggestionsSchema(BaseSchema):
    query = QueryField(max_length=MAX_QUERY, metadata={"description": "the text typed so far, e.g. \"coffee ma\""})
    region = _region()
    type = Choice(list(refs.SUGGESTION_TYPES), load_default="web", metadata={
        "description": "the search tab the suggestions are for: web (default), images, videos or maps"})
