# 港股红利 ETF（513530 / 520550）定时信号分析工作流

本压缩包包含一套基于 **GitHub Actions + Python + 大模型 API** 的定时分析工作流，用于在交易日收盘后自动拉取行情/参考指标、生成结构化快照，并由大模型对照四维买入规则输出简报。

## 目录结构

```text
.github/
  workflows/
    etf_dividend_check.yml
scripts/
  fetch_and_analyze.py
requirements.txt
README.md
```

## 四维买入评估规则

1. **股息性价比**：跟踪指数股息率 > 5.5%，且与 10 年期国债收益率利差 > 3.5%。
2. **情绪与拥挤度**：恒生科技等成长方向走强（如涨幅 > 1%），红利方向出现回调或成交温和（避免资金恐慌避险抱团追高）。
3. **价格与均线位置**：收盘价贴近或低于 20 日 / 60 日均线，或较近 20 日高点回撤 >= 3%。
4. **折溢价与除息干扰**：场内溢价率控制在合理低位（如 <= 0.2%），贴近或低于 IOPV；关注分红除息日，区分“除息跳空”与“真实下跌”。

## 部署与配置步骤

1. 将本包内的 `.github`、`scripts`、`requirements.txt` 解压并提交到 GitHub 仓库的默认分支（如 `main`）。
2. 在 GitHub 仓库 **Settings -> Secrets and variables -> Actions** 中配置以下 Secrets：
   - `LLM_API_KEY`（必填）：大模型接口密钥
   - `LLM_BASE_URL`（可选）：兼容 OpenAI Chat Completions 协议的接口地址，默认 `https://api.openai.com/v1`
   - `LLM_MODEL`（可选）：模型名称，默认 `gpt-4o-mini`
   - `NOTIFY_WEBHOOK_URL`（可选）：推送通知的 Webhook 地址；未配置时仅打印日志
3. 进入仓库 **Actions** 页面，选择 `HK Dividend ETF Signal Check`，点击 `Run workflow` 手动测试一次；确认抓取字段与输出无误后，定时任务将在工作日北京时间 `15:15`（UTC `07:15`）自动运行。

## 注意事项

- 本工作流仅作信息整理与策略信号辅助，不构成具体投资建议。
- 公开行情接口在不同环境或时段可能存在字段变动、延迟或访问波动，脚本已对缺失字段做 `None` 兜底，要求模型严禁编造缺失数值。
- 实际下单前建议在交易软件中核对最新 IOPV 折溢价率及官方分红公告。
