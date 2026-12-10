#!/usr/bin/env python3
"""HK Pulse — Real-Time Hong Kong Urban, Capital Flow, Mobility & Statistical Observatory."""

import asyncio
from contextlib import asynccontextmanager
import csv
from datetime import date, datetime, timedelta, timezone
import io
import logging
import math
import pathlib
import re
import statistics
import time
from typing import Any

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import httpx

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("hk-pulse")

HK_TZ = timezone(timedelta(hours=8))
BASE_DIR = pathlib.Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Official Hong Kong Public Open Data Endpoints (all keyless)
HKO_RHRREAD_URL = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=tc"
HKO_WARNSUM_URL = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=warnsum&lang=tc"
EPD_AQHI_URL = "https://dashboard.data.gov.hk/api/aqhi-individual?format=json"
HKMA_LIQUIDITY_URL = "https://api.hkma.gov.hk/public/market-data-and-statistics/daily-monetary-statistics/daily-figures-interbank-liquidity"
HKMA_FX_URL = "https://api.hkma.gov.hk/public/market-data-and-statistics/monthly-statistical-bulletin/er-ir/er-eeri-daily"
IMMD_DAILY_CSV_URL = "https://www.immd.gov.hk/opendata/hkt/transport/immigration_clearance/statistics_on_daily_passenger_traffic.csv"
IMMD_QUEUE_R_URL = "https://secure1.info.gov.hk/immd/mobileapps/2bb9ae17/data/CPQueueTimeR.json"
TDAS_ROUTE_URL = "https://tdas-api.hkemobility.gov.hk/tdas/api/route"
TD_CARPARK_URL = "https://api.data.gov.hk/v1/carpark-info-vacancy?data=vacancy&vehicleTypes=privateCar"
MTR_SCHEDULE_URL = "https://rt.data.gov.hk/v1/transport/mtr/getSchedule.php"
HA_AED_URL = "https://www.ha.org.hk/opendata/aed/aedwtdata2-tc.json"

# Strategic HK Traffic Corridors for TDAS Live Speed & Cross-Harbour Tunnel Monitoring
TRAFFIC_CORRIDORS = [
    {"id": "central_mk", "name": "中環 ➔ 旺角（過海走廊）", "start": {"lat": 22.2819, "long": 114.1583}, "end": {"lat": 22.3193, "long": 114.1694}},
    {"id": "cwb_kt", "name": "銅鑼灣 ➔ 觀塘（東隧走廊）", "start": {"lat": 22.2802, "long": 114.1850}, "end": {"lat": 22.3122, "long": 114.2255}},
    {"id": "st_tst", "name": "沙田 ➔ 尖沙咀（獅隧／九龍）", "start": {"lat": 22.3820, "long": 114.1880}, "end": {"lat": 22.2988, "long": 114.1722}},
    {"id": "tw_central", "name": "荃灣 ➔ 中環（西九／三號幹）", "start": {"lat": 22.3713, "long": 114.1142}, "end": {"lat": 22.2819, "long": 114.1583}},
]

MTR_HUBS = [
    {"line": "TWL", "sta": "CEN", "label": "荃灣線・中環"},
    {"line": "ISL", "sta": "ADM", "label": "港島線・金鐘"},
    {"line": "KTL", "sta": "MOK", "label": "觀塘線・旺角"},
    {"line": "EAL", "sta": "LOW", "label": "東鐵線・羅湖"},
]

PORT_LABELS = {
    "HGP": "香園圍",
    "HYW": "紅磡",
    "HZM": "港珠澳大橋",
    "LSC": "落馬洲支線",
    "LMC": "落馬洲",
    "LWS": "羅湖",
    "MKT": "文錦渡",
    "SBC": "深圳灣",
    "STK": "沙頭角",
    "WKS": "高鐵西九龍",
}

_CACHE: dict[str, tuple[float, Any]] = {}


def cache_get(key: str, ttl_sec: float) -> Any | None:
    entry = _CACHE.get(key)
    if entry and (time.monotonic() - entry[0]) < ttl_sec:
        return entry[1]
    return None


def cache_set(key: str, val: Any) -> Any:
    if isinstance(val, dict) and not val.get("ok", True):
        return val
    _CACHE[key] = (time.monotonic(), val)
    return val


# ---------------------------------------------------------------------------
# Statistical Helpers
# ---------------------------------------------------------------------------
def calc_series_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0}
    latest = values[-1]
    mean = statistics.fmean(values)
    stdev = statistics.stdev(values) if len(values) >= 2 else 0.0
    sorted_v = sorted(values)
    n = len(sorted_v)
    z_score = ((latest - mean) / stdev) if stdev > 1e-9 else 0.0
    below_or_eq = sum(1 for v in sorted_v if v <= latest)
    percentile = (below_or_eq / n) * 100.0
    ma7 = statistics.fmean(values[-7:]) if len(values) >= 7 else mean
    ma30 = statistics.fmean(values[-30:]) if len(values) >= 30 else mean

    # Ordinary least squares slope per day
    slope = 0.0
    if n >= 3:
        x_mean = (n - 1) / 2.0
        num = sum((i - x_mean) * (v - mean) for i, v in enumerate(values))
        den = sum((i - x_mean) ** 2 for i in range(n))
        slope = num / den if den > 1e-9 else 0.0

    return {
        "count": n,
        "latest": round(latest, 4),
        "mean": round(mean, 4),
        "stdev": round(stdev, 4),
        "median": round(statistics.median(sorted_v), 4),
        "min": round(sorted_v[0], 4),
        "max": round(sorted_v[-1], 4),
        "z_score": round(z_score, 3),
        "percentile": round(percentile, 1),
        "ma7": round(ma7, 4),
        "ma30": round(ma30, 4),
        "slope_per_day": round(slope, 4),
    }


def pearson_corr(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 5:
        return None
    mx = statistics.fmean(xs)
    my = statistics.fmean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx < 1e-9 or dy < 1e-9:
        return None
    return round(num / (dx * dy), 3)


def anomaly_label(z: float) -> str:
    az = abs(z)
    if az >= 2.0:
        return "顯著異常 (|Z|≥2)"
    if az >= 1.0:
        return "輕度偏離 (1≤|Z|<2)"
    return "常態區間 (|Z|<1)"


def parse_aed_minutes(text: str) -> float | None:
    t = str(text or "").strip()
    if not t:
        return None
    m_hr = re.search(r"([\d.]+)\s*小時", t)
    if m_hr:
        return float(m_hr.group(1)) * 60.0
    m_min = re.search(r"([\d.]+)\s*分鐘", t)
    if m_min:
        return float(m_min.group(1))
    return None


def parse_speed_kmh(val: str) -> float | None:
    m = re.search(r"([\d.]+)", str(val or ""))
    return float(m.group(1)) if m else None


def parse_eta_minutes(eta_str: str) -> int | None:
    parts = str(eta_str or "").strip().split(":")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]) * 60 + int(parts[1])
    return None


# ---------------------------------------------------------------------------
# Upstream Fetchers
# ---------------------------------------------------------------------------
async def fetch_weather(client: httpx.AsyncClient) -> dict[str, Any]:
    cached = cache_get("weather", 120)
    if cached:
        return cached
    r_cur, r_warn, r_aqhi = await asyncio.gather(
        client.get(HKO_RHRREAD_URL, timeout=10),
        client.get(HKO_WARNSUM_URL, timeout=10),
        client.get(EPD_AQHI_URL, timeout=10),
        return_exceptions=True,
    )
    out: dict[str, Any] = {"ok": True, "warnings": [], "aqhi": []}

    if not isinstance(r_cur, Exception) and r_cur.status_code == 200:
        d = r_cur.json()
        temps = (d.get("temperature") or {}).get("data") or []
        hko_temp = next((x for x in temps if x.get("place") == "香港天文台"), temps[0] if temps else None)
        hum = ((d.get("humidity") or {}).get("data") or [{}])[0]
        uv = ((d.get("uvindex") or {}).get("data") or [{}])[0]
        rain = (d.get("rainfall") or {}).get("data") or []
        max_rain = max((float(x.get("max") or 0) for x in rain), default=0.0)
        out["temp_c"] = hko_temp.get("value") if hko_temp else None
        out["temp_by_place"] = {x.get("place"): x.get("value") for x in temps if x.get("place")}
        out["humidity"] = hum.get("value")
        out["uv_index"] = uv.get("value")
        out["max_rainfall_mm"] = max_rain
        out["update_time"] = d.get("updateTime")

    if not isinstance(r_warn, Exception) and r_warn.status_code == 200:
        w = r_warn.json()
        if isinstance(w, dict):
            out["warnings"] = [
                {"name": v.get("name"), "code": v.get("code"), "type": v.get("type")}
                for v in w.values()
                if isinstance(v, dict)
            ]

    if not isinstance(r_aqhi, Exception) and r_aqhi.status_code == 200:
        aq = r_aqhi.json()
        if isinstance(aq, list) and aq:
            vals = [float(x["aqhi"]) for x in aq if isinstance(x.get("aqhi"), (int, float))]
            out["aqhi_mean"] = round(statistics.fmean(vals), 2) if vals else None
            out["aqhi_max"] = max(vals) if vals else None
            out["aqhi_stations"] = aq

    return cache_set("weather", out)


async def fetch_capital_raw(
    client: httpx.AsyncClient,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    cache_key = f"capital_raw:{from_date or 'latest'}:{to_date or 'latest'}"
    cached = cache_get(cache_key, 600)
    if cached:
        return cached

    if from_date:
        end_bound = to_date or datetime.now(HK_TZ).strftime("%Y-%m-%d")
        liq_params: dict[str, Any] = {
            "choose": "end_of_date",
            "from": from_date,
            "to": end_bound,
            "pagesize": 1000,
        }
        fx_params: dict[str, Any] = {
            "choose": "end_of_day",
            "from": from_date,
            "to": end_bound,
            "pagesize": 1000,
        }
    else:
        liq_params = {"pagesize": 400}
        fx_params = {"pagesize": 400}

    r_liq, r_fx = await asyncio.gather(
        client.get(HKMA_LIQUIDITY_URL, params=liq_params, timeout=15),
        client.get(HKMA_FX_URL, params=fx_params, timeout=15),
        return_exceptions=True,
    )

    liq_records: list[dict[str, Any]] = []
    if not isinstance(r_liq, Exception) and r_liq.status_code == 200:
        raw_liq = ((r_liq.json().get("result") or {}).get("records")) or []
        liq_records = [
            rec for rec in reversed(raw_liq)
            if rec.get("end_of_date") and rec.get("closing_balance") is not None
        ]
        liq_records.sort(key=lambda r: r["end_of_date"])

    fx_records: list[dict[str, Any]] = []
    if not isinstance(r_fx, Exception) and r_fx.status_code == 200:
        raw_fx = ((r_fx.json().get("result") or {}).get("records")) or []
        fx_records = [
            rec for rec in reversed(raw_fx)
            if rec.get("end_of_day") and rec.get("usd") is not None
        ]
        fx_records.sort(key=lambda r: r["end_of_day"])

    out = {
        "ok": bool(liq_records),
        "liq_records": liq_records,
        "fx_records": fx_records,
    }
    return cache_set(cache_key, out)


def _build_capital_payload(
    raw: dict[str, Any],
    start_date: str | None = None,
    end_date: str | None = None,
    tail_n: int | None = None,
) -> dict[str, Any]:
    liq_records = raw.get("liq_records") or []
    fx_records = raw.get("fx_records") or []

    if start_date or end_date:
        filtered = [
            rec for rec in liq_records
            if (not start_date or rec["end_of_date"] >= start_date)
            and (not end_date or rec["end_of_date"] <= end_date)
        ]
    elif tail_n:
        filtered = liq_records[-tail_n:]
    else:
        filtered = list(liq_records)

    out: dict[str, Any] = {"ok": False, "series": [], "stats": {}}
    if filtered:
        dates: list[str] = []
        agg_bal: list[float] = []
        hibor_on: list[float] = []
        hibor_1m: list[float] = []
        twi: list[float] = []
        base_rate: list[float] = []
        usd_series: list[float | None] = []

        fx_idx = 0
        fx_len = len(fx_records)
        last_fx_rec: dict[str, Any] | None = None

        for rec in filtered:
            d = rec["end_of_date"]
            dates.append(d)
            agg_bal.append(float(rec["closing_balance"]))
            hibor_on.append(float(rec["hibor_overnight"]) if rec.get("hibor_overnight") is not None else 0.0)
            hibor_1m.append(float(rec["hibor_fixing_1m"]) if rec.get("hibor_fixing_1m") is not None else 0.0)
            twi.append(float(rec["twi"]) if rec.get("twi") is not None else 0.0)
            base_rate.append(float(rec["disc_win_base_rate"]) if rec.get("disc_win_base_rate") is not None else 0.0)

            while fx_idx < fx_len and fx_records[fx_idx]["end_of_day"] <= d:
                last_fx_rec = fx_records[fx_idx]
                fx_idx += 1
            usd_series.append(float(last_fx_rec["usd"]) if last_fx_rec and last_fx_rec.get("usd") is not None else None)

        last = filtered[-1]
        out["ok"] = True
        out["dates"] = dates
        out["aggregate_balance_hkd_m"] = agg_bal
        out["hibor_overnight"] = hibor_on
        out["hibor_1m"] = hibor_1m
        out["twi"] = twi
        out["base_rate"] = base_rate
        out["usd_hkd"] = usd_series
        out["latest_date"] = last.get("end_of_date")
        out["cu_strongside"] = last.get("cu_strongside", 7.75)
        out["cu_weakside"] = last.get("cu_weakside", 7.85)
        out["stats"] = {
            "aggregate_balance": calc_series_stats(agg_bal),
            "hibor_1m": calc_series_stats(hibor_1m),
            "hibor_overnight": calc_series_stats(hibor_on),
            "twi": calc_series_stats(twi),
            "corr_hibor1m_twi": pearson_corr(hibor_1m, twi),
            "corr_bal_hibor1m": pearson_corr(agg_bal, hibor_1m),
        }

    fx_candidates = [
        r for r in fx_records
        if not end_date or r["end_of_day"] <= end_date
    ]
    if fx_candidates:
        latest_fx = fx_candidates[-1]
        usd = float(latest_fx.get("usd") or 7.80)
        # Position within 7.75 (strong) - 7.85 (weak) convertibility zone (0% = 7.75, 100% = 7.85)
        band_pct = round(min(max((usd - 7.75) / 0.10 * 100.0, 0.0), 100.0), 1)
        out["fx"] = {
            "date": latest_fx.get("end_of_day"),
            "usd": usd,
            "gbp": latest_fx.get("gbp"),
            "jpy": latest_fx.get("jpy"),
            "sgd": latest_fx.get("sgd"),
            "band_position_pct": band_pct,
        }

    return out


async def fetch_capital_flow(client: httpx.AsyncClient) -> dict[str, Any]:
    cached = cache_get("capital", 600)
    if cached:
        return cached
    raw = await fetch_capital_raw(client)
    out = _build_capital_payload(raw, tail_n=90)
    return cache_set("capital", out)


async def fetch_immigration_raw(client: httpx.AsyncClient) -> dict[str, Any]:
    cached = cache_get("immigration_raw", 600)
    if cached:
        return cached
    r_csv, r_queue = await asyncio.gather(
        client.get(IMMD_DAILY_CSV_URL, timeout=25),
        client.get(IMMD_QUEUE_R_URL, timeout=10),
        return_exceptions=True,
    )

    queues: list[dict[str, Any]] = []
    if not isinstance(r_queue, Exception) and r_queue.status_code == 200:
        qdata = r_queue.json()
        for code, info in qdata.items():
            if isinstance(info, dict):
                queues.append(
                    {
                        "code": code,
                        "name": PORT_LABELS.get(code, code),
                        "arr_queue": info.get("arrQueue", 0),
                        "dep_queue": info.get("depQueue", 0),
                    }
                )

    daily: dict[str, dict[str, int]] = {}
    port_by_date: dict[str, dict[str, int]] = {}
    if not isinstance(r_csv, Exception) and r_csv.status_code == 200:
        raw_text = r_csv.content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(raw_text))
        for row in reader:
            d_raw = (row.get("日期") or "").strip()
            if not d_raw:
                continue
            try:
                dt_iso = datetime.strptime(d_raw, "%d-%m-%Y").strftime("%Y-%m-%d")
            except ValueError:
                continue
            direction = (row.get("入境 / 出境") or "").strip()
            port = (row.get("管制站") or "").strip()
            hk_res = int(row.get("香港居民") or 0)
            ml_vis = int(row.get("內地訪客") or 0)
            oth_vis = int(row.get("其他訪客") or 0)
            tot = int(row.get("總計") or 0)

            bucket = daily.setdefault(
                dt_iso,
                {"hk_in": 0, "hk_out": 0, "ml_in": 0, "ml_out": 0, "oth_in": 0, "oth_out": 0, "tot_in": 0, "tot_out": 0},
            )
            if direction == "入境":
                bucket["hk_in"] += hk_res
                bucket["ml_in"] += ml_vis
                bucket["oth_in"] += oth_vis
                bucket["tot_in"] += tot
            elif direction == "出境":
                bucket["hk_out"] += hk_res
                bucket["ml_out"] += ml_vis
                bucket["oth_out"] += oth_vis
                bucket["tot_out"] += tot

            port_by_date.setdefault(dt_iso, {})
            port_by_date[dt_iso][port] = port_by_date[dt_iso].get(port, 0) + tot

    all_dates = sorted(daily.keys())
    out = {
        "ok": bool(all_dates),
        "live_queues": queues,
        "daily": daily,
        "port_by_date": port_by_date,
        "all_dates": all_dates,
    }
    return cache_set("immigration_raw", out)


def _build_immigration_payload(
    raw: dict[str, Any],
    start_date: str | None = None,
    end_date: str | None = None,
    tail_n: int | None = None,
    include_daily_ports: bool = False,
) -> dict[str, Any]:
    all_dates = raw.get("all_dates") or []
    daily = raw.get("daily") or {}
    port_by_date = raw.get("port_by_date") or {}

    if start_date or end_date:
        selected_dates = [
            d for d in all_dates
            if (not start_date or d >= start_date)
            and (not end_date or d <= end_date)
        ]
    elif tail_n:
        selected_dates = all_dates[-tail_n:]
    else:
        selected_dates = list(all_dates)

    out: dict[str, Any] = {"ok": False, "live_queues": raw.get("live_queues") or []}
    if not selected_dates:
        return out

    hk_net_out = [float(daily[d]["hk_out"] - daily[d]["hk_in"]) for d in selected_dates]
    vis_in = [float(daily[d]["ml_in"] + daily[d]["oth_in"]) for d in selected_dates]
    total_crossings = [float(daily[d]["tot_in"] + daily[d]["tot_out"]) for d in selected_dates]
    latest_d = selected_dates[-1]
    top_ports = sorted((port_by_date.get(latest_d) or {}).items(), key=lambda kv: kv[1], reverse=True)[:8]

    wkday = [daily[d]["tot_in"] + daily[d]["tot_out"] for d in selected_dates if datetime.strptime(d, "%Y-%m-%d").weekday() < 5]
    wkend = [daily[d]["tot_in"] + daily[d]["tot_out"] for d in selected_dates if datetime.strptime(d, "%Y-%m-%d").weekday() >= 5]

    out["ok"] = True
    out["latest_date"] = latest_d
    out["dates"] = selected_dates
    out["hk_net_outflow"] = hk_net_out
    out["visitor_inflow"] = vis_in
    out["total_crossings"] = total_crossings
    out["latest_detail"] = daily[latest_d]
    out["top_ports"] = [{"port": p, "total": v} for p, v in top_ports]
    out["stats"] = {
        "total_crossings": calc_series_stats(total_crossings),
        "hk_net_outflow": calc_series_stats(hk_net_out),
        "visitor_inflow": calc_series_stats(vis_in),
        "weekday_avg": round(statistics.fmean(wkday), 0) if wkday else 0,
        "weekend_avg": round(statistics.fmean(wkend), 0) if wkend else 0,
        "corr_hk_out_vis_in": pearson_corr(hk_net_out, vis_in),
    }
    if include_daily_ports:
        out["daily_top_ports"] = {
            d: [
                {"port": p, "total": v}
                for p, v in sorted((port_by_date.get(d) or {}).items(), key=lambda kv: kv[1], reverse=True)[:5]
            ]
            for d in selected_dates
        }
    return out


async def fetch_immigration(client: httpx.AsyncClient) -> dict[str, Any]:
    cached = cache_get("immigration", 600)
    if cached:
        return cached
    raw = await fetch_immigration_raw(client)
    out = _build_immigration_payload(raw, tail_n=90)
    return cache_set("immigration", out)


async def fetch_traffic(client: httpx.AsyncClient) -> dict[str, Any]:
    cached = cache_get("traffic", 60)
    if cached:
        return cached

    corridor_tasks = [
        client.post(TDAS_ROUTE_URL, json={"start": c["start"], "end": c["end"]}, timeout=10)
        for c in TRAFFIC_CORRIDORS
    ]
    mtr_tasks = [
        client.get(MTR_SCHEDULE_URL, params={"line": m["line"], "sta": m["sta"]}, timeout=8)
        for m in MTR_HUBS
    ]
    carpark_task = client.get(TD_CARPARK_URL, timeout=12)

    results = await asyncio.gather(*corridor_tasks, *mtr_tasks, carpark_task, return_exceptions=True)
    n_corr = len(TRAFFIC_CORRIDORS)
    n_mtr = len(MTR_HUBS)
    corr_res = results[:n_corr]
    mtr_res = results[n_corr : n_corr + n_mtr]
    car_res = results[-1]

    corridors = []
    speeds = []
    tunnel_etas: dict[str, list[int]] = {"cht": [], "eht": [], "wht": []}
    for meta, r in zip(TRAFFIC_CORRIDORS, corr_res):
        if isinstance(r, Exception) or r.status_code != 200:
            continue
        d = r.json()
        spd = parse_speed_kmh(d.get("jSpeed", ""))
        if spd is not None:
            speeds.append(spd)
        corridors.append(
            {
                "name": meta["name"],
                "speed_text": d.get("jSpeed"),
                "speed_kmh": spd,
                "dist": d.get("distU"),
                "eta": d.get("eta"),
            }
        )
        for alt in d.get("ar") or []:
            tname = alt.get("name")
            mins = parse_eta_minutes(alt.get("eta", ""))
            if tname in tunnel_etas and mins is not None:
                tunnel_etas[tname].append(mins)

    mtr_status = []
    for meta, r in zip(MTR_HUBS, mtr_res):
        if isinstance(r, Exception) or r.status_code != 200:
            continue
        jd = r.json()
        key = f"{meta['line']}-{meta['sta']}"
        station_data = (jd.get("data") or {}).get(key) or {}
        up_list = station_data.get("UP") or []
        down_list = station_data.get("DOWN") or []
        next_up = up_list[0].get("ttnt") if up_list else None
        next_dn = down_list[0].get("ttnt") if down_list else None
        mtr_status.append(
            {
                "label": meta["label"],
                "is_delay": jd.get("isdelay") == "Y",
                "next_up_min": next_up,
                "next_down_min": next_dn,
            }
        )

    carpark_summary = {"parks_reporting": 0, "total_vacancies": 0, "zero_vacancy_parks": 0}
    if not isinstance(car_res, Exception) and car_res.status_code == 200:
        parks = (car_res.json().get("results") or [])
        vac_list = []
        for p in parks:
            pc = (p.get("privateCar") or [])
            if pc:
                v = pc[0].get("vacancy")
                if isinstance(v, (int, float)) and v >= 0:
                    vac_list.append(int(v))
        if vac_list:
            carpark_summary = {
                "parks_reporting": len(vac_list),
                "total_vacancies": sum(vac_list),
                "median_vacancy": round(statistics.median(vac_list), 1),
                "zero_vacancy_parks": sum(1 for v in vac_list if v == 0),
                "full_rate_pct": round(sum(1 for v in vac_list if v == 0) / len(vac_list) * 100.0, 1),
            }

    out = {
        "ok": bool(corridors),
        "corridors": corridors,
        "avg_speed_kmh": round(statistics.fmean(speeds), 1) if speeds else None,
        "min_speed_kmh": min(speeds) if speeds else None,
        "tunnels": {
            "紅隧 (CHT)": round(statistics.fmean(tunnel_etas["cht"]), 1) if tunnel_etas["cht"] else None,
            "東隧 (EHT)": round(statistics.fmean(tunnel_etas["eht"]), 1) if tunnel_etas["eht"] else None,
            "西隧 (WHT)": round(statistics.fmean(tunnel_etas["wht"]), 1) if tunnel_etas["wht"] else None,
        },
        "mtr": mtr_status,
        "carparks": carpark_summary,
    }
    return cache_set("traffic", out)


async def fetch_healthcare(client: httpx.AsyncClient) -> dict[str, Any]:
    cached = cache_get("aed", 180)
    if cached:
        return cached
    out: dict[str, Any] = {"ok": False, "hospitals": [], "stats": {}}
    try:
        r = await client.get(HA_AED_URL, timeout=10)
        if r.status_code == 200:
            items = r.json().get("waitTime") or []
            waits = []
            hospitals = []
            for h in items:
                mins = parse_aed_minutes(h.get("t45p50", ""))
                if mins is not None:
                    waits.append(mins)
                hospitals.append(
                    {
                        "name": h.get("hospName"),
                        "t45p50": h.get("t45p50"),
                        "t45p95": h.get("t45p95"),
                        "minutes": mins,
                    }
                )
            hospitals.sort(key=lambda x: x["minutes"] or 0, reverse=True)
            out["ok"] = bool(hospitals)
            out["hospitals"] = hospitals
            if waits:
                out["stats"] = {
                    "mean_min": round(statistics.fmean(waits), 1),
                    "median_min": round(statistics.median(waits), 1),
                    "stdev_min": round(statistics.stdev(waits), 1) if len(waits) >= 2 else 0.0,
                    "max_min": max(waits),
                    "min_min": min(waits),
                }
    except Exception as exc:
        logger.warning("AED fetch error: %s", exc)
    return cache_set("aed", out)


# ---------------------------------------------------------------------------
# Geospatial Metadata & 3D Map Layer Builder
# ---------------------------------------------------------------------------
HOSPITAL_GEO: dict[str, dict[str, Any]] = {
    "雅麗氏何妙齡那打素醫院": {"alias": "雅麗氏何妙齡那打素醫院（大埔）", "district": "大埔區", "lng": 114.1748, "lat": 22.4586},
    "明愛醫院": {"alias": "明愛醫院", "district": "深水埗區", "lng": 114.1524, "lat": 22.3408},
    "廣華醫院": {"alias": "廣華醫院", "district": "油尖旺區", "lng": 114.1721, "lat": 22.3149},
    "北區醫院": {"alias": "北區醫院", "district": "北區", "lng": 114.1246, "lat": 22.4969},
    "北大嶼山醫院": {"alias": "北大嶼山醫院", "district": "離島區", "lng": 113.9392, "lat": 22.2820},
    "東區尤德夫人那打素醫院": {"alias": "東區尤德夫人那打素醫院", "district": "東區", "lng": 114.2364, "lat": 22.2696},
    "博愛醫院": {"alias": "博愛醫院", "district": "元朗區", "lng": 114.0416, "lat": 22.4454},
    "威爾斯親王醫院": {"alias": "威爾斯親王醫院", "district": "沙田區", "lng": 114.2016, "lat": 22.3797},
    "瑪嘉烈醫院": {"alias": "瑪嘉烈醫院", "district": "葵青區", "lng": 114.1348, "lat": 22.3405},
    "伊利沙伯醫院": {"alias": "伊利沙伯醫院", "district": "油尖旺區", "lng": 114.1748, "lat": 22.3091},
    "瑪麗醫院": {"alias": "瑪麗醫院", "district": "南區", "lng": 114.1311, "lat": 22.2703},
    "律敦治醫院": {"alias": "律敦治醫院", "district": "灣仔區", "lng": 114.1753, "lat": 22.2760},
    "長洲醫院": {"alias": "長洲醫院", "district": "離島區", "lng": 114.0315, "lat": 22.2088},
    "天水圍醫院": {"alias": "天水圍醫院", "district": "元朗區", "lng": 113.9958, "lat": 22.4586},
    "將軍澳醫院": {"alias": "將軍澳醫院", "district": "西貢區", "lng": 114.2702, "lat": 22.3177},
    "屯門醫院": {"alias": "屯門醫院", "district": "屯門區", "lng": 113.9762, "lat": 22.4071},
    "基督教聯合醫院": {"alias": "基督教聯合醫院", "district": "觀塘區", "lng": 114.2279, "lat": 22.3230},
    "仁濟醫院": {"alias": "仁濟醫院", "district": "荃灣區", "lng": 114.1197, "lat": 22.3694},
}

DISTRICT_STATION_MAP: dict[str, dict[str, str]] = {
    "中西區": {"temp": "香港天文台", "aqhi": "Central/Western"},
    "灣仔區": {"temp": "跑馬地", "aqhi": "Causeway Bay"},
    "東區": {"temp": "筲箕灣", "aqhi": "Eastern"},
    "南區": {"temp": "黃竹坑", "aqhi": "Southern"},
    "油尖旺區": {"temp": "京士柏", "aqhi": "Mong Kok"},
    "深水埗區": {"temp": "深水埗", "aqhi": "Sham Shui Po"},
    "九龍城區": {"temp": "九龍城", "aqhi": "Sham Shui Po"},
    "黃大仙區": {"temp": "黃大仙", "aqhi": "Kwun Tong"},
    "觀塘區": {"temp": "觀塘", "aqhi": "Kwun Tong"},
    "葵青區": {"temp": "青衣", "aqhi": "Kwai Chung"},
    "荃灣區": {"temp": "荃灣城門谷", "aqhi": "Tsuen Wan"},
    "屯門區": {"temp": "屯門", "aqhi": "Tuen Mun"},
    "元朗區": {"temp": "元朗公園", "aqhi": "Yuen Long"},
    "北區": {"temp": "打鼓嶺", "aqhi": "North"},
    "大埔區": {"temp": "大埔", "aqhi": "Tai Po"},
    "沙田區": {"temp": "沙田", "aqhi": "Sha Tin"},
    "西貢區": {"temp": "西貢", "aqhi": "Tseung Kwan O"},
    "離島區": {"temp": "赤鱲角", "aqhi": "Tung Chung"},
}

PORT_GEO: dict[str, dict[str, Any]] = {
    "羅湖": {"district": "北區", "lng": 114.1133, "lat": 22.5283},
    "落馬洲支線": {"district": "元朗區", "lng": 114.0694, "lat": 22.5150},
    "深圳灣": {"district": "元朗區", "lng": 113.9447, "lat": 22.5039},
    "高鐵西九龍": {"district": "油尖旺區", "lng": 114.1647, "lat": 22.3036},
    "港珠澳大橋": {"district": "離島區", "lng": 113.9508, "lat": 22.3164},
    "機場": {"district": "離島區", "lng": 113.9185, "lat": 22.3080},
    "香園圍": {"district": "北區", "lng": 114.1526, "lat": 22.5535},
    "落馬洲": {"district": "元朗區", "lng": 114.0752, "lat": 22.5204},
}

TUNNEL_GEO: dict[str, dict[str, Any]] = {
    "紅隧 (CHT)": {"district": "油尖旺區", "lng": 114.1816, "lat": 22.2925},
    "東隧 (EHT)": {"district": "觀塘區", "lng": 114.2229, "lat": 22.2974},
    "西隧 (WHT)": {"district": "油尖旺區", "lng": 114.1506, "lat": 22.2972},
}


def build_map_layers(
    weather: dict[str, Any],
    immigration: dict[str, Any],
    traffic: dict[str, Any],
    aed: dict[str, Any],
) -> dict[str, Any]:
    aed_stats = aed.get("stats") or {}
    aed_mean = float(aed_stats.get("mean_min") or 120.0)
    aed_std = float(aed_stats.get("stdev_min") or 60.0)

    aqhi_map = {
        x.get("station"): x
        for x in (weather.get("aqhi_stations") or [])
        if isinstance(x, dict) and x.get("station")
    }
    temp_map = weather.get("temp_by_place") or {}

    # Aggregate hospitals per district (pick highest wait time if multiple)
    dist_hosp: dict[str, dict[str, Any]] = {}
    markers: list[dict[str, Any]] = []

    for h in aed.get("hospitals") or []:
        name = h.get("name") or ""
        geo = HOSPITAL_GEO.get(name)
        if not geo:
            continue
        mins = float(h.get("minutes") or 0.0)
        z = round((mins - aed_mean) / aed_std, 2) if aed_std > 1e-6 else 0.0
        is_anom = mins >= 240.0 or z >= 1.0
        dist = geo["district"]
        item = {
            "kind": "hospital",
            "name": geo["alias"],
            "raw_name": name,
            "district": dist,
            "lng": geo["lng"],
            "lat": geo["lat"],
            "t45p50": h.get("t45p50") or "--",
            "t45p95": h.get("t45p95") or "--",
            "minutes": mins,
            "z_score": z,
            "anomaly": is_anom,
        }
        markers.append(item)
        if dist not in dist_hosp or mins > dist_hosp[dist]["minutes"]:
            dist_hosp[dist] = item

    # Border ports
    port_totals = {p["port"]: p["total"] for p in (immigration.get("top_ports") or [])}
    queue_map = {q["name"]: q for q in (immigration.get("live_queues") or [])}
    for pname, geo in PORT_GEO.items():
        tot = port_totals.get(pname, 0)
        q = queue_map.get(pname)
        is_anom = bool(q and (int(q.get("arr_queue", 0)) > 0 or int(q.get("dep_queue", 0)) > 0))
        markers.append(
            {
                "kind": "port",
                "name": pname,
                "district": geo["district"],
                "lng": geo["lng"],
                "lat": geo["lat"],
                "total_crossings": tot,
                "arr_queue": q.get("arr_queue", 0) if q else 0,
                "dep_queue": q.get("dep_queue", 0) if q else 0,
                "anomaly": is_anom,
            }
        )

    # Cross-harbour tunnels
    tunnels = traffic.get("tunnels") or {}
    for tname, geo in TUNNEL_GEO.items():
        eta_min = tunnels.get(tname)
        is_anom = bool(eta_min is not None and float(eta_min) >= 24.0)
        markers.append(
            {
                "kind": "tunnel",
                "name": tname,
                "district": geo["district"],
                "lng": geo["lng"],
                "lat": geo["lat"],
                "eta_min": eta_min,
                "anomaly": is_anom,
            }
        )

    # Build 18-district 3D attributes
    districts: dict[str, dict[str, Any]] = {}
    for dist_name, st_cfg in DISTRICT_STATION_MAP.items():
        t_val = temp_map.get(st_cfg["temp"], weather.get("temp_c"))
        aq_obj = aqhi_map.get(st_cfg["aqhi"]) or {}
        aq_val = aq_obj.get("aqhi")
        aq_risk = aq_obj.get("health_risk", "--")
        hosp = dist_hosp.get(dist_name)
        mins = float(hosp["minutes"]) if hosp else 0.0
        z = float(hosp["z_score"]) if hosp else 0.0
        # A hospital wait is a point observation, not a district-wide event.
        is_anom = isinstance(aq_val, (int, float)) and aq_val >= 7
        height_m = int(350 + min(mins, 420) * 6.5 + (float(aq_val) * 120 if isinstance(aq_val, (int, float)) else 0))
        districts[dist_name] = {
            "district": dist_name,
            "temp_c": t_val,
            "aqhi": aq_val,
            "aqhi_risk": aq_risk,
            "hospital_name": hosp["name"] if hosp else "區內無急症醫院",
            "aed_wait": hosp["t45p50"] if hosp else "--",
            "aed_p95": hosp["t45p95"] if hosp else "--",
            "aed_minutes": mins,
            "z_score": z,
            "anomaly": is_anom,
            "height_m": height_m,
        }

    return {"districts": districts, "markers": markers}


# ---------------------------------------------------------------------------
# Routes & Startup Pre-warmer
# ---------------------------------------------------------------------------
async def warm_cache_once() -> None:
    try:
        async with httpx.AsyncClient(headers={"User-Agent": "HK-Pulse-Observatory/1.0"}) as client:
            await asyncio.gather(
                fetch_weather(client),
                fetch_capital_flow(client),
                fetch_immigration(client),
                fetch_traffic(client),
                fetch_healthcare(client),
            )
        logger.info("Pre-warmed HK Pulse upstream caches.")
    except Exception as exc:
        logger.warning("Pre-warm warning: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    asyncio.create_task(warm_cache_once())
    yield


app = FastAPI(title="HK Pulse Observatory", lifespan=lifespan)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/snapshot")
async def api_snapshot() -> JSONResponse:
    async with httpx.AsyncClient(headers={"User-Agent": "HK-Pulse-Observatory/1.0"}) as client:
        weather, capital, immigration, traffic, aed = await asyncio.gather(
            fetch_weather(client),
            fetch_capital_flow(client),
            fetch_immigration(client),
            fetch_traffic(client),
            fetch_healthcare(client),
        )

    # Composite Statistical Anomaly Summary
    z_signals = []
    cap_stats = capital.get("stats") or {}
    imm_stats = immigration.get("stats") or {}

    if (cap_stats.get("hibor_1m") or {}).get("count", 0) > 0:
        z = cap_stats["hibor_1m"]["z_score"]
        z_signals.append({"name": "1個月 HIBOR", "z": z, "status": anomaly_label(z)})
    if (cap_stats.get("aggregate_balance") or {}).get("count", 0) > 0:
        z = cap_stats["aggregate_balance"]["z_score"]
        z_signals.append({"name": "銀行體系總結餘", "z": z, "status": anomaly_label(z)})
    if (imm_stats.get("total_crossings") or {}).get("count", 0) > 0:
        z = imm_stats["total_crossings"]["z_score"]
        z_signals.append({"name": "全港出入境總人次", "z": z, "status": anomaly_label(z)})
    if (imm_stats.get("hk_net_outflow") or {}).get("count", 0) > 0:
        z = imm_stats["hk_net_outflow"]["z_score"]
        z_signals.append({"name": "港人淨出境流量", "z": z, "status": anomaly_label(z)})

    map_layers = build_map_layers(weather, immigration, traffic, aed)

    return JSONResponse(
        {
            "generated_at_hk": datetime.now(HK_TZ).strftime("%Y-%m-%d %H:%M:%S HKT"),
            "z_signals": z_signals,
            "weather": weather,
            "capital": capital,
            "immigration": immigration,
            "traffic": traffic,
            "aed": aed,
            "map": map_layers,
        }
    )


@app.get("/api/history")
async def api_history(
    window: str = Query("90d", pattern="^(30d|90d|1y|custom)$"),
    start: str | None = Query(None),
    end: str | None = Query(None),
) -> JSONResponse:
    today_hk = datetime.now(HK_TZ).date()

    def _parse_date(val: str | None) -> date | None:
        if not val:
            return None
        try:
            return datetime.strptime(val.strip(), "%Y-%m-%d").date()
        except ValueError:
            return None

    end_dt = _parse_date(end) or today_hk
    start_dt = _parse_date(start)

    if start_dt is None:
        days_map = {"30d": 30, "90d": 90, "1y": 365, "custom": 90}
        start_dt = end_dt - timedelta(days=days_map.get(window, 90))

    if start_dt > end_dt:
        start_dt, end_dt = end_dt, start_dt

    start_iso = start_dt.strftime("%Y-%m-%d")
    end_iso = end_dt.strftime("%Y-%m-%d")

    async with httpx.AsyncClient(headers={"User-Agent": "HK-Pulse-Observatory/1.0"}) as client:
        cap_raw, imm_raw = await asyncio.gather(
            fetch_capital_raw(client),
            fetch_immigration_raw(client),
        )
        liq_recs = cap_raw.get("liq_records") or []
        if liq_recs and start_iso < liq_recs[0]["end_of_date"]:
            cap_raw = await fetch_capital_raw(client, from_date=start_iso, to_date=end_iso)

    capital = _build_capital_payload(cap_raw, start_date=start_iso, end_date=end_iso)
    immigration = _build_immigration_payload(
        imm_raw,
        start_date=start_iso,
        end_date=end_iso,
        include_daily_ports=True,
    )

    imm_all_dates = imm_raw.get("all_dates") or []
    cap_liq = cap_raw.get("liq_records") or []
    avail_min = imm_all_dates[0] if imm_all_dates else (cap_liq[0]["end_of_date"] if cap_liq else start_iso)
    avail_max = max(
        [d for d in [imm_all_dates[-1] if imm_all_dates else None, cap_liq[-1]["end_of_date"] if cap_liq else None] if d],
        default=end_iso,
    )

    return JSONResponse(
        {
            "generated_at_hk": datetime.now(HK_TZ).strftime("%Y-%m-%d %H:%M:%S HKT"),
            "range": {
                "window": window,
                "start": start_iso,
                "end": end_iso,
                "available_min_date": avail_min,
                "available_max_date": avail_max,
            },
            "capital": capital,
            "immigration": immigration,
        }
    )


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
