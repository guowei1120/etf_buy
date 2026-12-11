import json
import os
import time
from datetime import datetime
import akshare as ak
import pandas as pd
import requests


def with_retry(fn, retries: int = 3, delay: float = 2.0, default=None):
    for attempt in range(retries):
        try:
            return fn()
        except Exception:
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
    return default


def get_etf_metrics(symbol: str, name: str, spot_df: pd.DataFrame) -> dict:
    result = {
        "code": symbol,
        "name": name,
        "close": None,
        "chg_pct": None,
        "ma20": None,
        "ma60": None,
        "drawdown_from_20d_high_pct": None,
        "iopv": None,
        "premium_pct": None,
        "index_dividend_yield_pct": None,
        "ex_dividend_today": False,
        "recent_notice": None,
    }

    hist = with_retry(
        lambda: ak.fund_etf_hist_em(symbol=symbol, period="daily", adjust=""),
        retries=3,
        delay=2.0,
        default=pd.DataFrame(),
    )
    if hist is not None and not hist.empty:
        try:
            hist = hist.tail(70).copy()
            close = float(hist["收盘"].iloc[-1])
            chg_pct = float(hist["涨跌幅"].iloc[-1])
            ma20 = round(float(hist["收盘"].tail(20).mean()), 4)
            ma60 = round(float(hist["收盘"].tail(60).mean()), 4) if len(hist) >= 60 else None
            high_20d = float(hist["最高"].tail(20).max())
            drawdown = round((close - high_20d) / high_20d * 100, 2) if high_20d > 0 else None

            result.update({
                "close": close,
                "chg_pct": chg_pct,
                "ma20": ma20,
                "ma60": ma60,
                "drawdown_from_20d_high_pct": drawdown,
            })
        except Exception as exc:
            result["recent_notice"] = f"历史行情解析失败: {exc}"

    if spot_df is not None and not spot_df.empty:
        try:
            row = spot_df[spot_df["代码"].astype(str) == symbol]
            if not row.empty:
                r0 = row.iloc[0]
                for col in ["IOPV实时估值", "IOPV", "参考净值"]:
                    if col in spot_df.columns and pd.notna(r0.get(col)):
                        result["iopv"] = float(r0.get(col))
                        break
                for col in ["基金折价率", "溢价率", "折溢价率"]:
                    if col in spot_df.columns and pd.notna(r0.get(col)):
                        result["premium_pct"] = float(r0.get(col))
                        break
        except Exception:
            pass

    return result


def fetch_market_snapshot() -> dict:
    today = datetime.now().strftime("%Y-%m-%d")

    spot_df = with_retry(
        lambda: ak.fund_etf_spot_em(),
        retries=2,
        delay=2.0,
        default=pd.DataFrame(),
    )

    cn_10y = None
    bond_df = with_retry(
        lambda: ak.bond_zh_us_yield_em(),
        retries=2,
        delay=2.0,
        default=pd.DataFrame(),
    )
    if bond_df is not None and not bond_df.empty:
        target_col = None
        for col in ["中国国债收益率10年", "中国10年国债收益率", "10年期中国国债收益率"]:
            if col in bond_df.columns:
                target_col = col
                break
        if target_col is None:
            for col in bond_df.columns:
                if "10年" in str(col) and ("中国" in str(col) or "CN" in str(col).upper()):
                    target_col = col
                    break

        if target_col:
            valid_cn = pd.to_numeric(bond_df[target_col], errors="coerce").dropna()
            if not valid_cn.empty:
                cn_10y = round(float(valid_cn.iloc[-1]), 3)
        else:
            print("WARN bond_zh_us_yield_em columns:", bond_df.columns.tolist())

    tech_chg = None
    tech_hist = with_retry(
        lambda: ak.fund_etf_hist_em(symbol="513180", period="daily", adjust=""),
        retries=2,
        delay=2.0,
        default=pd.DataFrame(),
    )
    if tech_hist is not None and not tech_hist.empty and "涨跌幅" in tech_hist.columns:
        tech_chg = float(tech_hist["涨跌幅"].iloc[-1])

    return {
        "trade_date": today,
        "benchmark_tech_chg_pct": tech_chg,
        "cn_10y_yield_pct": cn_10y,
        "etfs": [
            get_etf_metrics("513530", "港股通红利ETF华泰柏瑞", spot_df),
            get_etf_metrics("520550", "港股红利低波ETF招商", spot_df),
        ],
    }


def analyze_with_llm(snapshot: dict) -> str:
    api_key = os.environ["LLM_API_KEY"]
    base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

    snapshot_json = json.dumps(snapshot, ensure_ascii=False, indent=2)
    prompt = (
        "你是严格的 ETF 买入信号审核助手。请仅根据下方 JSON 数据评估 513530 和 520550 是否适合买入：\n"
        "1. 严禁编造 JSON 中没有或为 null 的数字；若某项为 null，明确写“数据缺失”。\n"
        "2. 按4项打分（每项1分，满分4分）：\n"
        "   - 股息性价比：跟踪指数股息率 > 5.5% 且与 10 年期国债利差 > 3.5%。\n"
        "   - 分歧与拥挤度：恒生科技走强（>1%）且红利回调或成交温和。\n"
        "   - 均线与回撤：收盘价贴近/低于 MA20 或 MA60，或较近 20 日高点回撤 >= 3%。\n"
        "   - 折溢价与除息：溢价率 <= 0.2%；若当日为除息日，单独提醒跳空含除息因素。\n"
        "3. 控制在 250 字以内，先给每只 ETF 得分与【分批建仓 / 观望等待 / 暂缓追高】结论，再写 1 句执行提示。\n\n"
        f"输入数据：\n{snapshot_json}"
    )

    resp = requests.post(
        f"{base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def send_notification(text: str) -> None:
    webhook = os.environ.get("WEBHOOK_URL", "").strip()
    if not webhook:
        print(text)
        return

    payload = {"msgtype": "text", "text": {"content": text}}
    resp = requests.post(webhook, json=payload, timeout=15)
    resp.raise_for_status()


if __name__ == "__main__":
    snapshot = fetch_market_snapshot()
    report = analyze_with_llm(snapshot)
    send_notification(report)
