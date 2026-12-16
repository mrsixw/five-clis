"""five-clis — a batteries-included Python CLI template.

This is the demo app, written on the :mod:`fiveclis.app` layer: one
``app.new(...)`` call says who the app is and brings every built-in flag and
command, and ``greet`` is the only business logic. Replace ``greet`` with your
own commands. No ``import click`` is needed.
"""

import os
import random

from . import app
from .constants import (
    APP_ITEMS,
    APP_NAME,
    BINARY_NAME,
    ENVVAR_PREFIX,
    UPDATE_CHECK_REPO,
)
from .settings import Settings

__all__ = [
    "greet",
    "main",
]

#: Items the ``rainbow`` theme cycles through in the greeting.
RAINBOW_ITEMS = ["burgers", "shakes", "fries", "nuggets", "sodas"]

# Who this app is, said once, here, from constants.py. The library reads it
# back through current_app(); nothing else in the package imports the constants.
main = app.new(
    APP_NAME,
    binary_name=BINARY_NAME,
    envvar_prefix=ENVVAR_PREFIX,
    update_repo=UPDATE_CHECK_REPO,
    features=app.DEFAULT_FEATURES | {app.Feature.WHIMSY},
    help="""🍔 five-clis — a batteries-included Python CLI template.

    A working 'hello world' that demonstrates themes, seasonal colours,
    caching, config files, shell completions, and auto-update checks.
    Replace the ``greet`` command with your own business logic.

    Running with no subcommand is equivalent to ``five-clis greet``.
    """,
)


@main.command(default=True)
@app.option(
    "--name",
    default=None,
    metavar="NAME",
    help="Name to greet. Defaults to the current user.",
)
def greet(settings: Settings, name: str | None):
    """Greet someone (the demo business logic — replace with your own)."""
    app.info(f"Cooking up your CLI... {random.choice(APP_ITEMS)}")

    if name is None:
        name = os.environ.get("USER", os.environ.get("USERNAME", "world"))
    app.echo(settings.paint(f"Hello, {name}! 🍔"))

    if settings.colour:
        app.echo(settings.theme.apply(f"  Theme: {settings.theme_name}", role="accent"))

    # Demonstrate rainbow cycling
    if settings.theme_name == "rainbow" and settings.colour:
        for i, item in enumerate(RAINBOW_ITEMS):
            app.echo(settings.theme.apply_cycle(f"  • {item}", i))

    # The debug summary reads these. They are the demo's stand-in for whatever
    # your command actually did: swap them for real counters.
    settings.items_processed = 1
    settings.summary_rows["Greeted"] = name
