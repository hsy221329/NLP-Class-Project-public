"""Shared action names for the table, the player-only ledger and receipt replay."""
import re


# The metered transport recognizes /plan/1 and /plan/2. A short answer
# replaces the voice pass, so it has its own single planning request.
PLANS = ("plan/1", "plan/2")
SHORT_ANSWER = "short/plan/1"
VOICE = "voice/1"
BALLOTS = ("ballot/1", "ballot/2")
_ACTIONS = frozenset((*PLANS, SHORT_ANSWER, VOICE, *BALLOTS))
_PLAY = re.compile(r"play/[a-f0-9]{28}/[0-9]+-[a-f0-9]+/(.+)")
_HOST = re.compile(r"play/[a-f0-9]{28}/host/[a-f0-9]{24}/(?:route|explain|check)")
_REVIEW = re.compile(r"agency/spot32[a-f0-9]{24}/(?:direct|bind|prove|scope)/[a-f0-9]{28}")


def allowed_in_play(label):
    match = _PLAY.fullmatch(label)
    if match:
        return match[1] in _ACTIONS
    return bool(_HOST.fullmatch(label) or _REVIEW.fullmatch(label))
