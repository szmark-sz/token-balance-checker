# -*- coding: utf-8 -*-
"""providers 查询逻辑的单元测试（模拟 HTTP 响应，不发真实请求）。

运行：python -m unittest test_providers -v
"""

import unittest
from unittest import mock

import providers


def fake_fetch_factory(mapping):
    """按 URL 关键字返回预置 JSON 的假 _fetch_json。"""

    def _fake(url, api_key):
        for keyword, payload in mapping.items():
            if keyword in url:
                if isinstance(payload, Exception):
                    raise payload
                return payload
        raise AssertionError("未预料的 URL: %s" % url)

    return _fake


class TestDeepSeek(unittest.TestCase):
    def test_balance_parsing(self):
        payload = {
            "is_available": True,
            "balance_infos": [
                {
                    "currency": "USD",
                    "total_balance": "42.10",
                    "granted_balance": "0.00",
                    "topped_up_balance": "42.10",
                }
            ],
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_factory({"user/balance": payload})):
            r = providers.query_balance("deepseek", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 42.10")
        self.assertIn("充值 42.10", r.detail)

    def test_unavailable_flag(self):
        payload = {
            "is_available": False,
            "balance_infos": [
                {"currency": "CNY", "total_balance": "0.00", "granted_balance": "-", "topped_up_balance": "0.00"}
            ],
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_factory({"user/balance": payload})):
            r = providers.query_balance("deepseek", "sk-x")
        self.assertTrue(r.ok)
        self.assertIn("余额不足", r.detail)


class TestOpenRouter(unittest.TestCase):
    def test_credits_and_key(self):
        mapping = {
            "credits": {"data": {"total_credits": 100.0, "total_usage": 25.5}},
            "auth/key": {
                "data": {
                    "label": "my-key",
                    "usage": 25.5,
                    "limit": None,
                    "limit_remaining": None,
                    "is_free_tier": False,
                }
            },
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_factory(mapping)):
            r = providers.query_balance("openrouter", "sk-or-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 74.50")
        self.assertEqual(r.used, "USD 25.50")
        self.assertEqual(r.total, "USD 100.00")

    def test_key_limit_preferred(self):
        mapping = {
            "credits": {"data": {"total_credits": 0, "total_usage": 3.0}},
            "auth/key": {"data": {"usage": 3.0, "limit": 10.0, "limit_remaining": 7.0, "is_free_tier": False}},
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_factory(mapping)):
            r = providers.query_balance("openrouter", "sk-or-x")
        self.assertEqual(r.balance, "USD 7.00")
        self.assertEqual(r.total, "USD 10.00")


class TestSiliconFlow(unittest.TestCase):
    def test_user_info(self):
        payload = {
            "code": 20000,
            "message": "Ok",
            "status": True,
            "data": {"balance": "18.5", "totalBalance": "20", "chargeBalance": "20", "status": "normal"},
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_factory({"user/info": payload})):
            r = providers.query_balance("siliconflow_intl", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 18.50")
        self.assertEqual(r.total, "USD 20.00")


class TestOpenAIBilling(unittest.TestCase):
    def test_remaining(self):
        mapping = {
            "subscription": {"hard_limit_usd": 120.0},
            "usage": {"total_usage": 3050},  # 美分 = $30.50
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_factory(mapping)):
            r = providers.query_balance("openai_billing", "sk-x", "https://relay.example.com/v1")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 89.50")
        self.assertEqual(r.used, "USD 30.50")
        self.assertEqual(r.total, "USD 120.00")

    def test_missing_base_url(self):
        r = providers.query_balance("openai_billing", "sk-x", "")
        self.assertFalse(r.ok)
        self.assertIn("Base URL", r.detail)


class TestErrors(unittest.TestCase):
    def test_invalid_key(self):
        with mock.patch.object(
            providers, "_fetch_json", side_effect=providers.QueryError("密钥无效或无权限（HTTP 401）")
        ):
            r = providers.query_balance("deepseek", "sk-bad")
        self.assertFalse(r.ok)
        self.assertIn("401", r.detail)

    def test_empty_key(self):
        r = providers.query_balance("deepseek", "")
        self.assertFalse(r.ok)

    def test_unknown_provider(self):
        r = providers.query_balance("nope", "sk-x")
        self.assertFalse(r.ok)


def fake_fetch_kw(mapping):
    """接受 **kwargs 的假 _fetch_json（新服务商会传 headers/auth）。"""

    def _fake(url, api_key, **_kw):
        for keyword, payload in mapping.items():
            if keyword in url:
                if isinstance(payload, Exception):
                    raise payload
                return payload
        raise AssertionError("未预料的 URL: %s" % url)

    return _fake


class TestMoonshot(unittest.TestCase):
    def test_balance(self):
        payload = {"code": 0, "data": {"available_balance": 25.5, "cash_balance": 20.0, "voucher_balance": 5.5}, "succeed": True}
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"users/me/balance": payload})):
            r = providers.query_balance("moonshot_cn", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "CNY 25.50")
        self.assertIn("代金券", r.detail)


class TestNovita(unittest.TestCase):
    def test_ten_thousandths_usd(self):
        payload = {"availableBalance": 123456, "cashBalance": 100000}
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"user/balance": payload})):
            r = providers.query_balance("novita", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 12.35")


class TestStability(unittest.TestCase):
    def test_credits(self):
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"user/balance": {"credits": 88.5}})):
            r = providers.query_balance("stability", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "88.50 credits")


class TestElevenLabs(unittest.TestCase):
    def test_characters(self):
        payload = {"character_count": 2500, "character_limit": 10000, "tier": "creator"}
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"subscription": payload})):
            r = providers.query_balance("elevenlabs", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "7500 字符")
        self.assertEqual(r.used, "2500 字符")
        self.assertEqual(r.total, "10000 字符")


class TestOpenAIAdmin(unittest.TestCase):
    def test_costs_sum(self):
        payload = {
            "object": "page",
            "data": [
                {"results": [{"amount": {"value": 1.5, "currency": "usd"}}]},
                {"results": [{"amount": {"value": 2.25, "currency": "usd"}}]},
            ],
            "has_more": False,
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"organization/costs": payload})):
            r = providers.query_balance("openai_admin", "sk-admin-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.used, "USD 3.75")
        self.assertEqual(r.balance, "")


class TestAnthropicAdmin(unittest.TestCase):
    def test_costs_cents(self):
        payload = {
            "data": [
                {"results": [{"amount": "150", "currency": "USD"}]},
                {"results": [{"amount": "250", "currency": "USD"}]},
            ],
            "has_more": False,
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"cost_report": payload})):
            r = providers.query_balance("anthropic_admin", "sk-ant-admin-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.used, "USD 4.00")


class TestCustomJson(unittest.TestCase):
    def test_dot_path_and_divisor(self):
        payload = {"data": {"balance": 50000, "used": 10000}}
        extra = {"balance_path": "data.balance", "used_path": "data.used", "divisor": "10000", "currency": "USD"}
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"example.com": payload})):
            r = providers.query_balance("custom_json", "sk-x", "https://example.com/balance", extra)
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 5.00")
        self.assertEqual(r.used, "USD 1.00")

    def test_list_index_path(self):
        payload = {"balances": [{"amount": "12.34"}]}
        extra = {"balance_path": "balances.0.amount"}
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"example.com": payload})):
            r = providers.query_balance("custom_json", "sk-x", "https://example.com/b", extra)
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "USD 12.34")

    def test_missing_path_config(self):
        r = providers.query_balance("custom_json", "sk-x", "https://example.com/b", {})
        self.assertFalse(r.ok)


class TestOpenCodeGo(unittest.TestCase):
    def test_usage_windows(self):
        payload = {
            "usage": {
                "rolling": {"status": "ok", "percent": 62, "resetsAt": "2026-12-03T10:00:00Z"},
                "weekly": {"status": "ok", "percent": 31, "resetsAt": "2026-12-08T00:00:00Z"},
                "monthly": {"status": "ok", "percent": 44, "resetsAt": "2026-12-15T00:00:00Z"},
            }
        }
        with mock.patch.object(providers, "_fetch_json", fake_fetch_kw({"zen/go/v1/usage": payload})):
            r = providers.query_balance("opencode_go", "sk-x")
        self.assertTrue(r.ok)
        self.assertEqual(r.balance, "56%")
        self.assertEqual(r.used, "44%")
        self.assertIn("5小时已用 62%", r.detail)


if __name__ == "__main__":
    unittest.main()
