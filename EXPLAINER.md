---
type: Install Explainer
title: LiteLLM gateway install explainer
description: This file explains the gateway installation from the portable branch and the effect of each command.
tags: [litellm, gateway, install, portable, docker, podman]
status: active
generated:
  by: process:pi-agent/codex-auto/astra
  at: 2026-10-26T23:00:00+00:00
sources:
  - id: readme
    resource: README.md
  - id: compose
    resource: compose.yaml
  - id: compose-codex
    resource: compose.codex.yaml
  - id: compose-copilot
    resource: compose.copilot.yaml
  - id: dockerfile
    resource: Dockerfile
  - id: bake
    resource: docker-bake.hcl
  - id: env-example
    resource: .env.example
  - id: scripts
    resource: scripts/
  - id: docs
    resource: docs/
---

# LiteLLM gateway: installation explainer

This file explains a first installation of this gateway from the branch `portable`, one step at a time.
It is for a developer who wants to know what each command does to the computer.
[README.md](README.md) has the same steps in a short form.

How to read this file:

- Each step gives the command, the result that you see, and the reason.
- Each step has a "Drill-down" block. Open it to see each file, container, port and host that the step touches.
- The scripts in `scripts/` are the source of truth. The documents in `docs/` have more detail.

`gateway.example.com` and `local-llm.example` are placeholders. Replace them with your values.
The base steps ran on Linux amd64 without a provider key.
Verified on a Mac with Colima: Steps 1, 2, 4 and 6 to 8, and the scan of Step 9 ([docs/mac.md](docs/mac.md#colima-the-alternative)).
Not verified with Colima: the option `--wait` of Step 6 and `scripts/build.sh test` of Step 9.
Not verified on a Mac: the steps with Podman.

Sections: [Terms](#terms), [Overview](#overview), [Prerequisites](#prerequisites), [Install](#install), [Optional components](#optional-components),
[Mac specifics](#mac-specifics), [Components](#components), [How to remove it](#how-to-remove-it), [Reference](#reference),
[How to update this file for a new portable release](#how-to-update-this-file-for-a-new-portable-release).

## Terms

| Term | Meaning |
| --- | --- |
| Repository (repo) | The tracked files and their Git history. |
| Clone | A copy of the repository on the machine, made with `git clone`. |
| Checkout / working tree | The files of the selected Git revision in the clone. |
| Worktree | A separate checkout that shares the Git history and configuration of another checkout. |
| Remote | A named URL of another Git repository, kept in the configuration of the clone. |
| Upstream | The public LiteLLM project that supplies the base image and the original source. |
| Ref / refspec | A ref names a Git object. A refspec maps a source ref to a destination ref for a fetch or push. |
| Git index / staged content | The file versions that Git prepares for the next commit. |
| Snapshot / promotion | A snapshot copies a development tree without its history. Promotion creates that snapshot on `portable`. |
| Master key | A secret that gives administrator access to a LiteLLM proxy. |
| Virtual key | A client key that LiteLLM manages, with its own permissions and limits. |
| Host value | A value for one machine only, for example a private address or a host name. |
| Host gateway file | The untracked gateway configuration, normally `.local/config/gateway.yaml`, with the routes of one host. |
| Host override file | The untracked `.local/compose.host.yaml` file, with Compose settings for one host. |
| Image / container | An image holds the program files. A container runs a process from an image. |
| Bind mount | A host file or directory that the container runtime makes visible inside a container. |
| Named volume | Storage that the container runtime manages separately from the checkout and the container. |
| Loopback | The address `127.0.0.1`. Only programs on the same machine can reach it. Inside a container, it means that container. |
| Digest / index digest | A digest identifies content by its hash. An image index digest pins the image references for several platforms. |
| Label | A name and value in the metadata of an image. |
| BuildKit / Buildx builder | BuildKit builds images. Docker Buildx selects a builder that runs the build and keeps its cache. |
| Build context / target | The context contains files available to the build. A target names a build stage or a bake definition. |
| Compose project | The group of containers, networks and volumes that Docker Compose manages together. |
| Container runtime / VM | A runtime manages containers. A virtual machine (VM) supplies the Linux system for containers on a Mac. |
| Route / router | A route connects a model name or API path to a service. A router selects where a request goes. |
| Hook | Code that runs at a defined event. Git hooks check changes; Python hooks change LiteLLM behavior. |
| Codex account service | One LiteLLM process with the login tokens of one ChatGPT account. |
| Copilot service | A separate LiteLLM process with the login tokens of one GitHub Copilot account. |
| Provider / endpoint | A provider supplies model access. An endpoint is an address where a client calls a service. |
| API / CLI / UI | Application programming interface, command-line interface and user interface. |
| Reverse proxy | A service that receives client requests and forwards them to the gateway. |
| OAuth / refresh token | OAuth grants access after a login. A refresh token obtains new access tokens without another browser login. |
| Device code | A short-lived code that connects a container login to approval in a browser. |
| Streaming / tool call | Streaming sends an answer in parts. A tool call asks the client to run a named function. |
| Embedding | A numeric representation of text for search or comparison. |
| Cost map / allowance | The cost map lists model prices and capabilities. An allowance limits the use that an account permits. |
| TLS / CA bundle | TLS protects a connection. A certificate authority (CA) bundle lists the certificates that a client trusts. |
| JSON / YAML | Formats for structured configuration. The route scripts require JSON, even when the file name ends in `.yaml`. |
| OCI archive / provenance | An Open Container Initiative archive stores an image. Provenance records how a build produced the image. |
| CI / runner | Continuous integration (CI) runs automatic checks. A runner is the machine or process that runs them. |
| Homebrew bottle | A prebuilt package that Homebrew installs, without compiling its source. |
| File mode / user id | A file mode sets access permissions. A user id identifies the owner or the user of a process. |
| UTC / Unix epoch | Coordinated Universal Time (UTC) is the time standard here. The Unix epoch is the starting point for Unix timestamps. |
| Iterator / completion event | An iterator supplies stream events one at a time. A completion event reports that an item or response has finished. |

## Overview

The stack is an OpenAI-compatible gateway. A client sends a request to the gateway. The gateway sends it to a provider.
The gateway is LiteLLM 1.114.2 with the hooks and routers of this repo. Docker Compose runs it.
The base install has two services: `gateway` and `database`. The other services are optional and off by default.

```text
 host                            |  Compose project "litellm", network litellm_default
                                 |
 client --> 127.0.0.1:4321 ---------> gateway :4000 ---> providers (HTTPS)
            (the only published  |       |
             port)               |       +--> database :5432            volume litellm_postgres-data
                                 |       +--> codex1, codex2, codex3    optional, :4000 each
                                 |       +--> codex-router              optional, :4000
                                 |       +--> copilot                   optional, :4000
```

[docs/architecture.html](docs/architecture.html) shows these parts as an interactive graph with views, tours and a path finder; `python3 scripts/build-architecture-html.py` builds it.

### Footprint of the base install

| Kind | What the install makes | Step |
| --- | --- | --- |
| Containers | `litellm-gateway-1`, `litellm-database-1` | 6 |
| Images | `litellm-gateway:local` (about 2.7 GB on `linux/amd64`), the LiteLLM base image, the Postgres image and a Python build image | 6 |
| More images | The scanner image `zricethezav/gitleaks:v8.28.0`. The tests reuse the Python build image. | 9 |
| Published port | `127.0.0.1:4321`, to port 4000 of `gateway` | 6 |
| Network | `litellm_default` | 6 |
| Volume | `litellm_postgres-data`, the database | 6 |
| Files in the checkout | `.env`, mode 0600 | 4 |
| Git configuration | The remote `upstream`, fetch only | 2 |
| Git hooks (optional) | `core.hooksPath` and three files in `.git/scan-hooks/` | 3 |

The scripts write nothing outside the checkout. The exceptions are Docker objects (the table above and the build cache) and temporary files under `$TMPDIR`.

### Footprint of the optional components

| Component | Containers that it adds | Files that it adds in the checkout |
| --- | --- | --- |
| Host gateway file | none | `.local/config/gateway.yaml` |
| Host override file | none | `.local/compose.host.yaml` |
| Anthropic credential | none | `ANTHROPIC_API_KEY` in `.env`, one route in the host gateway file |
| Codex account services | `litellm-codex1-1`, `litellm-codex2-1`, `litellm-codex3-1`, `litellm-codex-router-1` | `secrets/codex.env`, `state/codex1/`, `state/codex2/`, `state/codex3/` |
| GitHub Copilot service | `litellm-copilot-1` | `secrets/copilot.env`, `state/copilot/`, `.local/config/copilot.yaml` |
| Local models | none | Routes in the host gateway file |

### What is different on portable

`local-dev` keeps private development history. `portable` keeps snapshot commits without that history.
Only `portable` and its release tags go to a public Git server ([docs/branches.md](docs/branches.md)).
`scripts/promote.sh` checks a snapshot and prints a plan by default.
`--apply` creates local refs. `--push` also publishes them.
A push needs separate approval of that plan. Promotion builds no image and changes no service.

| Subject | In a clone of `portable` |
| --- | --- |
| History | Private `origin` also accepts `local-dev` and automated update branches for CI. Each promotion copies the development tree. The previous snapshot is its only parent; the first snapshot has no parent. |
| New root | `--new-root` creates a snapshot without a parent. It does not erase old commits or tags. Targets must clone again. |
| Release tags | An annotated tag `portable-vX.Y.Z` marks a snapshot release. `X.Y.Z` is the portable version. |
| Image tag | `scripts/build.sh` uses `<litellm version>-pX.Y.Z` at that release tag. `LITELLM_VERSION` comes from `docker-bake.hcl`, not upstream Git history. |
| Between releases | Without a release tag at `HEAD`, the portable version uses `git describe`, or `0-g<hash>` without a matching tag. |
| Scan | Host values fail at level `fail` on `portable` and `portable-v*` tags. Secrets and policy findings always fail. |
| Remotes | `origin` is the server of the clone. `upstream` is absent until step 2. Development normally publishes through the remote `github`. |

[docs/image.md](docs/image.md) describes the image tags and labels. [docs/remotes.md](docs/remotes.md) describes the fetch-only upstream remote.

## Prerequisites

| Tool | Minimum | Why |
| --- | --- | --- |
| Docker with Compose v2 | Compose 2.35.0 | `compose.yaml` starts the stack. Two login scripts use `docker compose config --no-env-resolution`. |
| Docker Buildx with BuildKit | Buildx 0.19 | `Dockerfile` needs BuildKit. `scripts/build.sh` uses `docker buildx bake`. |
| Git | 2.24 | The `pre-merge-commit` hook of `scripts/install-hooks.sh`. `scripts/scan.sh` alone needs 2.5. |
| `python3` | 3.9 | The scripts on the host use the standard library only. |
| Node.js | major version 24 | A hard requirement of the build pipelines ([docs/ci.md](docs/ci.md)). No script of this repo runs Node; the pipeline runtime does. |
| `sh`, `curl` | none | The shell scripts and the health check. |

Tests used Git 2.39.5, Compose 5.5.0 and Buildx 0.36.1.
Not verified: the minimum versions themselves.
They come from the upstream release where each option first appears.
`sh scripts/check-prereqs.sh` checks each tool. It stops with exit code 1 when a hard requirement is missing, for example Node 22 instead of Node 24.
Run it before Step 1. On a Mac the runtime is Podman or Colima ([Mac specifics](#mac-specifics)).
There, run it with `--runtime podman` for Podman, or with `--runtime docker` for Colima.
The single commands are `git --version`, `docker compose version`, `docker buildx version`, `python3 --version` and `node --version`.

The install contacts these hosts. A network with a registry proxy or TLS inspection needs the settings of [Mac specifics](#mac-specifics).
The optional Codex and Copilot logins contact more hosts; their drill-down blocks name them.

| Host | Step | Why |
| --- | --- | --- |
| Your Git server | 1 | The clone |
| `ghcr.io` | 6, 9 | The LiteLLM base image |
| Docker Hub (`docker.io`) | 6, 9 | The Postgres image, the Python image of the tests, the scanner image |
| `pypi.org` | 9 | `pytest` for the tests in the image |
| The providers that you use | each request | For example OpenRouter |

## Install

Run each command in the root of the checkout.

### Step 1: Clone the repo

```sh
git clone <url of the repo> litellm
cd litellm
```

You see the usual output of `git clone`. The directory `litellm` now holds the checkout.
A release is on the branch `portable`, with a tag `portable-v*` for each release.

Expected result: the directory `litellm` holds the checkout from your Git server.

<details><summary>Drill-down: what the clone touches</summary>

| Piece | Detail |
| --- | --- |
| Files created | The directory `litellm/` with the tracked files and `.git/`. |
| Files that a clone does not have | `.env`, `.local/`, `secrets/` and `state/`. Later steps make them. |
| External hosts | Your Git server. A clone from a Git bundle contacts no host: `git clone -b portable litellm-portable.bundle litellm` ([docs/remotes.md](docs/remotes.md)). |
| Compose project name | `compose.yaml` sets `name: litellm`. The name of the directory does not change it. |
| Not touched | Docker. No container, image, network or volume exists after this step. |

</details>

### Step 2: Create the remote upstream

```sh
scripts/setup-remotes.sh
scripts/setup-remotes.sh --check
```

The first command prints two lines. The second command prints `upstream: configuration is correct`.

```text
origin: <url of your Git server> (not changed)
upstream: https://github.com/BerriAI/litellm.git (fetch only, push DISABLED, tagOpt --no-tags)
```

A clone does not copy the remote configuration, so each new clone needs this step once.
The remote lets you compare a file with an upstream LiteLLM release. The gateway runs without it.

Expected result: the second command prints `upstream: configuration is correct` and exits with code 0.

<details><summary>Drill-down: what <code>scripts/setup-remotes.sh</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Files changed | `.git/config` only: the section of the remote `upstream`. |
| Settings written | `remote.upstream.url` is `https://github.com/BerriAI/litellm.git`. `remote.upstream.pushurl` is `DISABLED`. `remote.upstream.tagOpt` is `--no-tags`. `remote.upstream.fetch` is a refspec that matches no upstream ref. The script removes `remote.upstream.mirror`. |
| Result | A push to `upstream` fails, and a plain `git fetch upstream` transfers nothing ([docs/remotes.md](docs/remotes.md)). |
| External hosts | None. The script fetches nothing. |
| Options | `--check` changes nothing: exit 0 for a correct configuration, exit 1 for a wrong one. `UPSTREAM_URL` in the environment names a mirror. |
| Not touched | The remote `origin`. The script prints its URL without credentials. |
| Later use | `scripts/fetch-upstream.sh v1.114.2` fetches one release tag from `github.com` into `refs/upstream/tags/`. |

</details>

### Step 3: Install the Git hooks (optional)

Do this step if you commit or push from this clone. Skip it if you only run the gateway.

```sh
scripts/install-hooks.sh
scripts/install-hooks.sh --check
```

You see `core.hooksPath = <path of the checkout>/.git/scan-hooks (main checkout and all worktrees)`. The second command prints a line that starts with `ok:`.
The hooks scan each commit, merge and push for secrets and for values of one host.
A hook fails closed: without Docker or the scanner image, the commit or the push stops. Pull the scanner image of step 9 first.

Expected result: the check prints a line that starts with `ok:` and exits with code 0.

<details><summary>Drill-down: what <code>scripts/install-hooks.sh</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Files created | `pre-commit`, `pre-merge-commit` and `pre-push` in `.git/scan-hooks/`, mode 0755. Each is a copy of `scripts/git-hooks/dispatch`. |
| Settings written | `core.hooksPath` in `.git/config`, with the absolute path of that directory. It applies to the main checkout and to each worktree. |
| What a hook runs | The copy runs `scripts/git-hooks/<hook>` of the working tree. `pre-commit` and `pre-merge-commit` run `scripts/scan.sh staged`. `pre-push` runs `scripts/scan.sh history` for the pushed commits. |
| Containers and hosts | Each scan starts short-lived scanner containers with `--rm` and `--network none` (step 9). It contacts no external host. |
| Not touched | The tracked files and `.git/hooks/`. With `core.hooksPath` set, Git runs no hook from `.git/hooks/`. |
| Refusal and removal | The script stops if `core.hooksPath` already has another value. `scripts/install-hooks.sh --uninstall` removes the setting and the three files. |
| Skipped hooks | `git commit --no-verify` and `git push --no-verify` skip the hooks. |

Run the script again after the checkout moves to another path. [docs/secret-handling.md](docs/secret-handling.md) describes the scan.

</details>

### Step 4: Create the file .env

```sh
python3 scripts/create-env.py
```

You see one line:

```text
create-env: wrote <path of the checkout>/.env (mode 0600) with new values for LITELLM_MASTER_KEY, CODEX_MASTER_KEY, COPILOT_MASTER_KEY, UI_PASSWORD, POSTGRES_PASSWORD, LITELLM_SALT_KEY
```

Compose reads the secrets of the stack from `.env`. The script makes a new random value for each secret.
It prints key names only, never a value.

Expected result: `.env` exists with mode 0600 and six new secrets. The script prints only their names.

Warning: do not copy `.env.example` to `.env`. Compose refuses to start with its empty secrets.

Warning: keep `LITELLM_SALT_KEY` unchanged after the first start. The database encrypts stored credentials with it.

<details><summary>Drill-down: what <code>scripts/create-env.py</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Files read | `.env.example`. |
| Files created | `.env`, mode 0600. |
| External hosts | None. The script uses the Python standard library only. |
| Argument | An optional directory that holds `.env.example` and gets `.env`. The default is the root of the repo. |
| Keys copied unchanged | `UI_USERNAME=admin`, `OPENROUTER_API_KEY` (empty), `LOCAL_API_KEY=local-no-key`, `LOCAL_API_BASE`, and the comment lines with the optional host settings. |
| Not touched | A `.env` that exists: the script stops and does not replace it. Docker. Each other file. |

Keys with a new random value:

| Key | Use |
| --- | --- |
| `LITELLM_MASTER_KEY` | The master key of the gateway. It gives administrator access. It starts with `sk-`. |
| `LITELLM_SALT_KEY` | The key that encrypts the credentials in the database. |
| `POSTGRES_PASSWORD` | The password of the database user `litellm`. Compose puts it into `DATABASE_URL`. |
| `UI_PASSWORD` | The password of the LiteLLM admin UI at `/ui`, with the user name `UI_USERNAME`. Not verified: a login to the UI. |
| `CODEX_MASTER_KEY` | The key between the gateway and the Codex account services. |
| `COPILOT_MASTER_KEY` | The key between the gateway and the service `copilot`. |

</details>

### Step 5: Add the provider keys to .env

Open `.env` in an editor. Set the key of each provider that you use, for example `OPENROUTER_API_KEY=<your key>`.

You see no output: this step is an edit.
The default configuration `config/gateway.example.yaml` has two routes. The route `openrouter/*` reads `OPENROUTER_API_KEY`.
The route `local/example-model` reads `LOCAL_API_BASE` and `LOCAL_API_KEY`.
The gateway also starts with an empty `OPENROUTER_API_KEY`. A route works only with its key.

Expected result: `.env` holds the provider keys that you set. The edit prints no output.

Warning: `.env` holds credentials. Do not add it to Git. Do not paste a key into a chat.

<details><summary>Drill-down: who reads <code>.env</code></summary>

| Piece | Detail |
| --- | --- |
| Files changed | `.env`, by you. Keep mode 0600. |
| Compose | Compose puts the values into the `${VAR}` places of the Compose files. The service `gateway` gets each key of `.env` as an environment variable (`env_file`). |
| Scripts | The scripts read a setting from the environment first, then from `.env` (`scripts/gateway_config.py`). |
| Optional host settings ([docs/host-configuration.md](docs/host-configuration.md)) | `GATEWAY_CONFIG`, `COPILOT_CONFIG`, `GATEWAY_PORT`, `LOCAL_ENDPOINTS`, `LOCAL_EMBEDDING_MODEL`, `LOCAL_EMBEDDING_BASE`, `LOCAL_EMBEDDING_PROVIDER`, `LOCAL_ONLY_ROUTES`, `GATEWAY_IMAGE`, `BASE_IMAGE`, `COMPOSE_FILE`. |
| When a change applies | At the start of the container. After an edit: `docker compose up -d --force-recreate gateway`. |
| Not touched | The service `database` gets only `POSTGRES_PASSWORD`. The Codex account services and `copilot` do not read `.env`: they read `secrets/codex.env` and `secrets/copilot.env`. |

</details>

### Step 6: Build the image and start the stack

```sh
docker compose up -d --build --wait
docker compose ps
```

The first command prints the build steps. Its last lines name the objects that Compose makes:

```text
 Image litellm-gateway:local Built
 Network litellm_default Created
 Volume litellm_postgres-data Created
 Container litellm-database-1 Healthy
 Container litellm-gateway-1 Healthy
```

With `--wait`, the command ends when both services are healthy. Without it, the request of step 7 can come too early and fail with `Connection reset by peer`.
After the build, a slow first start can take about 3 minutes: the health check has a start period of 90 seconds, then three more checks.
If the command stops with an error, read `docker compose logs gateway`.
`docker compose ps` shows the two services, each with `(healthy)`. The line of `gateway` shows `127.0.0.1:4321->4000/tcp`.
One command builds the gateway image from `Dockerfile` and starts the two services of `compose.yaml`.

Expected result: `docker compose ps` shows both services as healthy, with `127.0.0.1:4321->4000/tcp` for `gateway`.

<details><summary>Drill-down: what <code>docker compose up -d --build --wait</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Compose file and services | `compose.yaml`: `gateway` and `database`. |
| Files read | `compose.yaml`, `.env`, `Dockerfile`, `.dockerignore`, `image/hooks/`, `image/routers/`. |
| Image built | `litellm-gateway:local`, the target `gateway` of `Dockerfile`: the LiteLLM base image plus `image/hooks/` and `image/routers/`. |
| Images pulled | LiteLLM 1.114.2, Postgres 16.16 and the Python build image. `Dockerfile` and `compose.yaml` pin their index digests. |
| Containers | `litellm-gateway-1` and `litellm-database-1`. The gateway runs as the user `1000:1000`, with no capability and with `no-new-privileges`, and stops with a grace period of 60 seconds (`stop_grace_period`). Each container has `restart: unless-stopped` and keeps at most 3 log files of 10 MB. |
| Network and volume | The network `litellm_default`: both services use only this network. The volume `litellm_postgres-data`, at `/var/lib/postgresql/data` of `database`. |
| Ports | `gateway` listens on 4000 in the container. Compose publishes it on `127.0.0.1:4321`; `GATEWAY_PORT` changes the address. `database` listens on 5432 and publishes no port. |
| Mounts | `config/gateway.example.yaml` at `/config/config.yaml`, read-only. `GATEWAY_CONFIG` names another file. |
| Environment of `gateway` | Each key of `.env`, and `DATABASE_URL`, `HOME=/tmp`, `LITELLM_LOCAL_MODEL_COST_MAP=True` and `LITELLM_TELEMETRY=False`. |
| Health checks | `gateway`: a request to `/health/liveliness` every 30 seconds, with a start period of 90 seconds. `database`: `pg_isready` every 5 seconds. `gateway` starts after `database` is healthy. |
| External hosts | `ghcr.io` and Docker Hub, for the first build. LiteLLM sends no telemetry and uses the cost map of the image. |
| Not touched | `.env`. The start makes no file in the checkout. The hooks and routers are in the image; Compose does not mount them. |

Two other ways to get the image ([docs/image.md](docs/image.md)):

- `scripts/build.sh` builds the same target with `docker buildx bake -f docker-bake.hcl`. It first runs the target `smoke`, which starts Python in the image.
  It sets the labels for the revision, the version and the time from Git. The tag is `litellm-gateway:1.114.2-p<portable version>`.
  Compose uses that image only when `GATEWAY_IMAGE` in `.env` names it. The script pushes nothing without `--push`.
- A released image: set `GATEWAY_IMAGE` in `.env` to the registry name with its index digest. Then run `docker compose up -d --wait` without `--build`.

</details>

### Step 7: Check the health of the gateway

```sh
curl http://127.0.0.1:4321/health/liveliness
```

You see `"I'm alive!"`.
The answer shows that the gateway process runs and that the published port works. The request needs no key.

Expected result: the response is `"I'm alive!"`.

<details><summary>Drill-down: what the health check touches</summary>

| Piece | Detail |
| --- | --- |
| Request | One HTTP GET to the published address of `gateway`. Use the address of `GATEWAY_PORT` if you changed it. |
| Provider requests | None. `/health/liveliness` sends no request to a provider. The health check of the containers uses the same path. |
| Other health path | Not verified: the full `/health` endpoint of a proxy can send one request for each model. Do not use it for this check. |
| No answer | Read `docker compose ps`. While `gateway` shows `(health: starting)`, wait. Then read `docker compose logs gateway`. |

</details>

### Step 8: Check the authentication and the model list

```sh
python3 scripts/verify.py
```

You see `Authentication passed; <n> model entries`. With the default configuration and LiteLLM 1.114.2, `<n>` is 22.
The script shows that the gateway refuses a request without a valid key and accepts the master key.

Expected result: the script prints `Authentication passed; <n> model entries` and exits with code 0.
To test one model, run `python3 scripts/verify.py --model <model name>`. This sends one short chat request, which uses the allowance of the provider.

<details><summary>Drill-down: what <code>scripts/verify.py</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Files read | `.env`: `LITELLM_MASTER_KEY` and `GATEWAY_PORT`. |
| Requests | `GET /v1/models` with no key and with the key `sk-invalid-test`: each must give HTTP 401 or 403. Then `GET /v1/models` with the master key: it must give HTTP 200 and a list. |
| With `--model` | One `POST /v1/chat/completions` for each model, with the text `Reply only OK.` and `max_tokens` 128. |
| Address | `--base`, or `http://` plus `GATEWAY_PORT`, or `http://127.0.0.1:4321`. |
| Early stop | The script stops before a request if `.env` holds `REPLACE_WITH_` or an empty master key. |
| External hosts | None without `--model`. With `--model`, the gateway calls the provider of the model. |
| Not touched | Each file. The script prints no key and no error text of a provider. |

</details>

### Step 9: Run the tests and the scan

```sh
scripts/build.sh test
docker pull zricethezav/gitleaks:v8.28.0@sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854
scripts/scan.sh tree
```

The first command ends without an error when each test passes. The scan ends with exit code 0 when it has no finding.
The tests show that the hooks work with the pinned LiteLLM version. The scan shows that the tracked files hold no secret.
`scripts/scan.sh` stops with exit code 2 while the scanner image is absent. Pull the image once.
`scripts/build.sh test` needs about 8.1 GiB of memory ([docs/mac.md](docs/mac.md#memory-of-the-vm)). With less memory, add swap or run the tests on a larger machine.

Expected result: the tests pass, the scanner image is present, and the scan exits with code 0.

<details><summary>Drill-down: what <code>scripts/build.sh test</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Command that it runs | `docker buildx bake -f docker-bake.hcl test`, the target `test` of `Dockerfile`. |
| What runs | `python -m pytest` on `tests/` inside the gateway image, with no network in that build step. The build fails when a test fails. |
| Files read | `Dockerfile`, `docker-bake.hcl`, `image/`, `tests/`, `config/`, `scripts/` and the three Compose files. The script also reads the revision from Git. |
| Images pulled | The LiteLLM base image, and `python:3.13.18-slim-trixie` by digest for the install of `pytest`. |
| External hosts | `ghcr.io`, Docker Hub and `pypi.org`. pip checks the hash of each package. `PIP_INDEX_URL` names a mirror; `PIP_CA_FILE` names a CA bundle. |
| Output | None. The target exports no image and leaves no container. It adds only build cache. |
| Not touched | The running stack, `.env`, `secrets/` and `state/`. |
| Other tests | [tests/README.md](tests/README.md) has the other test commands, for example `sh tests/test_compose.sh`. |

</details>

<details><summary>Drill-down: what <code>scripts/scan.sh tree</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Scanner | gitleaks v8.28.0, in an image that `scripts/scan.sh` pins by digest. `GITLEAKS_IMAGE` names a mirror. |
| What it reads | The tracked files, the staged content and the names of the tracked files. |
| Rules | `.gitleaks.toml`, `scripts/host-values.deny`, `scripts/host-values.regex`, and `.local/host-values.deny` if that file exists. |
| Containers and temporary files | Short-lived containers with the name prefix `scan-gitleaks-`, with `--rm`, `--network none` and read-only mounts. One directory `scan.XXXXXX` under `$TMPDIR` (default `/tmp`), which the script removes at the end. |
| Result | Exit code 0: clean. Exit code 1: a finding. Exit code 2: a usage or tool error. The output never shows a secret value. |
| Not touched | `.env`, `secrets/` and `state/`. Git does not track them, so the mode `tree` does not read them. |

A secret always fails the scan. A value of one host fails it on the branch `portable` and prints a warning on other branches.

</details>

## Optional components

Each component below is off by default. Do steps 1 to 8 first.
Most components write routes into the host gateway file. Thus do steps 1 and 2 of the next section first.

### Host gateway file and host override file

`config/gateway.example.yaml` is a tracked example. Your own routes go into `.local/config/gateway.yaml`, the host gateway file.

1. Run `mkdir -p .local/config`. Then run `cp config/gateway.example.yaml .local/config/gateway.yaml`.
   Git ignores `.local/`, so an update of the repo does not change your file.
2. Add the line `GATEWAY_CONFIG=./.local/config/gateway.yaml` to `.env`. Compose then mounts your file in place of the example.
3. Edit the file, or let a script of the next sections fill it. Keep the JSON syntax: the scripts read the file as JSON.
4. Run `docker compose up -d --force-recreate gateway`. A mounted file needs a recreate, not a restart.

The host override file `.local/compose.host.yaml` is necessary only for a public address, for example `https://gateway.example.com`.
It gives the gateway a fixed container name and an external network for a reverse proxy.
[docs/host-configuration.md](docs/host-configuration.md) has the file and the `COMPOSE_FILE` line for `.env`.

<details><summary>Drill-down: the host files and the scripts that write them</summary>

| Piece | Detail |
| --- | --- |
| Files created | `.local/config/gateway.yaml` and, for a reverse proxy, `.local/compose.host.yaml`. |
| `.env` keys | `GATEWAY_CONFIG` names the gateway file. `COMPOSE_FILE` lists the Compose files, with the host override file last. |
| Scripts that write the gateway file | `scripts/enable-anthropic.py`, `scripts/enable-codex.py` and `scripts/sync-local-models.py`, through `scripts/gateway_config.py`. |
| How they write | They write a temporary file with mode 0644 and then replace the target. Without a host file they start from the example. |
| What they do not write | The line `GATEWAY_CONFIG` in `.env`. They print the line when `.env` does not have it. Add it yourself (step 2). |
| Guard | A script stops if `GATEWAY_CONFIG` points into `config/`. Thus no script changes a tracked file. |
| Host override file | It adds `container_name: litellm` and the external network `proxy`, which must exist. `docs/examples/Caddyfile.fragment` is an example route for Caddy. |

Warning: keep `name: litellm` in `compose.yaml` and do not use `-p`. Another project name makes a new, empty database volume.

</details>

### Anthropic credential

```sh
python3 scripts/enable-anthropic.py
docker compose up -d --force-recreate --wait gateway
python3 scripts/verify.py --model anthropic/MODEL_ID
```

The first command shows the hidden prompt `Separate Anthropic API key or OAuth token:`. Paste the credential. Press Enter.
It then prints the path of the host gateway file and the recreate command.
With `--wait`, the second command ends when the gateway is healthy. Replace `MODEL_ID` with an Anthropic model ID.
The route `anthropic/*` uses its own credential. The hidden prompt keeps the credential out of the shell history.

Warning: do not paste the credential into a shell argument or a chat.

<details><summary>Drill-down: what <code>scripts/enable-anthropic.py</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Files read | The host gateway file, or `config/gateway.example.yaml` if no host file exists. |
| Files changed | `.env`: the script removes each `ANTHROPIC_API_KEY` line, adds the new one, and replaces the file with a new file of mode 0600. The host gateway file: the script replaces the entry `anthropic/*`, with `api_key` set to `os.environ/ANTHROPIC_API_KEY`. |
| Check of the input | The credential must start with `sk-ant-` and have no white space. |
| Order | The script finds the host file first. A wrong `GATEWAY_CONFIG` thus stops it before `.env` changes. |
| External hosts | None. The gateway contacts Anthropic only at a request. |
| Not touched | The credentials of other tools, for example a Claude Code login. The script reads none and stores no refresh token. |
| OAuth token | It does not refresh here: replace it before it expires. |

Not verified: inference with a subscription token, and the permission of the provider. [docs/anthropic.md](docs/anthropic.md) has the details.

</details>

### Codex account services

`compose.codex.yaml` adds one LiteLLM process for each ChatGPT (Codex) account: `codex1`, `codex2` and `codex3`.
The script for the routes needs two logins or more.

1. Make the key file of the services. The services read `CODEX_MASTER_KEY` from it, not from `.env`.

   ```sh
   mkdir -p secrets
   grep '^CODEX_MASTER_KEY=' .env > secrets/codex.env
   chmod 600 secrets/codex.env
   ```

2. Make the token directories for the user of the containers. Omit `chown` if your user id is 1000.

   ```sh
   mkdir -p state/codex1 state/codex2 state/codex3
   sudo chown 1000:1000 state/codex1 state/codex2 state/codex3
   ```

   The directories must be writable for the user `1000:1000`. On Linux, Docker makes a missing directory with the owner `root`.
   The login then cannot write the token. Not verified: the directory owner on a Mac.
3. Run `sh scripts/login-codex.sh 1`. Then run `sh scripts/login-codex.sh 2`.
   Each command shows a URL and a device code.
   Open the URL in a browser with the ChatGPT account of that number. Enter the code. Use a separate browser profile for each account.
   The last line is `Login complete. Credentials stay in this account's token directory.`
   Not verified: the exact text of the URL and of the device code, and how long a device code stays valid.
4. Run `python3 scripts/enable-codex.py`. It adds the Codex routes to the host gateway file and stops when a token file is missing.
5. Run `docker compose -f compose.yaml -f compose.codex.yaml up -d --force-recreate`. It starts the account services and recreates the gateway.
   Then run `docker compose -f compose.yaml -f compose.codex.yaml up -d --wait gateway`. It ends when the gateway is healthy.
   With three logins, write `gateway codex3` at the end. Do not wait for `codex3` without a login.
   Without a login, `codex3` can stay unhealthy, and a wait for all services can then fail.
6. Run `python3 scripts/verify.py --model codex1/MODEL_ID --model codex2/MODEL_ID`. `MODEL_ID` is a model name of `config/gateway.codex.example.yaml`.

With two logins, stop the third service: `docker compose -f compose.yaml -f compose.codex.yaml stop codex3`.
Without a login, `codex3` can stay unhealthy, and a wait for all services can then fail. It also prints a device code again and again.
Add `compose.codex.yaml` to `COMPOSE_FILE` in `.env` to include the services in each `docker compose` command.

Warning: do not copy the refresh tokens of another client, for example a Codex CLI login, into `state/`. Concurrent refresh can break the original login.

<details><summary>Drill-down: what the Codex scripts and services touch</summary>

| Piece | Detail |
| --- | --- |
| Compose file and services | `compose.codex.yaml`: `codex1`, `codex2`, `codex3` and `codex-router`. They use the gateway image and do not build it. Each one listens on 4000 on the project network and publishes no port. |
| Files that you create | `secrets/codex.env`, mode 0600, with the one key `CODEX_MASTER_KEY`. |
| Login container | `scripts/login-codex.sh N` runs `docker compose run --rm --no-deps` for the service `codexN`. It mounts `scripts/login-codex.py` read-only. Docker removes the container at the end. |
| Token file | `state/codexN/auth.json`, mode 0600. Only the service `codexN` refreshes it. |
| External hosts | `auth.openai.com` for the login, `chatgpt.com` for the requests and for the usage check of `codex-router`. |
| `scripts/enable-codex.py` | It reads `state/codexN/auth.json` and `config/gateway.codex.example.yaml`. It writes the host gateway file only. `--accounts 2` or `--accounts 3` sets the number of accounts. |
| Routes written | `codex1/`, `codex2/`, `codex3/` and `codex-auto/` entries, and `router_settings.fallbacks` and `max_fallbacks`. The script keeps the other entries. `codexN/<model>` goes to `http://codexN:4000/v1` with `CODEX_MASTER_KEY`. `codex-auto/<model>` defaults to `codex3`, then `codex2`, then `codex1`. With two accounts, it uses `codex2`, then `codex1`, with no `codex3` route or target. |
| `codex-router` | An optional quota-aware router. It mounts `state/codex2` and `state/codex3` read-only. The default routes do not use it. |
| Not touched | `.env`. The logins of other clients. The token directory of another account. |

A later login for an account that exists: `sh scripts/reauth-codex.sh <1|2|3|all>`. `--check` prints the state and changes nothing.
The script stops one service. It moves `auth.json` to a backup with mode 0600.
It runs the login and then starts the service again.
`scripts/login-codex-account.sh` is for the prototype of [docs/codex-accounts.md](docs/codex-accounts.md). The account services do not use it.
Use `python3 scripts/switch-codex-order.py 2-3-1 --dry-run` to preview a new order when all three accounts are active.
Use `scripts/codex-account.sh deactivate codex2 --dry-run` to preview removing an account from `codex-auto`.
Activation adds an account at the end. The tool refuses to remove the last account.
With one active account, the router sends requests to that account without a quota check.
Remove `--dry-run` to request confirmation, save a backup and recreate only `codex-router`.
Warning: applying a change can interrupt active requests and clears the router's quota cache.
[docs/codex-services.md](docs/codex-services.md) covers the required override, token mounts, one account and router limits.

</details>

### GitHub Copilot service

`compose.copilot.yaml` adds the service `copilot` for the models of one GitHub Copilot account.
Do the steps in this order: the login comes before the first start of the service.

1. Make the key file of the service. The service reads `COPILOT_MASTER_KEY` from it, not from `.env`.

   ```sh
   mkdir -p secrets
   grep '^COPILOT_MASTER_KEY=' .env > secrets/copilot.env
   chmod 600 secrets/copilot.env
   ```

2. Run `sh scripts/login-copilot.sh` as root, or as a user with the user id 1000. Another user gets exit code 2: only root can give the directory to the user of the service.
   The container prints a URL and a code. Open the URL in a browser with the GitHub account. Enter the newest code.
   Each code is valid for one minute. The login ends with `Login complete. The token files stay in the token directory.`
3. Run `sh scripts/login-copilot.sh models --endpoints`. It prints the model ids of the account and the policy state of each id.
4. Copy `config/copilot.yaml` to `.local/config/copilot.yaml`. Keep only the ids of step 3. The tracked file holds placeholder ids.
   Then add `COPILOT_CONFIG=./.local/config/copilot.yaml` to `.env`.
5. Add `compose.copilot.yaml` to `COMPOSE_FILE` in `.env`: `COMPOSE_FILE=compose.yaml:compose.copilot.yaml`. Keep a host override file last in the list.
6. Run `docker compose up -d --wait copilot`. Then run `docker compose ps copilot`. The status must be `healthy`.
   `docker compose logs copilot | grep -c "ignoring and continuing"` must print 0: each counted line is an entry that the service dropped.
7. Copy the `model_list` entries of `config/gateway.copilot.example.yaml` into the host gateway file. Keep the aliases that the service has.
8. Run `docker compose up -d --force-recreate --wait gateway`. The gateway reads `COPILOT_MASTER_KEY` and the new routes at a recreate only.
   The command ends when the gateway is healthy.
9. Run `python3 scripts/verify.py --model copilot/sonnet --model copilot/codex`. Not verified: a request without streaming, which this script sends.

Warning: do not start the service before the login. Docker then makes `state/copilot/` with the owner `root`, and the service cannot write the key file.

Warning: the file `access-token` gives access to the Copilot allowance of the account. Do not copy it.

<details><summary>Drill-down: what the Copilot script and service touch</summary>

| Piece | Detail |
| --- | --- |
| Compose file and service | `compose.copilot.yaml`: `copilot`, on the gateway image. It listens on 4000 on the project network and publishes no port. |
| Files that you create | `secrets/copilot.env`, mode 0600, and `.local/config/copilot.yaml`. |
| `.env` keys | `COPILOT_MASTER_KEY` for the gateway, `COPILOT_CONFIG` and `COMPOSE_FILE`. No script writes the last two. |
| Login container | `docker run --rm --name litellm-copilot-login`, as the user `1000:1000`. It gets no env file, no master key and no project network. The hooks of the image are off. It uses the image of the service `gateway` in `compose.yaml`, or `LITELLM_IMAGE`. Build the image first (step 6 of the install). |
| Token directory | `state/copilot/`, owner `1000:1000`, mode 0700. The script makes it. `COPILOT_TOKEN_DIR` and `COPILOT_USER` change the path and the user. |
| Token files | `access-token`, the GitHub OAuth token. The login makes it with mode 0600. From LiteLLM 1.110.0 the service sends it to the Copilot API and only reads the file; it does not read or write `api-key.json`. |
| External hosts | `github.com` for the device login, `api.github.com/copilot_internal/user` for the API address of the account, `api.githubcopilot.com` (or the address of the account) for the models and the requests. |
| Service settings | `GITHUB_COPILOT_TOKEN_DIR=/state/copilot`. `GITHUB_COPILOT_DEVICE_CODE_URL` is a dead local address, so the service never starts a login. Do not remove it. |
| Gateway routes | `copilot/<alias>` goes to `http://copilot:4000` with `COPILOT_MASTER_KEY`. No script writes these routes. |
| Options | `--dry-run` prints the `docker` command and changes nothing. `models` lists the model ids; `--endpoints` adds the API paths and the policy state. |
| Not touched | The gateway gets no token directory. The login does not read `.env`. |

After a later login or a change of the service configuration: `docker compose up -d --force-recreate copilot`.
[docs/copilot.md](docs/copilot.md) has the streaming test, the alias contract, the failure table and the steps to end the login.

</details>

### Local models

```sh
python3 scripts/sync-local-models.py --endpoint vllm=http://local-llm.example:8001/v1
docker compose up -d --force-recreate gateway
```

The first command prints `vllm: <n> models` and the path of the host gateway file.
It reads the model list of an OpenAI-compatible endpoint and writes one route for each model: `vllm/<model id>`.
Use an address that the host and the container `gateway` can both reach.

<details><summary>Drill-down: what <code>scripts/sync-local-models.py</code> touches</summary>

| Piece | Detail |
| --- | --- |
| Endpoints | `--endpoint NAME=URL`, more than one time if necessary. Without the option, `LOCAL_ENDPOINTS` from the environment or from `.env`. |
| External hosts | One `GET <URL>/models` for each endpoint, with a timeout of 15 seconds. The script sends no key. |
| Files changed | The host gateway file only. The script removes each route that starts with `NAME/`. It adds one route for each model: `NAME/<model id>`. Each route has `model: openai/<model id>`, the URL as `api_base`, and `api_key` set to `os.environ/LOCAL_API_KEY`. |
| Embedding | `--embedding-model` and `--embedding-base`, or `LOCAL_EMBEDDING_MODEL` and `LOCAL_EMBEDDING_BASE`, add one dedicated embedding route. Set both or neither. |
| Safe stop | The script writes nothing if an endpoint does not answer or gives no model. With no endpoint it stops with exit code 1. |
| Not touched | The routes of other providers, `.env` and each container. |

</details>

## Mac specifics

Verified on a Mac: the steps of the section [Colima, the alternative](docs/mac.md#colima-the-alternative), with `portable-v0.13.0`. That section names its limits.
Not verified on a Mac: the steps with Podman. [docs/mac.md](docs/mac.md) has the full steps and the sources.
The steps are the same as on Linux. The table gives the differences.

| Step | Difference on a Mac |
| --- | --- |
| Prerequisites | The Mac has Apple silicon (`arm64`). You need a container runtime with a Linux `arm64` VM. Podman is the recommended replacement for Docker Desktop. Colima is an alternative that ran with this repo on a Mac. Each Homebrew formula that [docs/mac.md](docs/mac.md) names has an `arm64` bottle. |
| Prerequisites | With Homebrew: `brew install podman docker docker-compose node@24`. For Colima, install `colima` and `docker-buildx` in place of `podman`. Add `cliPluginsExtraDirs` to `~/.docker/config.json`, so that the Docker CLI finds the Compose plugin. Put `$(brew --prefix node@24)/bin` first on `PATH`. Then run `sh scripts/check-prereqs.sh --runtime podman` for Podman, or `sh scripts/check-prereqs.sh --runtime docker` for Colima. |
| Prerequisites | With Podman, create the VM with `podman machine init --cpus 4 --memory 8192 --disk-size 60`. Start it with `podman machine start`. Set `DOCKER_HOST` to the Podman socket, so that `docker compose` and the scripts talk to Podman. With Colima, start the VM and select its Docker context as [Colima, the alternative](docs/mac.md#colima-the-alternative) says. |
| 1 | Keep the checkout under `$HOME`. The Podman VM shares `/Users`, `/private` and `/var/folders` by default. Colima shares only `$HOME`. |
| 6 | With Colima, use the command of step 6. With Podman, build with `podman build --target gateway -t litellm-gateway:local .`. Then run `docker compose up -d --wait` without `--build`. `scripts/build.sh` and `docker compose build` need `docker buildx`, which Podman does not have. The build makes a `linux/arm64` image. Verified: the `arm64` gateway image runs with Colima and on a Linux `arm64` machine. Not verified: the build with Podman and the run of that image on a Mac. |
| 9 | Run the tests as [tests/README.md](tests/README.md) says, instead of `scripts/build.sh test`. With Podman, replace `docker run` with `podman run`. They need the same memory as in step 9. `scripts/scan.sh` runs through `docker run`, which goes to Podman on `DOCKER_HOST`. With Colima, the macOS `$TMPDIR` is under `/var/folders`, which the Colima VM does not see. Set `TMPDIR` to a directory under `$HOME` first. |
| Codex and Copilot | The services write to `state/` as the user `1000:1000`. Not verified: the directory owner on a Mac. |

A work network can need more settings. Not verified: a run with a registry proxy or with TLS inspection.

| Case | Setting |
| --- | --- |
| Registry proxy for the images | `BASE_IMAGE` in `.env`, `PYTHON_IMAGE` and `GITLEAKS_IMAGE` in the environment. Keep each digest. |
| Package proxy for the tests | `PIP_INDEX_URL` in the environment of `scripts/build.sh`. |
| TLS inspection: image pulls | With Podman: the CA in the trust store of the VM, through `podman machine ssh`. With Colima: the CA in `~/.docker/certs.d/`, then a restart of Colima. |
| TLS inspection: the tests | `PIP_CA_FILE` with a CA bundle, for example `PIP_CA_FILE=.local/ca-bundle.pem scripts/build.sh test`. |
| TLS inspection: the gateway at run time | `SSL_CERT_FILE` and a mount of the CA bundle, in an override file under `.local/`. |

## Components

### Services

| Service | Compose file | What it is | Listens on | Published to the host |
| --- | --- | --- | --- | --- |
| `gateway` | `compose.yaml` | The LiteLLM proxy that clients call. It holds the routes. | 4000 | `127.0.0.1:4321` |
| `database` | `compose.yaml` | Postgres. It holds virtual keys, spend and the settings from the UI. | 5432 | no |
| `codex1`, `codex2`, `codex3` | `compose.codex.yaml` | One LiteLLM proxy for each ChatGPT account, with `config/codex.yaml`. | 4000 | no |
| `codex-router` | `compose.codex.yaml` | `image/routers/quota_router.py`, an optional router for the Codex accounts. | 4000 | no |
| `copilot` | `compose.copilot.yaml` | A LiteLLM proxy with the `github_copilot/` provider, with `config/copilot.yaml`. | 4000 | no |

All services except `database` use one image: `GATEWAY_IMAGE`, or `litellm-gateway:local`.
They run as the user `1000:1000` with no capability. They reach each other by service name on the project network.

### Image layers

| Layer | Content |
| --- | --- |
| Base image | The upstream LiteLLM 1.114.2 image, pinned by index digest in `Dockerfile` and `docker-bake.hcl`. `BASE_IMAGE` names a mirror. |
| `image/hooks/` | The build copies these files to `/opt/litellm-gateway/image/hooks/`. `PYTHONPATH` names this directory. |
| `image/routers/` | The build copies `quota_router.py` and `decision_router.py` to `/opt/litellm-gateway/image/routers/`. |

Python imports `sitecustomize.py` from `PYTHONPATH` at each start. That file installs the hooks.
The add-on files have the owner `root` and are read-only. The image holds no route, no `.env`, no `secrets/` and no `state/`.

Warning: do not set `PYTHONPATH` in a Compose file. Another value turns the hooks off without an error.

| Hook in `image/hooks/` | What it does |
| --- | --- |
| `sitecustomize.py` | It stops an untested LiteLLM version, registers some model lookup keys and installs the hooks below. |
| `litellm_versions.py` | It holds `TESTED_VERSIONS`, the list of the tested LiteLLM versions for all hooks. |
| `responses_tool_finish.py` | It preserves completion-only function arguments and gives a completed streamed chat answer with tool calls the finish reason `tool_calls`. |
| `chatgpt_session_id.py` | It gives each request for a `chatgpt` deployment a stable session id, for the prompt cache. |
| `chatgpt_instructions.py` | For `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6.3-astra` only, it moves the non-empty instructions of the `chatgpt` provider from the field `instructions` into the first item of the input list, the stable start of the prompt. A request whose JSON key `extra_body` sets `instructions`, `input` or `model` goes out without this change. `CHATGPT_INSTRUCTIONS_HOOK=off` turns the hook off. |
| `chatgpt_auth_file.py` | It permits one ChatGPT account for each deployment. It is a prototype and off by default. |
| `model_capability_ids.py` | It restores explicit GPT capability lookup keys on LiteLLM 1.109.1, 1.110.2, 1.111.1, 1.112.2 and 1.114.2 without copying deployment prices. |

The Responses-to-Chat bridge can drop function arguments that arrive only in completion events, observed with parallel Codex tool calls.
`responses_tool_finish.py` emits those arguments once, from `response.function_call_arguments.done` or `response.output_item.done`.
It keeps the call id, function name and sequential chat tool index. Calls that already delivered arguments stay unchanged.
State belongs to each iterator and each call. The hook leaves incomplete, failed and cancelled events unchanged. Completion events never end the stream early.
From LiteLLM 1.112 upstream also recovers such arguments by output index, also of an incomplete, failed or cancelled item. When the hook recovers non-empty arguments at a known output index, it marks that index, so that upstream does not recover the arguments a second time there.
When an argument delta has no output index, the hook adds the index of its item if it knows that index. When the hook does not know the item id or the call id, it drops a non-empty argument fragment, so that it does not reach the first tool.
Tests cover the hook with LiteLLM 1.101.0, 1.109.1, 1.110.2, 1.111.1, 1.112.2 and 1.114.2. Remove it when the pinned upstream passes the regression tests without it.
`tests/test_responses_tool_finish.py` checks synthetic event sequences. [tests/README.md](tests/README.md) gives the pinned-image test commands.
Not verified: live parallel tool calls with this argument recovery hook.

`decision_router.py` is a prototype for the virtual model `auto` ([docs/decision-router.md](docs/decision-router.md)). The default configuration does not load it.

### Configuration files

| File in `config/` | Use |
| --- | --- |
| `gateway.example.yaml` | The default configuration of `gateway`: the routes `openrouter/*` and `local/example-model`. |
| `gateway.codex.example.yaml` | The Codex routes that `scripts/enable-codex.py` copies into the host gateway file. |
| `gateway.copilot.example.yaml` | The Copilot routes that you copy into the host gateway file. |
| `codex.yaml` | The configuration of `codex1`, `codex2` and `codex3`. |
| `copilot.yaml` | The configuration of `copilot`, with placeholder model ids. |
| `model-info.example.yaml` | A template for a model that the cost map of the image lacks ([docs/image.md](docs/image.md)). |
| `gateway.codex-accounts.example.yaml`, `decision-routes.example.yaml` | Examples for the two prototypes. |

### Directories of one host

Git ignores each of these paths. Back them up separately ([docs/operations.md](docs/operations.md)).

| Path | Content | Writer |
| --- | --- | --- |
| `.env` | The keys, the passwords and the host settings. Mode 0600. | `scripts/create-env.py`, you, `scripts/enable-anthropic.py` |
| `.local/` | The host gateway file, the host override file, a host copy of `copilot.yaml`, an optional deny list for the scan. | You and the scripts that write routes |
| `secrets/` | `codex.env` and `copilot.env`: the key of each optional service. Mode 0600. | You |
| `state/` | The login tokens: `state/codexN/auth.json` and `state/copilot/`. | The login containers and the services |

## How to remove it

Do the steps in this order. Stop at the step that fits your purpose.

1. Run `docker compose down`. Compose removes the containers and the network and keeps the database volume.
   Without the optional files in `COMPOSE_FILE`, name them: `docker compose -f compose.yaml -f compose.codex.yaml -f compose.copilot.yaml down`.

Warning: step 2 deletes the database: the virtual keys, the spend data and the settings from the UI.

2. Run `docker compose down -v`. Compose also removes the volume `litellm_postgres-data`.
3. Run `docker image rm litellm-gateway:local`. `docker image ls` shows the names of the other images of the table "Footprint of the base install".
   Delete each other image in the same way only if no other project uses it.
   These images are the LiteLLM base image, the Postgres image and the scanner image.

Warning: `docker buildx prune` deletes the unused build cache of all projects, not only of this one.

4. Run `scripts/install-hooks.sh --uninstall` if the clone stays. This removes the Git hooks.
   Run `git remote remove upstream` to remove the remote.

Warning: step 5 deletes the login tokens. Each account then needs a new login.

5. Run `rm -rf state` to delete the login tokens. The user `1000:1000` owns the token files, so the command can need `sudo`.
   For Copilot, also revoke the authorization of "GitHub Copilot Plugin" in the settings of the GitHub account.

Warning: step 6 deletes the keys of `.env` and your host configuration. Without a backup they are gone.

6. Run `rm -rf .env secrets .local` to delete the host files.

After step 6 the checkout has only tracked files. Delete the directory `litellm` to remove the last part.

## Reference

### Files of the install kit

The table lists each script, hook and test. The header comments describe their functions, except where a test has no header.
For those tests, the test cases supply the description. The table also includes the rule files and test support files.

| File | Function |
| --- | --- |
| `scripts/build-architecture-html.py` | Builds the interactive architecture page from the graph source; refuses an overlay build outside `.local/`. |
| `scripts/build.sh` | Builds the gateway image with Buildx bake; runs the smoke check before `gateway` and `release`. |
| `scripts/ci-check.sh` | Runs updater, shell, Compose, image and scan checks without a deployment. |
| `scripts/install-ci-tools.sh` | Installs hash-pinned tools in a disposable CI job container. |
| `scripts/update-upstream.py` | Prepares a stable upstream image update and opens a private Forgejo pull request after checks. |
| `scripts/check-prereqs.sh` | Checks the host tools before installation or a pipeline run; refuses a missing hard requirement. |
| `scripts/check-local-only-routes.py` | Exits with code 1 when a route of `LOCAL_ONLY_ROUTES` can reach a model outside the private network. |
| `scripts/create-env.py` | Creates `.env` with random secrets and mode 0600; refuses to replace an existing file. |
| `scripts/enable-anthropic.py` | Installs a separate Anthropic key or token without reading CLI credentials. |
| `scripts/enable-codex.py` | Adds Codex routes after separate account logins; leaves tracked files unchanged. |
| `scripts/fetch-upstream.sh` | Fetches one release tag into `refs/upstream/tags/`, with depth 1 and no initial file contents. |
| `scripts/gateway_config.py` | Finds and writes the host gateway configuration; never writes a tracked example. |
| `scripts/install-hooks.sh` | Copies the hook dispatcher and sets `core.hooksPath` for the main checkout and its worktrees. |
| `scripts/login-codex-account.py` | Runs the prototype device-code login inside a login container; keeps the auth file at mode 0600. |
| `scripts/login-codex-account.sh` | Starts that separate prototype login container for one account. |
| `scripts/login-codex.py` | Logs in inside one isolated Codex service; never imports CLI refresh tokens. |
| `scripts/login-codex.sh` | Starts the login container for `codex1`, `codex2` or `codex3`, with its separate token directory. |
| `scripts/login-copilot.py` | Runs a Copilot device login and checks the seat through the models endpoint, or lists models; never prints a token. |
| `scripts/login-copilot.sh` | Starts the separate Copilot login container and prepares its token directory. |
| `scripts/promote.sh` | Checks an isolated snapshot and release tag; defaults to a preview, with no image build or service change. |
| `scripts/public_check.sh` | Checks public trees, messages and identities; reads Git blobs without checkout filters and hashes accepted lines. |
| `scripts/reauth-codex.sh` | Stops one account service, saves its token, logs in and starts it again; restores the old token after an incomplete login. |
| `scripts/scan.sh` | Scans for secrets, host values and policy findings before publication or an image build. |
| `scripts/setup-remotes.sh` | Creates or repairs the fetch-only `upstream` remote; `--check` changes nothing. |
| `scripts/switch-codex-order.py` | Checks an existing quota router and changes the order of active accounts after confirmation. |
| `scripts/codex-account.sh` | Shows the active order or adds or removes an account from `codex-auto`. It does not change account services or login files. |
| `scripts/sync-local-models.py` | Refreshes local model routes from endpoints and preserves cloud routes and the dedicated embedding route. |
| `scripts/verify.py` | Checks authentication and model listing; optionally sends a small chat request. |
| `scripts/git-hooks/dispatch` | Runs the hook from the current working tree; refuses a missing tracked hook or scanner. |
| `scripts/git-hooks/pre-commit` | Scans staged changes; first tests scanner rules when those rules change. |
| `scripts/git-hooks/pre-merge-commit` | Runs the commit scan on a merge result before Git records a merge without conflicts. |
| `scripts/git-hooks/pre-push` | Checks outgoing refs and scans their history; refuses nonportable publication outside `origin`. |
| `scripts/host-values.deny` | Lists forbidden literal host-value patterns. |
| `scripts/host-values.regex` | Lists regular expressions for host values. |
| `scripts/public-patterns.tsv` | Lists the wording classes and patterns of the public check. |
| `scripts/public-allow.tsv` | Lists path-bound, hashed line exceptions to the public check. |
| `tests/README.md` | Gives the test commands, requirements and limits. |
| `tests/conftest.py` | Adds the router import path and refuses hook tests without the startup hook. |
| `tests/test_architecture_html.py` | Checks the architecture page builder, the committed page and the host-value rules on the page. |
| `tests/test_chatgpt_auth_file.py` | Tests the account-file hook offline with synthetic tokens and fake authentication endpoints. |
| `tests/test_chatgpt_instructions.py` | Tests the instructions hook offline with the request transformation of the `chatgpt` provider and no account. |
| `tests/test_chatgpt_session_id.py` | Tests stable session ids with a local fake ChatGPT backend and no real account. |
| `tests/test_check_prereqs.sh` | Tests prerequisite checks offline with fake tools on `PATH`. |
| `tests/test_codex_cache_continuity.py` | Tests routing and session continuity with local proxies and a fake provider; measures no real cache percentage. |
| `tests/test_codex_cost.py` | Checks Codex API-equivalent prices in the pinned proxy. |
| `tests/test_codex_routing.py` | Checks native Codex account selection and fallback routes with synthetic logins and temporary gateway files. |
| `tests/test_compose.sh` | Checks rendered Compose files in a temporary copy; starts no container and reads no host secrets. |
| `tests/test_copilot_config.py` | Checks the service configuration, gateway route example and optional `COPILOT_PROPOSAL` file. |
| `tests/test_create_env.py` | Tests `.env` creation, the `.env` change of `scripts/enable-anthropic.py` and the placeholder refusal in `scripts/verify.py`. |
| `tests/test_decision_router.py` | Tests the prototype decision router with simulated responses, timeouts and route settings. |
| `tests/test_host_separation.py` | Keeps host values out of the tracked gateway examples and Compose files. |
| `tests/test_image.sh` | Checks a built gateway image with temporary containers and `--network none`. |
| `tests/test_local_only_routes.py` | Checks that a local-only route has no path to a model outside the private network. |
| `tests/test_login_copilot.sh` | Tests the Copilot login command offline with `--dry-run` and fake Docker. |
| `tests/test_login_copilot_models.py` | Tests the models answer of the Copilot login offline; skipped without LiteLLM. |
| `tests/test_model_capability_ids.py` | Checks GPT capability registration while keeping opaque deployment ids and prices separate. |
| `tests/test_model_info.py` | Checks model capability and price entries for a model absent from the cost map. |
| `tests/test_promotion.sh` | Tests promotion with local bare remotes and simulated GitHub responses. |
| `tests/test_promotion_fixture.py` | Checks that a tagged portable source does not leak refs into the promotion scanner fixture. |
| `tests/test_promotion_scan.sh` | Tests promotion with the real scanner, an empty scratch repository and local bare remotes. |
| `tests/test_public_check.sh` | Tests public rules in a temporary repository with a scanner test double. |
| `tests/test_public_hook.sh` | Tests the push ref guard and history ranges with local hook inputs. |
| `tests/test_quota_router.py` | Tests quota-router account order, usage decisions and request handling with simulated inputs. |
| `tests/test_reauth_codex.sh` | Tests account reauthorization in a temporary tree with fake Docker; reads no host tokens. |
| `tests/test_responses_tool_finish.py` | Tests streamed tool arguments and finish reasons with synthetic event sequences. |
| `tests/test_scan.sh` | Tests scanner rules, hooks and hook installation in temporary repositories; needs the scanner image already present. |
| `tests/test_setup_remotes.sh` | Tests remote setup and tag fetching with a local repository in place of upstream. |
| `tests/test_sol_capabilities.py` | Checks Codex Sol capability lookups with the pinned LiteLLM image and startup hooks. |
| `tests/test_update_upstream.py` | Tests stable discovery and private update pull requests offline with temporary Git repositories. |
| `tests/test_switch_codex_order.py` | Checks order changes, confirmation, backups and deployment refusals with simulated Docker and real Compose rendering. |
| `tests/test_sync_local_models.py` | Checks that local-model refreshes keep the dedicated embedding route. |

### Environment variables and build arguments

The tables list configuration inputs, not temporary variables inside the scripts.
The defaults come from `.env.example`, the Compose files, `docker-bake.hcl` and the scripts.
A comment in `.env.example` is an optional setting, not an active value.

Compose and route settings (`.env`):

| Variable | Default | Effect |
| --- | --- | --- |
| `LITELLM_MASTER_KEY` | Empty in the example; required by Compose | Gives administrator access to the gateway. Step 4 generates it. |
| `LITELLM_SALT_KEY` | Empty in the example; required by Compose | Encrypts credentials in the database. Keep the generated value unchanged. |
| `POSTGRES_PASSWORD` | Empty in the example; required by Compose | Authenticates the database user and forms part of `DATABASE_URL`. |
| `UI_PASSWORD` | Empty in the example; required by Compose | Authenticates the admin UI login. Step 4 generates it. |
| `UI_USERNAME` | `admin` | Names the admin UI user. |
| `CODEX_MASTER_KEY` | Empty in the example; generated in step 4 | Authenticates gateway requests to Codex services; copy it into `secrets/codex.env`. |
| `COPILOT_MASTER_KEY` | Empty in the example; generated in step 4 | Authenticates gateway requests to Copilot; copy it into `secrets/copilot.env`. |
| `OPENROUTER_API_KEY` | Empty | Authenticates the `openrouter/*` route. |
| `LOCAL_API_KEY` | `local-no-key` | Supplies the key for local model routes. |
| `LOCAL_API_BASE` | `http://local-llm.example:8080/v1` | Supplies the endpoint for `local/example-model`. |
| `ANTHROPIC_API_KEY` | Not set | Supplies the separate Anthropic credential; the example comment has a placeholder only. |
| `GATEWAY_CONFIG` | Compose: `./config/gateway.example.yaml`; scripts: `.local/config/gateway.yaml` | Selects the gateway configuration. Set the host path before you recreate the gateway. |
| `COPILOT_CONFIG` | `./config/copilot.yaml` | Selects the configuration that `compose.copilot.yaml` mounts. |
| `GATEWAY_PORT` | `127.0.0.1:4321` | Sets the published host address and port; the container port stays 4000. |
| `LOCAL_ENDPOINTS` | Not set | Gives `scripts/sync-local-models.py` comma-separated `name=url` pairs. |
| `LOCAL_EMBEDDING_MODEL` | Not set | Names the dedicated embedding model; requires `LOCAL_EMBEDDING_BASE`. |
| `LOCAL_EMBEDDING_BASE` | Not set | Gives the dedicated embedding endpoint; requires `LOCAL_EMBEDDING_MODEL`. |
| `LOCAL_EMBEDDING_PROVIDER` | First endpoint name | Selects the provider name of the dedicated embedding route. |
| `LOCAL_ONLY_ROUTES` | Not set | Names comma-separated routes that must never reach a model outside the private network. |
| `GATEWAY_IMAGE` | `litellm-gateway:local` | Selects the image of every service except `database`. |
| `BASE_IMAGE` | The digest pin in `Dockerfile` | Selects the upstream image for a Compose build. Bake has the same pin. |
| `COMPOSE_FILE` | Not set: Compose reads `compose.yaml` | Lists Compose files separated by `:`. Keep the host override file last. |

`compose.yaml` also sets these container variables. They are not additional host inputs.

| Variable | Value | Effect |
| --- | --- | --- |
| `HOME` | `/tmp` | Gives the proxy process a writable home path. |
| `LITELLM_LOCAL_MODEL_COST_MAP` | `True` | Uses the cost map in the image. |
| `LITELLM_TELEMETRY` | `False` | Disables LiteLLM telemetry (older name). |
| `LITELLM_TELEMETRY_DISABLED` | `true` | Disables the telemetry package of LiteLLM 1.108.0 and later. The image sets it. |
| `LITELLM_OFFLINE_MODE` | `true` | LiteLLM uses its bundled copies instead of the catalogs it fetches on its own, for example the Codex model catalog from GitHub. The image sets it; [docs/image.md](docs/image.md) lists what it turns off. |
| `LITELLM_DISABLE_NO_REDIS_WARNING` | `true` | Suppresses the Redis warning for a single-process proxy. |
| `CHATGPT_TOKEN_DIR` | `/tokens` | Names the token directory for the shared proxy configuration. |
| `DATABASE_URL` | Built from `POSTGRES_PASSWORD`, host `database`, port 5432 and database `litellm` | Connects the gateway to Postgres. |
| `POSTGRES_DB`, `POSTGRES_USER` | `litellm` | Name the Postgres database and user. |

Build inputs (`scripts/build.sh`, `docker-bake.hcl` and `Dockerfile`):

| Variable or argument | Default | Effect |
| --- | --- | --- |
| `REGISTRY` | Empty | Adds the registry prefix to the image name. |
| `IMAGE_NAME` | `litellm-gateway` | Sets the image name. |
| `LITELLM_VERSION` | `1.114.2` | Sets the tag and LiteLLM version label; change it with `BASE_IMAGE`. |
| `PORTABLE_VERSION` | Script: Git release description; direct bake: `0` | Sets the portable part of the image version. |
| `TAG` | `<LITELLM_VERSION>-p<PORTABLE_VERSION>` | Sets the image tag. |
| `BASE_IMAGE` | The pin in `docker-bake.hcl`, equal to `Dockerfile` | Selects the LiteLLM base image; a mirror must keep its digest. |
| `BASE_NAME`, `BASE_DIGEST` | Bake splits `BASE_IMAGE` at `@` | Set the base-image labels as Dockerfile arguments, not separate bake inputs. |
| `PYTHON_IMAGE` | The digest pin in `docker-bake.hcl`, equal to `Dockerfile` | Supplies Python only for the pytest install stage. |
| `PIP_INDEX_URL` | `https://pypi.org/simple` | Selects the package index for the test target. |
| `PIP_CA_FILE` | Not set | Supplies a readable CA bundle through the BuildKit secret `pip-ca`. Relative paths start at the caller directory. |
| `SOURCE_URL` | Empty | Sets `org.opencontainers.image.source`; use the public repository URL. |
| `PROVENANCE` | `false` | Sets the release attestation: `false`, `min` or `max`. |
| `SOURCE_DATE_EPOCH` | Script: commit time; direct Dockerfile: `0` | Sets file times and supplies the time for `CREATED`. |
| `REVISION` | Script: `HEAD`, with `-dirty` for changes; direct bake: `unknown` | Sets the revision label. The script replaces an environment value. |
| `CREATED` | Script: UTC time from `SOURCE_DATE_EPOCH`; direct bake: Unix epoch | Sets the creation-time label. The script replaces an environment value. |
| `BUILDX_BUILDER` | Current Docker builder | Selects the Buildx builder; `scripts/build.sh --builder NAME` gives an explicit selection. |

Scan inputs (`scripts/scan.sh`):

| Variable | Default | Effect |
| --- | --- | --- |
| `GITLEAKS_IMAGE` | The pinned image reference in step 9 | Selects a scanner image, for example a mirror. The scanner never pulls it. |
| `SCAN_ENGINE` | `auto` | Uses Docker when available, else the pinned `gitleaks` binary. `docker` and `binary` select one engine. |
| `SCAN_REF` | Current branch and tags | Sets the ref used to choose the default scan level. |
| `SCAN_NAME_PREFIX` | `scan-` | Sets the name prefix of helper containers. |
| `SCAN_IMAGE_METHOD` | `mount` | Selects image mounting for a full-image scan; another value uses the export fallback. |
| `TMPDIR` | `/tmp` | Holds temporary files for scans, promotion and tests. |

Promotion and prerequisites:

| Variable or option | Default | Effect |
| --- | --- | --- |
| `PORTABLE_PUBLISH_NAME` | `litellm-gateway portable` | Sets the promotion author, committer and tagger name; `--name` takes precedence. |
| `PORTABLE_PUBLISH_EMAIL` | The neutral `.invalid` address in `scripts/promote.sh` | Sets the promotion identity address; `--email` takes precedence. |
| `PATH` | The caller environment | Selects the tools that `scripts/check-prereqs.sh` checks. Node must have major version 24. |
| `DOCKER_HOST` | Not set by the check | Points Docker commands at the Podman socket; the Podman check prints a note when it is absent. |
| `--runtime docker` / `--runtime podman` | Docker if its CLI exists, else Podman | Selects the prerequisite runtime checks. Podman needs version 4.0 or later and a Compose provider. |

`scripts/check-prereqs.sh` exposes no environment override for its minimum versions.
[docs/branches.md](docs/branches.md) gives the promotion options and approval rules.

### Documents

| Document | Subject |
| --- | --- |
| [README.md](README.md) | The quick start, branch rules and document list. |
| [docs/branches.md](docs/branches.md) | Branches, tags, publication remotes and the release procedure. |
| [docs/remotes.md](docs/remotes.md) | Fetch-only upstream setup and comparison of upstream releases. |
| [docs/host-configuration.md](docs/host-configuration.md) | `.env`, the host gateway file and the host override file. |
| [docs/image.md](docs/image.md) | Image content, build targets, variables, tags and `model_info` for a new model. |
| [docs/secret-handling.md](docs/secret-handling.md) | Secret and host-value scans, public checks and Git hooks. |
| [docs/mac.md](docs/mac.md) | Podman on a Mac, the Colima alternative and TLS inspection. |
| [docs/ci.md](docs/ci.md) | Daily Forgejo image updates, private pull requests, pipeline requirements and checks. |
| [docs/operations.md](docs/operations.md) | Secret handling, backup, recovery and base-image updates. |
| [docs/codex-services.md](docs/codex-services.md) | The supported account-service design, logins, reauthorization and quota router. |
| [docs/codex-accounts.md](docs/codex-accounts.md) | The optional prototype for several ChatGPT accounts in one process. |
| [docs/anthropic.md](docs/anthropic.md) | The separate Anthropic credential and its limits. |
| [docs/copilot.md](docs/copilot.md) | The Copilot service, login, token directory and gateway routes. |
| [docs/decision-routes.md](docs/decision-routes.md) | Pass-through routes to decision services. |
| [docs/decision-router.md](docs/decision-router.md) | The prototype router for the virtual model `auto`. |
| [docs/architecture.html](docs/architecture.html) | The interactive architecture graph, built from `docs/diagrams/architecture-graph.json`. |
| [docs/adr/0001-public-history-new-root.md](docs/adr/0001-public-history-new-root.md) | The decision to start public history from a new root. |
| [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) | The development issue tracker and the rules for agent access. |
| [docs/examples/Caddyfile.fragment](docs/examples/Caddyfile.fragment) | An example Caddy reverse-proxy route. |
| [tests/README.md](tests/README.md) | Test commands, requirements and limits. |

## How to update this file for a new portable release

Check these parts for each release of `portable`. The right column names the source of truth.

| Part of this file | Source |
| --- | --- |
| LiteLLM version, the digest of the base image and the size of the gateway image | `Dockerfile`, `docker-bake.hcl`, `docker image inspect <built-gateway-image> --format '{{.Size}}'` (bytes) |
| Postgres digest and major version | `compose.yaml` |
| Scanner version and digest | `scripts/scan.sh` |
| Minimum tool versions | [README.md](README.md), section "Quick start" |
| Script names, options and the output lines that this file quotes | `scripts/` |
| Keys of `.env` and the list of generated keys | `.env.example`, `GENERATED` in `scripts/create-env.py` |
| Services, ports, mounts, network and volume | `compose.yaml`, `compose.codex.yaml`, `compose.copilot.yaml` |
| Lists of the hooks, the routers and the configuration files | `image/hooks/`, `image/routers/`, `config/`, [docs/image.md](docs/image.md) |
| External hosts of the logins | The provider source of the pinned LiteLLM image |
| Each line that starts with "Not verified" | Remove it when a run verifies the statement, for example a run on a Mac. |

Keep the file generic: placeholders only, no host name, no account name and no private path.

To refresh the file:

1. Compare the quick start of [README.md](README.md) with the nine steps.
   Keep each command; this file also separates the optional hooks and the provider keys.
2. Compare each row of the table with its source.
   Change the text where the source changed, including the inventories in [Reference](#reference).
3. Check each repository path with `git ls-files`.
   Each relative link must name an existing file, and each anchor must match a heading of that file.
4. Stage the changed files with `git add EXPLAINER.md README.md docs/branches.md`.
   The checks read staged content as well as tracked working-tree content.
5. Run `sh scripts/public_check.sh --level fail tree`.
   The exit code must be 0.
6. Run `scripts/scan.sh --level fail tree`.
   The exit code must be 0.
7. Run `sh tests/test_check_prereqs.sh`.
   The last line must be `all tests passed`, with exit code 0.
