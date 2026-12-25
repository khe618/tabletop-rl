"""Game-plugin registry for the generic replay viewer.

The viewer never imports a game. A game plugs in by providing an object with
this interface (see ``GamePlugin``) as ``PLUGIN`` in a subpackage of
``tabletop_rl.games``; ``discover()`` finds them.

View contract (what the generic frontend reads from each view; everything
else in a view is for the game's own renderer):

- ``title``: str, a one-line label of the decision point;
- ``marker``: optional str; views that carry one become "jump to" buttons
  (e.g. "Age II");
- ``events``: list[str], what happened in the step that led to this view.

Annotation contract (``annotations(log)``): ``{view_index: [row, ...]}`` with
``row = {"player": str, "moves": [{"label": str, "p": float, "chosen": bool}],
"value": float (optional)}`` -- one row per player that annotated the
decision taken at that view. Rows also carry ``seat`` (index), and a move may
carry extra fields for the game's own renderer. A move's ``action`` (its action
index) lets a review show what it was worth (``analysis.py``).

Demo mode (optional): the landing page calls the renderer's
``render(container, view, context, {demo: {odds, reveal}})`` to show a replay
without controls. ``odds`` is the view's annotation rows, to draw on the
game's own pieces; ``reveal`` is false while the bot is still choosing and
true once its move should be marked. A renderer may ignore it.

The replay viewer (``/watch/game``) passes ``{seat, odds, final}`` to
``render`` instead: ``seat``, show the table from that player's place (a game
review opens at the reviewed player's); ``odds``, the view's annotation rows;
``final``, the score table, on the last step only. Any may be None, and a
renderer may ignore the last two.

Play contract (optional; a plugin with ``play_view`` can be played, see
``play.py``). The game's ``GameEnv`` (``tabletop_rl.rl.env.make_env(plugin.name)``)
runs the game; the plugin only renders it:

- ``play_snapshot(env)``: an opaque snapshot taken before each step (passed
  back as ``prev``);
- ``play_context(env, names)``: the renderer's static context (as
  ``context(log)``), ``names`` = one label per seat;
- ``play_view(env, seat, prev, step)``: the view of seat ``seat`` -- the
  same contract as a replay view, but containing ONLY what that seat may
  know (no other seat's private cards or choices), plus whatever the
  renderer needs to offer the seat its legal moves as action indices;
  ``seat`` None is a spectator (online rooms): public information only,
  every seat shown as an "other" seat, no legal moves, ``you`` None;
- ``play_events(prev, env, seat)``: list[str], what ``seat`` saw happen in
  the step ``prev -> env`` (``prev`` None: the start of the game; ``seat``
  None: what a spectator saw, public events only);
- ``play_past_view(snap, seat, prev, step)`` (optional): the ``play_view`` of an
  earlier position, given as its ``play_snapshot``. With it the renderer gets
  ``steps``: the views between the last one it was given and this one (that one
  included, if still kept), to show a bot's turn move by move.

The renderer module exports ``renderPlay(container, view, context, {seat,
onAct, onUndo, locked, history, final, steps})``; ``onAct(action_index, then)`` sends a move, with
``then`` (optional) the seat's answers to what it is asked next; ``onUndo`` takes
back the last one and is null when there is nothing to take back (always, unless
the env offers undo: see ``play.py``); ``history`` is what the seat saw happen lately; ``final`` is the score table once the game
is over.

Optional attributes: ``play_options``, the env options of a new game where the
players don't say otherwise; ``play_choices``, those a player may switch on, each
``{"option", "label", "hint", "on"}`` (a true-or-false env option, its checkbox, and
what an online room says once it is on); and ``first_bot``, the scripted bot offered first.

``rename(raw, names)`` replaces the players' names in a saved log: deleting an
account takes its name out of the games it played (``accounts.py``). A game
that can be played needs it.

Rules (optional): ``rules_page``, a path under ``ui/static`` to a standalone
HTML page the shell links as "Rules" (served at ``/rules/<name>``), and
``reference()``, static JSON the page may fetch from
``/api/games/<name>/reference``. A game without a page of its own can give
``rules_link``, the address of its publisher's rules.

Final contract (``final(log)``): ``{"players": [str], "rows": [{"label": str,
"values": [number per player], "total": bool (optional)}], "placing": [seat
indices best-first]}``.

Player counts. A game for several numbers of players says so in its environment
(``GameEnv.player_counts``); the site then offers the choice and starts the
environment with ``n_players=k``. Every hook above must work for each of them,
taking the number from the env or log it is given, and ``export_log`` must hold
what ``load_log`` needs to know it. The site adds ``n_players`` to a saved log
that has none. A trained bot plays the count it was trained on (``bot_counts``
in ``play.py``), so each count needs its own bot, or one that knows several.
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

GAMES_PACKAGE = "tabletop_rl.games"


@runtime_checkable
class GamePlugin(Protocol):
    name: str          # stable id, e.g. "chess"; logs may carry it as "game"
    title: str         # human name
    renderer: str      # ES module path under ui/static, exporting render(container, view, context)
    stylesheet: str | None

    def matches(self, raw: dict) -> bool:
        """Whether a parsed log file (raw JSON) belongs to this game."""

    def load_log(self, path: str | Path) -> Any:
        """Load a log file into the plugin's own (opaque) log object."""

    def meta(self, log: Any) -> dict:
        """Listing info: title, seed, players [str], winner str|None, decisions, annotated."""

    def views(self, log: Any) -> list[dict]:
        """One render-ready JSON view per decision point (initial state first)."""

    def final(self, log: Any) -> dict:
        """Final score table (see module docstring)."""

    def annotations(self, log: Any) -> dict[int, list[dict]]:
        """Per-view move probabilities / value estimates (see module docstring)."""

    def context(self, log: Any) -> dict:
        """Static per-log data for the renderer (passed as its third argument)."""


def discover(package: str = GAMES_PACKAGE) -> list[GamePlugin]:
    """Every ``PLUGIN`` found in the subpackages of ``package``."""
    try:
        pkg = importlib.import_module(package)
    except ImportError:
        return []
    found = []
    for mod in pkgutil.iter_modules(pkg.__path__, prefix=package + "."):
        if not mod.ispkg:
            continue
        m = importlib.import_module(mod.name)
        plugin = getattr(m, "PLUGIN", None)
        if plugin is not None:
            found.append(plugin)
    return found


class Registry:
    def __init__(self, plugins: list[GamePlugin]):
        self.plugins = list(plugins)
        self.by_name = {p.name: p for p in self.plugins}

    def for_raw(self, raw: Any) -> GamePlugin | None:
        """The plugin that owns a parsed log (by its ``game`` field, else by
        asking each plugin)."""
        if not isinstance(raw, dict):
            return None
        game = raw.get("game")
        if isinstance(game, str) and game in self.by_name:
            return self.by_name[game]
        for p in self.plugins:
            try:
                if p.matches(raw):
                    return p
            except Exception:  # noqa: BLE001 - a broken plugin must not break listing
                continue
        return None
