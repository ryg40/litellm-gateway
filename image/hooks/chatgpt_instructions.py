"""Send the ChatGPT base instructions as the first input item, not as instructions.

LiteLLM versions: TESTED_VERSIONS of litellm_versions.py. tests/test_chatgpt_instructions.py
passes on 1.111.1, 1.112.2 and 1.114.2. The hook needs the provider method transform_extra_body; on a
version without it (1.103.0) install() changes nothing and the other hooks still install.

The chatgpt provider of LiteLLM puts its base instructions (CHATGPT_DEFAULT_INSTRUCTIONS,
about 1,600 tokens) and the instructions of a Responses client into the top-level
instructions field. In observed traffic, later turns of GPT-6.2 models (sol, astra) did not
read these tokens from the prompt cache. The hook puts them into the stable start of the
input. It does the same for gpt-6.3-astra as a precaution: the cache reads of that model
are not measured. Not verified: the cause of the observed misses, and the cache gain of
the hook.

The hook acts only on the models in MODELS. A request
for another model keeps the instructions field. For a model in MODELS the hook takes the
instructions out of the request that the account proxy sends to ChatGPT and puts them,
with the same text, into a developer message before the other input items. A request
without instructions stays as it is.

LiteLLM merges the JSON key extra_body of a request into the request body after the
provider transformation (transform_extra_body). When extra_body sets instructions, input
or model, the hook undoes its change: the request goes out as LiteLLM sends it without
the hook, with the instructions field and the extra_body values. The undo removes only the
item object that the hook put into this request (InsertedItem), never a client item with
the same text, and restores the instructions value and the key order. Set
CHATGPT_INSTRUCTIONS_HOOK=off to turn the hook off. The hook reads no token and logs
nothing. Remove it when upstream sends no instructions field.
"""
from collections.abc import Mapping
import functools
import os

from litellm_versions import TESTED_VERSIONS, untested  # noqa: F401  (TESTED_VERSIONS for the tests)


# GPT-6.2: later turns, in observed traffic, did not read the instructions from the cache.
# gpt-6.3-astra: a precaution, not measured.
MODELS = frozenset({"gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.3-astra"})


def applies(model):
    """True when the hook acts on this model id (with or without a provider prefix)."""
    return isinstance(model, str) and model.rsplit("/", 1)[-1] in MODELS


def developer_item(text):
    return {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": text}]}


class InsertedItem(dict):
    """The developer item that instructions_as_input() put into one request.

    JSON gets only the dict. The attributes stay in the process, on this one object, and go
    away with the request: the replaced instructions value, the key order of the request
    before the change, and the model. LiteLLM 1.112.2 and 1.114.2 copy the request dict and its input
    list before the merge of extra_body, but keeps this item object.
    """

    def __init__(self, instructions, order, model):
        super().__init__(developer_item(instructions))
        self.instructions = instructions
        self.order = tuple(order)
        self.model = model


# Keys of extra_body that replace a part of the request that the hook changed.
OVERRIDES = ("instructions", "input", "model")


def restore_request(request):
    """Undo instructions_as_input() on request in place. Return the restored fields, or {}.

    Only the InsertedItem of this request goes out. The instructions value and the key
    order come back as they were before the change.
    """
    items = request.get("input")
    if "instructions" in request or not isinstance(items, list) or not items:
        return {}
    item = items[0]
    if not isinstance(item, InsertedItem) or request.get("model") != item.model:
        return {}
    restored = {"input": items[1:], "instructions": item.instructions}
    values = {**request, **restored}
    order = [key for key in item.order if key in values] + [key for key in request if key not in item.order]
    request.clear()
    request.update((key, values[key]) for key in order)
    return restored


def merged_extra(extra, request):
    """Return extra_body for the merge into request.

    When extra sets a key of OVERRIDES, restore the request as LiteLLM builds it without
    the hook, then let extra override it as upstream does. Return the restored fields with
    extra, so that a merge into a copy of request gets the same values.
    """
    if not any(key in extra for key in OVERRIDES):
        return extra
    restored = restore_request(request)
    return {**restored, **extra} if restored else extra


def instructions_as_input(request):
    """Move request["instructions"] into a leading developer item. Return True when request changed."""
    instructions = request.get("instructions")
    items = request.get("input")
    if not isinstance(instructions, str) or not instructions or not isinstance(items, list):
        return False
    item = InsertedItem(instructions, request, request.get("model"))
    request["input"] = [item, *items]
    del request["instructions"]
    return True


def install():
    """Wrap the two provider methods. Return True when the hook is active."""
    problem = untested()
    if problem:
        raise SystemExit(problem)
    if os.environ.get("CHATGPT_INSTRUCTIONS_HOOK") == "off":
        return False
    try:
        from litellm.llms.chatgpt.common_utils import get_chatgpt_default_instructions  # noqa: F401
        from litellm.llms.chatgpt.responses.transformation import ChatGPTResponsesAPIConfig
    except ImportError:
        return False
    if getattr(ChatGPTResponsesAPIConfig, "_gateway_instructions", False):
        return True
    original = getattr(ChatGPTResponsesAPIConfig, "transform_responses_api_request", None)
    original_extra = getattr(ChatGPTResponsesAPIConfig, "transform_extra_body", None)
    # Without transform_extra_body the hook cannot see an extra_body override: change nothing.
    if not callable(original) or not callable(original_extra):
        return False

    @functools.wraps(original)
    def transform_responses_api_request(self, *args, **kwargs):
        request = original(self, *args, **kwargs)
        if isinstance(request, dict) and applies(request.get("model")):
            instructions_as_input(request)
        return request

    # LiteLLM calls this with the transformed request and merges the result into it.
    @functools.wraps(original_extra)
    def transform_extra_body(self, *args, **kwargs):
        extra = original_extra(self, *args, **kwargs)
        request = kwargs.get("request", args[1] if len(args) > 1 else None)
        if isinstance(extra, Mapping) and isinstance(request, dict):
            return merged_extra(extra, request)
        return extra

    ChatGPTResponsesAPIConfig.transform_responses_api_request = transform_responses_api_request
    ChatGPTResponsesAPIConfig.transform_extra_body = transform_extra_body
    ChatGPTResponsesAPIConfig._gateway_instructions = True
    return True
