# Codex account services

This page describes the supported design for up to three ChatGPT (Codex) accounts: one LiteLLM process for each account.
`compose.codex.yaml` defines the services. It is off by default.

## Two designs

| Design | State | Document |
| --- | --- | --- |
| One process for each account: `codex1`, `codex2`, `codex3`, optional `codex-router` | Supported design | This page |
| One gateway process with the key `chatgpt_auth_file` for each deployment | Prototype. The hook is off by default. | [codex-accounts.md](codex-accounts.md) |

Upstream LiteLLM supports one ChatGPT account for each process. The services give each account its own process.
The prototype hook would let one process use more than one account. Use this page unless you test the prototype.

## Services

| Service | Use |
| --- | --- |
| `codex1` | LiteLLM proxy for account 1. Token directory `state/codex1/`. |
| `codex2` | LiteLLM proxy for account 2. Token directory `state/codex2/`. |
| `codex3` | LiteLLM proxy for account 3. Token directory `state/codex3/`. |
| `codex-router` | Optional quota-aware router (`image/routers/quota_router.py`). See "The router `codex-router`". |

The services use the gateway image and `config/codex.yaml`. They use only the project network and publish no host port.
Each service refreshes only the tokens of its own account.

## Set up the accounts

Warning: do not copy the refresh tokens of another client (for example a Codex CLI login) into these directories. Concurrent refresh can break the original login.

LiteLLM uses its native `chatgpt/` provider and the device authorization flow.
If the account requires it, enable device-code authorization in the security settings of the account.

1. Create `secrets/codex.env` with the same `CODEX_MASTER_KEY` as in `.env`. The three services read it; the gateway uses the key for the Codex routes.

   ```sh
   mkdir -p secrets
   grep '^CODEX_MASTER_KEY=' .env > secrets/codex.env
   chmod 600 secrets/codex.env
   ```

2. Start the login of the first account. Open the displayed URL with the first ChatGPT account and enter the code.

   ```sh
   sh scripts/login-codex.sh 1
   ```

3. Start the login of the second account. Use the second ChatGPT account, preferably in a separate browser profile.

   ```sh
   sh scripts/login-codex.sh 2
   ```

   Optional: with a third account, start its login in the same way, with `3`.
   The tokens go to `state/codex1/`, `state/codex2/` and `state/codex3/`. The directories must be writable for the user `1000:1000`.
   Not verified: the directory owner on a new clone and on a Mac.

4. Add the Codex routes to the host gateway file. The script stops when a token file of an account is missing.

   ```sh
   python3 scripts/enable-codex.py
   ```

   Without `--accounts`, the script counts the complete logins from `codex1` up. With two logins, `codex-auto/` targets `codex2` and falls back only to `codex1`. No route, primary URL or fallback uses `codex3`. `--accounts 2` or `--accounts 3` sets the number.

5. Start the account services and recreate the gateway. Then wait for the gateway.

   ```sh
   docker compose -f compose.yaml -f compose.codex.yaml up -d --force-recreate
   docker compose -f compose.yaml -f compose.codex.yaml up -d --wait gateway
   ```

   The first command waits for `codex1` and `codex2`, because `codex-router` depends on them. The second command ends when the gateway is healthy.
   With three logins, write `gateway codex3` at the end of the second command.
   Do not add `--wait` to the first command. Without a login, `codex3` can stay unhealthy, and a wait for all services can then fail.

6. Test an entitled model on each account. Replace `MODEL_ID` with a model name that has a route (section [Routes](#routes)), for example `luna`.

   ```sh
   python3 scripts/verify.py --model codex1/MODEL_ID --model codex2/MODEL_ID
   ```

   Add `--model codex3/MODEL_ID` only with three logins. With two logins, the gateway has no `codex3/` route and `scripts/verify.py` stops.
   With one login, test only `codex1/MODEL_ID`.

To include the services in each `docker compose` command, add `compose.codex.yaml` to `COMPOSE_FILE` ([host-configuration.md](host-configuration.md)).

### One, two or three accounts

`compose.codex.yaml` always defines `codex1`, `codex2`, `codex3` and `codex-router`. The number of logins decides what you start and which routes the gateway gets.

| Accounts | Routes | Services |
| --- | --- | --- |
| Three | `python3 scripts/enable-codex.py` (or `--accounts 3`): `codex1/`, `codex2/`, `codex3/` and `codex-auto/` with primary `codex3` and fallbacks `codex2`, then `codex1`. | Start all services (step 5). |
| Two | `python3 scripts/enable-codex.py` (or `--accounts 2`): no `codex3/` route, and `codex-auto/` uses primary `codex2` with fallback `codex1` only. | Start all services, then `docker compose -f compose.yaml -f compose.codex.yaml stop codex3`. Without a login, `codex3` can stay unhealthy, and a wait for all services can then fail. It also prints a device code again and again. |
| One | The script needs at least two logins and stops. Copy the `codex1/` entries of `config/gateway.codex.example.yaml` into the host gateway file by hand. | `docker compose -f compose.yaml -f compose.codex.yaml up -d --wait codex1`, then `docker compose up -d --force-recreate --wait gateway`. Do not start `codex-router`: it waits for a healthy `codex2`. |

To add an account later, run its login, run `scripts/enable-codex.py` again, and recreate the services (step 5). The script replaces the `codex1/`, `codex2/`, `codex3/` and `codex-auto/` entries of the host gateway file and keeps the other entries.
Each run rebuilds the automatic primary and fallbacks for the selected accounts. Selecting two accounts removes previous `codex3` routes and targets.
Not verified: a stack with one account.

## Reauthorize an account

`scripts/reauth-codex.sh` makes a new device-code login for one account service. Run it in the checkout that runs the services, as root or as the owner of `state/`.

```sh
sh scripts/reauth-codex.sh 3            # one account
sh scripts/reauth-codex.sh all          # codex1, codex2, codex3, one at a time
sh scripts/reauth-codex.sh all --check  # change nothing; print the state
```

Warning: do not copy the refresh tokens of another client (for example a Codex CLI login) into the token directories. Concurrent refresh can break the original login. The script makes a new login; it never imports a token.

What the script does for each account:

1. It prints the plan and asks for confirmation. `--yes` skips the question.
2. It stops the service `codexN`. A service refreshes its own token file while it runs, so a login beside a running service can race with that refresh.
3. It moves `state/codexN/auth.json` to `auth.json.before-reauth-<UTC time>` in the same directory, with mode 0600. The time has the form `20260101T000000Z`. With no token file, the login always asks for a device code.
   Not verified: whether the login asks for a new device code while a valid token file is present.
4. It runs `sh scripts/login-codex.sh N`. The login prints a URL and a device code. Open the URL with the ChatGPT account of this service, preferably in a separate browser profile, and enter the code.
5. It checks the new file: mode 0600, the owner of the old file, and non-empty `access_token` and `account_id`. It prints no value.
6. It starts the service and waits until the container is healthy. `REAUTH_HEALTH_TIMEOUT` sets the limit in seconds (default 120). `REAUTH_POLL_SECONDS` sets the time between two checks (default 5, a positive integer).
7. It removes old backups: the backup of this run and the 2 newest other backups stay. Only names of the exact form of step 3 count; a file with another name stays.
8. It reads the log of `codex-router` since the login and prints one result line, for example `codex3: OK: new login, service healthy after 35 s; no skip line in the router log since the login. Not a proof: ...`.

The script uses `scripts/login-codex.sh`, not `scripts/login-codex-account.sh`. `login-codex.sh` runs the login in a container of the service itself, so the token goes to the mount `./state/codexN:/tokens` with the user and the image of the service. `login-codex-account.sh` writes to `state/codex-accounts/<account>/` for the prototype of [codex-accounts.md](codex-accounts.md); no account service mounts that directory.

What a failure or a signal (Ctrl-C, a closed terminal, `kill`) does depends on the step:

| When | Token file | Service |
| --- | --- | --- |
| The stop fails | Not changed | Started again |
| After the move, before the new file passes step 5 | The old file goes back to `auth.json`. The script ends a login that still runs. | Started again. A service that was stopped before the run (`exited`, `created`, `dead`, no container) stays stopped. |
| The old file cannot go back | The backup stays in the directory. The script prints the `mv` command. | Stays stopped |
| After the new file passed step 5 (start fails, not healthy in time, signal) | The new file stays. The backup stays in the directory. | The script sends the start one more time and prints the command when it fails. |

In each of these cases the exit status is not 0. The script never puts the old file over a complete new login.

Limits:

- The service is away from the stop until it is healthy again: the time of the login in the browser, and then the start of the container. During this time a `codexN/<model>` route fails. The router uses the next account; on a request it logs `codexN skipped source=no-login`, at most once a minute.
- `all` works on one account at a time, in the order 1, 2, 3, and stops at the first failure. It never stops two account services at the same time.
- The router check is not a proof. The router logs a skip only when a request arrives. It never checks the last account of `CODEX_ACCOUNT_ORDER` (`codex1` by default), so it logs no skip for that account. No skip line means only that the log has no such line.
- A skip line of the account after the login gives a `WARNING` line and exit status 1. The new file stays.
- To prove a login, send a request to the account: `python3 scripts/verify.py --model codexN/MODEL_ID`. `MODEL_ID` is a model name that has a route (section [Routes](#routes)), for example `luna`.

`--check` prints one line for each account and exits with 0 only when each login is complete:

```
codex1: service=running health=healthy file=yes mode=600 login=complete expires_in=212.4h router_skip_line_2m=none
```

`login` is `complete`, `incomplete` (a key is empty or missing), `invalid` (not JSON), `unreadable` or `missing`. `expires_in` is the time to `expires_at` of the file, or `-` when the file has no such key. `router_skip_line_2m` is `yes` when the router log of the last 2 minutes has a skip line of the account, `none` when it has no such line, and `unknown` when the log was not available. `none` is not a proof (see "Limits"); the last line of the output says so.

`DOCKER` names the docker command of `reauth-codex.sh`. `scripts/login-codex.sh` always uses `docker` from `PATH`.
`tests/test_reauth_codex.sh` tests the script with a fake docker command.

Not verified: a run of `scripts/reauth-codex.sh` on a live account, and that a signal ends the login container. The script ends the login processes. Then it removes with `docker rm -f` each one-off container of the service in this checkout that did not exist before the login. Limit: it also removes another `docker compose run` of the same service that is started during the login. When stdin is a terminal, the script saves the terminal settings before the login and restores them after a signal; this is not verified on a terminal.
Not verified: the exact text of the URL and of the device code, and how long a device code stays valid.
Not verified: the time until the container is healthy after the start. The health check has a 30 s interval and a 90 s start period.
Not verified: `expires_at` in the token file of a live account, and its unit. The script accepts seconds, milliseconds and an ISO time.
Not verified: whether the old login stays valid at ChatGPT after a new login, so a restored old file can need a new login.

## Routes

`scripts/enable-codex.py` uses `config/gateway.codex.example.yaml` and selects the automatic primary and fallbacks for the available accounts:

| Route | Target |
| --- | --- |
| `codex1/<model>` | Account 1 |
| `codex2/<model>` | Account 2 |
| `codex3/<model>` | Account 3 |
| `codex-auto/<model>` | Account 3 first, then account 2, account 1 last. With two accounts: account 2, then account 1. |

Each route exists for the short names `luna`, `sol`, `astra` and `terra`.
Routes with a full upstream ID exist for `gpt-6-luna`, `gpt-6-sol`, `gpt-6.1-sol`, `gpt-6.1-terra` and `gpt-6.2-sol`.
The short names `sol` and `astra` target `gpt-6.2-sol` and `gpt-6.3-astra`.
The short names `luna` and `terra` target `gpt-6-luna` and `gpt-6.1-terra`.
A short name follows the newest allowed version. A full ID is a pinned name and does not move.
Astra has only the short name: no route has the full ID `gpt-6.3-astra`.
`gpt-6-terra` stays unconfigured: the new Terra route uses `gpt-6.1-terra`.
Terra uses separate route and capability entries, like Sol, to preserve native Codex streaming.
The gateway declares a conservative 272,000-token input limit; the API's larger 1,050,000-token window is unverified through ChatGPT Codex.
Its standard API-equivalent prices are $1 input, $5 output, $0.05 cached input and $1.25 cache writes per million tokens.
The cache-write price assumes 30-minute retention. Gateway prices are base-tier estimates; they do not apply long-context surcharges.
Source: [OpenAI Terra model documentation](https://developers.openai.com/api/docs/models/gpt-6.1-terra).
GPT-6.2 Sol and GPT-6.3 Astra also use separate route and capability entries to preserve native Codex streaming.
Both declare conservative limits of 272,000 input tokens and 128,000 output tokens.
Their API-equivalent base prices per million tokens are:

| Model | Input | Output | Cached input | Cache write |
| --- | --- | --- | --- | --- |
| `gpt-6.2-sol` | $2 | $10 | $0.10 | $2.50 |
| `gpt-6.3-astra` | $8 | $40 | $0.40 | $10 |

The API long-context tier costs more above 272,000 input tokens. The gateway applies no surcharge.
Sources of the prices: [OpenAI Sol model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-sol) and [OpenAI Astra model documentation](https://developers.openai.com/api/docs/models/gpt-6.3-astra).
The cache-write prices assume 30-minute retention.
Check model availability for each account before you add a route.

The cost that the gateway records for a non-stream request to an account service depends on the version of that service.
With a 1.109.1 account service it is 0 (header `x-litellm-response-cost: 0.0`, no key spend); with a 1.110.2 or 1.111.1 account service it is the configured price.
The gateway takes the cost header of the account service when the answer has one (`get_response_cost_from_hidden_params()` in `cost_calculator.py`).
This holds for the explicit routes `codexN/*` and for `codex-auto/*` with the native fallback. Rehearsals with a stub provider observed this.
`codex-router` does not pass that header (`image/routers/quota_router.py`): through the router, each `codex-auto/*` request gets the configured price.
Streams get the configured price too. A rehearsal with a stub provider observed these two results with 1.109.1 and 1.110.2.
Not run with 1.111.1, 1.112.2 or 1.114.2: a request through the router, and a stream on these routes. Not verified: the cost with a 1.112.2 or 1.114.2 account service.

`codex-auto/*` uses the native fallback of LiteLLM. The three-account default is `codex3`, then `codex2`, then `codex1` (`max_fallbacks: 2`).
With two accounts, the primary is `codex2` and the sole fallback is `codex1`.
`scripts/enable-codex.py` sets `router_settings.max_fallbacks` of the host gateway file to the number of fallback accounts (1 for two accounts, 2 for three) when the file has no value or a lower one. It keeps a higher value.
Each `codex-auto` entry has `cooldown_time: 60` and `RateLimitErrorAllowedFails: 0`.
[codex-accounts.md](codex-accounts.md) compares this fallback with `codex-router`.

Warning: a fallback cannot give allowance after all accounts reach their limits.

### Responses ids across an upgrade from 1.109.1

A Responses id that the gateway gives to a key with no user and no team belongs to that key from LiteLLM 1.110.2 on.

- Such a key loses its conversations at the gateway step. An id that it got from a 1.109.1 gateway gets HTTP 403, "This response id has no associated owner", from a 1.110.2 or 1.111.1 gateway.
  An id that it got from a 1.110.2 or 1.111.1 gateway gets HTTP 403 after a rollback of the gateway to 1.109.1 (an id of 1.111.1 with another message). The client must start the conversation again with the full input.
- Between 1.110.2 and 1.111.1, such a key keeps its ids in both directions.
- A key with a user keeps its ids in both directions, between all three versions.
- A direct call to an account service with its service key is not affected.
- `codex-auto/*` refuses `previous_response_id` with each version ([Router behavior](#router-behavior)).

Rehearsals with synthetic keys and a stub provider showed these results.

### Stable session id

ChatGPT Codex selects a prompt-cache server by the `session_id` header of a request. A conversation keeps its cache only when each of its requests has the same id.
The hook `image/hooks/chatgpt_session_id.py` sets that id in each proxy that has a `chatgpt` deployment. It applies to `codex-auto/*`, to the explicit routes `codex1/*`, `codex2/*` and `codex3/*`, and to the prototype of [codex-accounts.md](codex-accounts.md). It needs no setting.

- Without a client id and without a usable `prompt_cache_key`, the id is `prefix-<hash>`. The hash covers the model and the first user message, and:
  - for a chat request, each system and developer message. A later system or developer message therefore changes the id.
  - for a Responses request, `instructions` and the `system` and `developer` input items before the first user item, in their order.
    A later system or developer turn does not change the id. A request without such leading items keeps the id of the earlier hook.
  A conversation that grows with user and assistant turns keeps its id. Another first user message gives another id.
- A request with a non-empty string `prompt_cache_key` and no client id gets that key as its id. An empty key gives no id; then the hash above applies. The `chatgpt` provider does not send the key to ChatGPT.
  A key of more than 64 characters, or with a character that is not printable ASCII or an outer space, becomes its SHA-256 hex digest. The `session_id` header then stays valid, as in the `prompt_cache_key` step of the `chatgpt` provider of LiteLLM 1.111.1, 1.112.2 and 1.114.2.
  Through the gateway the key reaches the router, also with the Chat-to-Responses conversion (checked with 1.111.1, 1.112.2 and 1.114.2 in `tests/test_codex_cache_continuity.py`).
  A client with a stable system prompt and tools can send one key for each job. Each new job then asks ChatGPT for the same cache server.
  This is a preference, not a cache hit: ChatGPT can send a request with that id to another server, for example under load. Not verified: the cache-read share with a shared key.
- A client id applies when the client sends it to the proxy that has the `chatgpt` deployment: an account service, or the gateway of the prototype. There the client sets its own id with `litellm_session_id` in the request body. The hook also honors `litellm_session_id` in the JSON key `extra_body` of the request body, `session_id`, `metadata.session_id` and the header `x-litellm-session-id`.
  The JSON key `extra_body` is not the parameter `extra_body=` of the OpenAI SDK: the SDK merges the keys of that parameter into the top level of the body (checked with openai 2.33.0). That proxy sends the client id to ChatGPT as it is.
- Through the gateway, the routes `codexN/*` and `codex-auto/*` are `openai/` deployments. Such a deployment drops a top-level `litellm_session_id` of the client.
  Without Chat-to-Responses conversion, it sends `extra_body.litellm_session_id` to the next proxy as a top-level `litellm_session_id`.
  Here `extra_body` is the JSON key of the request body. With the OpenAI SDK, that is `extra_body={"extra_body": {"litellm_session_id": ...}}`.
  LiteLLM 1.109.1, 1.110.2 and 1.111.1 can select that conversion for GPT chat requests with tools and `reasoning_effort=xhigh`.
  From LiteLLM 1.110.2 the conversion of the gateway sends the system prompt as a `system` input item and no `instructions` (1.109.1 sent `instructions`); the hash covers that item.
  The account service sends that item to ChatGPT as a `developer` item. In the body to the account service, another chat request keeps its system prompt in `messages`, and a Responses request with `instructions` keeps them in `instructions`.
  The `chatgpt` provider of the account service then puts a chat system prompt into `instructions`. For `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6.3-astra`, the hook of "Base instructions" below then moves that text again.
  For the final ChatGPT body of these three models, see "Base instructions" below.
  Isolated stub probes showed this request shape with LiteLLM 1.110.2 and 1.111.1. The requests that both versions accept had the same shape and the same id.
  A rehearsal of 1.112.2 showed the same shape for a chat request with tools and `reasoning_effort=xhigh`. Not verified in that rehearsal: the id that the account service derived.
  A conversation that started on 1.109.1 and uses the conversion gets a new id at the gateway step of the upgrade, so its first request after that step can miss the prompt cache.
  With the services first, as in [operations.md](operations.md), this happens once. With a 1.111.1 gateway in front of a 1.109.1 account service, the older hook gives a third id.
  The stub sees the `session_id` header, not the cache hits of the provider.
  The conversion drops the extra session field. A later tool-disabled request can retain it, so the two requests can use different ids.
  An isolated fake-provider check reproduced this limit. This release does not fix it or establish a real cache-hit percentage.
  It drops `metadata.session_id` on `/v1/chat/completions`, and passes `metadata` on to the next proxy on `/v1/responses`.
  A historical check with LiteLLM 1.108.2 and a stub next proxy showed forwarding without that conversion on both endpoints.
  Not verified: the id that ChatGPT receives for `metadata.session_id` through the gateway on `/v1/responses`.
- Without a client id at the account service (or at `codex-router`), that proxy derives the id. The conversation still has a stable id, but not the id of the client.
- Do not set `general_settings.missing_session_id` in a proxy that has a `chatgpt` deployment: it gives each request a random id before the hook runs.
- Limit: a Responses client that sends only the new turn with `previous_response_id` and no session id gets another id for each turn. Such a client must send its own id.
- The hook acts on `/v1/chat/completions` and `/v1/responses`, and only when each deployment of the model group is a `chatgpt` deployment. A request for another provider does not change.
- The session id is not in the request body that ChatGPT receives. It is the value of `litellm_session_id` inside the proxy, so the logs of that proxy show it as the session of the request.
- Two conversations with the same hashed prefix (the first item of this list gives it for each endpoint), and with no client id and no usable `prompt_cache_key`, share one id. This is intended: they prefer the same cache server, which can hold their shared prefix.
- `codex-router` derives the id with the same function and sends it to the account service as `litellm_session_id`, so the account service keeps it.
  The router knows only `litellm_session_id` as a client id, at the top level or in the JSON key `extra_body`. It does not read `session_id`, `metadata.session_id` or the header `x-litellm-session-id`, and it does not send that header on.
  Without `litellm_session_id`, the router uses a usable `prompt_cache_key` or its digest, then the prefix hash, also when the client sent one of the other id fields.

A stable session id does not transfer the prompt cache between accounts. The first request on another account can be cold.
With unchanged eligibility, the preference order keeps the selected account. It does not provide permanent account affinity.
Native routes prefer the primary again after its cooldown expires. The quota router prefers a higher-priority account after its login or quota recovers.

`tests/test_codex_cache_continuity.py` checks the actual upstream headers with real proxies and fake providers for both automatic designs.
It covers repeated and growing conversations, explicit routes, fallbacks, tools and recovery. These tests do not measure a real cache percentage.

### Base instructions

The `chatgpt` provider of LiteLLM sends its base instructions (`CHATGPT_DEFAULT_INSTRUCTIONS`, about 1,600 tokens) and the instructions of a client in the field `instructions`.
In observed traffic, later turns of GPT-6.2 models (sol, astra) did not read the tokens of this field from the prompt cache. The hook below puts them into the stable start of the input.
The hook does the same for `gpt-6.3-astra` as a precaution. The cache gap is not measured for this model.
Not verified: the cause of the observed misses, and the cache gain of the hook.
The hook `image/hooks/chatgpt_instructions.py` acts only on `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6.3-astra` (`MODELS` in the hook). For these models the hook moves non-empty `instructions` text of the request that the provider built into a `developer` message, the first item of its input list, with the same text. Other models keep the field `instructions`. A request without instructions, with empty instructions or without an input list does not change.
Two request bodies differ here. The body from the gateway or `codex-router` to an account service is the client body: a chat system prompt, or the `instructions` of a Responses client, is still in it.
The account service builds the final ChatGPT body; the hook changes only that body. LiteLLM merges the JSON key `extra_body` of the request into that body after the provider transformation.
When `extra_body` sets `instructions` (also an empty value), `input` or `model`, the hook undoes its change. The body then goes out as without the hook: the field `instructions` with the base text or the `extra_body` value, no `developer` item from the hook, and the `extra_body` values. Only a request without these three keys in `extra_body` gets the `developer` item.
The undo removes only the item object that the hook put into this request, never a client `developer` item with the same text. It restores the `instructions` value and the key order of the request, so the body has the same bytes as without the hook (tested on 1.111.1, 1.112.2 and 1.114.2). The record of the change stays on that item object in the process and goes away with the request.
The hook needs the provider method `transform_extra_body`. On a LiteLLM version without it (1.103.0), the hook changes nothing, and the other hooks of the image still install.
`CHATGPT_INSTRUCTIONS_HOOK=off` in the environment of an account service turns the hook off. Not verified: the cache gain with a real ChatGPT account, and whether a `developer` item has the same priority for the model as the field `instructions`.

### Reasoning effort and tool calls

Luna and Sol requests keep `reasoning_effort=xhigh` and tool-choice support through the gateway and the account proxies.
The hook `image/hooks/sitecustomize.py` registers the lookup keys `gpt-6-luna`, `responses/gpt-6-luna`, `gpt-6-sol` and `responses/gpt-6-sol` until upstream has them.
`config/codex.yaml` also declares the capabilities of each model that it routes.
`gpt-6.1-sol` is not in the hook: `config/codex.yaml` and the gateway file have entries with `model_info` as in `config/model-info.example.yaml`. A later model needs no image change in the same way ([image.md](image.md), section "A new model").

Do not use `drop_params` or lower the reasoning effort to get past a validation error.
After an image update, test xhigh chat and streaming tool calls before you remove the hook.

Codex requires upstream streaming. `supports_native_streaming` in `config/codex.yaml` turns it on for each route.
An entry of `config/codex.yaml` with a name that ends in `-capabilities` is not a route: it registers the lookup key in its `model_info.id`, for example `responses/gpt-6.1-sol`.

Not verified: non-streaming requests through `codex1/*` and `codex2/*`. `codex-router` builds the response itself (see below).

## The router `codex-router`

`compose.codex.yaml` starts `codex-router`. The routes of `config/gateway.codex.example.yaml` do not use it: they use the native fallback.
The router stays in the image as an alternative for `codex-auto/*`. To use it, a host gateway file points the `codex-auto` entries at `http://codex-router:4000/v1` and has no fallbacks for them.

`codex-router` sets the response header `X-Codex-Account` to the name of the account service that answered, for example `codex3`. `tests/test_quota_router.py` checks it.
Only the router sets this header. The account services, the native fallback and LiteLLM do not set it.
So the routes of `config/gateway.codex.example.yaml` and of `scripts/enable-codex.py` give no `X-Codex-Account`, also not on `codex-auto/*`.
The gateway passes the header of the router to its client as `llm_provider-x-codex-account`, not as `X-Codex-Account`.
A check with LiteLLM 1.108.2 and a stub router showed this for streaming and non-streaming chat requests.

`CODEX_ACCOUNT_ORDER` in `compose.codex.yaml` lists the active account services in preference order. The default is `codex3,codex2,codex1`.
The first name is the preferred account. The last name is the final fallback, or the only route in single-account mode. The router does not ask for its usage or need its token mount.
Each other account has a read-only token mount and its own block state.
Without a `codex3` login, the default order skips it and uses `codex2`, then `codex1`. The mounts and health dependencies support two-account use.

Another order needs two settings in one override file: `CODEX_ACCOUNT_ORDER`, and a read-only mount `./state/<name>:/tokens/<name>:ro` for each account except the last.
`compose.codex.yaml` mounts only `state/codex2` and `state/codex3`. The router reads `/tokens/<name>/auth.json`; without the mount it finds no login and skips the account (`skipped source=no-login`).

```yaml
# .local/compose.host.yaml: codex1 first, codex3 last
services:
  codex-router:
    environment:
      CODEX_ACCOUNT_ORDER: "codex1,codex2,codex3"
    volumes:
      - ./state/codex1:/tokens/codex1:ro
```

Compose adds the mount to the two mounts of `compose.codex.yaml`. Not verified: a run with another order.

### Switch the account order

For a host that already uses `codex-router`, run:

```sh
python3 scripts/switch-codex-order.py 2-3-1
```

The script shows the current and requested orders, then asks for confirmation.
Give exactly the active accounts, so a reorder cannot add back a deactivated account. If all three are active, use `3-2-1` to return to account 3 first. Spaces or full names also work: `2 3 1` or `codex2,codex3,codex1`.

```sh
python3 scripts/switch-codex-order.py --status
python3 scripts/switch-codex-order.py 2-3-1 --dry-run
python3 scripts/switch-codex-order.py 3-2-1 --yes
```

Warning: Applying an order recreates `codex-router`. This can interrupt active requests and clears the router's quota cache.

The script uses the active `COMPOSE_FILE` from the environment or `.env`.
It changes only the existing `CODEX_ACCOUNT_ORDER` entry in `.local/compose.host.yaml`.
That file must appear in `COMPOSE_FILE` and contain exactly one mapping entry for the order.
The script keeps other settings, comments, Compose tags and file permissions.
It saves a private backup beside the override before an edit.
It serializes switches with `.local/.codex-order.lock` and refuses a second concurrent switch.

Before confirmation, the script checks the rendered configuration and the running container.
It refuses native gateway routing, gateway fallbacks, a changed image or deployment settings, and missing read-only token mounts.
Every account except the last needs its existing read-only token directory mount.
With three active accounts, `2-3-1` and `3-2-1` work with the default mounts.
An order with account 1 in a position other than last requires its read-only mount.
The script never reads or changes login tokens.

The apply command uses `--no-deps --no-build --pull never` and targets only `codex-router`.
It checks the new container's order, health and unchanged image.
It sends no inference, login or quota request. Quota blocks can still select an account later in the order.
A repeated request for the configured, running order changes nothing.

If recreation or verification fails, the requested file and its backup remain.
The script reports failure and makes no automatic rollback or second restart.
Use `--status` and inspect the router before retrying or restoring the backup.

### Activate or deactivate an account

```sh
scripts/codex-account.sh status
scripts/codex-account.sh deactivate codex2 --dry-run
scripts/codex-account.sh deactivate codex2
scripts/codex-account.sh activate codex2
```

Deactivation removes the account from `codex-auto` without changing the order of the other accounts.
Activation adds the account at the end. Use the order switch if you want it earlier.
Repeated activation or deactivation does not recreate the router if the active list already matches.
These commands change routing only. They do not activate or deactivate OpenAI accounts, change explicit `codexN/*` routes, stop account services, or change login files or mounts.
They share the order switch checks, backup, lock, and confirmation prompt. `--yes` skips the prompt.

The script refuses to deactivate the last active account.
Older images also refuse a one-account order. Before making that change, the script tests the exact router image in a temporary container with no network or production credentials.
Deploy a router image with single-account support before removing the second-to-last account.
With one account, the router makes no quota check and returns that account's response, including a 429, without trying another account.

### Router behavior

What the router does:

- Before a request, it asks the usage endpoint of each account in the order, except the last. It caches an available result for 60 seconds.
- An account without a complete token file (`access_token` and `account_id`) has no login. The router skips it. It logs `skipped source=no-login` on a request, at most once a minute. It is not a block.
- A service without a login waits for a device code at start. The health check tests if the service answers, not the login. Without a login, `codex3` can stay unhealthy, and a wait for all services can then fail. `codex-router` waits for `codex1` and `codex2` to be healthy and only for `codex3` to be started. Stop `codex3` with `docker compose stop codex3` until its login when the repeated device codes are unwanted.
- It uses the first account that has a login and is not blocked. An account is blocked while its primary or secondary window is exhausted.
- It reads the reset time of each window. It does not assume a fixed length for the primary window.
- While an account is blocked, the router asks its usage endpoint again every 60 seconds and clears the block when the account is allowed and no window is at 100 percent.
- An HTTP 429 from an account moves the request to the next candidate, before any response bytes reach the client. The answer of the last candidate goes back as it is. No retry loop runs.
- A 429 blocks the account. It honors a numeric `Retry-After` and a reset timestamp of the error, with a minimum of 60 seconds. A fresh usage check bounds the block: it never runs past the reset time of an exhausted window, and with no exhausted window it lasts at most 60 seconds.
- It does not switch accounts for authentication errors, invalid requests, network failures or server errors.
- If a usage check fails for an account with a login, the router tries that account. It does not spend the allowance of a later account on a guess.
- It sends each request upstream as a stream. For a non-streaming client, it builds one response from the stream, tool-call chunks included.
  For a non-streaming chat request it also asks for usage (`stream_options.include_usage: true`). Other `stream_options` of the client stay. Without it the built response had no usage, and the gateway recorded 0 prompt and 0 cached tokens for the request.
- It never retries a stream that it has partly sent. Clients must handle a failure in the middle of a stream.
- Each request must hold the full conversation. `previous_response_id` and `conversation` get HTTP 409: these continuations belong to one account. Use `codex1/`, `codex2/` or `codex3/` for them.
- `CODEX_REQUEST_TIMEOUT_SECONDS` sets the upstream deadline. `compose.codex.yaml` sets 555 seconds.
- Every block, kept block, unblock and skip is logged with its source, the HTTP status and the usage window fields. No token, account id or prompt content.
  The log is the standard error of the container: `docker compose -f compose.yaml -f compose.codex.yaml logs codex-router`. At a start the router logs `router order=...` with the order in use.

The router mounts the token directories read-only and never refreshes tokens. It reads the current token after a refresh by the account service.
The account services are the only token writers.
The block state is in memory. After a restart, the router asks the usage endpoints again.

Warning: the usage endpoint is not a stable public API. A change of its schema or access reduces the routing to the fallback after HTTP 429.

No quota-based routing can reserve allowance against other clients, for example CLI sessions, that use the same account.

Not verified: native Responses API requests through the full automatic route.

`tests/test_quota_router.py` tests the order, quota exhaustion, reset, the no-login skip, the 429 cascade through three accounts, streaming and aggregation with simulated responses.

Show the routing state of the router:

```sh
docker compose -f compose.yaml -f compose.codex.yaml exec -T codex-router python -c \
  'import os,json,urllib.request; r=urllib.request.Request("http://127.0.0.1:4000/routing/status",headers={"Authorization":"Bearer "+os.environ["CODEX_MASTER_KEY"]}); print(json.load(urllib.request.urlopen(r)))'
```

The answer has `order`, `preferred_account`, `selected_account` and one `accounts` entry for each name with `blocked_until`, `block_reason`, `blocked_since` and `logged_in`. The last account has `usage_checked: false`.
