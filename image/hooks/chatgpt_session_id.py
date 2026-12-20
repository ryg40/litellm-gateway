"""A stable ChatGPT session id for prompt-cache affinity.

LiteLLM versions: TESTED_VERSIONS of litellm_versions.py (1.101.0, 1.103.0,
1.106.2, 1.106.4, 1.106.6, 1.108.2, 1.109.1, 1.110.2, 1.111.1, 1.112.2 and 1.114.2).
tests/test_chatgpt_session_id.py with this hook passes on 1.103.0, 1.109.1, 1.110.2,
1.111.1, 1.112.2 and 1.114.2. Not verified: this hook on the other versions; their tests ran
with the hook of their release. The prompt_cache_key step passes its tests on 1.111.1, 1.112.2
and 1.114.2 only.

Codex routes a request to a prompt-cache server by its session_id header.
Upstream sets the header from litellm_session_id, session_id or
metadata.session_id, then from litellm_trace_id or litellm_call_id. The proxy
makes the last two new for each request, so a conversation without a client
id goes to another cache server with each request.

The hook adds one step before the proxy pre-call hooks. It acts only when
each deployment of the requested model group is a chatgpt deployment, and
only on /v1/chat/completions and /v1/responses. A request for another
provider stays as it is. The step sets litellm_session_id, which LiteLLM
does not send in the provider request body:
- to the session id of the client, when the client sent one in a key that
  upstream does not read on this endpoint (SESSION_KEYS);
- else to the prompt_cache_key of the client, or its SHA-256 hex digest when the
  key is longer than 64 characters or not printable ASCII;
- else to the id that cache_session_id() derives from the conversation prefix.
A request with litellm_session_id stays as it is. The step never fails a
request: after an error in it the request goes on unchanged. The hook reads no
token and logs nothing. Remove it when upstream gives a conversation a stable id.
"""
import hashlib
import json

from litellm_versions import TESTED_VERSIONS, untested  # noqa: F401  (TESTED_VERSIONS for the tests)

CALL_TYPES = ("acompletion", "aresponses")
# Where a client can put its session id, after litellm_session_id: (holder, key).
SESSION_KEYS = (("extra_body", "litellm_session_id"), (None, "session_id"),
                ("metadata", "session_id"), ("litellm_metadata", "session_id"))


MAX_KEY_LENGTH = 64


def cache_key_session_id(key):
    """The session id for a prompt_cache_key of the client, or None for no usable key.

    The id goes into the session_id header, so it must be printable ASCII. A key of 1 to
    MAX_KEY_LENGTH printable ASCII characters without a leading or trailing space stays as
    it is. Each other string key becomes its SHA-256 hex digest (64 characters), as in
    the prompt_cache_key step of the chatgpt provider of LiteLLM 1.111.1, 1.112.2 and 1.114.2
    (common_utils._prompt_cache_session_id), which also hashes a key that is not safe in
    a header. That step keeps a long safe key; this one hashes it, to bound the header.
    """
    if not isinstance(key, str) or not key:
        return None
    if len(key) <= MAX_KEY_LENGTH and key == key.strip() and all(32 <= ord(ch) <= 126 for ch in key):
        return key
    return hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()


def cache_session_id(payload):
    """Stable ChatGPT session id for prompt-cache affinity.

    Codex routes a request to a prompt-cache server by its session_id header. The
    account proxies set that header from litellm_session_id and otherwise use a
    random id per request, which spreads one conversation over many servers and
    lowers the cache-read rate. Keep a client id (top level or in extra_body);
    then use the prompt_cache_key of the client, the OpenAI field for a shared
    cache prefix, which the chatgpt provider does not send, as bounded printable
    ASCII (cache_key_session_id); derive one from the
    stable conversation prefix when the client sends neither.
    """
    explicit = payload.get("litellm_session_id")
    extra = payload.get("extra_body")
    if not explicit and isinstance(extra, dict):
        explicit = extra.get("litellm_session_id")
    if explicit:
        return str(explicit)
    key = cache_key_session_id(payload.get("prompt_cache_key"))
    if key:
        return key
    prefix = [payload.get("model")]
    messages = payload.get("messages")
    if isinstance(messages, list):
        prefix.append([m for m in messages if isinstance(m, dict) and m.get("role") in ("system", "developer")])
        prefix.append(next((m for m in messages if isinstance(m, dict) and m.get("role") == "user"), None))
    else:
        prefix.append(payload.get("instructions"))
        items = payload.get("input")
        if isinstance(items, list):
            # From 1.110.2 the chat-to-Responses bridge sends a chat system prompt as an
            # input item when it converts a chat request (for example tools with
            # reasoning_effort xhigh); plain chat to a chatgpt deployment still sends
            # instructions, as 1.109.1 did for each request. Hash the
            # system and developer items before the first user item, in their order.
            # Without such items the prefix, and so the id, is the one of earlier
            # versions; a later system or developer turn does not change it.
            leading = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("role") == "user":
                    break
                if item.get("role") in ("system", "developer"):
                    leading.append(item)
            if leading:
                prefix.append(leading)
            prefix.append(next((i for i in items if isinstance(i, dict) and i.get("role") == "user"), None))
        else:
            prefix.append(items)
    digest = hashlib.sha256(json.dumps(prefix, sort_keys=True, default=str).encode()).hexdigest()
    return "prefix-" + digest[:32]


def client_session_id(data):
    """The session id that the client sent outside litellm_session_id, or None."""
    for holder, key in SESSION_KEYS:
        values = data if holder is None else data.get(holder)
        if isinstance(values, dict) and values.get(key):
            return str(values[key])
    return None


def is_chatgpt_group(llm_router, model):
    """True when the model group has deployments and each one is a chatgpt deployment."""
    if llm_router is None or not isinstance(model, str):
        return False
    try:
        deployments = llm_router.get_model_list(model_name=model)
    except Exception:
        return False  # The step must not fail a request; the request stays as it is.
    if not deployments:
        return False
    for deployment in deployments:
        params = deployment.get("litellm_params") or {}
        name = params.get("model")
        if params.get("custom_llm_provider") != "chatgpt" and not (
                isinstance(name, str) and name.startswith("chatgpt/")):
            return False
    return True


def set_session_id(data, llm_router):
    """Give a request for a chatgpt model group its session id. Return True when data changed."""
    if data.get("litellm_session_id") or not is_chatgpt_group(llm_router, data.get("model")):
        return False
    try:
        session_id = client_session_id(data) or cache_session_id(data)
    except Exception:
        return False  # As above: the request goes on without the id.
    data["litellm_session_id"] = session_id
    return True


def install():
    problem = untested()
    if problem:
        raise SystemExit(problem)
    from litellm.proxy.utils import ProxyLogging

    if getattr(ProxyLogging, "_gateway_session_id", False):
        return
    original = ProxyLogging.pre_call_hook

    # pre_call_hook runs after the proxy has read the session headers of the
    # client into the body, and before the router makes litellm_trace_id.
    async def pre_call_hook(self, user_api_key_dict, data, call_type, *args, **kwargs):
        if isinstance(data, dict) and call_type in CALL_TYPES:
            from litellm.proxy import proxy_server

            set_session_id(data, proxy_server.llm_router)
        return await original(self, user_api_key_dict, data, call_type, *args, **kwargs)

    ProxyLogging.pre_call_hook = pre_call_hook
    ProxyLogging._gateway_session_id = True
