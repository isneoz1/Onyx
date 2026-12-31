"""Automatic context compaction.

When a conversation grows past a token budget, Onyx folds the older turns into
a single short summary message and keeps the most recent turns verbatim. This
keeps long sessions inside the model's context window without losing the thread.

The functions here are pure and take a ``summarize`` callback, so the policy is
easy to test without a live model. The agent supplies a callback that asks the
current provider for the summary.
"""

from __future__ import annotations

from typing import Callable

from . import messages as M


def estimate_tokens(messages: list[dict]) -> int:
    """A cheap, provider-agnostic token estimate (~4 chars/token)."""
    total = 0
    for m in messages:
        total += len(M.text_of(m))
        for call in m.get("tool_calls", []) or []:
            total += len(str(call.get("arguments", "")))
    return total // 4


def should_compact(messages: list[dict], budget: int) -> bool:
    return budget > 0 and estimate_tokens(messages) > budget


def compact(
    messages: list[dict],
    summarize: Callable[[list[dict]], str],
    *,
    budget: int,
    keep_recent: int = 6,
) -> tuple[list[dict], bool]:
    """Return (new_messages, did_compact).

    Keeps a leading system message and the last ``keep_recent`` messages intact;
    replaces everything in between with one summary note. Never splits a tool
    call from its result (it only ever cuts at the recent-tail boundary, and the
    tail is counted so it starts on an assistant/user message).
    """
    if not should_compact(messages, budget):
        return messages, False

    head: list[dict] = []
    body = messages
    if messages and messages[0]["role"] == "system":
        head = [messages[0]]
        body = messages[1:]

    if len(body) <= keep_recent + 1:
        return messages, False

    # Make sure the kept tail does not start with an orphan tool result.
    cut = len(body) - keep_recent
    while cut < len(body) and body[cut]["role"] == "tool":
        cut += 1
    to_summarise = body[:cut]
    tail = body[cut:]
    if not to_summarise:
        return messages, False

    summary = summarize(to_summarise).strip() or "(no summary available)"
    note = M.system(
        "Summary of the earlier part of this conversation (older messages were "
        "compacted to save context):\n" + summary
    )
    return head + [note] + tail, True


def build_summary_prompt(messages: list[dict]) -> list[dict]:
    """A self-contained prompt that asks a model to summarise a transcript."""
    transcript_lines = []
    for m in messages:
        role = m["role"]
        text = M.text_of(m)
        calls = m.get("tool_calls", []) or []
        if calls:
            names = ", ".join(c.get("name", "?") for c in calls)
            text = (text + f" [called: {names}]").strip()
        if text:
            transcript_lines.append(f"{role}: {text[:800]}")
    transcript = "\n".join(transcript_lines)
    return [
        M.system(
            "You compress conversations. Summarise the transcript below in under "
            "200 words: the goal, decisions made, files changed, and what remains "
            "to do. Be factual and specific; keep identifiers and paths."
        ),
        M.user(transcript),
    ]
