# Anthropic credential

The route `anthropic/*` sends requests to Anthropic with a separate credential.
The credential is an Anthropic API key or a separate OAuth token of a subscription.
`scripts/enable-anthropic.py` installs it.

## Permission

LiteLLM 1.101.0 recognizes the prefixes of Anthropic OAuth tokens and sets a bearer authorization header.
The image pins LiteLLM 1.114.2 (`Dockerfile`).
A historical check in the 1.108.2 image with a fake token and no network gave `authorization: Bearer` and no `x-api-key` for a key that starts with `sk-ant-oat`.
In LiteLLM 1.111.1, 1.112.2 and 1.114.2 the native (Rust) client sends the `/v1/messages` requests of this provider; the other request forms stay on the Python client.
A check in the 1.110.2, 1.111.1, 1.112.2 and 1.114.2 images sent requests with fake keys to a stub in place of Anthropic, on a network with no route to the outside:
`/v1/messages` and `/v1/chat/completions` with and without streaming, `/v1/responses` and the token count, with and without `api_base`.

- A key that starts with `sk-ant-oat` gives `authorization: Bearer`, the OAuth value in `anthropic-beta` and no `x-api-key`.
- An API key gives `x-api-key` and no `authorization`.
- A beta header of the client stays. The gateway key of the client reaches the provider in no case.

Not verified: a request to Anthropic with LiteLLM 1.111.1, 1.112.2 or 1.114.2.
This technical support does not give permission to use a subscription through a third-party tool.
Use an Anthropic API key if your subscription does not permit this use.

## Install the credential

Do not copy an existing Claude Code OAuth token. The installer needs no refresh token.

1. For a separate subscription token, run `claude setup-token` with its own configuration directory. For an API key, skip this step.

   ```sh
   mkdir -p secrets/claude-login
   chmod 700 secrets/claude-login
   CLAUDE_CONFIG_DIR="$PWD/secrets/claude-login" claude setup-token
   ```

2. Install the credential. The script reads it through a hidden prompt, writes `ANTHROPIC_API_KEY` to `.env` with mode 0600 and adds the route `anthropic/*` to the host gateway file.

   ```sh
   python3 scripts/enable-anthropic.py
   ```

   Warning: do not paste the credential into a shell argument or a chat.

3. Recreate the gateway. The gateway reads `.env` only when the container starts.

   ```sh
   docker compose up -d --force-recreate --wait gateway
   ```

   With `--wait`, the command ends when the gateway is healthy. If it stops with an error, read `docker compose logs gateway`.

4. Test an available model. Replace `MODEL_ID` with an Anthropic model ID.

   ```sh
   python3 scripts/verify.py --model anthropic/MODEL_ID
   ```

The script accepts only a credential that starts with `sk-ant-` and has no white space.

Not verified: inference with a subscription token, and the permission of the provider.
The replacement of an OAuth token is manual. No refresh token is shared.
