import pytest

from app import providers


def test_web_search_requires_an_api_key(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    with pytest.raises(providers.WebSearchError, match="TAVILY_API_KEY is missing"):
        providers.search_web("public web query")


def test_web_search_bounds_results_and_rejects_non_http_sources(monkeypatch):
    payloads = []

    class Response:
        status_code = 200

        def json(self):
            return {
                "results": [
                    {
                        "title": f"Result {index}",
                        "url": (
                            "javascript:alert(1)"
                            if index == 0
                            else f"https://example.test/{index}"
                        ),
                        "content": "snippet",
                    }
                    for index in range(7)
                ]
            }

    def fake_post(url, **kwargs):
        payloads.append((url, kwargs))
        return Response()

    monkeypatch.setenv("TAVILY_API_KEY", "test-api-key")
    monkeypatch.setattr(providers.httpx, "post", fake_post)

    results = providers.search_web("public web query")

    assert payloads[0][0] == "https://api.tavily.com/search"
    assert payloads[0][1]["json"]["query"] == "public web query"
    assert payloads[0][1]["json"]["max_results"] == 5
    assert len(results) == 4
    assert all(result["url"].startswith("https://") for result in results)
