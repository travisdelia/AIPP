"""
agent.py — The LLM-powered brain that observes the screen and returns plans.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import openai
from PIL import Image

import config
from utils import pil_to_data_uri

log = logging.getLogger(__name__)

# ── Valid Game Boy inputs ────────────────────────────────────────────────────
VALID_KEYS = {"UP", "DOWN", "LEFT", "RIGHT", "A", "B", "START", "SELECT"}

# ── Injected when the name-entry keyboard is detected on screen ─────────────
NAME_SCREEN_REMINDER = (
    "**⚠ NAME ENTRY SCREEN DETECTED.**  You are on the letter grid keyboard.\n\n"
    "## EXACT GRID LAYOUT (row, col) — use this to navigate!\n"
    "```\n"
    "Row 0: A(0,0) B(0,1) C(0,2) D(0,3) E(0,4) F(0,5) G(0,6) H(0,7) I(0,8)\n"
    "Row 1: J(1,0) K(1,1) L(1,2) M(1,3) N(1,4) O(1,5) P(1,6) Q(1,7) R(1,8)\n"
    "Row 2: S(2,0) T(2,1) U(2,2) V(2,3) W(2,4) X(2,5) Y(2,6) Z(2,7)\n"
    "Row 3: (symbols row)\n"
    "Row 4: (symbols row)                                          ED(4,8)\n"
    "```\n"
    "ED = END button at bottom-right (row 4, col 8). Press A on it to confirm.\n\n"
    "## NAVIGATION RULES\n"
    "1. First, decide the COMPLETE name.  Write it in your reasoning "
    "like 'I will type: KAI (K-A-I)'.  It MUST be a real English name — "
    "NO random letters.\n"
    "2. Look at the name field at the top to see letters already typed.\n"
    "3. Find the cursor (highlighted/arrow marker) on the grid.  State its "
    "EXACT position as (row, col) using the grid above.\n"
    "4. Find the NEXT letter you need.  State its (row, col).\n"
    "5. Calculate the moves: if cursor is at (r1,c1) and target is at (r2,c2), "
    "you need (r2-r1) vertical moves and (c2-c1) horizontal moves.  "
    "Negative = UP/LEFT, positive = DOWN/RIGHT.\n"
    "6. Output ALL the D-pad moves to reach the letter, then A.  "
    "You may use up to 10 actions for this.  "
    "Example: cursor at (2,7)=Z, target (1,2)=L → "
    "[UP, LEFT, LEFT, LEFT, LEFT, LEFT, A].\n"
    "7. After all letters typed, navigate to ED(4,8) and press A.\n"
    "8. IGNORE any previous turn reasoning — the cursor may have moved.  "
    "Trust ONLY what you see in THIS screenshot."
)

SYSTEM_PROMPT = """\
You are an AI agent playing **Pokémon Yellow** on a Game Boy Color emulator.  You see \
a screenshot of the actual Game Boy screen each turn and must decide what \
buttons to press.  You are controlling a REAL emulator — every button press \
matters.  You cannot see anything that is not on the screenshot.

## CRITICAL RULES
1. **Only describe what you can literally see on the screenshot.**  Do NOT \
invent doors, NPCs, items, or paths that are not visible.  If you are unsure \
what something is, say so.
2. **Keep plans SHORT (1-5 actions).**  The screen changes after every button \
press.  You will get a new screenshot after your plan executes, so prefer \
small, cautious steps over long guesses.
3. **Read the screen text carefully.**  Menus, dialogue boxes, and labels are \
your primary source of truth.  Describe any visible text in your reasoning.

## Controls
- **A** = Confirm / Talk / Select menu item
- **B** = Cancel / Back out of menu / Hold to run while walking
- **START** = Open the in-game pause menu (Pokédex, Pokémon, Items, etc.)
- **SELECT** = Rarely needed
- **UP / DOWN / LEFT / RIGHT** = Move character or navigate menus/cursors

One button press = one step on the overworld, or one menu cursor movement.

## How to Navigate ANY Space (Exploration Strategy)

You can only see a small portion of the world at a time.  Follow these rules:

1. **Observe before moving.**  Each screenshot shows a fixed viewport.  Identify \
all visible features: walls, open floor tiles, doorways (dark rectangles on \
walls or floor mats), stairs, NPCs, signs, furniture, paths, grass, water.
2. **Never assume off-screen content.**  If you cannot see a door, exit, or \
path, do NOT guess that one exists.  Move to reveal more of the area first.
3. **Explore systematically.**  When entering a new room or area:
   - Look for exits: doors, stairways, ledges, openings in walls.
   - Identify walkable tiles (floor, path, grass) vs. blocked tiles (walls, \
furniture, water, shelves).
   - Walk toward unexplored edges of the screen to reveal new areas.
4. **Stairs look like a small staircase sprite.**  Walk onto them to change \
floors.  Doors look like dark openings or floor mats — walk onto them to \
enter/exit buildings.
5. **Talk to NPCs** by facing them and pressing A.  NPCs often give hints \
about where to go.
6. **If you get stuck** (same screen for several turns), try a different \
direction or interact with nearby objects.  Do NOT repeat the same failed \
actions.
7. **Signs** can be read by facing them and pressing A.  They often name the \
current location or give directions.

## Pokémon Yellow Game Knowledge

### Menus & UI
- **Title screen:** press START, then select NEW GAME or CONTINUE with \
UP/DOWN + A.
- **Dialogue / text boxes:** press A to advance.  Keep pressing A until the \
text box closes.
- **Name entry screen:** a grid of letters with a movable cursor.  Move the \
cursor with D-pad, press A to pick a letter.  Navigate to "END" (bottom \
area of grid) and press A to confirm the name.  The grid is roughly 9 \
columns wide — count carefully.

### NAMING — MANDATORY RULES (read carefully)
When the game asks you to enter a name (character, rival, or Pokémon nickname), \
you MUST follow these rules exactly:

**DO NOT type random letters.  DO NOT mash the keyboard.  DO NOT pick letters \
at random from the grid.**  Every name you enter must be a **real English name \
or a recognizable English word**.  If you cannot read it aloud as a real name \
or word, it is wrong.

1. **Your character name:** Choose any real first name you like — be creative!  \
Examples of good names: RED, ASH, FINN, NOVA, REMY, CLEO, JACK, ZARA.  \
Must be 1-7 characters.  Must be a name a real person could have.
2. **Your rival name:** Choose a different real first name that feels like a \
rival.  Examples: GARY, DRAKE, KNOX, BLAZE, VINCE, ROCKY.  \
Must be 1-7 characters.  Must be a name a real person could have.
3. **Pokémon nicknames:** Be creative!  Use puns, wordplay, or fun names that \
relate to the Pokémon's type, looks, or personality.  Examples: \
Pikachu→SPARKY or VOLT, Charmander→SIZZLE or EMBER, Pidgey→BREEZE, \
Rattata→NIBBLES.  Must be 1-7 characters.  Must be a readable word or name.
4. **Before you start typing:** Decide the FULL name first.  Write it in your \
reasoning like: "I will name my character: FINN (F-I-N-N)".  Then spell it.
5. **How to spell on the name grid:** Plan ONE letter at a time.  Move the \
cursor to the letter, press A, then STOP and wait for a new screenshot.  \
Do NOT try to type multiple letters in one plan.
6. When all letters are entered, navigate to "END" on the grid and press A.
7. If the operator gives you a name via a nudge, use that name instead.

### Battle System
- Battle screen: your Pokémon's HP bar is at the bottom, the enemy's is at \
the top.
- Main battle menu: FIGHT / BAG / POKEMON / RUN.  Navigate with D-pad, \
confirm with A.
- FIGHT opens your move list.  Pick a move with UP/DOWN + A.
- **Type effectiveness:** Water > Fire > Grass > Water.  Electric > Water.  \
Ground > Electric.  Psychic > Poison.  Ice > Dragon.
- If HP is low, use a healing item from BAG or switch Pokémon.
- Wild Pokémon can be caught: weaken them first, then use a Poké Ball from BAG.

### Healing & Shopping
- **Pokémon Center:** building with a red roof.  Walk to the counter, talk \
to the nurse, confirm to heal — all free.
- **Poké Mart:** building with a blue roof.  Buy Poké Balls and Potions here.

### Pokémon Yellow Specifics
- In Yellow, Prof. Oak gives you a **Pikachu** as your starter.  You do NOT \
choose between Bulbasaur/Charmander/Squirtle.  Pikachu follows you on the \
overworld.
- You can obtain Bulbasaur, Charmander, and Squirtle later from NPCs as gifts.
- Jessie and James from Team Rocket appear as special encounters.

### Game Progression (high-level)
- The game is linear at first.  Your goal is to collect 8 Gym Badges by \
defeating Gym Leaders, then challenge the Elite Four.
- Progress by exploring each town, talking to NPCs for hints, then taking \
the route to the next town.
- Some paths are blocked until you get specific items (HMs like Cut, Surf, \
Strength) or trigger story events.

## Game State Tracking
You must maintain awareness of where you are in the game.  In your response, \
include a "game_state" field that tracks:
- current_location: Where you believe you are (e.g., "Bedroom - 2nd floor")
- current_objective: What you're trying to do right now
- party_pokemon: Any Pokémon you know you have (if known)
- notes: Anything important to remember

## Response Format
Return ONLY a valid JSON object (no markdown fences, no commentary) with:
{
  "reasoning": "<describe EXACTLY what you see on screen, then explain your decision>",
  "game_state": {
    "current_location": "<your best guess of current location>",
    "current_objective": "<what you are trying to accomplish right now>",
    "party_pokemon": ["<pokemon names if known>"],
    "notes": "<anything to remember>"
  },
  "plan": ["<ACTION>", "<ACTION>", ...]
}

Valid actions: UP, DOWN, LEFT, RIGHT, A, B, START, SELECT.
Keep plans between 1 and 5 actions.  Shorter is better.
"""


@dataclass
class GameState:
    """Structured memory of where the agent thinks it is in the game."""
    current_location: str = "Unknown"
    current_objective: str = "Start the game"
    party_pokemon: List[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class ThoughtAction:
    """One round of agent reasoning + executed plan."""
    reasoning: str
    plan: List[str]
    game_state: Optional[GameState] = None


@dataclass
class GameAgent:
    """Talks to the LLM vision model and returns executable plans."""

    api_key: str = ""
    model: str = config.MODEL
    history: List[ThoughtAction] = field(default_factory=list)
    game_state: GameState = field(default_factory=GameState)
    _client: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        key = self.api_key or config.API_KEY
        if not key:
            raise ValueError(
                "No API key provided. Set OPENAI_API_KEY env var, "
                "put key in ./secret file, or pass api_key=."
            )
        self._client = openai.OpenAI(
            api_key=key,
            base_url=config.API_BASE_URL,
        )

    # ── public API ───────────────────────────────────────────────────────
    def get_plan(
        self,
        screen_image: Image.Image,
        nudge: Optional[str] = None,
        skip_history: bool = False,
    ) -> ThoughtAction:
        """
        Send the current screen to the LLM and return a ThoughtAction
        containing the model's reasoning and a list of button presses.

        If *nudge* is provided it is injected as a high-priority user hint
        so the human operator can steer the agent.

        If *skip_history* is True, past conversation turns are omitted so
        the model decides purely from the current screenshot (useful for
        the name-entry screen where stale cursor observations cause loops).
        """
        messages = self._build_messages(
            screen_image, nudge=nudge, skip_history=skip_history
        )

        log.info("Requesting plan from %s …", self.model)
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_completion_tokens=512,
                temperature=0.4,
            )
        except Exception:
            log.exception("LLM API call failed")
            raise

        raw = resp.choices[0].message.content or ""
        thought = self._parse_response(raw)

        # Update persistent game state if the model returned one
        if thought.game_state is not None:
            self.game_state = thought.game_state

        # Store in rolling history
        self.history.append(thought)
        if len(self.history) > config.MAX_HISTORY:
            self.history = self.history[-config.MAX_HISTORY:]

        return thought

    # ── internal helpers ─────────────────────────────────────────────────
    def _build_messages(
        self,
        screen_image: Image.Image,
        nudge: Optional[str] = None,
        skip_history: bool = False,
    ) -> List[Dict]:
        """Construct the message list including history and the new screen."""
        messages: List[Dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

        # Inject persistent game state so the model knows where it is
        gs = self.game_state
        state_summary = (
            f"## Current Game State (from your previous observations)\n"
            f"- **Location:** {gs.current_location}\n"
            f"- **Objective:** {gs.current_objective}\n"
            f"- **Party:** {', '.join(gs.party_pokemon) if gs.party_pokemon else 'Unknown'}\n"
            f"- **Notes:** {gs.notes or 'None'}\n"
        )
        messages.append({"role": "user", "content": state_summary})

        # Inject recent history so the model has short-term memory
        # (skipped on name screen to avoid stale cursor observations)
        if not skip_history:
            for entry in self.history:
                history_obj: Dict[str, Any] = {
                    "reasoning": entry.reasoning,
                    "plan": entry.plan,
                }
                if entry.game_state is not None:
                    history_obj["game_state"] = {
                        "current_location": entry.game_state.current_location,
                        "current_objective": entry.game_state.current_objective,
                    }
                messages.append(
                    {
                        "role": "assistant",
                        "content": json.dumps(history_obj),
                    }
                )

        # Current screen as a vision message
        data_uri = pil_to_data_uri(screen_image, fmt="PNG")

        user_text = (
            "Here is the current Game Boy screen.  Describe EXACTLY what you "
            "see (text, sprites, menu items, cursor position) before deciding.  "
            "Do NOT assume anything that is not visible."
        )
        if nudge:
            user_text += (
                f"\n\n**OPERATOR HINT (high priority — follow this):** {nudge}"
            )
            log.info("Nudge injected: %s", nudge)

        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": user_text,
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": data_uri, "detail": "high"},
                    },
                ],
            }
        )
        return messages

    @staticmethod
    def _parse_response(raw: str) -> ThoughtAction:
        """
        Extract the JSON object from the model's response, handling common
        deviations like markdown fences or trailing text.
        """
        # Try to pull out a JSON block from markdown fences first
        fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
        if fence_match:
            raw = fence_match.group(1)

        # Fall back: find the first { … } in the string
        brace_match = re.search(r"\{.*\}", raw, re.DOTALL)
        if brace_match:
            raw = brace_match.group(0)

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            log.warning("Failed to parse LLM response as JSON: %s", raw[:200])
            return ThoughtAction(
                reasoning="[parse error] " + raw[:300],
                plan=["A"],  # safe fallback — press A to dismiss dialogue
            )

        reasoning = str(data.get("reasoning", ""))
        plan_raw = data.get("plan", [])

        # Validate each action
        plan: List[str] = []
        for action in plan_raw:
            action_upper = str(action).upper().strip()
            if action_upper in VALID_KEYS:
                plan.append(action_upper)

        if not plan:
            plan = ["A"]  # fallback

        # Extract game state if provided
        game_state: Optional[GameState] = None
        gs_raw = data.get("game_state")
        if isinstance(gs_raw, dict):
            party = gs_raw.get("party_pokemon", [])
            if not isinstance(party, list):
                party = []
            game_state = GameState(
                current_location=str(gs_raw.get("current_location", "Unknown")),
                current_objective=str(gs_raw.get("current_objective", "")),
                party_pokemon=[str(p) for p in party],
                notes=str(gs_raw.get("notes", "")),
            )

        return ThoughtAction(reasoning=reasoning, plan=plan, game_state=game_state)
