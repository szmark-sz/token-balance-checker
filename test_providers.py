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


if __name__ == "__main__":
    unittest.main()
