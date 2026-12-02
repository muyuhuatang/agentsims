"""
Detectors for the Adaptive Retrieval Engine.

Two detection modes:

  LoopDetector   — fires when an agent repeats itself across N consecutive ticks.
                   Uses cheap token-overlap similarity (no embedding model needed).

  InfoGapDetector — fires when an agent's reasoning contains phrases that indicate
                    it is operating on assumptions rather than facts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agentsims.core.agent import AgentResponse


# ---------------------------------------------------------------------------
# Signal dataclasses — returned by detectors, consumed by RetrieverEngine
# ---------------------------------------------------------------------------

@dataclass
class LoopSignal:
    """An agent is repeating itself."""
    agent_id: str
    reason: str                         # human-readable description of what triggered
    repeated_action_type: str = ""      # e.g. "statement"
    similarity_scores: list[float] = field(default_factory=list)  # pairwise content similarities


@dataclass
class InfoGapSignal:
    """An agent's reasoning reveals an information gap."""
    agent_id: str
    matched_phrases: list[str]          # which gap-signal phrases were found
    reasoning_excerpt: str              # first 300 chars of reasoning for context


# ---------------------------------------------------------------------------
# LoopDetector
# ---------------------------------------------------------------------------

class LoopDetector:
    """
    Detects behavioral stagnation by comparing an agent's last N responses.

    Triggers if ANY of the following hold across the window:
      1. Every response has the same primary action type.
      2. Pairwise content similarity between consecutive responses exceeds threshold.
      3. All stance_update dicts are empty (agent has stopped updating relationships).
      4. The first 80 chars of reasoning are near-identical (copy-paste reasoning).
    """

    def __init__(self, window: int = 3, similarity_threshold: float = 0.70) -> None:
        self.window = window
        self.threshold = similarity_threshold

    def check(
        self,
        agent_id: str,
        recent_responses: list[AgentResponse],
    ) -> LoopSignal | None:
        """
        Return a LoopSignal if a loop is detected, else None.

        `recent_responses` should be the last `window` responses in chronological
        order (oldest first). If fewer than `window` responses are available the
        detector waits — not enough history to be sure.
        """
        if len(recent_responses) < self.window:
            return None

        window = recent_responses[-self.window:]

        # 1. Action-type repetition — all primary actions have the same type
        types = [r.actions[0].type for r in window if r.actions]
        if len(types) == self.window and len(set(types)) == 1:
            return LoopSignal(
                agent_id=agent_id,
                reason=f"same action type '{types[0]}' in all {self.window} recent ticks",
                repeated_action_type=types[0],
            )

        # 2. Content similarity — consecutive response contents are near-identical
        contents = [
            " ".join(a.content for a in r.actions) for r in window if r.actions
        ]
        scores = []
        for i in range(len(contents) - 1):
            scores.append(self._jaccard(contents[i], contents[i + 1]))
        if scores and all(s >= self.threshold for s in scores):
            return LoopSignal(
                agent_id=agent_id,
                reason=f"action content near-identical across {self.window} ticks "
                       f"(avg similarity {sum(scores)/len(scores):.2f})",
                similarity_scores=scores,
            )

        # 3. Stance stagnation — no relationship updates across the entire window
        all_empty = all(not r.stance_update for r in window)
        if all_empty and self.window >= 3:
            return LoopSignal(
                agent_id=agent_id,
                reason=f"no stance updates in {self.window} consecutive ticks",
            )

        # 4. Reasoning similarity — first 80 chars are near-identical
        reasonings = [r.reasoning[:80] for r in window if r.reasoning and len(r.reasoning) > 20]
        if len(reasonings) == self.window:
            r_scores = [
                self._jaccard(reasonings[i], reasonings[i + 1])
                for i in range(len(reasonings) - 1)
            ]
            if r_scores and all(s >= self.threshold for s in r_scores):
                return LoopSignal(
                    agent_id=agent_id,
                    reason=f"reasoning text near-identical across {self.window} ticks",
                    similarity_scores=r_scores,
                )

        return None

    @staticmethod
    def _jaccard(a: str, b: str) -> float:
        """Token-level Jaccard similarity — cheap, no dependencies."""
        ta = set(a.lower().split())
        tb = set(b.lower().split())
        if not ta or not tb:
            return 0.0
        return len(ta & tb) / len(ta | tb)


# ---------------------------------------------------------------------------
# InfoGapDetector
# ---------------------------------------------------------------------------

class InfoGapDetector:
    """
    Detects when agent reasoning signals an information need.

    Scans the reasoning text for phrases that indicate the agent is guessing,
    assuming, or operating without facts it needs.
    """

    # Ordered by specificity — more specific phrases first
    GAP_SIGNALS: list[str] = [
        # Explicit acknowledgment of missing information
        "i don't have information",
        "i do not have information",
        "lack information",
        "limited information",
        "no data available",
        "no reliable data",
        "without knowing",
        "without access to",
        "need more information",
        "need real-time",
        "need current",
        # Assumption markers
        "i am assuming",
        "i'm assuming",
        "assuming that",
        "i assume",
        "based on assumptions",
        "if i had to guess",
        # Uncertainty markers
        "highly uncertain",
        "deeply uncertain",
        "unclear to me",
        "i am uncertain",
        "i'm uncertain",
        "it is unclear",
        "it's unclear",
        # Rhetorical questions in reasoning (agent is asking itself questions it can't answer)
        "what is the current",
        "what are the latest",
        "do i know",
    ]

    def check(self, agent_id: str, reasoning: str) -> InfoGapSignal | None:
        """Return InfoGapSignal if reasoning contains gap markers, else None."""
        if not reasoning or len(reasoning) < 30:
            return None

        text = reasoning.lower()
        matched = [phrase for phrase in self.GAP_SIGNALS if phrase in text]

        if matched:
            return InfoGapSignal(
                agent_id=agent_id,
                matched_phrases=matched[:5],  # cap at 5 for signal readability
                reasoning_excerpt=reasoning[:300],
            )
        return None
