"""Offline tests for the DuckDuckGo transport: which request each call
sends, and how the site's answers map to the error taxonomy.

    python -m pytest duckduckgo/test_fetch.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from duckduckgo import challenge, fetch  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def text(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return handle.read()


class Response:
    def __init__(self, body, status=200):
        self.text, self.status_code = body, status

    def json(self):
        return json.loads(self.text)


class Session:
    """Answers each GET from a list, in order, and keeps what was asked."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    fetch._tokens.clear()
    monkeypatch.setattr(fetch, "_retrying", lambda fn: fn())
    monkeypatch.setattr(fetch, "_drop_session", lambda: None)


def use(monkeypatch, *answers):
    session = Session(*answers)
    monkeypatch.setattr(fetch, "_session", lambda: session)
    return session


PAGE = Response(text("page_web_tesla.html"))
TOKEN = "4-153313027773133985433600337549712918488"


# ---- web -------------------------------------------------------------------------------

def test_web_first_page_is_the_page_then_its_script(monkeypatch):
    session = use(monkeypatch, PAGE, Response(text("web_tesla.d.js")))
    assert fetch.fetch_web("tesla", 1, "us-en", "-1", "w").startswith("window.execDeep")
    page, script = session.calls
    assert page["url"] == "https://duckduckgo.com/" and page["headers"] is None      # the profile's own navigation headers
    assert page["params"] == {"q": "tesla", "ia": "web", "kl": "us-en", "kp": "-1", "df": "w"}
    assert script["url"].startswith("https://links.duckduckgo.com/d.js?q=tesla&") and "&s=0&" in script["url"]
    assert script["headers"] == fetch.SCRIPT_HEADERS and script["headers"]["sec-fetch-mode"] == "no-cors"
    assert fetch._tokens["tesla"][1] == TOKEN                                            # the page's token is kept


def test_web_later_page_rewrites_the_offset_and_solves_the_challenge(monkeypatch):
    session = use(monkeypatch, PAGE, Response(text("challenge_more_results.js"), 202), Response(text("web_coffee_page_2.d.js")))
    monkeypatch.setattr(challenge, "solve", lambda script: "/d.js?q=coffee&s=25&jsa=abc")
    assert "DDG.pageLayout.load" in fetch.fetch_web("tesla", 3)
    assert "&s=25&" in session.calls[1]["url"] and "&dp=" in session.calls[1]["url"]
    assert session.calls[2]["url"] == "https://links.duckduckgo.com/d.js?q=coffee&s=25&jsa=abc"
    assert session.calls[2]["headers"] == fetch.SCRIPT_HEADERS


def test_web_refusals(monkeypatch):
    use(monkeypatch, PAGE, Response(text("web_block_page.d.js"), 202))
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_web("tesla")
    use(monkeypatch, PAGE, Response(text("web_thin_answer.d.js")))
    with pytest.raises(fetch.DuckDuckGoBlocked, match="thin"):
        fetch.fetch_web("tesla")
    use(monkeypatch, Response("<html>DDG.deep.anomalyDetectionBlock({})</html>", 202))
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_web("tesla")
    use(monkeypatch, PAGE, Response("gone", 403))
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_web("tesla")


def test_a_deep_page_in_the_thin_form_is_the_real_list(monkeypatch):
    use(monkeypatch, PAGE, Response(text("web_python_tutorial_page_14.d.js")))
    assert "DDG.pageLayout.load" in fetch.fetch_web("tesla", 14)


def test_web_upstream_errors(monkeypatch):
    use(monkeypatch, Response("<html></html>"))
    with pytest.raises(fetch.DuckDuckGoUpstreamError, match="no search token"):
        fetch.fetch_web("tesla")
    use(monkeypatch, PAGE, Response("oops", 500))
    with pytest.raises(fetch.DuckDuckGoUpstreamError):
        fetch.fetch_web("tesla")
    use(monkeypatch, ConnectionError("reset"))
    with pytest.raises(fetch.DuckDuckGoUpstreamError, match="request failed"):
        fetch.fetch_web("tesla")
    use(monkeypatch, PAGE, Response(text("challenge_more_results.js"), 202))
    monkeypatch.setattr(challenge, "solve", lambda script: (_ for _ in ()).throw(challenge.ChallengeError("no node")))
    with pytest.raises(fetch.DuckDuckGoUpstreamError, match="no node"):
        fetch.fetch_web("tesla", 2)


def test_a_challenge_answered_with_a_challenge_is_a_block(monkeypatch):
    use(monkeypatch, PAGE, Response(text("challenge_more_results.js"), 202), Response(text("challenge_first_call.js"), 202))
    monkeypatch.setattr(challenge, "solve", lambda script: "/d.js?q=coffee&jsa=abc")
    with pytest.raises(fetch.DuckDuckGoBlocked, match="refused"):
        fetch.fetch_web("tesla", 2)


# ---- the tab calls ---------------------------------------------------------------------

def test_images_reads_the_token_once_per_query(monkeypatch):
    answer = Response(text("images_mountain_lake_day.json"))
    session = use(monkeypatch, PAGE, answer, answer)
    assert len(fetch.fetch_images("tesla", 1, "de-de", "-1", "size:Large,color:Blue")["results"]) == 9
    fetch.fetch_images("tesla", 3)
    page, first, later = session.calls                                   # the second call asked no page
    assert page["params"] == {"q": "tesla", "ia": "images", "iax": "images"}
    assert first["url"] == "https://duckduckgo.com/i.js" and first["headers"] == fetch.CALL_HEADERS
    assert first["params"] == {"o": "json", "q": "tesla", "l": "de-de", "p": "-1", "f": "size:Large,color:Blue", "vqd": TOKEN}
    assert later["params"] == {"o": "json", "q": "tesla", "l": "us-en", "p": "1", "s": 200, "u": "bing", "vqd": TOKEN}


def test_videos_and_news_params(monkeypatch):
    session = use(monkeypatch, PAGE, Response(text("videos_guitar_lesson_day.json")),
                  Response(text("news_voyager_day.json")), Response(text("news_voyager_day.json")))
    fetch.fetch_videos("tesla", 2, "us-en", "-2", "videoDuration:short")
    fetch.fetch_news("tesla", 1, "uk-en", "1", "w")
    fetch.fetch_news("tesla", 3)
    assert session.calls[1]["url"] == "https://duckduckgo.com/v.js"
    assert session.calls[1]["params"] == {"q": "tesla", "o": "json", "l": "us-en", "p": "-2", "s": 60,
                                          "f": "videoDuration:short", "vqd": TOKEN}
    assert session.calls[2]["params"] == {"o": "json", "q": "tesla", "l": "uk-en", "p": "1", "noamp": "1", "m": "30",
                                          "nml": "0", "u": "bing", "uf": "0", "df": "w", "vqd": TOKEN}
    assert session.calls[3]["params"] == {"o": "json", "q": "tesla", "l": "us-en", "p": "-1", "noamp": "1", "s": 60,
                                          "u": "bing", "vqd": TOKEN}


def test_places_always_send_a_point(monkeypatch):
    session = use(monkeypatch, PAGE, Response(text("places_eiffel_tower.json")))
    assert fetch.fetch_places("tesla", 48.85, 2.29)["response_type"] == "places"
    assert session.calls[0]["params"] == {"q": "tesla", "ia": "maps", "iaxm": "maps"}
    assert session.calls[1]["url"] == "https://duckduckgo.com/local.js"
    assert session.calls[1]["params"] == {"tg": "maps_places", "rt": "D", "mkexp": "b", "wiki_info": "1", "q": "tesla",
                                          "is_requery": "1", "latitude": 48.85, "longitude": 2.29,
                                          "location_type": "geoip", "vqd": TOKEN}


def test_a_refused_token_is_forgotten(monkeypatch):
    use(monkeypatch, PAGE, Response(text("refused_wrong_token.txt"), 403))
    with pytest.raises(fetch.DuckDuckGoBlocked, match="403"):
        fetch.fetch_images("tesla")
    assert "tesla" not in fetch._tokens


def test_tab_call_refusals(monkeypatch):
    use(monkeypatch, PAGE, Response(text("refused_botnet_challenge.json"), 202))
    with pytest.raises(fetch.DuckDuckGoBlocked, match="bot challenge"):
        fetch.fetch_images("tesla")
    use(monkeypatch, Response("<html>blocked</html>"))
    with pytest.raises(fetch.DuckDuckGoBlocked, match="non-JSON"):
        fetch.fetch_videos("tesla")
    use(monkeypatch, Response("", 429))
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_news("tesla")
    use(monkeypatch, Response(text("news_voyager_day.json")))          # a news answer where images were asked
    with pytest.raises(fetch.DuckDuckGoUpstreamError, match="unexpected"):
        fetch.fetch_images("tesla")
    use(monkeypatch, Response("", 500))
    with pytest.raises(fetch.DuckDuckGoUpstreamError):
        fetch.fetch_images("tesla")


def test_suggestions(monkeypatch):
    session = use(monkeypatch, Response(text("suggestions_coffee_ma.json")), Response("[]"))
    assert fetch.fetch_suggestions("coffee ma", "de-de", "images")[0] == {"phrase": "coffee machine"}
    assert fetch.fetch_suggestions("zzzz") == []
    assert session.calls[0]["url"] == "https://duckduckgo.com/ac/" and session.calls[0]["headers"] == fetch.CALL_HEADERS
    assert session.calls[0]["params"] == {"q": "coffee ma", "kl": "de-de", "vertical": "images"}
    assert session.calls[1]["params"] == {"q": "zzzz", "kl": "us-en"}                   # no token, no page
    use(monkeypatch, Response("{}"))
    with pytest.raises(fetch.DuckDuckGoUpstreamError):
        fetch.fetch_suggestions("coffee")
    use(monkeypatch, Response("", 403))
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_suggestions("coffee")


# ---- the exit ladder -------------------------------------------------------------------

def test_the_last_try_rides_the_fallback_exit(monkeypatch):
    monkeypatch.undo()                                   # the real _retrying and session code
    built = []

    class Refusing:
        headers = {}

        def get(self, *args, **kwargs):
            return Response("", 429)

        def close(self):
            pass

    monkeypatch.setattr(fetch.egress, "exit_session", lambda exit, impersonate: built.append((exit, impersonate)) or Refusing())
    monkeypatch.setattr(fetch.config, "DUCKDUCKGO_EXIT", "direct")
    monkeypatch.setattr(fetch.config, "DUCKDUCKGO_FALLBACK_EXIT", "datacenter:isp")
    monkeypatch.setattr(fetch.config, "MAX_RETRIES", 3)
    monkeypatch.setattr(fetch.config, "RETRY_BACKOFF", 0)
    fetch._drop_session()
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_suggestions("coffee")
    assert built == [("direct", "safari260"), ("direct", "safari260"), ("datacenter:isp", "safari260")]
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_suggestions("coffee")
    assert built[3] == ("direct", "safari260")           # the fallback served one call, not the thread
    monkeypatch.setattr(fetch.config, "DUCKDUCKGO_FALLBACK_EXIT", None)
    del built[:]
    with pytest.raises(fetch.DuckDuckGoBlocked):
        fetch.fetch_suggestions("coffee")
    assert built == [("direct", "safari260")] * 3
    fetch._drop_session()


# ---- the challenge ---------------------------------------------------------------------

needs_node = pytest.mark.skipif(not challenge.node_path(), reason="node is not installed")


def _answer(link):
    import base64
    from urllib.parse import parse_qs, urlparse
    return json.loads(base64.b64decode(parse_qs(urlparse(link).query)["jsa"][0]))["h"]


@needs_node
@pytest.mark.parametrize("name, number, offset", [("challenge_more_results.js", 217215, "s=10"),
                                                  ("challenge_first_call.js", 100519, "s=600")])
def test_challenge_is_solved_to_the_browsers_answer(name, number, offset):
    script = text(name)
    assert challenge.is_challenge(script)
    link = challenge.solve(script)
    assert link.startswith("/d.js?q=coffee&") and offset in link and "jsa_hash=" in link
    assert _answer(link) == number


@needs_node
def test_challenge_failures_say_why():
    with pytest.raises(challenge.ChallengeError, match="no answer"):
        challenge.solve("let jsa = 1; throw new Error('boom');")
    unknown = text("challenge_more_results.js").replace("return s([", "document.createElement('div').innerHTML='<x>';return s([")
    assert challenge.solve(unknown)                                       # a fragment set but never measured is no failure
    with pytest.raises(challenge.ChallengeError, match="not in the table"):
        challenge.solve("let jsa = 1; var e = document.createElement('div'); e.innerHTML = '<i><b></i>'; "
                        "jsa = e.innerHTML.length; DDG.deep.initialize('/d.js?jsa=' + jsa, false);")


@needs_node
def test_the_script_gets_nothing_of_this_process():
    """The challenge is somebody else's code: no require, no process, no environment."""
    probe = ("let jsa = 1; var reach = 'none'; "
             "try { reach = typeof globalThis.constructor.constructor('return process')(); } catch (e) { reach = 'refused'; } "
             "var seen = [typeof require, typeof process, typeof fetch, reach].join(','); "
             "DDG.deep.initialize('/d.js?seen=' + seen + '&jsa=7', false);")
    assert "seen=undefined,undefined,undefined,refused" in challenge.solve(probe)


def test_what_is_not_a_challenge():
    assert not challenge.is_challenge(text("web_tesla.d.js")) and not challenge.is_challenge("")
    assert not challenge.is_challenge(None) and not challenge.is_challenge(text("web_block_page.d.js"))


def test_without_node(monkeypatch):
    monkeypatch.setattr(challenge, "node_path", lambda: None)
    with pytest.raises(challenge.ChallengeError, match="node is not installed"):
        challenge.solve(text("challenge_more_results.js"))
