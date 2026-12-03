# -*- coding: utf-8 -*-
"""
providers.py — 各服务商的余额/用量查询逻辑（纯标准库，无第三方依赖）。

每个服务商一个 query 函数，签名统一：
    query(api_key: str, base_url: str = "", extra: dict = None) -> BalanceResult

新增服务商只需在这里加一个函数，并在 PROVIDERS 里注册。
"""

import datetime
import json
import time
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


def _fetch_json(url, api_key, headers=None, auth="bearer"):
    """GET 一个 JSON 接口，返回解析后的 dict；失败抛 QueryError。

    auth: "bearer" -> Authorization: Bearer <key>（默认）
          "x-api-key" -> x-api-key: <key>
          "none" -> 不自动加鉴权头（鉴权头由 headers 传入）
    """
    hdrs = {"Accept": "application/json", "User-Agent": "TokenBalanceChecker/1.1"}
    if auth == "bearer" and api_key:
        hdrs["Authorization"] = "Bearer " + api_key
    elif auth == "x-api-key" and api_key:
        hdrs["x-api-key"] = api_key
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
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


def _fmt_value(amount, unit=""):
    """非金额数值格式化：1234.56 credits / 8000 字符。"""
    if amount is None or amount == "":
        return ""
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return ("%s %s" % (amount, unit)).strip()
    if value == int(value):
        text = "%d" % value
    else:
        text = "%.2f" % value
    return ("%s %s" % (text, unit)).strip()


def _dig(data, path):
    """按点号路径取值，如 data.balances.0.amount；取不到返回 None。"""
    if not path:
        return None
    cur = data
    for part in str(path).split("."):
        if cur is None:
            return None
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


# ---------------------------------------------------------------- DeepSeek

def query_deepseek(api_key, base_url="", extra=None):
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

def query_openrouter(api_key, base_url="", extra=None):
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


def query_siliconflow_intl(api_key, base_url="", extra=None):
    return _query_siliconflow(api_key, "https://api.siliconflow.com/v1")


def query_siliconflow_cn(api_key, base_url="", extra=None):
    return _query_siliconflow(api_key, "https://api.siliconflow.cn/v1")


# ------------------------------------------------------- Moonshot / Kimi

def _query_moonshot(api_key, host, currency):
    data = _fetch_json("https://%s/v1/users/me/balance" % host, api_key)
    info = (data or {}).get("data") or {}
    available = info.get("available_balance")
    if available is None:
        raise QueryError("接口未返回余额字段")
    detail_bits = []
    cash = info.get("cash_balance")
    voucher = info.get("voucher_balance")
    if cash is not None:
        detail_bits.append("现金 %s" % _fmt_money(cash, currency).split(" ", 1)[-1])
    if voucher not in (None, 0, "0", "0.0", "0.00"):
        detail_bits.append("代金券 %s" % _fmt_money(voucher, currency).split(" ", 1)[-1])
    return BalanceResult(
        ok=True,
        balance=_fmt_money(available, currency),
        detail="；".join(detail_bits),
    )


def query_moonshot_cn(api_key, base_url="", extra=None):
    return _query_moonshot(api_key, "api.moonshot.cn", "CNY")


def query_moonshot_ai(api_key, base_url="", extra=None):
    return _query_moonshot(api_key, "api.moonshot.ai", "USD")


# ------------------------------------------------------------------ Novita

def query_novita(api_key, base_url="", extra=None):
    """Novita AI：金额单位为万分之一美元（10000 = $1.00）。"""
    data = _fetch_json("https://api.novita.ai/v3/user/balance", api_key)
    info = data if isinstance(data, dict) else {}
    if isinstance(info.get("data"), dict):
        info = info["data"]
    available = info.get("availableBalance")
    if available is None:
        raise QueryError("接口未返回余额字段")
    detail_bits = []
    cash = info.get("cashBalance")
    if cash is not None:
        detail_bits.append("现金余额 %s" % _fmt_money(float(cash) / 10000.0, "USD"))
    return BalanceResult(
        ok=True,
        balance=_fmt_money(float(available) / 10000.0, "USD"),
        detail="；".join(detail_bits),
    )


# --------------------------------------------------------------- Stability

def query_stability(api_key, base_url="", extra=None):
    data = _fetch_json("https://api.stability.ai/v1/user/balance", api_key)
    credits = (data or {}).get("credits")
    if credits is None:
        raise QueryError("接口未返回 credits 字段")
    return BalanceResult(
        ok=True,
        balance=_fmt_value(credits, "credits"),
        detail="1 credit = $0.01",
    )


# -------------------------------------------------------------- ElevenLabs

def query_elevenlabs(api_key, base_url="", extra=None):
    data = _fetch_json(
        "https://api.elevenlabs.io/v1/user/subscription",
        api_key,
        headers={"xi-api-key": api_key},
        auth="none",
    )
    count = (data or {}).get("character_count")
    limit = (data or {}).get("character_limit")
    if count is None or limit is None:
        raise QueryError("接口未返回字符用量字段")
    detail_bits = []
    if data.get("tier"):
        detail_bits.append("套餐：%s" % data["tier"])
    return BalanceResult(
        ok=True,
        balance=_fmt_value(float(limit) - float(count), "字符"),
        used=_fmt_value(count, "字符"),
        total=_fmt_value(limit, "字符"),
        detail="；".join(detail_bits),
    )


# ------------------------------------------- OpenAI（组织 Admin Key 查消费）

def query_openai_admin(api_key, base_url="", extra=None):
    """OpenAI 没有预付余额概念；用组织 Admin Key 查近 30 天总消费。"""
    end = int(time.time())
    start = end - 30 * 24 * 3600
    total_cost = 0.0
    page = None
    for _ in range(50):  # 最多翻 50 页防死循环
        url = (
            "https://api.openai.com/v1/organization/costs"
            "?start_time=%d&end_time=%d&bucket_width=1d&limit=180" % (start, end)
        )
        if page:
            url += "&page=%s" % page
        data = _fetch_json(url, api_key)
        for bucket in (data or {}).get("data") or []:
            for item in bucket.get("results") or []:
                amount = (item.get("amount") or {}).get("value")
                if amount is not None:
                    total_cost += float(amount)
        if data.get("has_more") and data.get("next_page"):
            page = data["next_page"]
        else:
            break
    return BalanceResult(
        ok=True,
        used=_fmt_money(total_cost, "USD"),
        detail="近 30 天组织总消费（OpenAI 无预付余额，此处为消费统计）",
    )


# ----------------------------------------- Anthropic（Admin Key 查消费）

def query_anthropic_admin(api_key, base_url="", extra=None):
    """Anthropic 用 Admin API Key（sk-ant-admin…）查近 30 天总消费。

    cost_report 的 amount 是「美分」字符串，需除以 100。
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    start = now - datetime.timedelta(days=30)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    total_cents = 0.0
    page = None
    for _ in range(50):
        url = (
            "https://api.anthropic.com/v1/organizations/cost_report"
            "?starting_at=%s&ending_at=%s" % (start.strftime(fmt), now.strftime(fmt))
        )
        if page:
            url += "&page=%s" % page
        data = _fetch_json(
            url,
            api_key,
            headers={"anthropic-version": "2023-06-01"},
            auth="x-api-key",
        )
        for bucket in (data or {}).get("data") or []:
            for item in bucket.get("results") or []:
                amount = item.get("amount")
                if amount is not None:
                    total_cents += float(amount)
        if data.get("has_more") and data.get("next_page"):
            page = data["next_page"]
        else:
            break
    return BalanceResult(
        ok=True,
        used=_fmt_money(total_cents / 100.0, "USD"),
        detail="近 30 天组织总消费（Anthropic 无预付余额，此处为消费统计）",
    )


# ------------------------------------------------------------- OpenCode Go

def _fmt_reset(value):
    """resetsAt 可能是 ISO 字符串或时间戳，统一成 'MM-DD HH:MM'。"""
    if value is None:
        return ""
    try:
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        return datetime.datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(value).replace("T", " ")[:16]


def query_opencode_go(api_key, base_url="", extra=None):
    """OpenCode Go 是订阅制，没有金额余额；官方 usage 接口返回
    5 小时 / 每周 / 每月三个窗口的已用百分比。"""
    data = _fetch_json("https://opencode.ai/zen/go/v1/usage", api_key)
    usage = (data or {}).get("usage") or {}

    def pct(window):
        v = (usage.get(window) or {}).get("percent")
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    rolling, weekly, monthly = pct("rolling"), pct("weekly"), pct("monthly")
    if rolling is None and weekly is None and monthly is None:
        raise QueryError("接口未返回用量数据（该 Key 可能没有 Go 订阅）")
    bits = []
    for name, window, value in (("5小时", "rolling", rolling), ("每周", "weekly", weekly), ("每月", "monthly", monthly)):
        if value is None:
            continue
        bit = "%s已用 %.0f%%" % (name, value)
        reset = _fmt_reset((usage.get(window) or {}).get("resetsAt"))
        if reset:
            bit += "（%s 重置）" % reset
        bits.append(bit)
    balance = "%.0f%%" % (100.0 - monthly) if monthly is not None else ""
    used = "%.0f%%" % monthly if monthly is not None else ""
    return BalanceResult(
        ok=True,
        balance=balance,
        used=used,
        total="100%" if monthly is not None else "",
        detail="；".join(bits) + "（月度窗口口径）" if bits else "",
    )


# ------------------------------------------------- 通用中转站（OpenAI 账单接口）

def query_openai_billing(api_key, base_url="", extra=None):
    """兼容 one-api / new-api 等中转站的 OpenAI 风格账单接口。

    base_url 填 API 基础地址，如 https://example.com/v1
    剩余额度 = hard_limit_usd − usage(美分)/100
    """
    if not base_url:
        raise QueryError("中转站需要填写 API 基础地址（Base URL）")
    base = base_url.rstrip("/")
    sub = _fetch_json(base + "/dashboard/billing/subscription", api_key)
    hard_limit = sub.get("hard_limit_usd")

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


# ------------------------------------------------------------- 自定义 JSON

def query_custom_json(api_key, base_url="", extra=None):
    """任意返回 JSON 的余额接口：填完整 URL + 字段路径即可接入。

    extra 字段：
      balance_path / used_path / total_path：点号路径，如 data.balance、balances.0.amount
      divisor：除数（如接口以万分之一美元计填 10000），默认 1
      currency：币种/单位标注，如 USD、CNY、credits
      auth：bearer（默认）/ x-api-key / none
    """
    if not base_url:
        raise QueryError("自定义接口需要填写完整的接口地址（URL）")
    extra = extra or {}
    balance_path = (extra.get("balance_path") or "").strip()
    if not balance_path:
        raise QueryError("自定义接口需要填写「余额字段路径」")
    auth = (extra.get("auth") or "bearer").strip() or "bearer"
    data = _fetch_json(base_url, api_key, auth=auth)
    try:
        divisor = float(extra.get("divisor") or 1) or 1.0
    except (TypeError, ValueError):
        divisor = 1.0
    currency = (extra.get("currency") or "USD").strip() or "USD"

    def pick(path):
        value = _dig(data, path)
        if value is None:
            return ""
        try:
            return _fmt_money(float(value) / divisor, currency)
        except (TypeError, ValueError):
            return str(value)

    balance = pick(balance_path)
    if not balance:
        raise QueryError("按路径 %s 未取到数值，请检查字段路径" % balance_path)
    return BalanceResult(
        ok=True,
        balance=balance,
        used=pick((extra.get("used_path") or "").strip()),
        total=pick((extra.get("total_path") or "").strip()),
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
    "moonshot_cn": {
        "name": "Moonshot / Kimi（国内）",
        "query": query_moonshot_cn,
        "needs_base_url": False,
        "key_hint": "platform.moonshot.cn 的 API Key（人民币计价）",
    },
    "moonshot_ai": {
        "name": "Moonshot / Kimi（国际）",
        "query": query_moonshot_ai,
        "needs_base_url": False,
        "key_hint": "platform.kimi.ai 的 API Key（美元计价）",
    },
    "novita": {
        "name": "Novita AI",
        "query": query_novita,
        "needs_base_url": False,
        "key_hint": "novita.ai 的 API Key",
    },
    "stability": {
        "name": "Stability AI",
        "query": query_stability,
        "needs_base_url": False,
        "key_hint": "platform.stability.ai 的 API Key（余额单位 credits）",
    },
    "elevenlabs": {
        "name": "ElevenLabs（字符用量）",
        "query": query_elevenlabs,
        "needs_base_url": False,
        "key_hint": "elevenlabs.io 的 API Key（查字符额度用量）",
    },
    "openai_admin": {
        "name": "OpenAI（Admin Key 查近30天消费）",
        "query": query_openai_admin,
        "needs_base_url": False,
        "key_hint": "组织 Admin API Key（普通 Key 无权限）；OpenAI 无预付余额，只统计消费",
    },
    "anthropic_admin": {
        "name": "Anthropic（Admin Key 查近30天消费）",
        "query": query_anthropic_admin,
        "needs_base_url": False,
        "key_hint": "Admin API Key（sk-ant-admin 开头）；只统计消费",
    },
    "opencode_go": {
        "name": "OpenCode Go（订阅用量）",
        "query": query_opencode_go,
        "needs_base_url": False,
        "key_hint": "OpenCode 的 API Key；显示 5小时/每周/每月窗口已用百分比",
    },
    "openai_billing": {
        "name": "通用中转站（OpenAI 账单接口）",
        "query": query_openai_billing,
        "needs_base_url": True,
        "key_hint": "中转站的 API Key，并填写其 API 基础地址",
    },
    "custom_json": {
        "name": "自定义 JSON 接口（任意服务商）",
        "query": query_custom_json,
        "needs_base_url": True,
        "needs_extra": True,
        "key_hint": "填完整接口 URL 和返回 JSON 的字段路径，可接入任何服务商",
    },
}


def query_balance(provider_id, api_key, base_url="", extra=None):
    """统一入口：返回 BalanceResult，永不抛异常。"""
    provider = PROVIDERS.get(provider_id)
    if provider is None:
        return BalanceResult(ok=False, detail="未知服务商：%s" % provider_id)
    if not api_key:
        return BalanceResult(ok=False, detail="未填写 API Key")
    try:
        return provider["query"](api_key, base_url, extra)
    except QueryError as e:
        return BalanceResult(ok=False, detail=str(e))
    except Exception as e:
        return BalanceResult(ok=False, detail="查询出错：%s" % (e,))
