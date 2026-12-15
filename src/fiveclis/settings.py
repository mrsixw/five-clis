"""Resolved runtime settings shared across commands.

The CLI group callback builds one :class:`Settings` from flags + config file
and stores it on ``ctx.obj``; commands made with ``app.command()`` receive it
as their first argument, and plain Click commands via ``@click.pass_obj``.
Business modules can accept a ``Settings`` instead of a pile of loose
parameters.
"""

import time
from dataclasses import dataclass, field
from typing import Any

from .constants import DEFAULT_CACHE_TTL
from .ui import Theme, apply_seasonal_colour

__all__ = [
    "Settings",
]


@dataclass
class Settings:
    """Runtime settings resolved from CLI flags, config file, and defaults."""

    cfg: dict = field(default_factory=dict)
    config_path: str | None = None
    theme_name: str = "default"
    theme: Theme = field(default_factory=Theme)
    seasonal_colours: bool = True
    seasonal_calendar: str = "western"
    colour: bool = True
    cache_enabled: bool = False
    cache_ttl: int = DEFAULT_CACHE_TTL
    update_check: bool = True
    update_summary: bool = False
    #: Whether the app opted into whimsy: gates the easter eggs and gifts.
    whimsy: bool = False
    burger: bool = False
    cake: bool = False
    debug_summary: bool = False
    #: How much work the command did, for the debug summary's "Items processed".
    items_processed: int = 0
    #: Extra labelled rows for the debug summary, such as request counts.
    summary_rows: dict[str, str] = field(default_factory=dict)
    #: The app's own global options, by Click parameter name, resolved flag,
    #: then config file, then default. See ``App.global_option``.
    options: dict[str, Any] = field(default_factory=dict)
    #: When this invocation started, for the debug summary's elapsed row.
    #: monotonic, so a clock adjustment mid-run cannot produce a negative time.
    started_at: float = field(default_factory=time.monotonic)

    def paint(self, text: str, *, index: int = 0, role: str = "primary") -> str:
        """Colour *text* per the resolved colour/seasonal/theme settings.

        Seasonal colours win over the theme when enabled; ``--no-colour``
        disables both. *index* drives cycling palettes (Pride, Holi, …).
        """
        if not self.colour:
            return text
        if self.seasonal_colours:
            return apply_seasonal_colour(text, index, calendar=self.seasonal_calendar)
        return self.theme.apply(text, role=role)
