"""Sentry's ntfy alerts carry the saved photo, and never lose the text over it."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import threading
from types import SimpleNamespace

import pytest
import requests

from openpilot.starpilot.sentry_mode.notifications import NotificationOwner
from openpilot.starpilot.tandem import ntfy_photo

PHOTOS = {"wide": b"\xff\xd8wide\xff\xd9", "cabin": b"\xff\xd8cabin\xff\xd9"}
TEXT = "Parked motion detected (warning)."


class Ntfy:
  """A local ntfy topic that records each request and answers photos with a chosen status, or 0 to hang up."""

  def __init__(self) -> None:
    self.received: list[tuple[dict[str, str], bytes]] = []
    self.photo_status = 200
    ntfy = self

    class Handler(BaseHTTPRequestHandler):
      def do_POST(self) -> None:
        ntfy.received.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
        if "Filename" in self.headers and not ntfy.photo_status:
          self.close_connection = True
          return
        self.send_response(ntfy.photo_status if "Filename" in self.headers else 200)
        self.send_header("Content-Length", "0")
        self.end_headers()

      def log_message(self, *args: object) -> None:
        pass

    self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    self.url = f"http://127.0.0.1:{self.server.server_port}/topic"
    threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def ntfy() -> Iterator[Ntfy]:
  topic = Ntfy()
  yield topic
  topic.server.shutdown()
  topic.server.server_close()


def deliver(tmp_path: Path, ntfy: Ntfy, photos: dict[str, bytes], ticks: int = 1) -> str:
  """Record one motion event, run the sender, and return the channel's last state."""
  clock = [1000.0]
  event = {"eventId": "a" * 32, "kind": "warning", "wallTimeNs": int(1001e9)}
  store = SimpleNamespace(snapshot=lambda: {"events": [event]}, images=lambda _event: list(photos),
                          image=lambda _event, camera: photos[camera])
  owner = NotificationOwner(tmp_path / "notifications", store, clock=lambda: clock[0], allow_http=True)
  try:
    owner.action({"action": "configure", "channel": "ntfy", "enabled": True, "url": ntfy.url, "token": "private-token"})
    clock[0] = 1002.0
    for _ in range(ticks):
      owner.tick()
      clock[0] += 601
    return str(owner.snapshot()["channels"]["ntfy"]["lastState"])
  finally:
    owner.close()


@pytest.mark.parametrize("cameras", [("wide", "cabin"), ("cabin",)])
def test_motion_alert_carries_the_first_photo(tmp_path: Path, ntfy: Ntfy, cameras: tuple[str, ...]) -> None:
  assert deliver(tmp_path, ntfy, {camera: PHOTOS[camera] for camera in cameras}) == "sent"
  [(headers, body)] = ntfy.received
  assert body == PHOTOS[cameras[0]]
  assert headers["Filename"] == f"{cameras[0]}.jpg" and headers["Content-Type"] == "image/jpeg"
  assert headers["Message"] == TEXT
  assert headers["Title"] == "StarPilot Sentry Mode" and headers["Priority"] == "urgent"
  assert headers["Authorization"] == "Bearer private-token"


def test_alert_without_a_photo_is_starpilots_text(tmp_path: Path, ntfy: Ntfy) -> None:
  assert deliver(tmp_path, ntfy, {}) == "sent"
  [(headers, body)] = ntfy.received
  assert body.decode() == TEXT and "Filename" not in headers and "Message" not in headers


@pytest.mark.parametrize("status", [400, 413, 429, 503, 0])
def test_failed_photo_sends_the_text_at_once(tmp_path: Path, ntfy: Ntfy, status: int) -> None:
  ntfy.photo_status = status
  assert deliver(tmp_path, ntfy, PHOTOS) == "sent"
  assert [body for _, body in ntfy.received] == [PHOTOS["wide"], TEXT.encode()]


def test_stalled_photo_upload_sends_the_text_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
  """The server stops reading the photo, as a very slow connection looks to the sender."""
  monkeypatch.setattr(ntfy_photo, "PHOTO_TIMEOUT", (0.3, 1))
  received: list[bytes] = []
  done = threading.Event()
  with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
    listener.bind(("127.0.0.1", 0))
    listener.listen()

    def serve() -> None:
      stalled, _ = listener.accept()
      with stalled:
        text, _ = listener.accept()
        with text:
          while TEXT.encode() not in b"".join(received):
            received.append(text.recv(4096))
          text.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
          done.wait(5)

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    photo = ("files[0]", ("wide.jpg", bytes(8_000_000), "image/jpeg"))
    response = ntfy_photo.post(f"http://127.0.0.1:{listener.getsockname()[1]}/topic", TEXT, {}, lambda: [photo])
    assert response.status_code == 200
    response.close()
    done.set()
    server.join(5)


def test_alert_keeps_its_photo_for_the_retry_when_nothing_gets_through(tmp_path: Path, ntfy: Ntfy, monkeypatch: pytest.MonkeyPatch) -> None:
  sent: list[bytes] = []
  real = ntfy_photo._send

  def offline_at_first(url: str, body: bytes, headers: Mapping[str, str], timeout: tuple[float, float]) -> requests.Response:
    sent.append(body)
    if len(sent) <= 2:
      raise requests.ConnectionError
    return real(url, body, headers, timeout)

  monkeypatch.setattr(ntfy_photo, "_send", offline_at_first)
  assert deliver(tmp_path, ntfy, PHOTOS, ticks=2) == "sent"
  assert sent == [PHOTOS["wide"], TEXT.encode(), PHOTOS["wide"]]
  assert [body for _, body in ntfy.received] == [PHOTOS["wide"]]
