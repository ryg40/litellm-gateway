# Gateway image

The gateway image is the upstream LiteLLM image at a pinned index digest plus
the hooks and routers of this repo. `Dockerfile` defines it, `docker-bake.hcl`
defines the targets, and `scripts/build.sh` starts a build.

## Content

| Path in the image | Source in the repo | Use |
| --- | --- | --- |
| `/opt/litellm-gateway/image/hooks/` | `image/hooks/` | start-up hooks; `sitecustomize.py` loads at each Python start |
| `/opt/litellm-gateway/image/routers/` | `image/routers/` | `quota_router.py`, `decision_router.py` |

- `PYTHONPATH=/opt/litellm-gateway/image/hooks`. Python imports `sitecustomize` from it at start.
- `PYTHONDONTWRITEBYTECODE=1`. The add-on directories are read-only.
- `LITELLM_LOCAL_MODEL_COST_MAP=True`, `LITELLM_TELEMETRY=False` and `LITELLM_TELEMETRY_DISABLED=true`.
  LiteLLM uses the cost map of the installed version and sends no telemetry, also with `docker run` or a
  CI job without Compose. From 1.108.0, `LITELLM_TELEMETRY_DISABLED` is the switch of the new telemetry
  package; `LITELLM_TELEMETRY` is the older name.
- `LITELLM_OFFLINE_MODE=true`. Where LiteLLM fetches data on its own, it uses its bundled copy or skips the step
  (`litellm_core_utils/offline_mode.py`, `is_offline_mode()`). Requests to configured providers and the device logins
  are not affected. In LiteLLM 1.114.2 these modules read it:

  | Module | Without offline mode | With offline mode |
  | --- | --- | --- |
  | `proxy/common_utils/codex_catalog_source.py` | `GET /v1/models?client_version=` fetches the Codex model catalog of that release from `raw.githubusercontent.com` (upstream PR 50318) | the bundled catalog |
  | `anthropic_beta_headers_manager.py` | the Anthropic beta-header map from GitHub | the bundled map |
  | `litellm_core_utils/get_model_cost_map.py` | the cost map from GitHub | the local map; `LITELLM_LOCAL_MODEL_COST_MAP=True` already forces it |
  | `litellm_core_utils/get_blog_posts.py` | the blog feed of the UI | the local copy |
  | `proxy/management_endpoints/policy_endpoints/endpoints.py` | guardrail policy templates from GitHub | the local backup |
  | `proxy/public_endpoints/public_endpoints.py` | auto-router presets | the bundled presets |
  | `proxy/ui_crud_endpoints/latest_release_endpoints.py` | the latest-release check of the UI | off |
  | `proxy/auth/password_policy.py` | the breach check of UI login passwords at haveibeenpwned | off |
  | `utils.py` | Hugging Face tokenizers for Cohere `command-r`, Llama 2 and Llama 3 names | none: `token_counter` uses tiktoken. The bundled Anthropic and DeepSeek tokenizers stay. |
  | `llms/bedrock/count_tokens/kimi_k3.py` | the Kimi K3 token table from Hugging Face | the Hugging Face cache only |
  | `litellm_core_utils/ecb_reference_rates.py` | the daily euro reference rates of the ECB for the currency display | none: the fetch fails with "LITELLM_OFFLINE_MODE is set" |

  No route of the example configurations uses these fetches. The breach check applies only to UI users with a
  password. The source of 1.114.2 is the evidence for each row; 1.112.0 added the row of the ECB rates. A run of the 1.111.1 image on a network with a stub
  in place of the public hosts checked the rows of the Codex catalog, the cost map, the blog feed and the policy templates:
  no request with the settings of the image, and a request for each of them in the controls without these settings.
  Not verified in a run: the other rows, and each row with the 1.114.2 image.
- The add-on files are owned by `root:root` with mode `0444`; the runtime user cannot change them.
- The runtime user is `65532:65532` (`nonroot` of the Wolfi base). A Compose `user:` setting replaces it.
  In LiteLLM 1.111.1, 1.112.2 and 1.114.2 this user owns `/app` and can change the program files of LiteLLM there; in 1.110.2 it cannot.
  The Compose files run the image as `1000:1000`, which cannot. For `docker run`, set `--user 1000:1000 -e HOME=/tmp`.
- The layout under `/opt/litellm-gateway` mirrors the repo. `tests/conftest.py` finds
  the hooks at `<root>/image/hooks`, so the `test` target runs the unchanged tests against the image paths.

The image does not contain route configuration, `.env`, `secrets/`, `state/`,
`.local/`, Git data, tests or documents. `.dockerignore` is an allowlist: it
sends only `image/hooks/`, `image/routers/` and, for the `test` target,
`tests/`, `config/`, `scripts/`, `compose.yaml`, `compose.codex.yaml`, `compose.copilot.yaml` and `Dockerfile` to the builder.

The final stage `gateway` has `COPY`, `ENV`, `LABEL`, `USER` and `ARG` steps only. The
stage `addons` sets owner, mode and file times; it runs on the build platform
(`FROM --platform=$BUILDPLATFORM`). A build for another platform therefore
needs no emulation (QEMU). From LiteLLM 1.111.0 the base image runs as `65532`, and `chown` needs root.
So `addons` sets `USER 0:0`. The final stage does not inherit this user.
The 1.114.2 base image still runs as `65532:65532`. It keeps the same entry point and has no default command. 1.112.2 added `CHECKPOINT_DISABLE=1`, which turns off the update check of the Prisma CLI.
From 1.113 the base image ships precompiled bytecode of its Python files (upstream PRs 57613 and 57614). The files are checked hash-based `.pyc` files, so Python compares them with the source at each import.
`PYTHONDONTWRITEBYTECODE=1` of the base image and of this image stays. No process writes new bytecode, and the hook files have none.
The 1.114.2 base image is 2.71 GB (1.112.2: 2.37 GB).
The image adds no Python package of its own. The 1.109.1 gateway image replaced `filelock` 3.32.7
and `oauthlib` 4.0.0 of its base with hash-pinned 4.2.1 and 4.0.1. The base images of 1.110.2, 1.111.1 and 1.112.2
have `filelock` 4.2.4 and `oauthlib` 4.0.1, so the image no longer replaces them. The 1.114.2 base image has `filelock` 4.3.2 and `oauthlib` 4.0.1.

## Hooks

`sitecustomize.py` loads the hooks at each Python start. Each hook changes LiteLLM in the process and has a reason to exist only until upstream changes.

| File in `image/hooks/` | What it does | Remove it when |
| --- | --- | --- |
| `sitecustomize.py` | Stops an untested LiteLLM version. Registers the lookup keys of `gpt-6-luna`, `gpt-6-sol` and `responses/gpt-6-astra`. Installs the hooks below. | Upstream has the lookup keys: remove the static entries. The file stays while one hook stays. |
| `litellm_versions.py` | The list `TESTED_VERSIONS` for all hooks. | No hook stays. |
| `responses_tool_finish.py` | Preserves completion-only function arguments and gives a streamed chat answer with tool calls the finish reason `tool_calls`. From 1.112 upstream also recovers completion-only arguments by output index; when the hook recovers non-empty arguments at a known output index, it marks that index, so that upstream does not recover the arguments a second time there. | The pinned upstream bridge passes `tests/test_responses_tool_finish.py` without the hook. |
| `chatgpt_session_id.py` | Gives a request for a `chatgpt` deployment a stable session id ([codex-services.md](codex-services.md), section "Stable session id"). `quota_router.py` imports `cache_session_id` from it. | Upstream gives a conversation without a client id a stable `session_id` header. Then keep `cache_session_id` for the router, or move it back into `quota_router.py`. |
| `chatgpt_instructions.py` | For `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6.3-astra` only, moves the non-empty `instructions` text (the base instructions of the `chatgpt` provider and the instructions of a client) into the first item of the input list: in observed traffic, later GPT-6.2 turns did not read that field from the prompt cache ([codex-services.md](codex-services.md), section "Base instructions"). This is not measured for `gpt-6.3-astra`. When the JSON key `extra_body` sets `instructions`, `input` or `model`, the request goes out as without the hook: same keys, values and key order, and a client `developer` item with the base text stays. On a LiteLLM version without the provider method `transform_extra_body` (1.103.0), the hook changes nothing and the other hooks still install. `CHATGPT_INSTRUCTIONS_HOOK=off` turns it off. | Upstream sends no `instructions` field to ChatGPT, or ChatGPT caches it. |
| `chatgpt_auth_file.py` | One guarded ChatGPT account for each deployment. Off by default ([codex-accounts.md](codex-accounts.md)). The reviewed native paths of 1.109.1, 1.110.2, 1.111.1, 1.112.2 and 1.114.2 (`REVIEWED_NATIVE_VERSIONS`) keep the local security policy. | Upstream passes the path-confinement, client-header, refresh-isolation and no-login tests without this hook. |
| `model_capability_ids.py` | Restores provider lookup for explicit GPT capability ids on 1.109.1, 1.110.2, 1.111.1, 1.112.2 and 1.114.2 (`VERSIONS`), without copying deployment prices. The router of 1.110.2, 1.111.1, 1.112.2 and 1.114.2 still registers deployment ids with `add_to_provider_model_sets=False`. | Upstream passes the model-info template tests without this hook. |

When you remove a hook, remove its file, its lines in `sitecustomize.py`, its test module in `tests/` and the name of that module in `HOOK_TESTS` of `tests/conftest.py`.
`quota_router.py` needs `image/hooks` on `PYTHONPATH`, as the image sets it.

## Run

The entry point of the base image stays: `/app/docker-entrypoint.sh` from LiteLLM 1.111.0, `docker/prod_entrypoint.sh` before.
Arguments that start with `-` run the monolithic proxy, as before. From 1.111.0 the base image has no default command; Compose gives the arguments.
The new entry point can also start single components, for example `gateway` and `backend`.
Use this image for the proxy only. Not verified: the other components in this image.

Gateway, with the usual LiteLLM arguments:

```
docker run ... litellm-gateway:1.114.2-pX.Y.Z --config /config/config.yaml --host 0.0.0.0 --port 4000
```

Router (Compose: `entrypoint: ["python", "-m", "uvicorn"]`):

```
docker run ... --entrypoint python litellm-gateway:1.114.2-pX.Y.Z \
  -m uvicorn quota_router:app --app-dir /opt/litellm-gateway/image/routers --host 0.0.0.0 --port 4000
```

Do not set `PYTHONPATH` to another value in Compose, or keep
`/opt/litellm-gateway/image/hooks` as its first entry. Without it the hooks do not load.

## Compose

`compose.yaml`, `compose.codex.yaml` and `compose.copilot.yaml` use this image for `gateway`, `codex1`, `codex2`,
`codex3`, `codex-router` and `copilot`: `image: ${GATEWAY_IMAGE:-litellm-gateway:local}`. They mount no hook or router file
and set no `PYTHONPATH`. `codex-router` runs `quota_router:app` with
`--app-dir /opt/litellm-gateway/image/routers`.

The service `gateway` has a `build:` section for the target `gateway`. `docker compose build` and
`docker compose up -d --build` therefore build `litellm-gateway:local` with the defaults of `Dockerfile`.
`BASE_IMAGE` comes from the environment or `.env` when it is set. This build sets no revision,
version or time labels: use `scripts/build.sh` for an image that you publish.

A deployment sets `GATEWAY_IMAGE` to a released image with its index digest, for example
`ghcr.io/owner/litellm-gateway@sha256:<digest>`, and runs `docker compose up -d` without `--build`.
Compose pulls the image when it is missing. With `--build` and a digest name the build fails:
`refusing to create a tag with a digest reference`.

`docs/host-configuration.md` has the settings and a method to test a changed hook without a new build.

## A new model

A new model needs no image change: add `model_list` entries with `model_info` as in
`config/model-info.example.yaml`, and restart the proxy.

LiteLLM checks the parameters of a `gpt-5*` or `gpt-6*` request against its cost map, by the bare model
name. A model that the map of the image lacks, for example `gpt-6.1-sol`, gets HTTP 400 for
`reasoning_effort: xhigh` and for `tool_choice` on an `openai/` or a `chatgpt/` route. A plain request works.
The router registers the deployment id of a `model_list` entry as a cost-map key. An entry with
`model_info.id` equal to the bare model name therefore passes the check.

| Key in `model_info` | Value |
| --- | --- |
| `id` | The bare model name, for example `gpt-6.1-sol`. No provider prefix, no `responses/`. |
| `litellm_provider` | `openai`. Without it the check fails. |
| `mode` | `chat` in the gateway. |
| `input_cost_per_token`, `output_cost_per_token`, `cache_read_input_token_cost`, `cache_creation_input_token_cost` | USD per token. API-equivalent estimates, not subscription charges. |
| `supports_reasoning`, `supports_xhigh_reasoning_effort`, `supports_function_calling`, `supports_tool_choice` | `true`. |

- Only one entry of a proxy has the id. Other entries for the same model (an alias, a second account)
  have no `model_info` and use the registered key.
- The entry with the id stands before the other entries for the same model. With another entry first,
  the proxy reports cost 0.0 for the model.
- `router.get_model_ids()` returns the id. A rehearsal with spend logs on showed `LiteLLM_SpendLogs.model_id` equal to
  `model_info.id` (`gpt-6.2-sol`) on 1.109.1, 1.110.2, 1.111.1 and 1.112.2, and the same id in `/v1/model/info` of 1.111.1 and 1.112.2.
  From 1.112.0 the cost map has rows for `gpt-6.2-sol` and `gpt-6.2-astra`; `model_capability_ids.py` is still needed (the model-info tests fail without it on 1.112.2 and 1.114.2).
- The form covers explicit `model_list` entries. It does not cover a wildcard route.
- The account service (`chatgpt/responses/<model>`) uses two entries, as the section `account` of the example shows.
  The route entry has `mode: responses`, `supports_native_streaming: true` and the flags, with no `id` and no
  `litellm_provider`. A second entry, which is not a route, has `id: responses/<model>`, `litellm_provider: openai`,
  `mode: responses` and the flags; its `litellm_params.model` must not start with `chatgpt/`.
  With `litellm_provider: openai` on the route entry, LiteLLM sends the backend request without `stream` and
  Codex answers HTTP 400 "Stream must be set to true".
- A hop with `litellm_proxy/<model>` has no parameter check at the gateway. There `model_info` gives the prices only.
- The gateway reports the cost from these prices in the header `x-litellm-response-cost` and in the usage log.
  An account service reports no cost for a `chatgpt/` route; this is the same for the models of the image.
- The registration stays after a reload of the cost map: the router registers its deployments again.
- The comments of `config/model-info.example.yaml` give the example prices per million tokens and their tier.

The static entries for `gpt-6-luna`, `gpt-6-sol` and `responses/gpt-6-astra` stay in `image/hooks/sitecustomize.py`.

Warning: a gateway entry that gets its prices only from the static entries (`gpt-6-luna`, `gpt-6-sol`)
reports cost 0.0 after a reload of the cost map. The request still returns 200.
`config/gateway.codex.example.yaml` has the prices in `model_info` of `codex1/gpt-6-luna` and `codex1/gpt-6-sol`.
A host file without these two `model_info` blocks must not schedule or trigger `/reload/model_cost_map`.

The current image suite runs against LiteLLM 1.114.2.
The version allowlist also retains earlier qualified releases.
The account hook supports native auth-file forwarding while preserving the local security rules.
Verify the pinned upstream image signature with the independently pinned Cosign key before deployment.

## Build

```
scripts/build.sh                          # gateway, host platform, loaded into the local image store
scripts/build.sh test                     # repo tests inside the image
scripts/build.sh --oci /tmp/gw.tar release  # linux/amd64 and linux/arm64 as an OCI archive
REGISTRY=ghcr.io/owner scripts/build.sh --push release
```

`scripts/build.sh` gets the revision and the commit time from Git, refuses a
dirty tree for `release`, and pushes only with `--push`. It gives
`-f docker-bake.hcl` to bake. Without `-f`, bake also reads `compose.yaml` and
merges the service `gateway` into the target `gateway`. `docker-bake.hcl` is read
last, so its values win: with buildx 0.36.1, `docker buildx bake --print` gives
the same definition for `gateway`, `test` and `release` with and without `-f`.
Give `-f docker-bake.hcl` anyway when you call bake directly, so that a later
change of `compose.yaml` cannot change the build.

| Target | Platforms | Output |
| --- | --- | --- |
| `gateway` (default) | host | local image store |
| `smoke` | host | none; the build fails when Python does not start in the gateway image |
| `test` | host | none; the build fails when a test fails |
| `release` | `linux/amd64`, `linux/arm64` | `--push` or `--oci FILE` |

Before `gateway` and `release`, `scripts/build.sh` builds the target `smoke`.
The stage `smoke` starts `python -c pass` on top of the gateway image of the host platform,
with the hooks as at run time. The hooks stop a LiteLLM version that is not in
`TESTED_VERSIONS` (`image/hooks/litellm_versions.py`), so a build on an untested
`BASE_IMAGE` fails at build time, with the message of the hook. The stage is not
part of the gateway image.
A direct `docker buildx bake gateway` or `release` runs no smoke step.

The `release` target needs a builder with the `docker-container` driver, or
Docker with the containerd image store. The classic `docker` driver cannot
export two platforms:

```
docker buildx create --name gateway-builder --driver docker-container
scripts/build.sh --builder gateway-builder --oci /tmp/gw.tar release
```

### Variables

| Variable | Default | Use |
| --- | --- | --- |
| `REGISTRY` | empty | registry part of the tag |
| `IMAGE_NAME` | `litellm-gateway` | image name |
| `LITELLM_VERSION` | `1.114.2` | tag and label; change with `BASE_IMAGE` |
| `PORTABLE_VERSION` | `X.Y.Z` of the `portable-vX.Y.Z` tag | tag and label |
| `TAG` | `<LITELLM_VERSION>-p<PORTABLE_VERSION>` | image tag |
| `BASE_IMAGE` | `ghcr.io/berriai/litellm@sha256:bbd6a421…` | upstream image; a mirror of the same digest is permitted |
| `PYTHON_IMAGE` | `python:3.13.18-slim-trixie` by digest | installs pytest for the `test` target |
| `PIP_INDEX_URL` | `https://pypi.org/simple` | package index of the `test` target; a mirror is permitted |
| `PIP_CA_FILE` | empty | `scripts/build.sh` only: CA bundle for the package index, given as the BuildKit secret `pip-ca` |
| `SOURCE_URL` | empty | `org.opencontainers.image.source`; give the URL of the public repo |
| `PROVENANCE` | `false` | provenance attestation of `release`: `false`, `min`, `max` |
| `SOURCE_DATE_EPOCH` | commit time | file times and `created` label |

Tag format: `<registry>/litellm-gateway:<litellm version>-p<portable version>`,
for example `ghcr.io/owner/litellm-gateway:1.114.2-pX.Y.Z` for the tag `portable-vX.Y.Z`.
Without a `portable-vX.Y.Z` tag at HEAD, the portable version is the `git describe` form,
for example `0.1.0-3-gabc1234`, or `0-gabc1234` when no such tag exists.

### Labels

`org.opencontainers.image.source`, `.revision`, `.version`, `.created`,
`.base.name`, `.base.digest`, `.title`, `.description` and `litellm.version`.
No label names a host. Other labels (`dev.chainguard.*`, `.vendor`, `.url`,
`.authors`) come from the base image unchanged.

### Reproducible builds

Two `release` builds of the same revision with the same `SOURCE_DATE_EPOCH`
give the same index digest. The stage `addons` sets the file times of the
add-on files to `SOURCE_DATE_EPOCH`, and `scripts/build.sh` sets
`rewrite-timestamp=true` for the directories that the build creates. The
layers therefore do not depend on the checkout time. With
`PROVENANCE=min` or `max` the platform images stay the same, but the index
digest changes: the attestation holds the build start time and an invocation ID.

## Tests

- `scripts/build.sh test` runs `pytest` on `tests/` inside the image. A stage
  from `PYTHON_IMAGE` installs `pytest`, `pluggy` and `iniconfig` with
  `--require-hashes`; the base image has no `pip`.
- `sh tests/test_image.sh IMAGE` checks a built image: hook loaded, stream
  iterator patched, session id step installed, routers importable and the router starts, user not
  `root`, file owner and mode, content, entry point, labels.
  The label check needs an image of `scripts/build.sh`. `docker compose up -d --build` makes `litellm-gateway:local` with the
  revision `unknown`, and the check fails. `scripts/build.sh --print gateway` shows the full image name under `tags`,
  and `scripts/build.sh` builds it. The section "Variables" gives the tag rule.
- `tests/test_model_info.py` loads `config/model-info.example.yaml` into a `Router` and checks the
  parameter check and the prices for `gpt-6.1-sol`, with and without the required `model_info` keys.

## Update the base image

1. Set `BASE_IMAGE` (index digest) and `LITELLM_VERSION` in `Dockerfile` and `docker-bake.hcl`.
2. Add the version to `TESTED_VERSIONS` in `image/hooks/litellm_versions.py` after a review of the upstream change.
   The list is the same for all hooks.
   [operations.md](operations.md) has the full procedure.
3. Run `scripts/build.sh test`. All tests must pass.
