"""The saved camera photo on Sentry's ntfy alerts, as StarPilot 6 sent it."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import requests

# Seconds to connect, then to wait for an answer. Sending the whole body has to fit in the first, so a photo gets longer.
TIMEOUT = (3, 10)
PHOTO_TIMEOUT = (15, 10)

# One of Sentry's multipart fields: its name, then the file's name, bytes and type.
Attachment = tuple[str, tuple[str, bytes, str]]


def post(url: str, message: str, headers: Mapping[str, str], photos: Callable[[], Sequence[Attachment]]) -> requests.Response:
  """Send a Sentry alert to an ntfy topic, with the event's first photo when it has one.

  ntfy takes one attachment a message, as the request's body, with the text in a header. When that fails for any reason,
  such as a slow connection or attachments being off, the text goes alone at once rather than waiting for a retry. If
  only ntfy's answer to the photo was lost, the alert shows twice.

  Args:
    url: The ntfy topic.
    message: The alert's text, in ASCII so it fits a header.
    headers: The alert's title, priority, tags and authorization.
    photos: Reads the event's saved photos, the wide camera's first.

  Returns:
    ntfy's response, unread, for the caller to close.
  """
  attachments = photos()
  if attachments:
    name, photo, kind = attachments[0][1]
    try:
      response = _send(url, photo, {**headers, "Content-Type": kind, "Filename": name, "Message": message}, PHOTO_TIMEOUT)
      if response.ok:
        return response
      response.close()
    except requests.RequestException:
      pass  # Sentry retries the whole alert if the text fails too.
  return _send(url, message.encode(), headers, TIMEOUT)


def _send(url: str, body: bytes, headers: Mapping[str, str], timeout: tuple[float, float]) -> requests.Response:
  """Post one body the way Sentry's sender does: no redirects, and the response left unread."""
  return requests.post(url, data=body, headers=dict(headers), timeout=timeout, allow_redirects=False, stream=True)
