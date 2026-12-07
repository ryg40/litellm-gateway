# Tests

Run the tests inside the LiteLLM image that the proxies use.
`tests/conftest.py` stops the run when it collects a hook test and
`image/hooks` is not on `PYTHONPATH`, or `image/hooks/sitecustomize.py` did
not load. The hook tests need the hook as the proxies load it at start-up.
`HOOK_TESTS` in `tests/conftest.py` lists them. The other tests need only the
standard library, for example `python3 -m pytest tests/test_sync_local_models.py`
on the host.
`tests/conftest.py` puts `image/routers` on `sys.path`, so the router tests
import `quota_router` and `decision_router` without other settings.
`quota_router` imports `chatgpt_session_id` from `image/hooks`, so
`tests/test_quota_router.py` is in `HOOK_TESTS` too.

The image does not contain `pytest`. Install it once into a separate directory:

```
mkdir -p /tmp/litellm-pytest
docker run --rm -v /tmp/litellm-pytest:/pt python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 \
  pip install --no-cache-dir --target /pt pytest
```

Run the commands from the repository root.

## LiteLLM 1.112.2 (pinned in `Dockerfile` and `docker-bake.hcl`)

From LiteLLM 1.111.0 the image runs as `65532`, which cannot read a private file of the checkout,
for example `.local/host-values.deny`. The command therefore sets your user.

```
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp --entrypoint python \
  -v "$PWD":/w:ro -v /tmp/litellm-pytest:/pt:ro \
  -e PYTHONPATH=/pt:/w/image/hooks -e PYTHONDONTWRITEBYTECODE=1 \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True -w /w \
  ghcr.io/berriai/litellm@sha256:3c608333c550304e7fbfa2bcfc0cb9d6a901bba99d9b797d0ea1e3dcb268ed6f \
  -m pytest -p no:cacheprovider -q tests
```

## LiteLLM 1.101.0 (the previous pin)

```
docker run --rm --network none --entrypoint python \
  -v "$PWD":/w:ro -v /tmp/litellm-pytest:/pt:ro \
  -e PYTHONPATH=/pt:/w/image/hooks -e PYTHONDONTWRITEBYTECODE=1 \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True -w /w \
  ghcr.io/berriai/litellm@sha256:d295634e09c648dcdb72c4cc2dd226f5fb87823a73e88cbbed6f205e4deb044b \
  -m pytest -p no:cacheprovider -q tests
```

The hooks permit only the versions in `TESTED_VERSIONS` of
`image/hooks/litellm_versions.py`. Before you pin another LiteLLM version, add
the version there, run these tests in the new image, and keep the version only
when the tests pass.

## In the gateway image

`scripts/build.sh test` builds the `test` target of `Dockerfile`. It runs
`pytest` on `tests/` inside the gateway image, with the hooks at their image
path `/opt/litellm-gateway/image/hooks`. The build installs a hash-pinned
`pytest` and needs no directory from above. The build fails when a test fails.
To test another base image, set `BASE_IMAGE` and `LITELLM_VERSION`:

```
BASE_IMAGE=ghcr.io/berriai/litellm@sha256:d295634e09c648dcdb72c4cc2dd226f5fb87823a73e88cbbed6f205e4deb044b \
  LITELLM_VERSION=1.101.0 scripts/build.sh test
```

`tests/test_image.sh` checks a built gateway image: hook loaded, stream
iterator patched, session id step installed, routers importable and the router starts, user not `root`,
file owner and mode, image content, entry point, health check command and the
value of each label. `litellm.version` must equal the LiteLLM version in the
image. `EXPECT_REVISION`, `EXPECT_BASE_NAME` and `EXPECT_BASE_DIGEST` give exact
values; without them the check tests the format.
Each container runs with `--rm` and `--network none`.

```
IMAGE_NAME=litellm-gateway TAG=local scripts/build.sh
sh tests/test_image.sh litellm-gateway:local
```

## Compose configuration

`tests/test_compose.sh` checks the rendered Compose configuration. It runs only
`docker compose config` on a temporary copy, with `.env` from `scripts/create-env.py`.
It starts no container. It needs `docker compose` and `python3`.

```
sh tests/test_compose.sh
```

## GitHub Copilot

`tests/test_login_copilot.sh` checks `scripts/login-copilot.sh` with `--dry-run` and a
fake docker command. It starts no container. The checks differ for root and for another user.
`tests/test_copilot_config.py` checks `config/copilot.yaml`, the configuration of the service `copilot`,
and `config/gateway.copilot.example.yaml`, the gateway routes to the service.
`COPILOT_PROPOSAL` names a host proposal file to check with the rules of the gateway routes.
`tests/test_login_copilot_models.py` checks the models answer of `scripts/login-copilot.py` offline: a list of models,
an empty list, answers of another form and an HTTP error. It needs the LiteLLM image; on a host without LiteLLM it is skipped.
The two tests need `sh` and `python3` only; `unittest` is in the standard library.
`tests/test_compose.sh` renders `compose.copilot.yaml`.

```
sh tests/test_login_copilot.sh
python3 -m unittest tests.test_copilot_config
COPILOT_PROPOSAL=path/to/copilot-routes.json python3 -m unittest tests.test_copilot_config
```

## Codex reauthorization

`tests/test_reauth_codex.sh` checks `scripts/reauth-codex.sh` on a temporary copy of the tree with a fake docker command on `PATH`.
It starts no container and reads no token of the host. It needs `sh` and `python3`.

```
sh tests/test_reauth_codex.sh
```

## Codex account-order switch

`tests/test_switch_codex_order.py` tests order and account changes with synthetic host files and simulated Docker operations.
It checks activation, deactivation, the single-account image guard, confirmation, a dry run, backups, token mounts, deployment differences and failure handling.
One check uses real `docker compose config` to prove that only the order changes with a `!override` volume list.
It starts no container, reads no host token and changes no running service.
The tests need Python's standard library; the real rendering check also needs Docker Compose.

```sh
python3 -m unittest discover -s tests -p test_switch_codex_order.py
```

## Host prerequisites

`tests/test_check_prereqs.sh` checks `scripts/check-prereqs.sh` with fake tools on `PATH`: Node 24 passes,
Node 22 and Node 25 fail, and the Podman path needs a Compose provider. It runs on the host without Docker.

```
sh tests/test_check_prereqs.sh
```

## Promotion commands

These tests use temporary repositories under `$TMPDIR` (default `/tmp`).
They need Git, POSIX `sh` and Python 3.9 or later.
The promotion tests use local bare remotes and a fake `gh`; they contact no Git server.
The unit tests replace the secret scanner with a test double. Run the real scanner gates separately.
The public hook tests check source refs, valid version tags, deletion restrictions and history ranges.
The promotion suite moves branch and tag refs between checks and both push calls.
It also checks URL rewrites, redacted paths, installed hook invocation and the documented clean-clone procedure.
Refusal tests check the reason as well as the exit code.
The public suite checks committed blobs against different index and working-tree content.
It covers encoded text, binary flags, submodules, symlinks, private filenames and path-bound line exceptions.
`test_promotion_scan.sh` uses the real scanner in an empty scratch repository with copied fixture files and a synthetic local deny list.
It imports no source refs or release tags. It checks UTF-16 payloads and a real pre-push hook, using only local bare remotes.
`test_promotion_fixture.py` runs that suite from a tagged portable checkout and verifies that its source refs remain unchanged.
Set `TMPDIR` to a scratch root you create to keep every test directory under that root.
Not verified: real GitHub, macOS execution, malicious concurrent policy edits or every unsupported encoding.

```sh
sh tests/test_promotion.sh
sh tests/test_public_check.sh
sh tests/test_public_hook.sh
sh tests/test_promotion_scan.sh
python3 -m unittest discover -s tests -p test_promotion_fixture.py
scripts/public_check.sh selftest
scripts/scan.sh selftest
scripts/scan.sh --level fail tree
scripts/public_check.sh --level fail tree
```

## Codex cache continuity

`tests/test_codex_cache_continuity.py` uses the account and upstream fixtures of
`tests/test_chatgpt_auth_file.py` and `tests/test_chatgpt_session_id.py`.
It starts three real account proxies and three local gateways, plus the quota router.
The account proxies load `config/codex.yaml` with the authentication-file hook off.
Synthetic tokens and temporary gateway files stay under a temporary directory.
Only loopback HTTP requests reach fake providers; the pinned test build runs with no external network.

The tests check actual upstream `session_id` headers, both native account counts,
quota selection, ordered fallbacks, model aliases, growing turns and streaming tools.
Local test-only controls reset native cooldown state between cases and simulate its expiry.
A fake clock advances quota revalidation without changing the production policy.
All processes and temporary files are removed by fixture cleanup.

The tests prove routing and session continuity, not a real cache hit percentage.
A stable id does not transfer a cache between accounts. Recovery can preempt a lower-priority account.

The package index of the `test` target is `PIP_INDEX_URL`, and `PIP_CA_FILE`
gives a CA bundle for it (`docs/ci.md`).

## Daily updater

`tests/test_update_upstream.py` uses temporary Git repositories and fake release, image, and Forgejo responses.
It checks stable version selection, digest/platform validation, pin consistency, private-only publication,
exact branch pushes, duplicate requests, pagination, and recovery after a lost create response.
It uses no token or network. Run it on the host, because the gateway test image has no Git.

```sh
python3 -m unittest discover -s tests -p test_update_upstream.py
```

`sh scripts/ci-check.sh` runs these tests and the complete CI checks.
It needs the tools installed by `scripts/install-ci-tools.sh` and a Docker daemon.
It builds a unique temporary image tag and never changes a running service.
