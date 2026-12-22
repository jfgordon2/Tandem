"""Sentry's ntfy alerts carry the saved photo, and never lose the text over it."""
from __future__ import annotations

from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from openpilot.starpilot.sentry_mode.notifications import MAX_ATTEMPTS, NotificationOwner

PHOTOS = {"wide": b"\xff\xd8wide\xff\xd9", "cabin": b"\xff\xd8cabin\xff\xd9"}
TEXT = "Parked motion detected (warning)."


class Ntfy:
  """A local ntfy topic that records each request and answers photos with a chosen status."""

  def __init__(self) -> None:
    self.received: list[tuple[dict[str, str], bytes]] = []
    self.photo_status = 200
    ntfy = self

    class Handler(BaseHTTPRequestHandler):
      def do_POST(self) -> None:
        ntfy.received.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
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


@pytest.mark.parametrize("status", [400, 413, 429])
def test_refused_photo_sends_the_text_at_once(tmp_path: Path, ntfy: Ntfy, status: int) -> None:
  ntfy.photo_status = status
  assert deliver(tmp_path, ntfy, PHOTOS) == "sent"
  assert [body for _, body in ntfy.received] == [PHOTOS["wide"], TEXT.encode()]


def test_last_attempt_drops_a_photo_that_keeps_failing(tmp_path: Path, ntfy: Ntfy) -> None:
  ntfy.photo_status = 503
  assert deliver(tmp_path, ntfy, PHOTOS, ticks=MAX_ATTEMPTS) == "sent"
  assert [body for _, body in ntfy.received] == [PHOTOS["wide"]] * (MAX_ATTEMPTS - 1) + [TEXT.encode()]
