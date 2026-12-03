"""End route in the menu while it's open (design/onroadbar-tight.html). The driving view says whether a route is being
guided and what ending it does; the sidebar, a separate widget beside it under MainLayout, shows the button."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class RouteLink:
  """Whether a route is being guided, and the driving view's End route."""
  navigating: bool = False
  end: Callable[[], None] | None = None

  def end_route(self) -> None:
    """End the route, as the bar's End route does."""
    if self.end is not None:
      self.end()


ROUTE = RouteLink()
