# HK Pulse｜香港實時城市脈動 ＆ 統計觀測站

直連香港政府與公營機構開放數據（全部免 API Key），即時聚合呈現香港的**資金進出口、出入境人流、路面車速與過海隧道、港鐵班次、停車場車位、天氣空氣及急症室輪候**，並內建統計學觀測指標（90 日 Z-Score 異常偵測、百分位數、7/30 日移動平均、平日 vs 週末比較、皮爾森相關係數）。

## 檔案結構
- `app.py`：FastAPI 後端聚合與統計運算引擎（提供 `/` 儀表板與 `/api/snapshot` JSON API）
- `static/index.html`：深色即時儀表板前端（Tailwind CSS + Chart.js）
- `Dockerfile` / `requirements.txt`：可直接一鍵部署至 Google Cloud Run

## 本機啟動方式
```bash
uv run --with fastapi --with uvicorn --with httpx uvicorn app:app --host 127.0.0.1 --port 8099
```
啟動後開啟 `http://127.0.0.1:8099` 即可瀏覽。
