import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
import quota_router as router


def quota_payload(used=2, reset=2000, secondary=None):
    return {"rate_limit": {"allowed": used < 100, "limit_reached": used >= 100,
                           "primary_window": {"used_percent": used, "reset_at": reset,
                                              "limit_window_seconds": 18000},
                           "secondary_window": secondary}}


def write_token(directory, name):
    path = Path(directory) / name
    path.mkdir(parents=True, exist_ok=True)
    (path / "auth.json").write_text(json.dumps({"access_token": "secret-token", "account_id": "secret-account"}))
    return path / "auth.json"


class OrderTests(unittest.TestCase):
    def test_default_order(self):
        self.assertEqual(router.account_order(None), ["codex3", "codex2", "codex1"])

    def test_custom_order(self):
        self.assertEqual(router.account_order(" codex1 ,codex2"), ["codex1", "codex2"])

    def test_single_account_order(self):
        self.assertEqual(router.account_order("codex1"), ["codex1"])

    def test_rejects_bad_orders(self):
        for value in ("codex2,codex2", "codex2,other", "codex0,codex1", "", ","):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                router.account_order(value)


class WindowTests(unittest.TestCase):
    def test_available(self):
        self.assertEqual(router.exhausted_until(quota_payload(), 1000), 0)

    def test_five_hour_exhaustion(self):
        self.assertEqual(router.exhausted_until(quota_payload(100), 1000), 2000)

    def test_weekly_exhaustion(self):
        payload = quota_payload(2, secondary={"used_percent": 100, "reset_at": 9000})
        self.assertEqual(router.exhausted_until(payload, 1000), 9000)

    def test_both_exhausted(self):
        payload = quota_payload(100, secondary={"used_percent": 100, "reset_at": 9000})
        self.assertEqual(router.exhausted_until(payload, 1000), 9000)

    def test_reset_after(self):
        payload = {"rate_limit": {"primary_window": {"used_percent": 100, "reset_after_seconds": 500}}}
        self.assertEqual(router.exhausted_until(payload, 1000), 1500)

    def test_missing_data(self):
        with self.assertRaises(ValueError):
            router.exhausted_until({}, 1000)


class QuotaTests(unittest.IsolatedAsyncioTestCase):
    async def test_reset_returns_to_account_and_cache(self):
        now = [1000]
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(200, json=quota_payload(100 if now[0] < 2000 else 0))
        with tempfile.TemporaryDirectory() as tmp:
            path = write_token(tmp, "codex2")
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                quota = router.Quota(client, "codex2", path, clock=lambda: now[0])
                self.assertFalse(await quota.usable())
                now[0] = 1030
                self.assertFalse(await quota.usable())
                self.assertEqual(len(calls), 1)
                # While blocked, re-validate once per CACHE_SECONDS.
                now[0] = 1500
                self.assertFalse(await quota.usable())
                self.assertEqual(len(calls), 2)
                now[0] = 2001
                self.assertTrue(await quota.usable())
                self.assertTrue(await quota.usable())
                self.assertEqual(len(calls), 3)

    async def test_missing_token_skips_account(self):
        # No login file: the account cannot serve. It is skipped, not blocked.
        async with httpx.AsyncClient() as client:
            quota = router.Quota(client, "codex3", "/nonexistent/auth.json", clock=lambda: 1000)
            with self.assertLogs("quota_router", "INFO") as logs:
                self.assertFalse(await quota.usable())
            self.assertIn("codex3 skipped source=no-login", logs.output[0])
            self.assertFalse(quota.logged_in())
            self.assertEqual((quota.blocked_until, quota.block_reason), (0, None))

    async def test_placeholder_token_skips_account(self):
        # A worker that waits for a device code writes only device_code_requested_at.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.json"
            path.write_text(json.dumps({"device_code_requested_at": 1000.0}))
            async with httpx.AsyncClient() as client:
                quota = router.Quota(client, "codex3", path, clock=lambda: 1000)
                self.assertFalse(quota.logged_in())
                self.assertFalse(await quota.usable())
            path.write_text("not json")
            async with httpx.AsyncClient() as client:
                self.assertFalse(router.Quota(client, "codex3", path).logged_in())

    async def test_usage_failure_keeps_account_usable(self):
        # A login exists but the usage check fails: the worker gets the request.
        def handler(request):
            return httpx.Response(500)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_token(tmp, "codex2")
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                quota = router.Quota(client, "codex2", path, clock=lambda: 1000)
                self.assertTrue(await quota.usable())

    async def test_retry_after_without_usage_is_bounded(self):
        # Unknown usage: a 429 blocks for at most CACHE_SECONDS.
        with tempfile.TemporaryDirectory() as tmp:
            path = write_token(tmp, "codex2")
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as client:
                quota = router.Quota(client, "codex2", path, clock=lambda: 1000)
                await quota.rate_limited(429, {'retry-after': '300'}, b'{}')
                self.assertEqual(quota.blocked_until, 1000 + router.CACHE_SECONDS)
                self.assertEqual(quota.block_reason, '429')
                self.assertFalse(await quota.usable())


class BlockTests(unittest.IsolatedAsyncioTestCase):
    """Block and unblock decisions, re-validation and 429 bounds."""

    async def run_quota(self, test):
        self.now = [1000]
        self.calls = []
        self.payload = [quota_payload(0)]
        def handler(request):
            self.calls.append(request)
            if isinstance(self.payload[0], int):
                return httpx.Response(self.payload[0])
            return httpx.Response(200, json=self.payload[0])
        with tempfile.TemporaryDirectory() as tmp:
            path = write_token(tmp, "codex2")
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                await test(router.Quota(client, "codex2", path, clock=lambda: self.now[0]))

    async def test_usage_block_is_logged_without_secrets(self):
        async def test(quota):
            self.payload[0] = quota_payload(2, secondary={'used_percent': 100, 'reset_at': 9000})
            with self.assertLogs('quota_router', 'INFO') as logs:
                self.assertFalse(await quota.usable())
            text = '\n'.join(logs.output)
            self.assertIn('codex2 block source=usage', text)
            self.assertIn('blocked_until=1970-01-01T02:30:00+00:00', text)
            self.assertIn('secondary_window.used_percent=100', text)
            self.assertNotIn('secret', text)
            self.assertEqual((quota.block_reason, quota.blocked_since), ('usage', 1000))
        await self.run_quota(test)

    async def test_revalidation_clears_block(self):
        async def test(quota):
            self.payload[0] = quota_payload(2, secondary={'used_percent': 100, 'reset_at': 9000})
            self.assertFalse(await quota.usable())
            self.payload[0] = quota_payload(0)
            self.now[0] = 1000 + router.CACHE_SECONDS - 1
            self.assertFalse(await quota.usable())
            self.assertEqual(len(self.calls), 1)
            self.now[0] = 1000 + router.CACHE_SECONDS
            with self.assertLogs('quota_router', 'INFO') as logs:
                self.assertTrue(await quota.usable())
            self.assertIn('codex2 unblock source=usage', logs.output[0])
            self.assertEqual(len(self.calls), 2)
            self.assertEqual((quota.blocked_until, quota.block_reason, quota.blocked_since), (0, None, None))
        await self.run_quota(test)

    async def test_revalidation_failure_keeps_block(self):
        async def test(quota):
            self.payload[0] = quota_payload(100, reset=9000)
            self.assertFalse(await quota.usable())
            for status in (500, 401):
                self.payload[0] = status
                self.now[0] += router.CACHE_SECONDS
                with self.assertLogs('quota_router', 'INFO') as logs:
                    self.assertFalse(await quota.usable())
                self.assertIn('block kept source=usage-check-failed', logs.output[0])
                self.assertEqual(quota.blocked_until, 9000)
            self.assertEqual(len(self.calls), 3)
        await self.run_quota(test)

    async def test_revalidation_still_exhausted_keeps_block(self):
        async def test(quota):
            self.payload[0] = quota_payload(100, reset=9000)
            self.assertFalse(await quota.usable())
            self.now[0] += router.CACHE_SECONDS
            self.assertFalse(await quota.usable())
            self.assertEqual((quota.blocked_until, quota.block_reason, quota.blocked_since), (9000, 'usage', 1000))
        await self.run_quota(test)

    async def test_429_on_healthy_account_is_short(self):
        async def test(quota):
            body = json.dumps({'error': {'resets_at': 1000 + 48 * 3600}}).encode()
            with self.assertLogs('quota_router', 'INFO') as logs:
                await quota.rate_limited(429, {'retry-after': '172800'}, body)
            self.assertEqual(quota.blocked_until, 1000 + router.CACHE_SECONDS)
            self.assertIn('source=429', logs.output[0])
            self.assertIn('status=429', logs.output[0])
            self.assertIn('retry-after=172800', logs.output[0])
            self.assertIn('resets_at=1970-01-03T00:16:40+00:00', logs.output[0])
            # The next check after CACHE_SECONDS finds the account healthy.
            self.now[0] += router.CACHE_SECONDS
            self.assertTrue(await quota.usable())
            self.assertIsNone(quota.block_reason)
        await self.run_quota(test)

    async def test_429_not_later_than_usage_reset(self):
        async def test(quota):
            self.payload[0] = quota_payload(2, secondary={'used_percent': 100, 'reset_at': 9000})
            await quota.rate_limited(429, {}, json.dumps({'error': {'resets_at': 99999}}).encode())
            self.assertEqual(quota.blocked_until, 9000)
            self.assertEqual(quota.block_reason, '429')
        await self.run_quota(test)

    async def test_429_retry_after_within_exhausted_window(self):
        async def test(quota):
            self.payload[0] = quota_payload(100, reset=9000)
            await quota.rate_limited(429, {'retry-after': '300'}, b'not json')
            self.assertEqual(quota.blocked_until, 1300)
        await self.run_quota(test)

    async def test_expired_block_is_logged(self):
        async def test(quota):
            await quota.rate_limited(429, {}, b'{}')
            self.now[0] += router.CACHE_SECONDS
            with self.assertLogs('quota_router', 'INFO') as logs:
                self.assertTrue(await quota.usable())
            self.assertIn('codex2 unblock source=expired was=429', logs.output[0])
        await self.run_quota(test)


class ProxyTests(unittest.TestCase):
    """Requests through the app with the default order codex3, codex2, codex1."""

    def invoke(self, responses, payload=None, blocked=(), logins=("codex3", "codex2"),
               capture=None, order=None, exhausted=(), path='chat/completions'):
        calls = []
        def handler(request):
            calls.append(request.url.host)
            if capture is not None:
                capture.append(request.content)
            reply = responses[len(calls)-1]
            if isinstance(reply, httpx.HTTPError):
                raise reply
            if isinstance(reply, httpx.Response):
                return reply
            code, content = reply
            content_type = 'text/event-stream' if content.startswith(b'data:') else 'application/json'
            return httpx.Response(code, content=content, headers={'content-type': content_type})
        with tempfile.TemporaryDirectory() as tmp:
            for name in logins:
                write_token(tmp, name)
            env = {'CODEX_MASTER_KEY': 'test-key', 'CODEX_TOKEN_DIR': tmp}
            with patch.dict('os.environ', env):
                os.environ.pop('CODEX_ACCOUNT_ORDER', None)
                if order is not None:
                    os.environ['CODEX_ACCOUNT_ORDER'] = order
                with TestClient(router.app) as client:
                    original = router.app.state.client
                    mock = httpx.AsyncClient(transport=httpx.MockTransport(handler))
                    router.app.state.client = mock
                    for name, q in router.app.state.router.quotas.items():
                        q.available = None if name in exhausted else True
                        q.checked = q.clock()
                        q.blocked_until = q.clock() + 60 if name in blocked else 0
                        q.usage = AsyncMock(return_value=quota_payload(
                            100 if name in exhausted else 0, reset=q.clock() + 3600))
                    try:
                        result = client.post('/v1/' + path, headers={'Authorization': 'Bearer test-key'},
                                             json=payload or {'model': 'test', 'messages': []})
                        self.quotas = router.app.state.router.quotas
                    finally:
                        client.portal.call(mock.aclose)
                        router.app.state.client = original
        return result, calls

    def test_primary_only(self):
        result, calls = self.invoke([(200, b'{"choices": []}')])
        self.assertEqual(calls, ['codex3'])
        self.assertEqual(result.headers['x-codex-account'], 'codex3')

    def test_both_blocked_select_last(self):
        result, calls = self.invoke([(200, b'{}')], blocked=('codex3', 'codex2'))
        self.assertEqual(calls, ['codex1'])

    def test_blocked_preferred_selects_second(self):
        result, calls = self.invoke([(200, b'{}')], blocked=('codex3',), logins=('codex3', 'codex2'))
        self.assertEqual(calls, ['codex2'])
        self.assertEqual(result.headers['x-codex-account'], 'codex2')

    def test_exhausted_preferred_selects_second(self):
        result, calls = self.invoke([(200, b'{}')], exhausted=('codex3',))
        self.assertEqual(calls, ['codex2'])
        self.assertEqual(self.quotas['codex3'].block_reason, 'usage')

    def test_both_exhausted_select_last(self):
        result, calls = self.invoke([(200, b'{}')], exhausted=('codex3', 'codex2'))
        self.assertEqual(calls, ['codex1'])
        self.assertTrue(all(q.block_reason == 'usage' for q in self.quotas.values()))
        self.assertNotIn('codex1', self.quotas)

    def test_missing_preferred_login_selects_second(self):
        result, calls = self.invoke([(200, b'{}')], logins=('codex2',))
        self.assertEqual(calls, ['codex2'])
        self.assertEqual(result.headers['x-codex-account'], 'codex2')
        self.assertEqual(self.quotas['codex3'].usage.await_count, 0)

    def test_both_missing_logins_select_last(self):
        result, calls = self.invoke([(200, b'{}')], logins=())
        self.assertEqual(calls, ['codex1'])
        self.assertTrue(all(q.usage.await_count == 0 for q in self.quotas.values()))

    def test_429_falls_back_once_without_preferred_login(self):
        result, calls = self.invoke([(429, b'{}'), (200, b'{}')], logins=('codex2',))
        self.assertEqual(calls, ['codex2', 'codex1'])
        self.assertEqual(result.headers['x-codex-account'], 'codex1')

    def test_429_moves_to_second_account(self):
        result, calls = self.invoke([(429, b'{}'), (200, b'{}')], logins=('codex3', 'codex2'))
        self.assertEqual(calls, ['codex3', 'codex2'])
        self.assertEqual(result.headers['x-codex-account'], 'codex2')
        self.assertEqual(self.quotas['codex3'].block_reason, '429')
        self.assertIsNone(self.quotas['codex2'].block_reason)

    def test_429_cascades_through_all_accounts(self):
        result, calls = self.invoke([(429, b'{}'), (429, b'{}'), (200, b'{}')], logins=('codex3', 'codex2'))
        self.assertEqual(calls, ['codex3', 'codex2', 'codex1'])
        self.assertEqual(result.headers['x-codex-account'], 'codex1')
        self.assertEqual(self.quotas['codex3'].block_reason, '429')
        self.assertEqual(self.quotas['codex2'].block_reason, '429')

    def test_all_exhausted_no_loop(self):
        result, calls = self.invoke([(429, b'{}'), (429, b'{}'), (429, b'{}')], logins=('codex3', 'codex2'))
        self.assertEqual(result.status_code, 429)
        self.assertEqual(calls, ['codex3', 'codex2', 'codex1'])
        self.assertNotIn('codex1', self.quotas)

    def test_custom_order(self):
        result, calls = self.invoke([(429, b'{}'), (200, b'{}')], logins=('codex1',), order='codex1,codex2')
        self.assertEqual(calls, ['codex1', 'codex2'])
        self.assertEqual(set(self.quotas), {'codex1'})

    def test_single_account_returns_its_429_without_fallback(self):
        result, calls = self.invoke([(429, b'{}')], order="codex1")
        self.assertEqual(result.status_code, 429)
        self.assertEqual(calls, ["codex1"])
        self.assertEqual(result.headers["x-codex-account"], "codex1")
        self.assertEqual(self.quotas, {})

    def test_single_account_status(self):
        with patch.dict("os.environ", {"CODEX_MASTER_KEY": "test-key", "CODEX_ACCOUNT_ORDER": "codex1"}), \
                TestClient(router.app) as client:
            result = client.get("/routing/status", headers={"Authorization": "Bearer test-key"})
        self.assertEqual(result.status_code, 200)
        body = result.json()
        self.assertEqual(body["order"], ["codex1"])
        self.assertEqual(body["preferred_account"], "codex1")
        self.assertEqual(body["selected_account"], "codex1")
        self.assertEqual(set(body["accounts"]), {"codex1"})
        self.assertFalse(body["accounts"]["codex1"]["usage_checked"])
        self.assertEqual(body["codex1_blocked_until"], 0)
        self.assertIsNone(body["block_reason"])
        self.assertIsNone(body["blocked_since"])

    def test_previous_default_is_an_explicit_custom_order(self):
        result, calls = self.invoke([(429, b'{}'), (429, b'{}'), (200, b'{}')],
                                    order='codex2,codex3,codex1')
        self.assertEqual(calls, ['codex2', 'codex3', 'codex1'])

    def test_other_errors_do_not_spend_later_accounts(self):
        for status in (400, 401, 403, 500):
            result, calls = self.invoke([(status, b'{}')], logins=('codex3', 'codex2'))
            self.assertEqual(result.status_code, status)
            self.assertEqual(calls, ['codex3'])

    def test_network_error_does_not_spend_later_accounts(self):
        result, calls = self.invoke([httpx.ConnectError('unavailable')])
        self.assertEqual(result.status_code, 502)
        self.assertEqual(calls, ['codex3'])

    def test_partial_stream_is_not_retried(self):
        result, calls = self.invoke([(200, b'data: partial\n\n')],
                                    payload={'model': 'test', 'stream': True})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.text, 'data: partial\n\n')
        self.assertEqual(calls, ['codex3'])

    def test_stream_error_after_first_bytes_is_not_retried(self):
        class FailingStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'data: partial\n\n'
                raise httpx.ReadError('interrupted stream')
        sent = []
        response = httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=FailingStream())
        with self.assertRaises(httpx.ReadError):
            self.invoke([response], payload={'model': 'test', 'stream': True}, capture=sent)
        self.assertEqual(len(sent), 1)

    def test_streaming(self):
        result, calls = self.invoke([(200, b'data: ok\n\ndata: [DONE]\n\n')],
                                    payload={'model': 'test', 'stream': True})
        self.assertIn('data: [DONE]', result.text)
        self.assertEqual(calls, ['codex3'])

    def test_nonstream_aggregation(self):
        chunk = {'id': 'chatcmpl-test', 'object': 'chat.completion.chunk', 'created': 1000,
                 'model': 'gpt-5.6-luna', 'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': 'OK'}, 'finish_reason': 'stop'}]}
        chunk['usage'] = {'prompt_tokens': 10, 'completion_tokens': 1, 'total_tokens': 11}
        content = ('data: ' + json.dumps(chunk) + '\n\ndata: [DONE]\n\n').encode()
        result, calls = self.invoke([(200, content)])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['choices'][0]['message']['content'], 'OK')
        self.assertEqual(result.json()['usage']['total_tokens'], 11)
        self.assertEqual(calls, ['codex3'])

    def test_partial_nonstream_is_not_retried(self):
        result, calls = self.invoke([(200, b'data: {}\n\n')])
        self.assertEqual(result.status_code, 502)
        self.assertEqual(calls, ['codex3'])

    def test_session_id_derived_from_prefix(self):
        base = {'model': 'gpt-6-luna', 'messages': [{'role': 'system', 'content': 'rules'}, {'role': 'user', 'content': 'first'}]}
        longer = {**base, 'messages': base['messages'] + [{'role': 'assistant', 'content': 'a'}, {'role': 'user', 'content': 'second'}]}
        other = {**base, 'messages': [{'role': 'system', 'content': 'other rules'}, {'role': 'user', 'content': 'first'}]}
        self.assertEqual(router.cache_session_id(base), router.cache_session_id(longer))
        self.assertNotEqual(router.cache_session_id(base), router.cache_session_id(other))
        self.assertTrue(router.cache_session_id(base).startswith('prefix-'))
        responses = {'model': 'gpt-6-luna', 'instructions': 'rules', 'input': [{'role': 'user', 'content': 'first'}]}
        self.assertEqual(router.cache_session_id(responses),
                         router.cache_session_id({**responses, 'input': responses['input'] + [{'role': 'user', 'content': 'second'}]}))

    def test_session_id_from_client_is_kept(self):
        self.assertEqual(router.cache_session_id({'litellm_session_id': 'pi-session'}), 'pi-session')
        self.assertEqual(router.cache_session_id({'extra_body': {'litellm_session_id': 'pi-session'}}), 'pi-session')

    def test_upstream_request_carries_session_id(self):
        sent = []
        result, calls = self.invoke([(200, b'{"choices": []}')], payload={'model': 'test', 'messages': [{'role': 'user', 'content': 'hi'}]}, capture=sent)
        self.assertEqual(calls, ['codex3'])
        body = json.loads(sent[0])
        self.assertTrue(body['litellm_session_id'].startswith('prefix-'))
        self.assertTrue(body['stream'])

    def test_nonstream_chat_asks_the_account_for_usage(self):
        sent = []
        chat = {'model': 'test', 'messages': [{'role': 'user', 'content': 'hi'}]}
        self.invoke([(200, b'{"choices": []}')], payload=chat, capture=sent)
        self.assertEqual(json.loads(sent[0])['stream_options'], {'include_usage': True})
        # Other stream options of a non-stream client stay; only include_usage is forced.
        for options, expected in (({'include_usage': False, 'include_obfuscation': False},
                                   {'include_usage': True, 'include_obfuscation': False}),
                                  ('not an object', {'include_usage': True}),
                                  (None, {'include_usage': True})):
            sent.clear()
            self.invoke([(200, b'{"choices": []}')], payload={**chat, 'stream_options': options}, capture=sent)
            self.assertEqual(json.loads(sent[0])['stream_options'], expected)
        # A streaming client keeps its own stream options; the Responses path has none.
        for payload, path in (({**chat, 'stream': True}, 'chat/completions'),
                              ({'model': 'test', 'input': 'hi'}, 'responses')):
            sent.clear()
            self.invoke([(200, b'{"choices": []}')], payload=payload, capture=sent, path=path)
            self.assertNotIn('stream_options', json.loads(sent[0]))

    def test_429_keeps_session_id_and_request_parameters(self):
        sent = []
        payload = {'model': 'test', 'messages': [{'role': 'user', 'content': 'hi'}],
                   'stream': True, 'reasoning_effort': 'xhigh', 'tool_choice': 'required',
                   'tools': [{'type': 'function', 'function': {'name': 'ping'}}],
                   'litellm_session_id': 'client-session'}
        result, calls = self.invoke([(429, b'{}'), (429, b'{}'), (200, b'data: [DONE]\n\n')],
                                    payload=payload, capture=sent)
        self.assertEqual(calls, ['codex3', 'codex2', 'codex1'])
        self.assertEqual(result.status_code, 200)
        self.assertEqual([json.loads(body) for body in sent], [payload] * 3)

    def test_continuation_rejected(self):
        result, calls = self.invoke([], payload={'previous_response_id': 'resp_test'})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(calls, [])

    def test_status_reports_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_token(tmp, 'codex3')
            with patch.dict('os.environ', {'CODEX_MASTER_KEY': 'test-key', 'CODEX_TOKEN_DIR': tmp}), TestClient(router.app) as client:
                q = router.app.state.router.quotas['codex3']
                now = q.clock()
                q.blocked_until, q.block_reason, q.blocked_since, q.checked = now + 30, '429', now, now
                body = client.get('/routing/status', headers={'Authorization': 'Bearer test-key'}).json()
                self.assertEqual(body['order'], ['codex3', 'codex2', 'codex1'])
                self.assertEqual(body['preferred_account'], 'codex3')
                self.assertEqual(body['selected_account'], 'codex1')
                self.assertEqual(body['block_reason'], '429')
                self.assertEqual(body['blocked_since'], router.iso(now))
                self.assertEqual(body['codex3_blocked_until'], now + 30)
                self.assertEqual(body['accounts']['codex3']['block_reason'], '429')
                self.assertTrue(body['accounts']['codex3']['logged_in'])
                self.assertFalse(body['accounts']['codex2']['logged_in'])
                self.assertFalse(body['accounts']['codex1']['usage_checked'])
                q.blocked_until, q.block_reason, q.blocked_since, q.available = 0, None, None, True
                body = client.get('/routing/status', headers={'Authorization': 'Bearer test-key'}).json()
                self.assertEqual((body['selected_account'], body['block_reason'], body['blocked_since']), ('codex3', None, None))
                self.assertNotIn('secret', json.dumps(body))

    def test_authentication(self):
        with patch.dict('os.environ', {'CODEX_MASTER_KEY': 'test-key'}), TestClient(router.app) as client:
            self.assertEqual(client.post('/v1/chat/completions', json={}).status_code, 401)
            self.assertEqual(client.get('/routing/status').status_code, 401)
            self.assertEqual(client.get('/health/liveliness').status_code, 200)


class TimeoutTests(unittest.TestCase):
    def test_default_deadline(self):
        with patch.dict('os.environ', {'CODEX_MASTER_KEY': 'test-key'}):
            os.environ.pop('CODEX_REQUEST_TIMEOUT_SECONDS', None)
            with TestClient(router.app):
                self.assertEqual(router.app.state.client.timeout.read, 180)
                self.assertEqual(router.app.state.client.timeout.connect, 10)

    def test_reads_deadline(self):
        with patch.dict('os.environ', {'CODEX_MASTER_KEY': 'test-key', 'CODEX_REQUEST_TIMEOUT_SECONDS': '555'}):
            with TestClient(router.app):
                self.assertEqual(router.app.state.client.timeout.read, 555)
                self.assertEqual(router.app.state.client.timeout.connect, 10)

    def test_rejects_bad_deadlines(self):
        for value in ['0', 'nan', 'inf', '3601', 'not-a-number']:
            with self.subTest(value=value), patch.dict('os.environ', {'CODEX_MASTER_KEY': 'test-key', 'CODEX_REQUEST_TIMEOUT_SECONDS': value}):
                with self.assertRaises((ValueError, RuntimeError)):
                    with TestClient(router.app):
                        pass

    def test_rejects_bad_order(self):
        with patch.dict('os.environ', {'CODEX_MASTER_KEY': 'test-key', 'CODEX_ACCOUNT_ORDER': ''}):
            with self.assertRaises(RuntimeError):
                with TestClient(router.app):
                    pass


if __name__ == '__main__':
    unittest.main()
