"""The saved camera photo on Sentry's ntfy alerts, as StarPilot 6 sent it."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import requests

TIMEOUT = (3, 10)
# ntfy's answers when it won't take the photo: attachments off, too large, or over the day's bandwidth.
PHOTO_REFUSED = (400, 413, 429)

# One of Sentry's multipart fields: its name, then the file's name, bytes and type.
Attachment = tuple[str, tuple[str, bytes, str]]


def post(url: str, message: str, headers: Mapping[str, str], photos: Callable[[], Sequence[Attachment]],
         last_attempt: bool = False) -> requests.Response:
  """Send a Sentry alert to an ntfy topic, with the event's first photo when it has one.

  ntfy takes one attachment a message, as the request's body, with the text in a header. The text always gets its
  chance: it goes alone when ntfy refuses the photo, and on the last attempt, in case the photo is what kept failing.

  Args:
    url: The ntfy topic.
    message: The alert's text, in ASCII so it fits a header.
    headers: The alert's title, priority, tags and authorization.
    photos: Reads the event's saved photos, the wide camera's first.
    last_attempt: Whether the alert won't be tried again.

  Returns:
    ntfy's response, unread, for the caller to close.
  """
  attachments = [] if last_attempt else photos()
  if attachments:
    name, photo, kind = attachments[0][1]
    response = _send(url, photo, {**headers, "Content-Type": kind, "Filename": name, "Message": message})
    if response.status_code not in PHOTO_REFUSED:
      return response
    response.close()
  return _send(url, message.encode(), headers)


def _send(url: str, body: bytes, headers: Mapping[str, str]) -> requests.Response:
  """Post one body the way Sentry's sender does: no redirects, and the response left unread."""
  return requests.post(url, data=body, headers=dict(headers), timeout=TIMEOUT, allow_redirects=False, stream=True)
