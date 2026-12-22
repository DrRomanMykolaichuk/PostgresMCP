"""Exercise the actual HTTP listener without a browser or a database."""

import socket
import threading
from urllib.request import ProxyHandler, build_opener

import uvicorn

import day5


def test_web_start_on_busy_port(monkeypatch):
    opened = []
    original = uvicorn.Server.run

    active = []

    def capture(url):
        try:
            with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
                opened.append((url, response.read()))
        finally:
            active[0].should_exit = True

    monkeypatch.setattr(day5.webbrowser, "open", capture)
    monkeypatch.setattr(day5.os, "startfile", capture, raising=False)

    def run(server, sockets):
        active.append(server)
        timer = threading.Timer(15, lambda: setattr(server, "should_exit", True))
        timer.start()
        try:
            original(server, sockets=sockets)
        finally:
            timer.cancel()

    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setattr(day5, "URL", day5.URL)
    with socket.socket() as occupied:
        try:
            occupied.bind(("127.0.0.1", 8787))
            occupied.listen()
        except OSError:
            pass
        day5.main()
    assert len(opened) == 1
    assert opened[0][0] != "http://127.0.0.1:8787"
    assert b"PostgresMCP" in opened[0][1]
