"""Tests for image/hooks/chatgpt_instructions.py: base instructions as the first input item.

Run them as tests/README.md states. The tests call the request transformation of the
chatgpt provider; they use no network and no account.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest

from litellm.llms.base_llm.responses.transformation import BaseResponsesAPIConfig
from litellm.llms.chatgpt.common_utils import get_chatgpt_default_instructions
from litellm.llms.chatgpt.responses.transformation import ChatGPTResponsesAPIConfig
from litellm.types.router import GenericLiteLLMParams

import chatgpt_instructions as hook

SYSTEM = {"type": "message", "role": "system", "content": [{"type": "input_text", "text": "You are a probe."}]}
USER = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "first question"}]}


def transform(items, model="gpt-6.2-sol", **params):
    return ChatGPTResponsesAPIConfig().transform_responses_api_request(
        model, copy.deepcopy(items), params, GenericLiteLLMParams(), {})


def build(transform_request, transform_extra, items, extra_body, model, params):
    """The request body after the merge of extra_body, as the Responses handler of LiteLLM builds it.

    The handler copies the transformed request (normalize_responses_api_request_dict: a new
    dict and, on 1.112.2, a new input list) and merges extra_body into that copy in place.
    """
    config = ChatGPTResponsesAPIConfig()
    data = transform_request(config, model, copy.deepcopy(items), dict(params), GenericLiteLLMParams(), {})
    data = BaseResponsesAPIConfig.normalize_responses_api_request_dict(data)
    data.update(transform_extra(config, extra_body=extra_body, request=data, model=model,
                                litellm_params=GenericLiteLLMParams()))
    return data


def final_body(items, extra_body, model="gpt-6.2-sol", **params):
    """The request body with the hook."""
    return build(ChatGPTResponsesAPIConfig.transform_responses_api_request,
                 ChatGPTResponsesAPIConfig.transform_extra_body, items, extra_body, model, params)


def base_body(items, extra_body, model="gpt-6.2-sol", **params):
    """The request body that LiteLLM builds without the hook (the unwrapped methods)."""
    return build(ChatGPTResponsesAPIConfig.transform_responses_api_request.__wrapped__,
                 ChatGPTResponsesAPIConfig.transform_extra_body.__wrapped__, items, extra_body, model, params)


def developer(text):
    return {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": text}]}


class InstalledTransformTests(unittest.TestCase):
    """The installed hook: the request to ChatGPT has no instructions field."""

    def test_base_instructions_become_the_first_input_item(self):
        request = transform([SYSTEM, USER])
        self.assertNotIn("instructions", request)
        self.assertEqual(request["input"][0], developer(get_chatgpt_default_instructions()))
        # The system item of the client follows as a developer item, then the user item.
        self.assertEqual(request["input"][1]["role"], "developer")
        self.assertEqual(request["input"][1]["content"], SYSTEM["content"])
        self.assertEqual(request["input"][2], USER)
        self.assertEqual(len(request["input"]), 3)

    def test_client_instructions_keep_their_text_after_the_base_text(self):
        request = transform([USER], instructions="Answer briefly.")
        self.assertNotIn("instructions", request)
        self.assertEqual(request["input"][0],
                         developer(f"{get_chatgpt_default_instructions()}\n\nAnswer briefly."))
        self.assertEqual(request["input"][1:], [USER])

    def test_string_input_gets_the_same_leading_item(self):
        request = ChatGPTResponsesAPIConfig().transform_responses_api_request(
            "gpt-6.2-astra", "first question", {}, GenericLiteLLMParams(), {})
        self.assertNotIn("instructions", request)
        self.assertEqual(request["input"][0], developer(get_chatgpt_default_instructions()))
        self.assertEqual(request["input"][1]["role"], "user")

    def test_growing_turns_keep_a_byte_stable_prefix(self):
        answer = {"type": "message", "role": "assistant",
                  "content": [{"type": "output_text", "text": "answer"}]}
        second = {**USER, "content": [{"type": "input_text", "text": "second question"}]}
        first = transform([SYSTEM, USER])
        later = transform([SYSTEM, USER, answer, second])
        self.assertEqual(later["input"][:len(first["input"])], first["input"])
        self.assertNotIn("instructions", later)

    def test_models_without_the_gap_keep_the_instructions_field(self):
        for model in ("gpt-6-luna", "gpt-6.1-terra", "gpt-6-sol", "gpt-6.1-sol", "gpt-6-astra"):
            with self.subTest(model=model):
                request = transform([SYSTEM, USER], model)
                self.assertEqual(request["instructions"], get_chatgpt_default_instructions())
                self.assertNotEqual(request["input"][0], developer(get_chatgpt_default_instructions()))
                body = final_body([USER], {"instructions": "Extra rules."}, model)
                self.assertEqual(body["instructions"], "Extra rules.")
        for model in ("gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.3-astra", "responses/gpt-6.2-sol"):
            with self.subTest(model=model):
                self.assertNotIn("instructions", transform([USER], model))

    def test_extra_body_overrides_give_the_body_without_the_hook(self):
        # Upstream merges extra_body after the transformation. When it sets instructions,
        # input or model, the hook undoes its change, so the body is the one without the hook.
        replaced = {**USER, "content": [{"type": "input_text", "text": "replaced"}]}
        base = get_chatgpt_default_instructions()
        cases = (("gpt-6.2-sol", {"instructions": "Extra rules.", "max_output_tokens": 9}, {}),
                 ("gpt-6.2-sol", {"instructions": ""}, {}),
                 ("gpt-6.2-sol", {"instructions": None}, {}),
                 ("gpt-6.2-astra", {"instructions": "Extra rules.", "input": [USER]}, {}),
                 ("gpt-6.2-sol", {"input": [replaced]}, {}),
                 ("gpt-6.2-sol", {"model": "gpt-6-luna"}, {}),
                 ("gpt-6-luna", {"model": "gpt-6.2-sol"}, {}),
                 # The client text comes before the base text: upstream keeps the value as it is.
                 ("gpt-6.2-sol", {"model": "gpt-6-luna"}, {"instructions": f"Before.\n\n{base}"}),
                 ("gpt-6.2-astra", {"instructions": "x"}, {"instructions": f"Before.\n\n{base}"}),
                 # Request fields that upstream puts before instructions keep their place.
                 ("gpt-6.2-sol", {"instructions": ""}, {"reasoning": {"effort": "low"}}),
                 ("gpt-6.2-sol", {"model": "gpt-6-luna"},
                  {"reasoning": {"effort": "low"}, "instructions": "Local rule."}),
                 ("gpt-6.2-sol", {"input": [replaced]}, {"max_output_tokens": 128}),
                 ("gpt-6.2-sol", {"input": [replaced]}, {"tools": [{"type": "function", "name": "t"}]}),
                 ("gpt-6.2-astra", {"instructions": None},
                  {"max_output_tokens": 128, "reasoning": {"effort": "low"}, "tool_choice": "auto"}))
        for model, extra, params in cases:
            with self.subTest(model=model, extra=extra, params=params):
                body = final_body([SYSTEM, USER], extra, model, **params)
                expected = base_body([SYSTEM, USER], extra, model, **params)
                # Same keys, values and key order as without the hook.
                self.assertEqual(list(body), list(expected))
                self.assertEqual(json.dumps(body), json.dumps(expected))
                self.assertIn("instructions", body)
                self.assertFalse(any(isinstance(item, hook.InsertedItem) for item in body["input"]))
                for key, value in extra.items():
                    self.assertEqual(body[key], value)
                if "instructions" not in extra:
                    self.assertEqual(body["instructions"], expected["instructions"])
                if "input" not in extra:
                    self.assertEqual(body["input"][-1], USER)

    def test_a_client_item_with_the_base_text_stays(self):
        # A developer item of the client with exactly the base text is not the item of the hook.
        client = developer(get_chatgpt_default_instructions())
        for model, extra, params in (("gpt-6.2-sol", {"instructions": ""}, {}),
                                     ("gpt-6.2-sol", {"model": "gpt-6-luna"}, {}),
                                     ("gpt-6.2-astra", {"input": [USER]}, {"reasoning": {"effort": "low"}}),
                                     ("gpt-6.2-sol", {"max_output_tokens": 9}, {})):
            with self.subTest(model=model, extra=extra):
                body = final_body([client, USER], extra, model, **params)
                expected = base_body([client, USER], extra, model, **params)
                if set(extra) & set(hook.OVERRIDES):
                    self.assertEqual(json.dumps(body), json.dumps(expected))
                else:
                    self.assertEqual(body["input"][1:], expected["input"])
                if "input" not in extra:
                    self.assertEqual(body["input"].count(client), len(body["input"]) - 1)
                    self.assertEqual(body["input"][-2:], [client, USER])
        # The merge alone, on a request that the hook did not change.
        request = {"model": "gpt-6.2-sol", "input": [copy.deepcopy(client), USER]}
        before = copy.deepcopy(request)
        extra = {"instructions": ""}
        self.assertIs(hook.merged_extra(extra, request), extra)
        self.assertEqual(json.dumps(request), json.dumps(before))
        self.assertIs(ChatGPTResponsesAPIConfig().transform_extra_body(
            extra_body=extra, request=request, model="gpt-6.2-sol",
            litellm_params=GenericLiteLLMParams()).get("input"), None)
        self.assertEqual(json.dumps(request), json.dumps(before))

    def test_the_inserted_item_survives_a_copy_and_reaches_json_as_a_plain_item(self):
        data = transform([USER], reasoning={"effort": "low"})
        item = data["input"][0]
        self.assertIsInstance(item, hook.InsertedItem)
        self.assertEqual(json.dumps(item), json.dumps(developer(get_chatgpt_default_instructions())))
        # A shallow copy with a new input list (1.112.2) and a deep copy keep the item and its record.
        for copied in ({**data, "input": list(data["input"])}, copy.deepcopy(data)):
            with self.subTest(copied=type(copied["input"][0]).__name__):
                self.assertIsInstance(copied["input"][0], hook.InsertedItem)
                restored = hook.restore_request(copied)
                self.assertEqual(restored["instructions"], get_chatgpt_default_instructions())
                self.assertEqual(list(copied), ["model", "input", "reasoning", "instructions",
                                                "store", "stream", "include"])
                self.assertEqual(copied["input"], [USER])

    def test_extra_body_override_merged_into_a_copy(self):
        # The values also hold when the caller merges into a copy of the request.
        config = ChatGPTResponsesAPIConfig()
        data = transform([USER])
        merged = {**copy.deepcopy(data), **config.transform_extra_body(
            extra_body={"model": "gpt-6-luna"}, request=data, model="gpt-6.2-sol",
            litellm_params=GenericLiteLLMParams())}
        self.assertEqual(merged, base_body([USER], {"model": "gpt-6-luna"}))

    def test_extra_body_without_an_override_keeps_the_leading_item(self):
        for extra in ({"max_output_tokens": 9}, {"metadata": {"a": "b"}}):
            with self.subTest(extra=extra):
                body = final_body([USER], extra)
                self.assertNotIn("instructions", body)
                self.assertEqual(body["input"], [developer(get_chatgpt_default_instructions()), USER])
                for key, value in extra.items():
                    self.assertEqual(body[key], value)

    def test_other_request_fields_stay(self):
        request = transform([SYSTEM, USER], reasoning={"effort": "xhigh"})
        self.assertEqual(request["store"], False)
        self.assertEqual(request["stream"], True)
        self.assertIn("reasoning.encrypted_content", request["include"])
        self.assertEqual(request["reasoning"], {"effort": "xhigh"})


class StepTests(unittest.TestCase):
    """instructions_as_input() on its own."""

    def test_merge_without_a_hooked_request_stays(self):
        extra = {"instructions": "x"}
        for request in ({"model": "gpt-6.2-sol", "input": "text"}, {"model": "gpt-6.2-sol"},
                        {"model": "gpt-6.2-sol", "input": [USER], "instructions": "y"},
                        {"model": "gpt-6-luna", "input": [developer(get_chatgpt_default_instructions()), USER]},
                        {"model": "gpt-6.2-sol", "input": [developer("Not the base text."), USER]}):
            before = copy.deepcopy(request)
            self.assertIs(hook.merged_extra(extra, request), extra)
            self.assertEqual(request, before)

    def test_request_without_instructions_stays(self):
        for request in ({"input": [USER]}, {"input": [USER], "instructions": ""},
                        {"input": "text", "instructions": "x"}, {"instructions": "x"}):
            before = copy.deepcopy(request)
            self.assertFalse(hook.instructions_as_input(request))
            self.assertEqual(request, before)

    def test_install_twice_wraps_once(self):
        wrapped = ChatGPTResponsesAPIConfig.transform_responses_api_request
        extra = ChatGPTResponsesAPIConfig.transform_extra_body
        hook.install()
        self.assertIs(ChatGPTResponsesAPIConfig.transform_responses_api_request, wrapped)
        self.assertIs(ChatGPTResponsesAPIConfig.transform_extra_body, extra)
        request = transform([USER])
        self.assertEqual(sum(1 for item in request["input"] if item.get("role") == "developer"), 1)




HOOKS = Path(__file__).resolve().parents[1] / "image" / "hooks"


class VersionGuardTests(unittest.TestCase):
    """A LiteLLM version without transform_extra_body (1.103.0)."""

    def test_install_without_transform_extra_body_changes_nothing(self):
        classes = [cls for cls in ChatGPTResponsesAPIConfig.__mro__
                   if "transform_extra_body" in vars(cls) or "_gateway_instructions" in vars(cls)]
        saved = {cls: {name: vars(cls)[name] for name in ("transform_extra_body", "_gateway_instructions")
                       if name in vars(cls)} for cls in classes}
        wrapped = ChatGPTResponsesAPIConfig.transform_responses_api_request
        try:
            for cls, names in saved.items():
                for name in names:
                    delattr(cls, name)
            self.assertIs(hook.install(), False)
            self.assertFalse(hasattr(ChatGPTResponsesAPIConfig, "transform_extra_body"))
            self.assertFalse(getattr(ChatGPTResponsesAPIConfig, "_gateway_instructions", False))
            self.assertIs(ChatGPTResponsesAPIConfig.transform_responses_api_request, wrapped)
        finally:
            ChatGPTResponsesAPIConfig.transform_responses_api_request = wrapped
            for cls, names in saved.items():
                for name, value in names.items():
                    setattr(cls, name, value)

    def test_startup_without_transform_extra_body_installs_the_other_hooks(self):
        # sitecustomize.py at start-up, in a new interpreter without the hooks on PYTHONPATH.
        code = textwrap.dedent(f"""
            import runpy, sys
            sys.path.insert(0, {str(HOOKS)!r})
            from litellm.llms.chatgpt.responses.transformation import ChatGPTResponsesAPIConfig as C
            for cls in C.__mro__:
                if "transform_extra_body" in vars(cls):
                    delattr(cls, "transform_extra_body")
            runpy.run_path({str(HOOKS / "sitecustomize.py")!r}, run_name="sitecustomize")
            import litellm
            print("astra", "responses/gpt-6-astra" in litellm.model_cost)
            print("instructions", getattr(C, "_gateway_instructions", False))
        """)
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                                timeout=300, check=False)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertNotIn("Error", result.stderr)
        self.assertIn("astra True", result.stdout)
        self.assertIn("instructions False", result.stdout)


if __name__ == "__main__":
    unittest.main()
