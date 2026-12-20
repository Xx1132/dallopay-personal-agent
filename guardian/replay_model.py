"""ReplayChatModel — a deterministic chat model for `--replay`.

It plugs into the *real* Deep Agents graph (create_deep_agent: planning middleware,
tool node, state) in place of an LLM, so the full agent loop runs offline with no API key.

Each turn it reads the conversation so far and emits the next tool call:
  1. write_todos               (Deep Agents planning step)
  2. read_event_history + read_user_profile + read_invoices_ledger   (parallel)
  3. policy.triage(...) on those *tool results*
       ACT    -> create_draft_artifact  -> enqueue_approval
       SILENT -> record_no_action
  4. write_todos (all completed) and a final JSON summary message.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from . import policy

EVENT_RE = re.compile(r"<event>\s*(\{.*?\})\s*</event>", re.S)
PATHS_RE = re.compile(r"<paths>\s*(\{.*?\})\s*</paths>", re.S)


class ReplayChatModel(BaseChatModel):
    """Deterministic stand-in for an LLM. Same input, same tool calls, every time."""

    @property
    def _llm_type(self) -> str:
        return "guardian-replay"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ReplayChatModel":
        return self

    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None,
                  **kwargs: Any) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    # ------------------------------------------------------------------------
    def _next(self, messages: list[BaseMessage]) -> AIMessage:
        human_idx = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        content = messages[human_idx].content
        prompt = content if isinstance(content, str) else "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
        event = json.loads(EVENT_RE.search(prompt).group(1))
        paths = json.loads(PATHS_RE.search(prompt).group(1))
        tail = messages[human_idx + 1:]

        names: dict[str, str] = {}
        results: dict[str, Any] = {}
        for m in tail:
            if isinstance(m, AIMessage):
                for tc in m.tool_calls:
                    names[tc["id"]] = tc["name"]
            elif isinstance(m, ToolMessage):
                name = names.get(m.tool_call_id, m.name)
                try:
                    results[name] = json.loads(m.content) if isinstance(m.content, str) else m.content
                except (TypeError, json.JSONDecodeError):
                    results[name] = m.content
        n = sum(len(m.tool_calls) for m in tail if isinstance(m, AIMessage))
        todo_calls = sum(1 for v in names.values() if v == "write_todos")
        eid = event["event_id"]

        def call(*calls: tuple[str, dict]) -> AIMessage:
            return AIMessage(content="", tool_calls=[
                {"name": name, "args": args, "id": f"call_{eid}_{n + i + 1}", "type": "tool_call"}
                for i, (name, args) in enumerate(calls)])

        if "write_todos" not in results:
            return call(("write_todos", {"todos": policy.plan_todos(event)}))

        if not {"read_event_history", "read_user_profile", "read_invoices_ledger"} <= results.keys():
            return call(("read_event_history", {"path": paths["history"]}),
                        ("read_user_profile", {"path": paths["profile"]}),
                        ("read_invoices_ledger", {"path": paths["ledger"]}))

        decision = policy.triage(event, results["read_user_profile"], results["read_invoices_ledger"],
                                 results["read_event_history"])
        done = [{"content": t["content"], "status": "completed"} for t in policy.plan_todos(event)]

        if decision.outcome == "ACT":
            if "create_draft_artifact" not in results:
                return call(("create_draft_artifact", {"type": decision.draft_type, "content": decision.draft,
                                                       "evidence": decision.evidence, "event_id": eid}))
            draft = results["create_draft_artifact"]
            if isinstance(draft, dict) and draft.get("refused"):
                return self._final(event, "SILENT", "GUARDRAIL_REFUSED", draft["refused"])
            if "enqueue_approval" not in results:
                return call(("enqueue_approval", {"event_id": eid, "thread_key": event["thread_key"],
                                                  "action": decision.code, "draft_id": draft["draft_id"],
                                                  "summary": decision.summary, "evidence": decision.evidence}))
            queued = results["enqueue_approval"]
            if queued.get("refused"):
                return self._final(event, "SILENT", "GUARDRAIL_REFUSED", queued["refused"])
            if todo_calls < 2:
                return call(("write_todos", {"todos": done}))
            return self._final(event, "ACT", decision.code, decision.reason, queued.get("approval_id"))

        if "record_no_action" not in results:
            return call(("record_no_action", {"event_id": eid, "thread_key": event["thread_key"],
                                              "reason_code": decision.code, "reason": decision.reason}))
        if todo_calls < 2:
            return call(("write_todos", {"todos": done}))
        return self._final(event, "SILENT", results["record_no_action"].get("reason_code", decision.code), decision.reason)

    @staticmethod
    def _final(event: dict, outcome: str, code: str, reason: str, approval_id: str | None = None) -> AIMessage:
        body = {"event_id": event["event_id"], "outcome": outcome, "code": code, "reason": reason}
        if approval_id:
            body["approval_id"] = approval_id
        return AIMessage(content=json.dumps(body, ensure_ascii=False))
