"""robots.txt status handling per RFC 9309."""

from unittest.mock import Mock, patch

import requests

from src.collector.robots_checker import RobotsChecker


def _resp(status: int, text: str = "") -> Mock:
    return Mock(status_code=status, text=text)


def test_robots_404_allows_all() -> None:
    with patch("requests.get", return_value=_resp(404)):
        assert RobotsChecker("bot").can_fetch("https://a.example/news.xml")


def test_robots_5xx_and_network_error_deny() -> None:
    with patch("requests.get", return_value=_resp(503)):
        assert not RobotsChecker("bot").can_fetch("https://b.example/x")
    with patch("requests.get", side_effect=requests.ConnectionError):
        assert not RobotsChecker("bot").can_fetch("https://c.example/x")


def test_robots_disallow_respected() -> None:
    with patch("requests.get", return_value=_resp(200, "User-agent: *\nDisallow: /")):
        assert not RobotsChecker("bot").can_fetch("https://d.example/x")
