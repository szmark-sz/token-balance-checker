# -*- coding: utf-8 -*-
"""
providers.py — 各服务商的余额/用量查询逻辑（纯标准库，无第三方依赖）。

每个服务商一个 query 函数，签名统一：
    query(api_key: str, base_url: str = "") -> BalanceResult

新增服务商只需在这里加一个函数，并在 PROVIDERS 里注册。
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

TIMEOUT = 30  # 秒


@dataclass
class BalanceResult:
    ok: bool
    balance: str = ""   # 剩余余额（带币种的展示文本）
    used: str = ""      # 已用金额（展示文本）
    total: str = ""     # 总额度（展示文本）
    detail: str = ""    # 备注 / 错误信息


class QueryError(Exception):
    """查询失败，message 为给用户看的中文说明。"""


def _fetch_json(url, api_key):
    """GET 一个 JSON 接口，返回解析后的 dict；失败抛 QueryError。"""
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + api_key,
            "Accept": "application/json",
            "User-Agent": "TokenBalanceChecker/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        msg = _extract_error_message(body)
        if e.code in (401, 403):
            raise QueryError("密钥无效或无权限（HTTP %d）%s" % (e.code, ("：" + msg) if msg else ""))
        raise QueryError("接口返回 HTTP %d%s" % (e.code, ("：" + msg) if msg else ""))
    except urllib.error.URLError as e:
        raise QueryError("网络连接失败：%s" % (e.reason,))
    except Exception as e:  # 超时等
        raise QueryError("请求失败：%s" % (e,))
    try:
        return json.loads(body)
    except ValueError:
        raise QueryError("接口返回的不是 JSON 数据")


def _extract_error_message(body):
    """尽量从错误响应体里提取一句可读信息。"""
    if not body:
        return ""
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()[:120]
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:120]
        if isinstance(err, str):
            return err[:120]
        if data.get("message"):
            return str(data["message"])[:120]
    return ""


def _fmt_money(amount, currency="USD"):
    """金额格式化：USD 42.10 / CNY 110.00。amount 可为 str/float/None。"""
    if amount is None or amount == "" or amount == "-":
        return ""
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "%s %s" % (currency, amount)
    return "%s %.2f" % (currency, value)


# ---------------------------------------------------------------- DeepSeek

def query_deepseek(api_key, base_url=""):
    data = _fetch_json("https://api.deepseek.com/user/balance", api_key)
    infos = data.get("balance_infos") or []
    if not infos:
        raise QueryError("接口未返回余额信息")
    balances, details = [], []
    for info in infos:
        cur = info.get("currency", "USD")
        balances.append(_fmt_money(info.get("total_balance"), cur))
        details.append(
            "%s 充值 %s / 赠送 %s"
            % (
                cur,
                _fmt_money(info.get("topped_up_balance"), cur).split(" ", 1)[-1],
                _fmt_money(info.get("granted_balance"), cur).split(" ", 1)[-1],
            )
        )
    detail = "；".join(details)
    if data.get("is_available") is False:
        detail = "余额不足，API 当前不可用。" + detail
    return BalanceResult(ok=True, balance=" / ".join(balances), detail=detail)


# --------------------------------------------------------------- OpenRouter

def query_openrouter(api_key, base_url=""):
    credits = _fetch_json("https://openrouter.ai/api/v1/credits", api_key).get("data") or {}
    keyinfo = {}
    try:
        keyinfo = _fetch_json("https://openrouter.ai/api/v1/auth/key", api_key).get("data") or {}
    except QueryError:
        pass  # credits 成功即可，key 信息拿不到不算失败

    total_credits = credits.get("total_credits")
    total_usage = credits.get("total_usage")
    limit = keyinfo.get("limit")
    limit_remaining = keyinfo.get("limit_remaining")
    key_usage = keyinfo.get("usage")

    if limit_remaining is not None:
        balance = _fmt_money(limit_remaining, "USD")
    elif total_credits is not None and total_usage is not None:
        balance = _fmt_money(float(total_credits) - float(total_usage), "USD")
    else:
        balance = ""

    used_val = key_usage if key_usage is not None else total_usage
    total_val = limit if limit is not None else total_credits

    detail_bits = []
    if keyinfo.get("label"):
        detail_bits.append("密钥：%s" % keyinfo["label"])
    if keyinfo.get("is_free_tier"):
        detail_bits.append("免费层级密钥")
    if limit is None and total_credits is not None:
        detail_bits.append("账户总额度为充值总额")
    return BalanceResult(
        ok=True,
        balance=balance,
        used=_fmt_money(used_val, "USD"),
        total=_fmt_money(total_val, "USD"),
        detail="；".join(detail_bits),
    )


# -------------------------------------------------------------- SiliconFlow

def _query_siliconflow(api_key, base):
    data = _fetch_json(base.rstrip("/") + "/user/info", api_key)
    if isinstance(data, dict) and data.get("code") not in (None, 20000, 0, 200):
        raise QueryError("接口返回错误：%s" % (data.get("message") or data.get("code")))
    info = (data or {}).get("data") or {}
    balance = info.get("balance")
    if balance is None:
        raise QueryError("接口未返回余额字段")
    detail_bits = []
    if info.get("status"):
        detail_bits.append("状态：%s" % info["status"])
    charge = info.get("chargeBalance")
    if charge not in (None, "", "0", "0.0", "0.00"):
        detail_bits.append("其中充值余额 %s" % charge)
    return BalanceResult(
        ok=True,
        balance=_fmt_money(balance, "USD"),
        total=_fmt_money(info.get("totalBalance"), "USD"),
        detail="；".join(detail_bits),
    )


def query_siliconflow_intl(api_key, base_url=""):
    return _query_siliconflow(api_key, "https://api.siliconflow.com/v1")


def query_siliconflow_cn(api_key, base_url=""):
    return _query_siliconflow(api_key, "https://api.siliconflow.cn/v1")


# ------------------------------------------------- 通用中转站（OpenAI 账单接口）

def query_openai_billing(api_key, base_url=""):
    """兼容 one-api / new-api 等中转站的 OpenAI 风格账单接口。

    base_url 填 API 基础地址，如 https://example.com/v1
    剩余额度 = hard_limit_usd − usage(美分)/100
    """
    if not base_url:
        raise QueryError("中转站需要填写 API 基础地址（Base URL）")
    base = base_url.rstrip("/")
    sub = _fetch_json(base + "/dashboard/billing/subscription", api_key)
    hard_limit = sub.get("hard_limit_usd")
    import datetime

    today = datetime.date.today()
    start = "2020-01-01"
    end = (today + datetime.timedelta(days=1)).isoformat()
    usage = _fetch_json(
        "%s/dashboard/billing/usage?start_date=%s&end_date=%s" % (base, start, end),
        api_key,
    )
    total_usage_cents = usage.get("total_usage")
    used_usd = (float(total_usage_cents) / 100.0) if total_usage_cents is not None else None

    if hard_limit is not None and float(hard_limit) >= 100_000_000:
        return BalanceResult(
            ok=True,
            balance="无固定上限",
            used=_fmt_money(used_usd, "USD"),
            detail="该站未设置额度上限（按量计费）",
        )
    balance = None
    if hard_limit is not None and used_usd is not None:
        balance = float(hard_limit) - used_usd
    return BalanceResult(
        ok=True,
        balance=_fmt_money(balance, "USD"),
        used=_fmt_money(used_usd, "USD"),
        total=_fmt_money(hard_limit, "USD"),
    )


# ------------------------------------------------------------------ 注册表

PROVIDERS = {
    "deepseek": {
        "name": "DeepSeek",
        "query": query_deepseek,
        "needs_base_url": False,
        "key_hint": "platform.deepseek.com 的 API Key",
    },
    "openrouter": {
        "name": "OpenRouter",
        "query": query_openrouter,
        "needs_base_url": False,
        "key_hint": "openrouter.ai 的 API Key",
    },
    "siliconflow_intl": {
        "name": "硅基流动（国际版）",
        "query": query_siliconflow_intl,
        "needs_base_url": False,
        "key_hint": "cloud.siliconflow.com 的 API Key",
    },
    "siliconflow_cn": {
        "name": "硅基流动（国内版）",
        "query": query_siliconflow_cn,
        "needs_base_url": False,
        "key_hint": "cloud.siliconflow.cn 的 API Key",
    },
    "openai_billing": {
        "name": "通用中转站（OpenAI 账单接口）",
        "query": query_openai_billing,
        "needs_base_url": True,
        "key_hint": "中转站的 API Key，并填写其 API 基础地址",
    },
}


def query_balance(provider_id, api_key, base_url=""):
    """统一入口：返回 BalanceResult，永不抛异常。"""
    provider = PROVIDERS.get(provider_id)
    if provider is None:
        return BalanceResult(ok=False, detail="未知服务商：%s" % provider_id)
    if not api_key:
        return BalanceResult(ok=False, detail="未填写 API Key")
    try:
        return provider["query"](api_key, base_url)
    except QueryError as e:
        return BalanceResult(ok=False, detail=str(e))
    except Exception as e:
        return BalanceResult(ok=False, detail="查询出错：%s" % (e,))
