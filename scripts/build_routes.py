#!/usr/bin/env python3
"""Generate data/static/routes.json: SCHEMATIC major seaborne supply-chain routes for the GLOBE view.
Paths follow the usual sea lanes through named chokepoints. They show where flows go, not vessel tracks or volumes.
Coordinates are [lon, lat]. Edit and re-run to change routes."""
import json
from pathlib import Path

# ---- reusable sea-lane legs ----------------------------------------------------------
GULF_OUT = [[50.2, 26.7], [53.5, 26.3], [56.4, 26.5], [58.6, 24.3], [61.5, 21.5]]            # Ras Tanura -> Hormuz -> Arabian Sea
QATAR_OUT = [[51.6, 25.95], [53.5, 26.3], [56.4, 26.5], [58.6, 24.3], [61.5, 21.5]]          # Ras Laffan -> Hormuz
ARABIAN_TO_MALACCA = [[68.0, 14.0], [77.0, 6.5], [80.6, 5.6], [88.0, 5.8], [94.5, 6.6], [96.5, 6.4], [98.5, 5.2], [100.0, 3.6], [101.6, 2.4], [103.3, 1.3], [103.8, 1.15]]
SINGAPORE_TO_SHANGHAI = [[104.4, 1.25], [107.5, 6.0], [111.5, 12.0], [115.5, 18.5], [119.5, 23.0], [122.3, 28.0], [122.6, 30.8]]
SINGAPORE_TO_JAPAN = [[104.4, 1.25], [109.0, 7.5], [116.0, 17.0], [121.6, 21.0], [124.5, 25.0], [130.0, 30.5], [135.5, 33.0], [138.0, 34.1], [139.8, 34.95]]
SINGAPORE_TO_KOREA = [[104.4, 1.25], [109.0, 7.5], [116.0, 17.0], [121.6, 21.0], [124.5, 26.5], [127.5, 32.5], [129.4, 35.4]]
ARABIAN_TO_REDSEA = [[57.0, 16.5], [51.0, 13.0], [45.5, 12.3], [43.4, 12.6], [41.0, 16.0], [38.0, 21.0], [35.0, 25.8], [33.8, 27.6], [32.6, 29.8], [32.35, 31.3]]
MED_WEST = [[32.35, 31.3], [28.0, 33.5], [22.0, 35.0], [15.0, 36.6], [11.5, 37.4], [5.0, 37.5], [-2.0, 36.2], [-5.6, 35.95]]
GIB_TO_ROTTERDAM = [[-5.6, 35.95], [-9.6, 37.0], [-9.8, 43.0], [-6.0, 48.3], [-1.5, 50.0], [1.5, 51.0], [3.7, 51.95]]
CAPE_EAST_TO_WEST = [[60.0, 5.0], [57.0, -10.0], [52.0, -28.0], [38.0, -34.0], [30.0, -35.5], [18.5, -35.6], [12.0, -28.0], [5.0, -12.0], [0.0, -5.0], [-5.0, 2.0], [-15.0, 5.0], [-20.0, 12.0], [-20.0, 20.0], [-18.0, 28.0], [-13.0, 34.0], [-9.6, 37.0]]
USGC_OUT = [[-94.7, 29.3], [-90.0, 26.5], [-85.0, 24.3], [-81.0, 24.1], [-79.7, 25.8], [-77.0, 29.0]]
USGC_TO_EUROPE = USGC_OUT + [[-65.0, 36.0], [-45.0, 42.0], [-25.0, 46.0], [-10.0, 48.5], [-5.0, 49.4], [1.5, 51.0], [3.7, 51.95]]
BALTIC_OUT = [[28.6, 60.3], [25.0, 59.8], [20.5, 58.2], [17.0, 56.0], [14.0, 55.2], [12.7, 55.9], [11.2, 57.6], [8.0, 57.9], [4.0, 56.5], [2.0, 52.5], [1.5, 51.0], [-1.5, 50.0], [-6.0, 48.3], [-9.8, 43.0], [-9.6, 37.0], [-5.6, 35.95]]
MED_EAST = list(reversed(MED_WEST))  # Gibraltar -> Port Said
BLACKSEA_OUT = [[37.8, 44.6], [34.0, 43.2], [31.0, 42.0], [29.05, 41.2], [28.0, 40.8], [26.4, 40.15], [25.5, 39.0], [25.0, 36.8]]
ODESA_OUT = [[30.75, 46.4], [30.6, 45.0], [29.6, 43.0], [29.05, 41.2], [28.0, 40.8], [26.4, 40.15], [25.5, 39.0], [25.0, 36.8]]
PANAMA_ATL_TO_PAC = [[-79.9, 9.4], [-79.5, 8.9], [-79.3, 8.0], [-79.6, 7.0], [-81.0, 6.6], [-84.0, 7.0]]
NOLA_TO_PANAMA = [[-89.3, 28.9], [-87.0, 25.0], [-85.6, 21.6], [-82.0, 16.0], [-79.9, 9.4]]
PACIFIC_TO_CHINA = [[-110.0, 15.0], [-140.0, 22.0], [-170.0, 28.0], [160.0, 32.0], [140.0, 31.0], [128.0, 30.0], [122.6, 30.8]]
SANTOS_TO_CAPE = [[-46.3, -24.1], [-35.0, -30.0], [-10.0, -36.0], [18.5, -36.0]]
CAPE_TO_CHINA = [[30.0, -35.5], [55.0, -28.0], [80.0, -15.0], [100.0, -8.0], [105.8, -6.0], [108.5, -3.0], [108.8, 1.5], [111.5, 12.0], [115.5, 18.5], [119.5, 23.0], [122.3, 28.0], [122.6, 30.8]]


def route(rid, commodity, name, path, chokepoints, note=""):
    return {"id": rid, "commodity": commodity, "name": name, "path": path, "chokepoints": chokepoints, "note": note}


ROUTES = [
    # Crude & products
    route("crude-gulf-china", "crude", "Persian Gulf → China", GULF_OUT + ARABIAN_TO_MALACCA + SINGAPORE_TO_SHANGHAI, ["Strait of Hormuz", "Malacca Strait"]),
    route("crude-gulf-japan", "crude", "Persian Gulf → Japan/Korea", GULF_OUT + ARABIAN_TO_MALACCA + SINGAPORE_TO_JAPAN, ["Strait of Hormuz", "Malacca Strait"]),
    route("crude-gulf-india", "crude", "Persian Gulf → India", GULF_OUT[:4] + [[66.0, 23.0], [69.7, 22.5]], ["Strait of Hormuz"]),
    route("crude-gulf-europe", "crude", "Persian Gulf → Europe (Red Sea/Suez)", GULF_OUT + ARABIAN_TO_REDSEA + MED_WEST + GIB_TO_ROTTERDAM, ["Strait of Hormuz", "Bab el-Mandeb Strait", "Suez Canal", "Gibraltar Strait"], "Diverted via the Cape of Good Hope when the Red Sea is disrupted."),
    route("crude-gulf-europe-cape", "crude", "Persian Gulf → Europe (Cape of Good Hope)", GULF_OUT + [[62.0, 14.0]] + CAPE_EAST_TO_WEST + GIB_TO_ROTTERDAM[1:], ["Strait of Hormuz", "Cape of Good Hope"]),
    route("crude-usgc-europe", "crude", "US Gulf Coast → Europe", USGC_TO_EUROPE, ["Dover Strait"]),
    route("crude-russia-baltic-india", "crude", "Russia Baltic → India", BALTIC_OUT + MED_EAST[1:] + list(reversed(ARABIAN_TO_REDSEA))[1:] + [[60.0, 16.0], [66.0, 21.0], [69.7, 22.5]], ["Oresund Strait", "Dover Strait", "Gibraltar Strait", "Suez Canal", "Bab el-Mandeb Strait"]),
    route("crude-russia-blacksea", "crude", "Russia Black Sea (Novorossiysk) → Med/Asia", BLACKSEA_OUT + [[28.0, 33.5], [32.35, 31.3]], ["Bosporus Strait"]),
    route("crude-wafrica-asia", "crude", "West Africa → Asia", [[7.0, 3.8], [5.0, -5.0], [8.0, -20.0], [18.5, -36.0]] + CAPE_TO_CHINA, ["Cape of Good Hope", "Sunda Strait"]),
    route("crude-brazil-china", "crude", "Brazil → China", SANTOS_TO_CAPE + CAPE_TO_CHINA, ["Cape of Good Hope"]),
    # LNG
    route("lng-qatar-asia", "lng", "Qatar → Japan/Korea/China", QATAR_OUT + ARABIAN_TO_MALACCA + SINGAPORE_TO_KOREA, ["Strait of Hormuz", "Malacca Strait"]),
    route("lng-qatar-europe", "lng", "Qatar → Europe", QATAR_OUT + ARABIAN_TO_REDSEA + MED_WEST + GIB_TO_ROTTERDAM, ["Strait of Hormuz", "Bab el-Mandeb Strait", "Suez Canal"]),
    route("lng-us-europe", "lng", "US Gulf Coast → Europe", [[-93.9, 29.7]] + USGC_TO_EUROPE[1:], []),
    route("lng-us-asia", "lng", "US Gulf Coast → Asia (Panama)", [[-93.9, 29.7], [-90.0, 26.0]] + NOLA_TO_PANAMA[2:] + PANAMA_ATL_TO_PAC + [[-110.0, 15.0], [-140.0, 25.0], [-170.0, 32.0], [160.0, 35.0], [139.8, 35.1]], ["Panama Canal"]),
    route("lng-australia-asia", "lng", "Australia → Japan/China", [[130.8, -12.3], [128.5, -9.0], [125.5, -5.0], [125.7, -3.0], [126.3, 0.0], [127.0, 3.0], [129.0, 6.0], [129.0, 12.0], [130.0, 24.0], [135.5, 33.0], [138.0, 34.1], [139.8, 34.95]], []),
    # Containers
    route("box-asia-europe", "container", "Asia → North Europe (Suez)", list(reversed(SINGAPORE_TO_SHANGHAI)) + list(reversed(ARABIAN_TO_MALACCA))[1:] + [[57.0, 16.5]] + ARABIAN_TO_REDSEA[1:] + MED_WEST + GIB_TO_ROTTERDAM, ["Taiwan Strait", "Malacca Strait", "Bab el-Mandeb Strait", "Suez Canal", "Gibraltar Strait", "Dover Strait"]),
    route("box-asia-europe-cape", "container", "Asia → North Europe (Cape diversion)", list(reversed(SINGAPORE_TO_SHANGHAI)) + list(reversed(ARABIAN_TO_MALACCA))[1:-4] + [[75.0, 3.0], [65.0, 2.0]] + CAPE_EAST_TO_WEST[1:] + GIB_TO_ROTTERDAM[1:], ["Malacca Strait", "Cape of Good Hope"]),
    route("box-transpacific", "container", "Asia → US West Coast", [[122.6, 30.8], [128.0, 30.0], [135.0, 31.5], [142.0, 34.5], [160.0, 42.0], [180.0, 45.0], [-160.0, 44.0], [-140.0, 40.0], [-125.0, 35.5], [-118.25, 33.7]], []),
    route("box-asia-useast", "container", "Asia → US East Coast (Panama)", [[122.6, 30.8], [128.0, 30.0], [140.0, 31.5], [160.0, 32.0], [-170.0, 28.0], [-140.0, 20.0], [-110.0, 13.0], [-84.0, 7.0], [-81.0, 6.6], [-79.6, 7.0], [-79.3, 8.0], [-79.5, 8.9], [-79.9, 9.4], [-78.0, 15.0], [-74.0, 20.0], [-73.0, 30.0], [-74.0, 40.5]], ["Panama Canal"]),
    # Grain & oilseeds
    route("grain-blacksea", "grain", "Black Sea grain → MENA", ODESA_OUT + [[28.5, 33.6], [29.9, 31.3]], ["Bosporus Strait"]),
    route("grain-usgulf-asia", "grain", "US Gulf grain → Asia (Panama)", NOLA_TO_PANAMA + PANAMA_ATL_TO_PAC + PACIFIC_TO_CHINA, ["Panama Canal"]),
    route("grain-brazil-china", "grain", "Brazil soybeans → China", SANTOS_TO_CAPE + CAPE_TO_CHINA, ["Cape of Good Hope"]),
    route("grain-pnw-asia", "grain", "US Pacific Northwest grain → Asia", [[-124.1, 46.2], [-140.0, 47.0], [-170.0, 47.0], [160.0, 43.0], [145.0, 37.0], [141.0, 33.5], [133.0, 31.2], [130.6, 30.2], [127.5, 32.0], [123.5, 35.0], [120.6, 35.8]], []),
    # Iron ore, coal, copper
    route("ore-australia-china", "metals", "Australia iron ore → China", [[118.6, -20.3], [116.5, -14.0], [115.7, -8.9], [117.0, -6.0], [118.2, -3.5], [119.0, 0.0], [119.6, 2.5], [121.5, 4.0], [125.8, 4.6], [127.5, 7.0], [127.0, 15.0], [125.5, 22.0], [123.5, 28.0], [122.8, 32.0], [121.5, 35.3], [120.6, 35.8]], ["Lombok Strait", "Makassar Strait"]),
    route("ore-brazil-china", "metals", "Brazil iron ore → China", [[-44.4, -2.5], [-43.0, -1.0], [-35.0, -2.0], [-33.0, -8.0], [-30.0, -20.0], [-10.0, -34.0], [18.5, -36.0]] + CAPE_TO_CHINA, ["Cape of Good Hope"]),
    route("copper-chile-china", "metals", "Chile/Peru copper → China", [[-70.4, -23.6], [-80.0, -20.0], [-110.0, -10.0], [-150.0, 0.0], [175.0, 12.0], [150.0, 22.0], [130.0, 28.5], [122.6, 30.8]], []),
    route("coal-indonesia-china", "metals", "Indonesia (Kalimantan) coal → China", [[114.5, -4.2], [111.0, -3.6], [108.8, -1.5], [108.8, 2.0], [111.5, 10.0], [115.5, 18.5], [119.5, 23.0], [121.0, 26.5]], []),
]

COMMODITIES = {
    "crude": {"label": "Crude & products", "color": "#ff9f1a"},
    "lng": {"label": "LNG", "color": "#4dd0e1"},
    "container": {"label": "Containers", "color": "#5fb0ff"},
    "grain": {"label": "Grain & oilseeds", "color": "#c7e35a"},
    "metals": {"label": "Iron ore, coal, copper", "color": "#c084fc"},
}

if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "data/static/routes.json"
    out.write_text(json.dumps({
        "note": "Schematic major seaborne routes through the usual chokepoints. Illustrative of where flows go, not vessel tracks or volumes. "
                "Live chokepoint traffic comes from IMF PortWatch; live positions from AIS.",
        "commodities": COMMODITIES, "routes": ROUTES}, separators=(",", ":")))
    print(f"wrote {out} ({len(ROUTES)} routes)")
