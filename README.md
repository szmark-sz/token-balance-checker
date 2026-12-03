# Token Balance Checker

一个轻量的桌面小工具：在一个窗口里查询多个 AI API 账号的**余额 / 已用量 / 总额度**。

A lightweight desktop tool to check balances and usage of your AI API accounts in one window.

## 支持的服务商 / Supported providers

| 服务商 | 查询内容 | 接口 |
|---|---|---|
| DeepSeek | 各币种余额（充值/赠送分项） | `GET api.deepseek.com/user/balance` |
| OpenRouter | 剩余额度、已用、总额度 | `GET openrouter.ai/api/v1/credits` + `/auth/key` |
| 硅基流动（国际版） | 余额、总余额 | `GET api.siliconflow.com/v1/user/info` |
| 硅基流动（国内版） | 余额、总余额 | `GET api.siliconflow.cn/v1/user/info` |
| Moonshot / Kimi（国内） | 可用余额（现金/代金券分项） | `GET api.moonshot.cn/v1/users/me/balance` |
| Moonshot / Kimi（国际） | 可用余额（现金/代金券分项） | `GET api.moonshot.ai/v1/users/me/balance` |
| Novita AI | 可用余额 | `GET api.novita.ai/v3/user/balance`（金额 ÷10000 = 美元） |
| Stability AI | credits 余额 | `GET api.stability.ai/v1/user/balance` |
| ElevenLabs | 字符额度（剩余/已用/总） | `GET api.elevenlabs.io/v1/user/subscription` |
| OpenAI | 近 30 天总消费（需组织 **Admin Key**） | `GET api.openai.com/v1/organization/costs` |
| Anthropic | 近 30 天总消费（需 **Admin Key**） | `GET api.anthropic.com/v1/organizations/cost_report` |
| OpenCode Go | 订阅用量（5小时/每周/每月窗口百分比） | `GET opencode.ai/zen/go/v1/usage` |
| 通用中转站 | 剩余额度、已用、总额度 | OpenAI 风格账单接口 `/v1/dashboard/billing/*`（兼容 one-api / new-api） |
| **自定义 JSON 接口** | 任意字段 | 填任意接口 URL + JSON 字段路径，见下节 |

### 自定义 JSON 接口（接入任何其他服务商）

只要服务商提供一个「带 Key 请求、返回 JSON」的余额接口，就能接入：

1. 服务商选「自定义 JSON 接口（任意服务商）」
2. 接口 URL 填完整地址，API Key 照常填
3. 字段路径按点号写，如 `data.balance`、列表下标 `balances.0.amount`
4. 金额若不是标准单位可填除数（如以万分之一美元计填 `10000`）；币种可填 USD/CNY/credits 等
5. 鉴权方式可选 Bearer（默认）/ x-api-key / 无

示例（Deepgram，需把项目 ID 写进 URL）：URL `https://api.deepgram.com/v1/projects/<项目ID>/balances`，余额字段 `balances.0.amount`。

### 关于「所有服务商」

已内置**全部提供 Key 查余额/用量官方接口的主流服务商**。以下厂商官方**没有**提供普通 API Key 可查的余额接口，只能在其控制台网页查看（任何工具都查不了，不是本工具缺失）：

- OpenAI / Anthropic 普通 Key（已用 Admin Key 查消费的方式支持，见上表）
- Google Gemini、Groq、Mistral、Cohere、Together、Fireworks、xAI 等（仅控制台）
- 智谱、火山方舟、阿里云百炼等国内厂商（仅控制台；其云账号计费接口需 AK/SK 签名，非单个 Key 可查）
- 阶跃星辰 StepFun（官方无公开计费 API）

## 功能

- 多账号管理：添加、编辑、删除，可为每个 Key 起备注名
- 一键查询全部 / 查询选中，查询在后台线程进行，界面不卡顿
- 自动刷新：可设置每 N 分钟自动查询一次（0 = 关闭）
- 密钥脱敏显示；配置只保存在本机，不经过任何第三方服务器，查询直连各服务商官方接口

## 下载 exe（Windows，免安装 Python）

到本仓库的 [Releases](https://github.com/szmark-sz/token-balance-checker/releases) 页面下载 `TokenBalanceChecker.exe`，双击即可运行（单文件，由 GitHub Actions 在 Windows 环境用 PyInstaller 打包）。

## 运行方式（源码）

零第三方依赖，只需要 **Python 3.9+**（Tkinter 是 Python 自带的）：

```bash
python app.py
```

## 打包成 exe（Windows）

```bat
pip install pyinstaller
build.bat
```

生成的 `TokenBalanceChecker.exe` 在 `dist\` 目录下，可单独分发。

## 配置文件位置

- Windows：`%APPDATA%\TokenBalanceChecker\config.json`
- macOS / Linux：`~/.token-balance-checker/config.json`

⚠️ API Key 以明文保存在本地配置文件中（方便本地工具类软件使用），请勿把该文件发给他人。

## 项目结构

```
app.py          图形界面（Tkinter）
providers.py    各服务商查询逻辑（新增服务商只需加一个函数并注册）
storage.py      本地配置读写
test_providers.py  查询逻辑单元测试（模拟响应）：python -m unittest test_providers -v
build.bat       Windows 一键打包脚本
```

## 如何新增服务商

在 `providers.py` 里写一个 `query_xxx(api_key, base_url="", extra=None) -> BalanceResult` 函数，
用 `_fetch_json(url, api_key)` 发请求，然后在 `PROVIDERS` 字典里注册即可，界面会自动出现。

## License

MIT
