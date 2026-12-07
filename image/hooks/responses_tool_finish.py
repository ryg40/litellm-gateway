"""Responses-to-Chat bridge fixes, tested with LiteLLM 1.101.0 and 1.103.0.

The upstream bridge drops completion-only function arguments, observed with
parallel Codex tool calls. It also loses tool evidence when terminal output is
empty. Keep both forms of evidence per iterator. From 1.112 upstream recovers
completion-only arguments by output index, also of an incomplete, failed or
cancelled item; the hook then adds no second copy. A completion without an
output index (function arguments, custom tool input or item) gets the index of
its known item before upstream reads it; an
unknown one gets no upstream recovery against output index 0. A delta without an
output index also gets the index of its known item; the hook drops the fragment of
an unknown item, and a later indexed completion stays eligible for recovery. Never end early
or change incomplete, failed or cancelled events. Remove when the pinned
upstream bridge passes the regression tests without this hook.
"""
from litellm_versions import TESTED_VERSIONS, untested  # noqa: F401  (TESTED_VERSIONS for the tests)


def install():
    problem = untested()
    if problem:
        raise SystemExit(problem)
    from litellm.completion_extras.litellm_responses_transformation.transformation import (
        OpenAiResponsesToChatCompletionStreamIterator as Iterator,
    )
    from litellm.responses.litellm_completion_transformation.transformation import (
        LiteLLMCompletionResponsesConfig,
    )
    from litellm.types.utils import (
        ChatCompletionToolCallChunk, Delta, ModelResponseStream, StreamingChoices,
    )

    if getattr(Iterator, "_gateway_tool_finish", False):
        return
    original = Iterator.chunk_parser
    # The completion events from which upstream recovers tool arguments or custom
    # tool input by output index, with 0 for a missing index.
    COMPLETION_EVENTS = ("response.function_call_arguments.done", "response.custom_tool_call_input.done",
                         "response.output_item.done")
    # The fragment events that upstream sends to the tool at the output index, with 0
    # for a missing index. From 1.112 upstream also marks that index as streamed.
    DELTA_EVENTS = ("response.function_call_arguments.delta", "response.custom_tool_call_input.delta")
    # An event type that upstream does not handle. Upstream answers it with an empty
    # content chunk and adds the stream id and the served service tier, as to each chunk.
    DROPPED_DELTA = {"type": "gateway.dropped_tool_delta"}

    def chunk_parser(self, chunk):
        event = chunk.get("type")
        completion = event in COMPLETION_EVENTS
        if (completion or event in DELTA_EVENTS) and chunk.get("output_index") is None:
            chunk, known = resolve_output_index(self, chunk)
            # A fragment of an unknown item has no tool. Drop it, so that it does not reach
            # the tool at output index 0 and a later indexed completion still recovers. The
            # replacement chunk comes from upstream, which marks no tool as streamed for it.
            if event in DELTA_EVENTS and not known and chunk.get("delta"):
                return original(self, dict(DROPPED_DELTA))
        # Upstream reads a missing output index as 0. An unknown item must not send its
        # arguments or input to the tool at output index 0; the hook recovers function
        # arguments below.
        streamed = getattr(self, "_tool_arguments_streamed_outputs", None)
        guard = (completion and chunk.get("output_index") is None
                 and isinstance(streamed, frozenset) and 0 not in streamed)
        if guard:
            self._tool_arguments_streamed_outputs = streamed | {0}
        try:
            result = original(self, chunk)
        finally:
            if guard:
                self._tool_arguments_streamed_outputs = streamed
        choices = result.choices if result is not None else []
        calls = [call for choice in choices if choice.delta
                 for call in choice.delta.tool_calls or []]
        if calls:
            self._gateway_saw_tool = True

        if event in ("response.output_item.added", "response.output_item.done",
                     "response.function_call_arguments.delta", "response.function_call_arguments.done"):
            item = chunk.get("item") or {}
            is_arguments = event.startswith("response.function_call_arguments.")
            if is_arguments or item.get("type") in ("function_call", "custom_tool_call"):
                if not hasattr(self, "_gateway_tool_calls"):
                    self._gateway_tool_calls = {}
                states = self._gateway_tool_calls
                output_index = chunk.get("output_index")
                item_id = item.get("id") or chunk.get("item_id")
                call_id = item.get("call_id") or chunk.get("call_id")
                keys = [(kind, value) for kind, value in (
                    ("output_index", output_index), ("item_id", item_id), ("call_id", call_id),
                ) if value is not None]
                if keys:
                    state = next((states[key] for key in keys if key in states), None)
                    if state is None:
                        state = {"item": {}, "head_sent": False, "has_arguments": False}
                    for key in keys:
                        states[key] = state
                    metadata = state["item"]
                    metadata.update(item)
                    for field, value in (("id", item_id), ("call_id", call_id), ("name", chunk.get("name"))):
                        if value is not None:
                            metadata[field] = value
                    if output_index is not None:
                        state["output_index"] = output_index
                    # Use the parser's chat index, not the Responses output index.
                    for call in calls:
                        state["index"] = call.index
                        if call.id or (call.function and call.function.name):
                            state["head_sent"] = True
                        if call.function and call.function.arguments:
                            state["has_arguments"] = True
                    arguments = chunk.get("arguments") if is_arguments else item.get("arguments")
                    completed = event in ("response.function_call_arguments.done", "response.output_item.done")
                    status = item.get("status") or (chunk.get("response") or {}).get("status")
                    if (completed and isinstance(arguments, str)
                            and metadata.get("type", "function_call") == "function_call"
                            and status not in ("incomplete", "failed", "cancelled")
                            and not state["has_arguments"]):
                        # An empty completion only sends the head, once. The first nonempty
                        # completion sends the arguments; later completions add nothing.
                        if arguments == "" and state["head_sent"]:
                            return result
                        if arguments:
                            state["has_arguments"] = True
                            # From 1.112 upstream recovers completion-only arguments per output
                            # index. Mark this index as streamed, so a later completion event of
                            # the item gets no second copy of the arguments from upstream.
                            streamed = getattr(self, "_tool_arguments_streamed_outputs", None)
                            if isinstance(streamed, frozenset) and "output_index" in state:
                                self._tool_arguments_streamed_outputs = streamed | {state["output_index"]}
                        head_sent, state["head_sent"] = state["head_sent"], True
                        if "index" not in state:
                            state["index"] = self._sequential_tool_call_index(
                                self._tool_call_index_map, state.get("output_index", keys[0]))
                        tool = ChatCompletionToolCallChunk(
                            id=None if head_sent else
                            LiteLLMCompletionResponsesConfig._tool_call_id_from_responses_item(
                                metadata.get("id"), metadata.get("call_id")),
                            index=state["index"], type="function",
                            function={"name": None if head_sent else metadata.get("name") or None,
                                      "arguments": arguments},
                        )
                        if result is None:
                            result = self._with_stream_scoped_id(ModelResponseStream(choices=[]))
                        if not result.choices:
                            result.choices.append(StreamingChoices(index=0, delta=Delta(), finish_reason=None))
                        choice = result.choices[0]
                        if choice.delta is None:
                            choice.delta = Delta()
                        choice.delta.tool_calls = Delta(tool_calls=[*(choice.delta.tool_calls or []), tool]).tool_calls
                        self._gateway_saw_tool = True

        if event == "response.completed" and getattr(self, "_gateway_saw_tool", False) and result is not None:
            for choice in result.choices:
                if choice.finish_reason == "stop":
                    choice.finish_reason = "tool_calls"
        return result

    def resolve_output_index(self, chunk):
        """Return the chunk with the output index of its known item, and whether the item is known.

        A known item without an output index keeps the chunk unchanged."""
        item = chunk.get("item") or {}
        states = getattr(self, "_gateway_tool_calls", {})
        known = False
        for key in (("item_id", item.get("id") or chunk.get("item_id")),
                    ("call_id", item.get("call_id") or chunk.get("call_id"))):
            state = states.get(key) if key[1] is not None else None
            if state is not None:
                known = True
                if state.get("output_index") is not None:
                    return {**chunk, "output_index": state["output_index"]}, True
        return chunk, known

    Iterator.chunk_parser = chunk_parser
    Iterator._gateway_tool_finish = True
