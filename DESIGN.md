# HK Pulse — `DESIGN.md` (Inspired by `HISS°` Editorial Kinetic System)

## 1. Visual Direction
Fuse **`HISS°` editorial kinetic brand showcase** with **Hong Kong real-time urban & financial telemetry**:
- **Dynamic Full-Bleed Hero Themes (4 Modes)** that smoothly re-theme background, ink contrast, giant watermark typography, and glassmorphic telemetry card:
  1. `capital` (資金脈動): `#C85A32` terracotta burnt-orange ground, `#FAF7F2` cream ink, watermark `CAPITAL`
  2. `border` (口岸人流): `#F4D03F` warm butter-yellow ground, `#161616` charcoal ink, watermark `BORDER`
  3. `transit` (城市動脈): `#A8E063` electric pistachio-lime ground, `#141D12` deep forest ink, watermark `TRANSIT`
  4. `alert` (醫療負荷): `#14161B` deep midnight charcoal ground, `#F4F1EA` off-white ink, `#EF4444` signal-red accent, watermark `ALERT`
- **Section 2 (3D Observatory)**: Warm editorial cream `#F4F1EA` ground with `#141414` charcoal ink and oversized bold typography (`十八區。實時脈動。`), housing the MapLibre 3D 18-district map.
- **Section 3 (Charts & Telemetry Grid)**: Matte charcoal `#111215` ground with `#F4F1EA` ink and crisp hairline borders (`rgba(244, 241, 234, 0.14)`).
- **Footer**: Deep `#0B0C0E` with infinite live ticker and edge-to-edge `HK PULSE°` wordmark.

## 2. Typography Pairing
- **Display**: `"Plus Jakarta Sans"`, `"PingFang HK"`, `"Noto Sans TC"`, sans-serif (700/800, tight tracking `-0.03em`)
- **Editorial Serif**: `"Instrument Serif"`, `"Noto Serif TC"`, Georgia, serif (regular & italic for mode titles and manifesto)
- **Data / Monospace**: `"JetBrains Mono"`, `ui-monospace`, monospace (`font-variant-numeric: tabular-nums`)

## 3. Anti-Slop Floor
- All theme tokens declared in `:root` and `[data-mode="..."]`.
- Never use `transition: all`, never use emojis as UI icons, never use purple-blue gradients, never invent fake data.
- `overflow-x: clip` on `html, body`, `:focus-visible` outlines, `prefers-reduced-motion: reduce`.
- Preserve all `/api/snapshot` live data bindings, 3D MapLibre district extrusions (constant `fill-extrusion-opacity`), and hover tooltips.
