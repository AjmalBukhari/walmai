"""First-run AI-name setup — the WalmAI flow.

The moment WalmAI starts without a configured AI name, this module asks the
user to choose one. From then on the name replaces "WalmAI" everywhere:
CLI, voice, HUD, tray, persona prompt.

Non-interactive paths:
* ``WALMAI_AI_NAME`` env var skips the prompt entirely.
* ``walmai name "<name>"`` re-sets it any time.
"""

from __future__ import annotations

import os

from walmai import branding
from walmai.config import DEFAULT_AI_NAME

SUGGESTIONS = [
    "Jarvis",
    "Friday",
    "Ultron",
    "WalmAI",
    "Alexa",
    "Sam",
]


def needs_setup() -> bool:
    """True when the user has not chosen an AI name yet."""
    return not branding.is_setup()


def setup_from_env() -> str | None:
    """Honour ``WALMAI_AI_NAME`` (used by tests / headless installs)."""
    env = os.environ.get("WALMAI_AI_NAME", "").strip()
    if env:
        return branding.set_name(env)
    return None


def run_setup_cli(console=None, *, force: bool = False) -> str:
    """Interactive first-run name setup. Returns the stored name."""
    from rich.console import Console

    console = console or Console()

    env_name = setup_from_env()
    if env_name:
        console.print(f"[green]✓[/green] {branding.apply(branding.ui_strings()['name_saved'])}")
        return env_name

    if not needs_setup() and not force:
        return branding.get_name()

    console.print()
    console.print(
        "[bold]WalmAI[/bold] — Personal AI, On Personal Devices.", style="red"
    )
    console.print()
    prompt = branding.apply(
        "{Name} setup: apne AI ka naam kya rakhein?"
    )
    console.print(f"[bold cyan]{prompt}[/bold cyan]")
    console.print(
        "Suggestions: " + ", ".join(SUGGESTIONS) + f"  (default: {DEFAULT_AI_NAME})"
    )

    try:
        import questionary  # optional nicer prompts
    except ImportError:
        questionary = None

    name = ""
    if questionary is not None:
        answer = questionary.text(
            "AI ka naam:", default=DEFAULT_AI_NAME, validate=_validator
        ).ask()
        name = answer or ""
    else:
        try:
            name = input("AI ka naam > ").strip()
        except (EOFError, KeyboardInterrupt):
            name = ""

    if not name:
        name = DEFAULT_AI_NAME

    try:
        stored = branding.set_name(name)
    except ValueError as exc:
        console.print(f"[red]✗ {exc}[/red]")
        stored = branding.set_name(DEFAULT_AI_NAME)
        console.print(f"[yellow]Default use kiya: {DEFAULT_AI_NAME}[/yellow]")

    console.print()
    console.print(
        f"[bold green]✓ {branding.apply('{Name} set ho gaya!')}[/bold green] "
        f"Ab har jagah sirf [bold]{stored}[/bold]."
    )
    console.print(
        branding.apply(branding.ui_strings()["greeting"]), style="dim"
    )
    console.print()
    return stored


def _validator(answer: str | None) -> bool:
    if answer is None:
        return True
    try:
        branding.validate_name(answer)
        return True
    except ValueError:
        return False


def rename_cli(new_name: str, console=None) -> str:
    """``walmai name "X"`` — rename the AI at any time."""
    from rich.console import Console

    console = console or Console()
    stored = branding.set_name(new_name)
    console.print(
        f"[bold green]✓[/bold green] {branding.apply('{Name} set ho gaya!')} "
        f"Ab har jagah sirf [bold]{stored}[/bold]."
    )
    return stored
