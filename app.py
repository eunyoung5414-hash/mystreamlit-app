"""
SEOUL PICK - 오늘 어디가 한산할까? (UI/UX 풀 리디자인 & 한국어 지도 완비 최종본)

[Spyder에서 실행]  이 파일을 열고 F5 → Streamlit 서버가 켜지고 브라우저가 열립니다.
[터미널에서 실행]  streamlit run app.py
[배포]             GitHub에 app.py, requirements.txt 업로드 후 Streamlit Cloud 배포

데이터 출처: 서울 열린데이터광장 '서울시 실시간 도시데이터'
"""
from __future__ import annotations

import html
import json
import os
import random
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from urllib.parse import quote

import altair as alt
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv
from streamlit.runtime import exists as streamlit_is_running

# app.py와 같은 폴더의 .env 파일 읽기 (utf-8-sig: 메모장 BOM 대응)
load_dotenv(Path(__file__).with_name(".env"), encoding="utf-8-sig")

# 별도 입력 없이 바로 사용할 기본 인증키 (Streamlit Secrets / .env가 있으면 우선 적용)
DEFAULT_SEOUL_KEY = "67435345567375703630526b466a6d"
ALL_PLACES_LABEL = "전체 보기 (서울 전체)"


# ─────────────────────────────────────────────────────────────
# 0. Spyder(F5)로 실행하면 streamlit run 으로 자동 전환
# ─────────────────────────────────────────────────────────────
def launch_from_ide():
    cmd = [
        sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__),
        "--server.showEmailPrompt=false",
    ]
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(
        cmd,
        creationflags=flags,
        cwd=os.path.dirname(os.path.abspath(__file__)),
    )
    print("Streamlit 서버를 시작했습니다. 잠시 후 브라우저가 열립니다.")
    print("열리지 않으면 http://localhost:8501 로 접속하세요.")
    print("종료하려면 새로 열린 검은 창을 닫으세요.")


# ─────────────────────────────────────────────────────────────
# 1. 서울시 실시간 도시데이터 121곳 & 상황별 원클릭 프리셋
# ─────────────────────────────────────────────────────────────
def _split(text: str) -> list[str]:
    return [name.strip() for name in text.split("|") if name.strip()]


PLACES = {
    "고궁·문화유산": _split("경복궁|광화문·덕수궁|보신각|서울 암사동 유적|창덕궁·종묘"),
    "관광특구": _split(
        "강남 MICE 관광특구|동대문 관광특구|명동 관광특구|이태원 관광특구|"
        "잠실 관광특구|종로·청계 관광특구|홍대 관광특구"),
    "공원": _split(
        "강서한강공원|고척돔|광나루한강공원|광화문광장|국립중앙박물관·용산가족공원|"
        "난지한강공원|남산공원|노들섬|뚝섬한강공원|망원한강공원|반포한강공원|보라매공원|"
        "북서울꿈의숲|서대문독립공원|서리풀공원·몽마르뜨공원|서울대공원|서울숲공원|"
        "송현녹지광장|아차산|안양천|양화한강공원|어린이대공원|여의도한강공원|여의서로|"
        "올림픽공원|월드컵공원|응봉산|이촌한강공원|잠실종합운동장|잠실한강공원|"
        "잠원한강공원|청계산|홍제폭포"),
    "발달상권": _split(
        "가락시장|가로수길|광장(전통)시장|김포공항|남대문시장|노량진|덕수궁길·정동길|"
        "북창동 먹자골목|북촌한옥마을|서촌|성수카페거리|송리단길·호수단길|신촌 스타광장|"
        "압구정로데오거리|여의도|연남동|영등포 타임스퀘어|용리단길|이태원 앤틱가구거리|"
        "익선동|인사동|잠실롯데타워·석촌호수|창동 신경제 중심지|청담동 명품거리|"
        "청량리 제기동 일대 전통시장|해방촌·경리단길|DDP(동대문디자인플라자)|"
        "DMC(디지털미디어시티)"),
    "인구밀집지역": _split(
        "가산디지털단지역|강남역|건대입구역|고덕역|고속터미널역|교대역|구로디지털단지역|"
        "구로역|군자역|대림역|동대문역|뚝섬역|미아사거리역|발산역|사당역|삼각지역|"
        "서울대입구역|서울식물원·마곡나루역|서울역|선릉역|성신여대입구역|수유역|숭례문|"
        "시의회 앞|신논현역·논현역|신도림역|신림역|신정네거리역|신촌·이대역|쌍문역|"
        "양재역|역삼역|연신내역|오목교역·목동운동장|왕십리역|용산역|이태원역|잠실새내역|"
        "잠실역|장지역|장한평역|천호역|총신대입구(이수)역|충정로역|합정역|혜화역|"
        "홍대입구역(2호선)|회기역"),
}
CATEGORY_OF = {name: cat for cat, names in PLACES.items() for name in names}

PRESETS = {
    "⭐ 대표 명소": [
        "광화문·덕수궁", "경복궁", "명동 관광특구", "홍대 관광특구",
        "서울숲공원", "여의도한강공원", "반포한강공원", "북촌한옥마을",
        "성수카페거리", "익선동", "DDP(동대문디자인플라자)", "잠실롯데타워·석촌호수",
    ],
    "🌿 공원·한강": [
        "서울숲공원", "반포한강공원", "여의도한강공원", "뚝섬한강공원",
        "망원한강공원", "남산공원", "올림픽공원", "북서울꿈의숲",
        "노들섬", "이촌한강공원",
    ],
    "🏛️ 고궁·산책": [
        "경복궁", "광화문·덕수궁", "창덕궁·종묘", "북촌한옥마을",
        "서촌", "익선동", "인사동", "덕수궁길·정동길",
    ],
    "☕ 핫플·데이트": [
        "성수카페거리", "연남동", "익선동", "송리단길·호수단길",
        "용리단길", "가로수길", "해방촌·경리단길", "홍대 관광특구",
        "잠실롯데타워·석촌호수", "DDP(동대문디자인플라자)",
    ],
    "☔ 실내 추천": [
        "국립중앙박물관·용산가족공원", "DDP(동대문디자인플라자)",
        "잠실롯데타워·석촌호수", "영등포 타임스퀘어", "강남 MICE 관광특구",
        "여의도", "고속터미널역", "용산역", "서울식물원·마곡나루역",
    ],
}

INDOOR_FRIENDLY = {
    "국립중앙박물관·용산가족공원", "DDP(동대문디자인플라자)", "잠실롯데타워·석촌호수",
    "영등포 타임스퀘어", "강남 MICE 관광특구", "광화문·덕수궁", "명동 관광특구",
    "홍대 관광특구", "잠실 관광특구", "이태원 관광특구", "동대문 관광특구",
    "종로·청계 관광특구", "강남역", "성수카페거리", "고척돔", "여의도",
    "고속터미널역", "용산역", "신도림역", "왕십리역", "서울역", "김포공항",
    "서울식물원·마곡나루역", "가로수길", "인사동", "익선동", "DMC(디지털미디어시티)",
}

FALLBACK_COORDS = {
    "경복궁": (37.5796, 126.9770),
    "광화문·덕수궁": (37.5716, 126.9768),
    "창덕궁·종묘": (37.5794, 126.9910),
    "명동 관광특구": (37.5636, 126.9827),
    "홍대 관광특구": (37.5563, 126.9237),
    "서울숲공원": (37.5444, 127.0374),
    "여의도한강공원": (37.5284, 126.9343),
    "반포한강공원": (37.5103, 126.9960),
    "뚝섬한강공원": (37.5292, 127.0699),
    "망원한강공원": (37.5556, 126.8946),
    "남산공원": (37.5512, 126.9882),
    "북촌한옥마을": (37.5826, 126.9830),
    "서촌": (37.5792, 126.9707),
    "성수카페거리": (37.5446, 127.0560),
    "익선동": (37.5744, 126.9896),
    "인사동": (37.5742, 126.9857),
    "연남동": (37.5612, 126.9255),
    "DDP(동대문디자인플라자)": (37.5665, 127.0092),
    "잠실롯데타워·석촌호수": (37.5125, 127.1025),
    "영등포 타임스퀘어": (37.5171, 126.9033),
    "국립중앙박물관·용산가족공원": (37.5239, 126.9804),
    "강남 MICE 관광특구": (37.5117, 127.0595),
    "올림픽공원": (37.5209, 127.1214),
    "노들섬": (37.5177, 126.9581),
    "여의도": (37.5256, 126.9242),
    "북서울꿈의숲": (37.6204, 127.0411),
    "이촌한강공원": (37.5173, 126.9705),
    "송리단길·호수단길": (37.5097, 127.1086),
    "용리단길": (37.5305, 126.9718),
    "가로수길": (37.5206, 127.0230),
    "해방촌·경리단길": (37.5416, 126.9866),
    "덕수궁길·정동길": (37.5661, 126.9736),
    "고속터미널역": (37.5049, 127.0049),
    "용산역": (37.5298, 126.9648),
    "서울식물원·마곡나루역": (37.5694, 126.8350),
}

# 혼잡도 단계: (정렬순서, 혼잡비율, 다크/라이트 공용 고대비 HEX색상, 이모지)
LEVELS = {
    "여유": (1, 1.00, "#22c55e", "🟢"),
    "보통": (2, 0.72, "#eab308", "🟡"),
    "약간 붐빔": (3, 0.40, "#f97316", "🟠"),
    "붐빔": (4, 0.15, "#ef4444", "🔴"),
}
UNKNOWN_LEVEL = (9, 0.35, "#94a3b8", "⚪")

# 사용자 취향별 가중치: (혼잡, 강수, 미세먼지, 기온, 주차) -> 합계 100
SCORE_MODES = {
    "균형 추천 (기본)": (55, 20, 15, 10, 0),
    "한산함 최우선": (75, 10, 9, 6, 0),
    "날씨·쾌적함 중시": (35, 30, 20, 15, 0),
    "자차·주차 편리 중시": (45, 15, 12, 8, 20),
}

KST = timezone(timedelta(hours=9))


# ─────────────────────────────────────────────────────────────
# 2. API 호출 및 XML 해석
# ─────────────────────────────────────────────────────────────
def get_api_key() -> str:
    """Streamlit Secrets → .env → 기본 내장 키 순서로 로드"""
    for name in ("seoulkey", "SEOUL_API_KEY"):
        try:
            value = st.secrets.get(name, "")
        except Exception:
            value = ""
        value = (value or os.getenv(name, "")).strip()
        if value:
            return value
    return DEFAULT_SEOUL_KEY


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fields(element) -> dict:
    if element is None:
        return {}
    return {c.tag: (c.text or "").strip() for c in element if len(c) == 0}


def _extract_coords(city, place_name: str) -> tuple[float | None, float | None]:
    lats, lons = [], []
    coord_paths = [
        ("./PRK_STTS/PRK_STTS", "LAT", "LNG"),
        ("./SBIKE_STTS/SBIKE_STTS", "SBIKE_Y", "SBIKE_X"),
        ("./BUS_STN_STTS/BUS_STN_STTS", "BUS_STN_Y", "BUS_STN_X"),
    ]
    for xpath, lat_tag, lon_tag in coord_paths:
        for node in city.findall(xpath):
            lat = to_float(node.findtext(lat_tag))
            lon = to_float(node.findtext(lon_tag))
            if lat and lon and 37.40 <= lat <= 37.72 and 126.75 <= lon <= 127.20:
                lats.append(lat)
                lons.append(lon)
        if lats:
            break

    if lats and lons:
        return round(median(lats), 5), round(median(lons), 5)
    return FALLBACK_COORDS.get(place_name, (None, None))


def parse_citydata(xml_bytes: bytes, place_name: str) -> dict:
    root = ET.fromstring(xml_bytes)
    city = root.find(".//CITYDATA")
    if city is None:
        code = root.findtext(".//RESULT.CODE") or root.findtext(".//CODE") or "?"
        msg = (root.findtext(".//RESULT.MESSAGE") or root.findtext(".//MESSAGE")
               or "데이터가 없습니다.")
        raise ValueError(f"{code} {msg.strip()}")

    live = city.find("./LIVE_PPLTN_STTS/LIVE_PPLTN_STTS")
    if live is None:
        raise ValueError("실시간 인구 데이터가 없습니다.")

    subway = []
    for s in city.findall("./SUB_STTS/SUB_STTS"):
        stn = (s.findtext("SUB_STN_NM") or "").strip()
        line = (s.findtext("SUB_STN_LINE") or "").strip()
        label = f"{stn} ({line}호선)" if line else stn
        if stn and label not in subway:
            subway.append(label)

    lat, lon = _extract_coords(city, place_name)

    return {
        "name": place_name,
        "lat": lat,
        "lon": lon,
        "live": _fields(live),
        "forecast": [_fields(f) for f in live.findall("./FCST_PPLTN/FCST_PPLTN")],
        "weather": _fields(city.find("./WEATHER_STTS/WEATHER_STTS")),
        "road": _fields(city.find(".//AVG_ROAD_DATA")),
        "parking": [_fields(p) for p in city.findall("./PRK_STTS/PRK_STTS")],
        "subway": subway,
    }


def fetch_place(api_key: str, place: str):
    url = (f"http://openapi.seoul.go.kr:8088/{quote(api_key, safe='')}"
           f"/xml/citydata/1/5/{quote(place, safe='')}")
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        data = parse_citydata(response.content, place)
        return place, data, None
    except requests.RequestException as e:
        return place, None, f"통신 오류 ({type(e).__name__})"
    except (ET.ParseError, ValueError) as e:
        return place, None, str(e).replace(api_key, "***")


@st.cache_data(ttl=300, show_spinner=False)
def fetch_many(api_key: str, places: tuple[str, ...]):
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda p: fetch_place(api_key, p), places))
    data = {p: d for p, d, _ in results if d}
    errors = {p: e for p, _, e in results if e}
    fetched_at = datetime.now(KST).strftime("%H:%M")
    return data, errors, fetched_at


# ─────────────────────────────────────────────────────────────
# 3. 주차장 파싱, 맞춤형 점수 산출 및 추천 이유 생성
# ─────────────────────────────────────────────────────────────
def parking_rows(parking: list[dict]) -> list[dict]:
    """서울시 실시간 도시데이터 기준: CUR_PRK_CNT = 실시간 주차 가능 대수"""
    rows = []
    for p in parking:
        total = to_float(p.get("CPCTY"))
        avail = to_float(p.get("CUR_PRK_CNT"))
        free = None
        if p.get("CUR_PRK_YN") == "Y" and avail is not None:
            free = max(int(avail), 0)
            if total is not None and total > 0:
                free = min(free, int(total))
        rows.append({
            "주차장": p.get("PRK_NM", "-"),
            "전체 면수": None if total is None else int(total),
            "주차 가능 면수": free,
            "기본요금(원)": p.get("RATES") or "-",
            "주소": p.get("ROAD_ADDR") or p.get("ADDRESS") or "-",
        })
    return rows


def outing_score(
    level: str,
    w: dict,
    indoor: bool,
    parking_free: int | None,
    mode: str = "균형 추천 (기본)",
) -> int:
    w_crowd, w_rain, w_dust, w_temp, w_park = SCORE_MODES.get(
        mode, SCORE_MODES["균형 추천 (기본)"])

    c_ratio = LEVELS.get(level, UNKNOWN_LEVEL)[1]

    raining = w.get("PRECPT_TYPE", "") not in ("", "-", "없음", "정보없음")
    r_ratio = 1.0 if not raining else (0.75 if indoor else 0.15)

    pm10 = (w.get("PM10_INDEX") or "").replace(" ", "")
    d_ratio = {
        "좋음": 1.0,
        "보통": 0.75,
        "나쁨": 0.55 if indoor else 0.15,
        "매우나쁨": 0.45 if indoor else 0.10,
    }.get(pm10, 0.55)

    temp = to_float(w.get("TEMP"))
    if temp is None:
        t_ratio = 0.55
    elif 10 <= temp <= 26:
        t_ratio = 1.0
    elif 0 <= temp <= 30:
        t_ratio = 0.65
    else:
        t_ratio = 0.55 if indoor else 0.20

    if parking_free is None:
        p_ratio = 0.40
    elif parking_free >= 100:
        p_ratio = 1.0
    elif parking_free >= 30:
        p_ratio = 0.80
    elif parking_free >= 10:
        p_ratio = 0.55
    else:
        p_ratio = 0.25

    total = (w_crowd * c_ratio + w_rain * r_ratio + w_dust * d_ratio
             + w_temp * t_ratio + w_park * p_ratio)
    return int(round(total))


def make_reason(row: pd.Series) -> str:
    tags = []
    if row["혼잡도"] == "여유":
        tags.append("매우 한산함")
    elif row["혼잡도"] == "보통":
        tags.append("무난한 혼잡도")
    if row["미세먼지"] == "좋음":
        tags.append("공기 쾌적")
    if row["강수"] in ("-", "없음", "정보없음"):
        if pd.notna(row["기온"]) and 12 <= row["기온"] <= 25:
            tags.append("야외 산책 최적")
    elif row["실내가능"]:
        tags.append("비·눈 피할 실내OK")
    if pd.notna(row["주차가능"]) and row["주차가능"] >= 50:
        tags.append("주차 여유")
    if row["도로소통"] == "원활":
        tags.append("도로 원활")
    return " · ".join(tags[:3]) if tags else "실시간 조건 종합 추천"


def build_table(data: dict, score_mode: str = "균형 추천 (기본)") -> pd.DataFrame:
    rows = []
    for name, d in data.items():
        live, w = d["live"], d["weather"]
        level = live.get("AREA_CONGEST_LVL", "정보없음")
        indoor = name in INDOOR_FRIENDLY
        low = to_float(live.get("AREA_PPLTN_MIN"))
        high = to_float(live.get("AREA_PPLTN_MAX"))
        pop_avg = None if low is None or high is None else int((low + high) / 2)

        free_list = [r["주차 가능 면수"] for r in parking_rows(d["parking"])
                     if r["주차 가능 면수"] is not None]
        parking_free = sum(free_list) if free_list else None

        rows.append({
            "장소": name,
            "분류": CATEGORY_OF.get(name, "기타"),
            "실내가능": indoor,
            "혼잡도": level,
            "순서": LEVELS.get(level, UNKNOWN_LEVEL)[0],
            "추정인구": pop_avg,
            "기온": to_float(w.get("TEMP")),
            "강수": w.get("PRECPT_TYPE") or "-",
            "미세먼지": w.get("PM10_INDEX") or "-",
            "초미세먼지": w.get("PM25_INDEX") or "-",
            "도로소통": d["road"].get("ROAD_TRAFFIC_IDX") or "-",
            "주차가능": parking_free,
            "추천점수": outing_score(level, w, indoor, parking_free, score_mode),
            "lat": d.get("lat"),
            "lon": d.get("lon"),
        })

    table = pd.DataFrame(rows)
    table["추정인구"] = pd.to_numeric(table["추정인구"], errors="coerce").round().astype("Int64")
    table["주차가능"] = pd.to_numeric(table["주차가능"], errors="coerce").round().astype("Int64")
    table["추천이유"] = table.apply(make_reason, axis=1)
    return table.sort_values(["순서", "추정인구"], na_position="last").reset_index(drop=True)


# ─────────────────────────────────────────────────────────────
# 4. 고급 UI/UX 디자인 시스템 (다크/라이트 완벽 호환 + Pretendard)
# ─────────────────────────────────────────────────────────────
CSS = """
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');

html, body, [class*="css"], .stApp {
  font-family: 'Pretendard', -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif !important;
  letter-spacing: -0.015em;
}
.block-container {
  max-width: 1180px;
  padding-top: 2.1rem;
  padding-bottom: 3rem;
}

/* ── 1. Hero Banner ── */
.hero {
  position: relative;
  overflow: hidden;
  color: #f8fafc;
  border-radius: 28px;
  padding: 36px 40px 32px;
  margin-bottom: 18px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background:
    radial-gradient(circle at 88% 12%, rgba(56, 189, 248, 0.34), transparent 42%),
    radial-gradient(circle at 12% 95%, rgba(16, 185, 129, 0.32), transparent 46%),
    linear-gradient(128deg, #06282a 0%, #0d4f52 46%, #1d4ed8 100%);
  box-shadow: 0 20px 48px rgba(2, 6, 23, 0.32);
}
.hero-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}
.hero .brand {
  font-size: 12.5px;
  letter-spacing: 4.5px;
  font-weight: 800;
  color: #a7f3d0;
  text-transform: uppercase;
}
.live-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 13px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.42);
  border: 1px solid rgba(110, 231, 183, 0.38);
  backdrop-filter: blur(8px);
  font-size: 12px;
  font-weight: 700;
  color: #d1fae5;
}
.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #34d399;
  box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.75);
  animation: pulseLive 2s infinite;
}
@keyframes pulseLive {
  0% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.75); }
  70% { box-shadow: 0 0 0 9px rgba(52, 211, 153, 0); }
  100% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0); }
}
.hero .title {
  font-size: clamp(28px, 3.8vw, 42px);
  font-weight: 900;
  line-height: 1.18;
  margin: 4px 0 10px;
  letter-spacing: -0.03em;
}
.hero .subtitle {
  font-size: 15px;
  color: rgba(241, 245, 249, 0.88);
  max-width: 660px;
  line-height: 1.55;
}
.hero-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 18px;
}
.hero .chip {
  padding: 6px 13px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.13);
  border: 1px solid rgba(255, 255, 255, 0.18);
  backdrop-filter: blur(6px);
  font-size: 12.5px;
  font-weight: 600;
  color: #f8fafc;
}

/* ── 2. 상단 KPI 통계 Bento 바 ── */
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(136px, 1fr));
  gap: 12px;
  margin: 12px 0 22px;
}
.stat {
  background: var(--secondary-background-color);
  color: var(--text-color);
  border-radius: 18px;
  padding: 15px 18px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-top: 3px solid var(--c);
  box-shadow: 0 6px 18px rgba(2, 6, 23, 0.08);
  transition: transform 0.2s ease, border-color 0.2s ease;
}
.stat:hover {
  transform: translateY(-2px);
  border-color: var(--c);
}
.stat-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  opacity: 0.72;
  margin-bottom: 5px;
}
.stat-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c);
  flex-shrink: 0;
}
.stat b {
  font-size: 24px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}

/* ── 3. TOP 3 / 비교 / 상세 Bento 카드 ── */
.card {
  position: relative;
  background: var(--secondary-background-color);
  color: var(--text-color);
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 22px;
  padding: 22px 22px 20px;
  margin-bottom: 12px;
  overflow: hidden;
  box-shadow: 0 10px 26px rgba(2, 6, 23, 0.12);
  transition: transform 0.22s ease, box-shadow 0.22s ease, border-color 0.22s ease;
}
.card::before {
  content: "";
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 5px;
  background: linear-gradient(90deg, var(--c), #38bdf8);
}
.card:hover {
  transform: translateY(-4px);
  border-color: rgba(56, 189, 248, 0.55);
  box-shadow: 0 16px 34px rgba(2, 6, 23, 0.22);
}
.card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.card .rank-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  background: rgba(148, 163, 184, 0.14);
  color: var(--text-color);
}
.card .cat-tag {
  font-size: 11.5px;
  font-weight: 600;
  opacity: 0.68;
}
.card .name {
  font-size: 20px;
  font-weight: 800;
  line-height: 1.3;
  margin: 4px 0 8px;
  min-height: 52px;
  letter-spacing: -0.02em;
}
.card .reason {
  display: inline-block;
  font-size: 12px;
  font-weight: 700;
  color: #10b981;
  background: rgba(16, 185, 129, 0.13);
  border: 1px solid rgba(16, 185, 129, 0.28);
  padding: 3px 10px;
  border-radius: 999px;
  margin-bottom: 12px;
}
.score-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-top: 2px;
}
.card .score {
  font-size: 34px;
  font-weight: 900;
  font-variant-numeric: tabular-nums;
  background: linear-gradient(90deg, #10b981, #38bdf8);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  line-height: 1.1;
}
.card .score-max {
  font-size: 13px;
  font-weight: 600;
  opacity: 0.6;
  margin-left: 3px;
}
.bar {
  height: 7px;
  border-radius: 99px;
  background: rgba(148, 163, 184, 0.2);
  margin: 8px 0 14px;
  overflow: hidden;
}
.bar i {
  display: block;
  height: 100%;
  border-radius: 99px;
  background: linear-gradient(90deg, #10b981, #38bdf8);
}

/* 카드 내부 2x2 미니 그리드 */
.meta-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-bottom: 14px;
}
.meta-item {
  background: rgba(148, 163, 184, 0.09);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 12px;
  padding: 8px 10px;
}
.meta-item span {
  display: block;
  font-size: 11px;
  opacity: 0.65;
  margin-bottom: 2px;
}
.meta-item b {
  font-size: 13px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

/* 네이버 / 카카오 길찾기 버튼 */
.nav-row {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}
.nav-btn {
  flex: 1;
  text-align: center;
  padding: 7px 10px;
  border-radius: 11px;
  font-size: 12px;
  font-weight: 700;
  text-decoration: none !important;
  transition: transform 0.16s ease, filter 0.16s ease;
}
.nav-btn:hover {
  transform: translateY(-1px);
  filter: brightness(1.08);
}
.nav-naver {
  background: rgba(3, 199, 90, 0.14);
  color: #22c55e !important;
  border: 1px solid rgba(3, 199, 90, 0.35);
}
.nav-kakao {
  background: rgba(250, 204, 21, 0.14);
  color: #eab308 !important;
  border: 1px solid rgba(250, 204, 21, 0.35);
}

/* ── 4. 스페셜 배너 ── */
.best {
  border-radius: 22px;
  padding: 24px 28px;
  margin-bottom: 18px;
  color: #f8fafc;
  line-height: 1.75;
  border: 1px solid rgba(52, 211, 153, 0.38);
  background:
    radial-gradient(circle at 92% 15%, rgba(56, 189, 248, 0.28), transparent 40%),
    linear-gradient(125deg, #064e3b 0%, #0f766e 52%, #1e40af 100%);
  box-shadow: 0 14px 32px rgba(6, 78, 59, 0.26);
}
.best .eyebrow {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 1px;
  color: #a7f3d0;
  text-transform: uppercase;
}
.best .pick {
  font-size: clamp(22px, 3vw, 28px);
  font-weight: 900;
  margin-right: 10px;
}
.random-box {
  border-radius: 20px;
  padding: 18px 24px;
  margin-bottom: 18px;
  background: linear-gradient(125deg, rgba(245, 158, 11, 0.16), rgba(56, 189, 248, 0.16));
  color: var(--text-color);
  border: 1.5px solid rgba(245, 158, 11, 0.45);
  line-height: 1.75;
}
.lock-box {
  border-radius: 18px;
  padding: 16px 22px;
  margin: 4px 0 16px;
  background: linear-gradient(125deg, rgba(14, 116, 144, 0.22), rgba(37, 99, 235, 0.20));
  color: var(--text-color);
  border: 1.5px solid rgba(56, 189, 248, 0.55);
  line-height: 1.75;
}
.vs-win {
  border-radius: 18px;
  padding: 16px 22px;
  margin-bottom: 16px;
  background: linear-gradient(125deg, rgba(16, 185, 129, 0.18), rgba(56, 189, 248, 0.18));
  color: var(--text-color);
  border: 1.5px solid rgba(16, 185, 129, 0.45);
  font-weight: 700;
  font-size: 16px;
}

/* ── 5. 뱃지 & 섹션 타이틀 ── */
.badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #ffffff;
  border-radius: 999px;
  padding: 3px 11px;
  font-size: 12px;
  font-weight: 700;
  background: var(--c);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18);
}
.section-label {
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.02em;
  opacity: 0.78;
  margin: 6px 0 10px;
}
.sidebar-brand {
  border-radius: 16px;
  padding: 14px 16px;
  margin-bottom: 14px;
  background: linear-gradient(130deg, rgba(16, 185, 129, 0.18), rgba(37, 99, 235, 0.18));
  border: 1px solid rgba(56, 189, 248, 0.28);
}
.sidebar-brand .sb-title {
  font-size: 16px;
  font-weight: 900;
  letter-spacing: 1px;
}
.sidebar-brand .sb-sub {
  font-size: 12px;
  opacity: 0.75;
  margin-top: 2px;
}

/* ── 6. Streamlit 기본 위젯 고급화 ── */
.stTabs [data-baseweb="tab-list"] {
  gap: 8px;
  background: var(--secondary-background-color);
  padding: 6px;
  border-radius: 16px;
  border: 1px solid rgba(148, 163, 184, 0.2);
}
.stTabs [data-baseweb="tab"] {
  height: 42px;
  border-radius: 12px !important;
  padding: 0 16px !important;
  font-weight: 700 !important;
  font-size: 14px !important;
  border: none !important;
  transition: all 0.18s ease;
}
.stTabs [aria-selected="true"] {
  background: linear-gradient(130deg, #0d9488, #2563eb) !important;
  color: #ffffff !important;
  box-shadow: 0 4px 14px rgba(13, 148, 136, 0.35);
}
.stTabs [data-baseweb="tab-highlight"] {
  display: none !important;
}
.stButton > button {
  border-radius: 13px !important;
  font-weight: 700 !important;
  transition: transform 0.16s ease, box-shadow 0.16s ease !important;
}
.stButton > button:hover {
  transform: translateY(-1px);
}
.stButton > button[kind="primary"] {
  background: linear-gradient(130deg, #0d9488, #2563eb) !important;
  border: none !important;
  color: #ffffff !important;
  box-shadow: 0 6px 16px rgba(13, 148, 136, 0.32) !important;
}
div[data-testid="stExpander"] {
  border-radius: 16px !important;
  border: 1px solid rgba(148, 163, 184, 0.22) !important;
  overflow: hidden;
}
div[data-testid="stMetric"] {
  background: var(--secondary-background-color);
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 16px;
  padding: 14px 18px;
  box-shadow: 0 4px 12px rgba(2, 6, 23, 0.06);
}
.footer-bar {
  text-align: center;
  padding: 18px 12px 6px;
  font-size: 12.5px;
  opacity: 0.65;
  border-top: 1px solid rgba(148, 163, 184, 0.2);
  margin-top: 28px;
}
</style>
"""


def color_of(level: str) -> str:
    return LEVELS.get(level, UNKNOWN_LEVEL)[2]


def badge(level: str) -> str:
    return f'<span class="badge" style="--c:{color_of(level)}">{html.escape(level)}</span>'


def temp_text(value) -> str:
    return "-" if pd.isna(value) else f"{value:.1f}℃"


def naver_map_url(place: str) -> str:
    return f"https://map.naver.com/p/search/{quote('서울 ' + place)}"


def kakao_map_url(place: str) -> str:
    return f"https://map.kakao.com/link/search/{quote('서울 ' + place)}"


def level_color(show_legend: bool = True):
    return alt.Color(
        "혼잡도:N",
        legend=alt.Legend(orient="top", titleFontSize=12, labelFontSize=12) if show_legend else None,
        scale=alt.Scale(
            domain=list(LEVELS),
            range=[v[2] for v in LEVELS.values()],
        ),
    )


def style_altair(chart):
    return (
        chart.configure(background="transparent")
             .configure_view(strokeWidth=0)
             .configure_axis(gridOpacity=0.22, domainOpacity=0.35, labelFont="Pretendard", titleFont="Pretendard")
             .configure_legend(labelFont="Pretendard", titleFont="Pretendard")
    )


def short_label(name: str) -> str:
    return (
        name.replace(" 관광특구", "")
            .replace("(동대문디자인플라자)", "")
            .replace("·용산가족공원", "")
    )


# ─────────────────────────────────────────────────────────────
# 5. 상황별 프리셋 & 접이식 장소 선택기
# ─────────────────────────────────────────────────────────────
def _reset_map_focus():
    st.session_state["map_focus_place"] = ALL_PLACES_LABEL


def apply_preset(preset_name: str):
    targets = set(PRESETS.get(preset_name, []))
    for category, names in PLACES.items():
        st.session_state[f"places_{category}"] = [n for n in names if n in targets]
    st.session_state["categories"] = list(PLACES)
    st.session_state["active_preset"] = preset_name
    st.session_state["map_focus_place"] = ALL_PLACES_LABEL
    st.session_state["_last_chart_pick"] = None
    st.session_state.pop("random_pick", None)


def clear_selection():
    for category in PLACES:
        st.session_state[f"places_{category}"] = []
    st.session_state["active_preset"] = "직접 선택"
    st.session_state["map_focus_place"] = ALL_PLACES_LABEL
    st.session_state["_last_chart_pick"] = None
    st.session_state.pop("random_pick", None)


def render_selector() -> list[str]:
    if "categories" not in st.session_state:
        apply_preset("⭐ 대표 명소")

    for key in ["categories"] + [f"places_{c}" for c in PLACES]:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]

    st.markdown('<div class="section-label">🎯 상황별 원클릭 테마 선택</div>', unsafe_allow_html=True)
    preset_names = list(PRESETS.keys())
    p_cols = st.columns(len(preset_names))
    active = st.session_state.get("active_preset", "")
    for col, pname in zip(p_cols, preset_names):
        btn_type = "primary" if active == pname else "secondary"
        col.button(pname, on_click=apply_preset, args=(pname,),
                   type=btn_type, width="stretch")

    current_places = []
    for category in PLACES:
        current_places += st.session_state.get(f"places_{category}", [])

    with st.expander(
        f"📍 서울 121곳 중 직접 고르기 (현재 {len(current_places)}곳 선택됨 · 클릭해서 펼치기)",
        expanded=False,
    ):
        c1, c2 = st.columns([3, 1])
        c1.caption("원하는 분류를 켜고 장소를 눌러 추가/제거하세요. (쾌적한 속도를 위해 20곳 이내 권장)")
        c2.button("🧹 모두 해제", on_click=clear_selection, width="stretch")

        categories = st.pills("장소 분류", list(PLACES),
                              selection_mode="multi", key="categories")
        places = []
        for category, names in PLACES.items():
            if category in categories:
                places += st.pills(
                    f"**{category}** ({len(names)}곳)",
                    names,
                    selection_mode="multi",
                    key=f"places_{category}",
                )
        if len(places) > 25:
            st.warning(f"현재 {len(places)}곳이 선택되어 로딩이 다소 걸릴 수 있습니다. "
                       "20곳 이내 선택을 권장합니다.")
        return places


# ─────────────────────────────────────────────────────────────
# 6. 지도-분포 상호 연동 헬퍼 (무인증 한국어 지도 + 테마 스위치)
# ─────────────────────────────────────────────────────────────
def _extract_chart_pick(chart_state) -> str | None:
    if not chart_state:
        return None
    sel = chart_state.get("selection") if isinstance(chart_state, dict) else getattr(chart_state, "selection", None)
    if not sel:
        return None
    items = sel.get("spot_select") if isinstance(sel, dict) else getattr(sel, "spot_select", None)
    if isinstance(items, list) and items and isinstance(items[0], dict):
        return items[0].get("장소")
    return None


def _build_leaflet_html(map_df: pd.DataFrame, selected_place: str | None) -> str:
    """API 키 없이 iframe에서도 즉시 표시되는 한국어 다크/일반/위성 지도"""
    # 위도·경도 순으로 정렬해 인접 명소의 라벨 방향이 서로 겹치지 않게 분산
    sorted_df = map_df.sort_values(["lat", "lon"], ascending=[False, True]).reset_index(drop=True)
    points = []
    for _, row in sorted_df.iterrows():
        pop = None if pd.isna(row["추정인구"]) else int(row["추정인구"])
        park = None if pd.isna(row["주차가능"]) else int(row["주차가능"])
        points.append({
            "name": row["장소"],
            "short": short_label(row["장소"]),
            "cat": row["분류"],
            "level": row["혼잡도"],
            "color": color_of(row["혼잡도"]),
            "score": int(row["추천점수"]),
            "pop_txt": "정보 없음" if pop is None else f"약 {pop:,}명",
            "radius": 10 if pop is None else round(min(25, max(10, (pop ** 0.5) * 0.082)), 1),
            "temp": temp_text(row["기온"]),
            "pm10": str(row["미세먼지"]),
            "road": str(row["도로소통"]),
            "park_txt": "미제공" if park is None else f"약 {park:,}면",
            "reason": str(row["추천이유"]),
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
            "naver": naver_map_url(row["장소"]),
            "kakao": kakao_map_url(row["장소"]),
        })

    points_json = json.dumps(points, ensure_ascii=False).replace("</", "<\\/")
    selected_json = json.dumps(selected_place, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css" />
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  html, body {{
    height: 100%; width: 100%; margin: 0; padding: 0;
    background: transparent;
    font-family: 'Pretendard', -apple-system, BlinkMacSystemFont, sans-serif;
  }}
  #map {{
    height: 100%; width: 100%;
    background: #0b1120;
    border-radius: 18px;
    border: 1.5px solid rgba(148, 163, 184, 0.26);
    box-sizing: border-box;
    overflow: hidden;
  }}
  /* 한국어 일반 지도 타일을 선명한 네이비 다크 모드로 변환 (마커·팝업 색상은 유지) */
  .leaflet-layer.kr-dark-tiles {{
    filter: invert(100%) hue-rotate(180deg) brightness(90%) contrast(94%) saturate(70%);
  }}
  /* 우측 상단 지도 스타일 전환 컨트롤 다크 디자인 */
  .leaflet-control-layers {{
    background: rgba(15, 23, 42, 0.90) !important;
    color: #f8fafc !important;
    border: 1px solid rgba(148, 163, 184, 0.4) !important;
    border-radius: 12px !important;
    backdrop-filter: blur(8px);
    box-shadow: 0 6px 18px rgba(0,0,0,0.4) !important;
    font-size: 12px !important;
    font-weight: 600 !important;
  }}
  .leaflet-control-layers-expanded {{
    padding: 8px 12px !important;
  }}
  .leaflet-bar a {{
    background: rgba(15, 23, 42, 0.90) !important;
    color: #f8fafc !important;
    border-color: rgba(148, 163, 184, 0.35) !important;
  }}
  .leaflet-bar a:hover {{
    background: #1e293b !important;
  }}
  .spot-tip {{
    background: rgba(15, 23, 42, 0.92) !important;
    color: #f8fafc !important;
    border: 1px solid rgba(148, 163, 184, 0.5) !important;
    border-radius: 8px !important;
    padding: 2px 8px !important;
    font-size: 11px !important;
    font-weight: 700 !important;
    box-shadow: 0 4px 10px rgba(0,0,0,0.45) !important;
    white-space: nowrap;
  }}
  .spot-tip-locked {{
    background: linear-gradient(120deg, #0f766e, #2563eb) !important;
    color: #ffffff !important;
    border: 1.5px solid #7dd3fc !important;
    font-size: 12.5px !important;
    padding: 3px 10px !important;
    z-index: 1000 !important;
  }}
  .leaflet-tooltip-top:before, .leaflet-tooltip-bottom:before,
  .leaflet-tooltip-left:before, .leaflet-tooltip-right:before {{
    display: none !important;
  }}
  .leaflet-popup-content-wrapper {{
    background: rgba(15, 23, 42, 0.96); color: #f8fafc;
    border: 1.5px solid #38bdf8; border-radius: 16px;
    backdrop-filter: blur(8px);
    box-shadow: 0 12px 30px rgba(0,0,0,0.65);
  }}
  .leaflet-popup-tip {{ background: #0f172a; }}
  .leaflet-popup-close-button {{ color: #94a3b8 !important; }}
  .pop-card {{ min-width: 220px; line-height: 1.65; font-size: 12.5px; }}
  .pop-title {{ font-size: 15px; font-weight: 900; margin-bottom: 4px; }}
  .pop-badge {{
    display: inline-block; padding: 2px 9px; border-radius: 999px;
    color: #fff; font-weight: 700; font-size: 11.5px; margin-right: 6px;
  }}
  .pop-score {{ color: #38bdf8; font-weight: 900; font-size: 14px; }}
  .pop-reason {{
    margin: 6px 0; padding: 4px 9px; border-radius: 8px;
    background: rgba(16, 185, 129, 0.16); color: #6ee7b7; font-size: 11.5px;
    border: 1px solid rgba(16, 185, 129, 0.3);
  }}
  .pop-links {{ display: flex; gap: 6px; margin-top: 9px; }}
  .pop-links a {{
    flex: 1; text-align: center; padding: 4px 8px;
    border-radius: 8px; background: #1e293b; color: #7dd3fc;
    text-decoration: none; font-size: 11.5px; font-weight: 700;
    border: 1px solid #334155;
  }}
  .pop-links a:hover {{ background: #334155; }}
</style>
</head>
<body>
<div id="map"></div>
<script>
  const points = {points_json};
  const selectedName = {selected_json};

  // API 키·Referer 제한 없이 한국어 지명·지하철역까지 표시되는 3가지 베이스맵
  const krDark = L.tileLayer(
    "https://mt{{s}}.google.com/vt/lyrs=m&hl=ko&x={{x}}&y={{y}}&z={{z}}",
    {{
      subdomains: ["0", "1", "2", "3"],
      maxZoom: 19,
      className: "kr-dark-tiles",
      attribution: "&copy; Map Data"
    }}
  );
  const krLight = L.tileLayer(
    "https://mt{{s}}.google.com/vt/lyrs=m&hl=ko&x={{x}}&y={{y}}&z={{z}}",
    {{
      subdomains: ["0", "1", "2", "3"],
      maxZoom: 19,
      attribution: "&copy; Map Data"
    }}
  );
  const satHybrid = L.tileLayer(
    "https://mt{{s}}.google.com/vt/lyrs=y&hl=ko&x={{x}}&y={{y}}&z={{z}}",
    {{
      subdomains: ["0", "1", "2", "3"],
      maxZoom: 19,
      attribution: "&copy; Imagery"
    }}
  );

  const map = L.map("map", {{
    zoomControl: true,
    layers: [krDark]
  }}).setView([37.552, 126.988], 11.5);

  L.control.layers(
    {{
      "🌙 한국어 다크 (기본)": krDark,
      "☀️ 한국어 일반": krLight,
      "🛰️ 서울 위성": satHybrid
    }},
    null,
    {{ position: "topright", collapsed: true }}
  ).addTo(map);

  const bounds = [];
  let lockedMarker = null;
  let lockedCoord = null;
  const dirs = ["top", "right", "bottom", "left"];

  function dirOffset(dir, r) {{
    if (dir === "top") return [0, -(r + 5)];
    if (dir === "bottom") return [0, r + 5];
    if (dir === "right") return [r + 6, 0];
    return [-(r + 6), 0];
  }}

  function popupHtml(p) {{
    return `
      <div class="pop-card">
        <div class="pop-title">${{p.name}} <span style="font-size:11px;color:#94a3b8;font-weight:600;">(${{p.cat}})</span></div>
        <div style="margin-bottom:4px;">
          <span class="pop-badge" style="background:${{p.color}}">${{p.level}}</span>
          <span class="pop-score">${{p.score}}점</span>
        </div>
        <div class="pop-reason">✨ ${{p.reason}}</div>
        <div>👥 추정인구: <b>${{p.pop_txt}}</b></div>
        <div>🌡️ 기온/미세먼지: <b>${{p.temp}} · ${{p.pm10}}</b></div>
        <div>🚗 도로/주차: <b>${{p.road}} · ${{p.park_txt}}</b></div>
        <div class="pop-links">
          <a href="${{p.naver}}" target="_blank" rel="noopener noreferrer">🗺️ 네이버 지도 ↗</a>
          <a href="${{p.kakao}}" target="_blank" rel="noopener noreferrer">📍 카카오맵 ↗</a>
        </div>
      </div>`;
  }}

  points.forEach((p, idx) => {{
    const isLocked = selectedName && p.name === selectedName;
    const isDimmed = selectedName && !isLocked;

    if (isLocked) {{
      L.circleMarker([p.lat, p.lon], {{
        radius: p.radius + 12,
        color: "#38bdf8",
        weight: 3,
        fillColor: "#38bdf8",
        fillOpacity: 0.24,
        interactive: false
      }}).addTo(map);
    }}

    const marker = L.circleMarker([p.lat, p.lon], {{
      radius: isLocked ? p.radius + 3 : p.radius,
      color: isLocked ? "#ffffff" : "rgba(255,255,255,0.88)",
      weight: isLocked ? 3 : 1.8,
      fillColor: p.color,
      fillOpacity: isLocked ? 0.96 : (isDimmed ? 0.30 : 0.88)
    }}).addTo(map);

    marker.bindPopup(popupHtml(p), {{ maxWidth: 275, offset: [0, -4] }});

    const d = isLocked ? "bottom" : dirs[idx % dirs.length];
    const tipText = isLocked
      ? `📍 ${{p.short}} · ${{p.score}}점`
      : `<span style="color:${{p.color}}">●</span> ${{p.short}}`;

    marker.bindTooltip(tipText, {{
      permanent: true,
      direction: d,
      offset: isLocked ? [0, p.radius + 8] : dirOffset(d, p.radius),
      className: isLocked ? "spot-tip spot-tip-locked" : "spot-tip",
      opacity: isDimmed ? 0.45 : 0.96
    }});

    marker.on("click", () => {{
      map.panTo([p.lat, p.lon], {{ animate: true }});
    }});

    bounds.push([p.lat, p.lon]);
    if (isLocked) {{
      lockedMarker = marker;
      lockedCoord = [p.lat, p.lon];
    }}
  }});

  if (lockedMarker && lockedCoord) {{
    map.setView(lockedCoord, 14, {{ animate: true }});
    setTimeout(() => lockedMarker.openPopup(), 250);
  }} else if (bounds.length === 1) {{
    map.setView(bounds[0], 13);
  }} else if (bounds.length > 1) {{
    map.fitBounds(bounds, {{ padding: [40, 40], maxZoom: 13 }});
  }}
</script>
</body>
</html>"""


def _assign_label_positions(q_df: pd.DataFrame, x_max: float) -> pd.DataFrame:
    df = q_df.sort_values(["추정인구_수", "추천점수"]).reset_index(drop=True)
    placed = []
    slots, aligns = [], []

    for _, row in df.iterrows():
        nx = float(row["추정인구_수"]) / max(x_max, 1.0)
        ny = float(row["추천점수"]) / 112.0

        if nx < 0.13:
            align = "left"
        elif nx > 0.86:
            align = "right"
        else:
            align = "center"

        used = set()
        for px, py, pslot in placed:
            if abs(nx - px) < 0.22 and abs(ny - py) < 0.14:
                used.add(pslot)

        chosen = 0
        for candidate in (0, 1, 2, 3):
            if candidate not in used:
                chosen = candidate
                break

        placed.append((nx, ny, chosen))
        slots.append(chosen)
        aligns.append(align)

    df["label_slot"] = slots
    df["label_align"] = aligns
    return df


# ─────────────────────────────────────────────────────────────
# 7. 대시보드 섹션 렌더링
# ─────────────────────────────────────────────────────────────
def render_stats(table: pd.DataFrame, fetched_at: str):
    items = [("조회 장소", f"{len(table)}곳", "#38bdf8")]
    for level in LEVELS:
        items.append((level, f"{(table['혼잡도'] == level).sum()}곳", color_of(level)))
    items.append(("기준 시각", fetched_at, "#a855f7"))
    boxes = "".join(
        f'<div class="stat" style="--c:{c}">'
        f'<div class="stat-head"><span class="stat-dot"></span>{k}</div>'
        f'<b>{v}</b></div>'
        for k, v, c in items
    )
    st.markdown(f'<div class="stats">{boxes}</div>', unsafe_allow_html=True)


def render_random_banner(table: pd.DataFrame):
    pick_name = st.session_state.get("random_pick")
    if not pick_name or pick_name not in set(table["장소"]):
        return
    row = table[table["장소"] == pick_name].iloc[0]
    people = "-" if pd.isna(row["추정인구"]) else f"약 {row['추정인구']:,}명"
    st.markdown(f"""
<div class="random-box">
<div style="font-size:12px;font-weight:800;opacity:0.75;margin-bottom:4px;">🎲 TODAY'S RANDOM PICK</div>
<span style="font-size:22px;font-weight:900;margin-right:8px;">{html.escape(row['장소'])}</span>{badge(row['혼잡도'])}<br>
추천 점수 <b>{row['추천점수']}점</b> · 👥 {people} · 🌡️ {temp_text(row['기온'])}
 · 😷 {html.escape(row['미세먼지'])} · ✨ {html.escape(row['추천이유'])}
<div class="nav-row" style="max-width:300px;margin-top:10px;">
<a class="nav-btn nav-naver" href="{naver_map_url(row['장소'])}" target="_blank">🗺️ 네이버 지도 ↗</a>
<a class="nav-btn nav-kakao" href="{kakao_map_url(row['장소'])}" target="_blank">📍 카카오맵 ↗</a>
</div>
</div>""", unsafe_allow_html=True)


def render_top3(table: pd.DataFrame, score_mode: str):
    head_l, head_r = st.columns([3.2, 1.4])
    head_l.subheader(f"🌿 지금 가기 좋은 추천 TOP 3 · {score_mode}")
    include_station = head_r.checkbox("역세권(인구밀집지역) 포함", value=False)

    pool = table if include_station else table[table["분류"] != "인구밀집지역"]
    if pool.empty:
        pool = table

    calm = pool[pool["혼잡도"].isin(["여유", "보통"])]
    if calm.empty:
        st.warning("현재 '여유·보통' 장소가 없어, 추천 점수가 높은 순으로 표시합니다.")
        calm = pool

    top = calm.sort_values(["추천점수", "추정인구"], ascending=[False, True]).head(3)
    columns = st.columns(3)
    medals = ["🥇 1순위", "🥈 2순위", "🥉 3순위"]

    for i, (column, (_, row)) in enumerate(zip(columns, top.iterrows())):
        people = "-" if pd.isna(row["추정인구"]) else f"약 {row['추정인구']:,}명"
        parking = "미제공" if pd.isna(row["주차가능"]) else f"약 {row['주차가능']:,}면"
        indoor_tag = " · 🏠실내OK" if row["실내가능"] else ""
        column.markdown(f"""
<div class="card" style="--c:{color_of(row['혼잡도'])}">
<div class="card-top">
<span class="rank-pill">{medals[i]}</span>
<span class="cat-tag">{html.escape(row['분류'])}{indoor_tag}</span>
</div>
<div class="name">{html.escape(row['장소'])}</div>
<div class="reason">✨ {html.escape(row['추천이유'])}</div>
<div class="score-row">
<div><span class="score">{row['추천점수']}</span><span class="score-max">/ 100점</span></div>
{badge(row['혼잡도'])}
</div>
<div class="bar"><i style="width:{row['추천점수']}%"></i></div>
<div class="meta-grid">
<div class="meta-item"><span>👥 추정 인구</span><b>{people}</b></div>
<div class="meta-item"><span>🌡️ 현재 기온</span><b>{temp_text(row['기온'])}</b></div>
<div class="meta-item"><span>😷 미세먼지</span><b>{html.escape(row['미세먼지'])}</b></div>
<div class="meta-item"><span>🅿️ 주차 가능</span><b>{parking}</b></div>
</div>
<div class="nav-row">
<a class="nav-btn nav-naver" href="{naver_map_url(row['장소'])}" target="_blank">🗺️ 네이버 지도 ↗</a>
<a class="nav-btn nav-kakao" href="{kakao_map_url(row['장소'])}" target="_blank">📍 카카오맵 ↗</a>
</div>
</div>""", unsafe_allow_html=True)


def render_map_and_quadrant(table: pd.DataFrame):
    options = [ALL_PLACES_LABEL] + table["장소"].tolist()

    chart_pick = _extract_chart_pick(st.session_state.get("quadrant_chart"))
    last_pick = st.session_state.get("_last_chart_pick")
    if chart_pick != last_pick:
        st.session_state["_last_chart_pick"] = chart_pick
        if chart_pick in options:
            st.session_state["map_focus_place"] = chart_pick
        elif chart_pick is None:
            st.session_state["map_focus_place"] = ALL_PLACES_LABEL

    if st.session_state.get("map_focus_place") not in options:
        st.session_state["map_focus_place"] = ALL_PLACES_LABEL

    fc1, fc2 = st.columns([3.8, 1])
    focused = fc1.selectbox(
        "🎯 장소 선택 → 왼쪽 지도 & 오른쪽 분포 동시 잠금 (오른쪽 차트의 원을 직접 클릭해도 잠깁니다)",
        options=options,
        key="map_focus_place",
    )
    fc2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    fc2.button(
        "🔓 전체 보기",
        on_click=_reset_map_focus,
        width="stretch",
        disabled=(focused == ALL_PLACES_LABEL),
    )

    selected_place = None if focused == ALL_PLACES_LABEL else focused

    if selected_place:
        row = table[table["장소"] == selected_place].iloc[0]
        pop_txt = "-" if pd.isna(row["추정인구"]) else f"약 {int(row['추정인구']):,}명"
        park_txt = "미제공" if pd.isna(row["주차가능"]) else f"약 {int(row['주차가능']):,}면"
        st.markdown(f"""
<div class="lock-box">
<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
<div>🔒 <b style="font-size:17px;">{html.escape(selected_place)}</b> <span style="opacity:0.7;font-size:13px;">({html.escape(row['분류'])})</span> &nbsp; {badge(row['혼잡도'])}</div>
<div style="font-weight:900;color:#38bdf8;font-size:18px;">추천 점수 {int(row['추천점수'])}점</div>
</div>
<div style="margin-top:6px;font-size:13.5px;opacity:0.92;">
👥 {pop_txt} · 🌡️ {temp_text(row['기온'])} · 😷 미세먼지 {html.escape(row['미세먼지'])}
 · 🚗 도로 {html.escape(row['도로소통'])} · 🅿️ 주차 {park_txt} · ✨ {html.escape(row['추천이유'])}
</div>
<div class="nav-row" style="max-width:300px;margin-top:10px;">
<a class="nav-btn nav-naver" href="{naver_map_url(selected_place)}" target="_blank">🗺️ 네이버 길찾기 ↗</a>
<a class="nav-btn nav-kakao" href="{kakao_map_url(selected_place)}" target="_blank">📍 카카오맵 ↗</a>
</div>
</div>""", unsafe_allow_html=True)

    c_left, c_right = st.columns([1.15, 1])

    with c_left:
        st.markdown("#### 🗺️ 서울 실시간 혼잡도 지도")
        map_df = table.dropna(subset=["lat", "lon"]).copy()
        if map_df.empty:
            st.info("지도에 표시할 위치 정보가 없습니다.")
        else:
            st.caption("🟢 여유 · 🟡 보통 · 🟠 약간 붐빔 · 🔴 붐빔 · 우측 상단 버튼으로 다크/일반/위성 지도를 전환할 수 있습니다.")
            map_html = _build_leaflet_html(map_df, selected_place)
            components.html(map_html, height=455)

    with c_right:
        st.markdown("#### 🎯 황금 나들이 스팟 분포 (인구 vs 추천점수)")
        q_df = table.dropna(subset=["추정인구"]).copy()
        if q_df.empty:
            st.info("분포 차트에 표시할 인구 데이터가 없습니다.")
        else:
            q_df["추정인구_수"] = q_df["추정인구"].astype(int)
            q_df["라벨"] = q_df["장소"].map(short_label)
            q_df["선택됨"] = q_df["장소"] == selected_place if selected_place else False
            q_df["투명도"] = q_df["선택됨"].map(lambda s: 1.0 if (not selected_place or s) else 0.28)
            q_df["원크기"] = q_df["선택됨"].map(lambda s: 320 if s else 175)

            x_max = max(int(q_df["추정인구_수"].max() * 1.15), 10000)
            q_df = _assign_label_positions(q_df, x_max)

            st.caption("왼쪽 위(인구는 적고 추천 점수는 높은 영역)가 최적입니다. 원을 클릭하면 왼쪽 지도가 잠깁니다.")

            x_enc = alt.X(
                "추정인구_수:Q",
                title="실시간 추정 인구 (명)",
                scale=alt.Scale(domain=[0, x_max], nice=True),
            )
            y_enc = alt.Y(
                "추천점수:Q",
                title="나들이 추천 점수 (점)",
                scale=alt.Scale(domain=[0, 112]),
            )

            point_sel = alt.selection_point(name="spot_select", fields=["장소"])
            layers = []

            if selected_place:
                sel_df = q_df[q_df["선택됨"]]
                if not sel_df.empty:
                    layers.append(
                        alt.Chart(sel_df).mark_rule(
                            color="#38bdf8", strokeDash=[5, 4], strokeWidth=1.5, opacity=0.8
                        ).encode(x=x_enc)
                    )
                    layers.append(
                        alt.Chart(sel_df).mark_rule(
                            color="#38bdf8", strokeDash=[5, 4], strokeWidth=1.5, opacity=0.8
                        ).encode(y=y_enc)
                    )
                    layers.append(
                        alt.Chart(sel_df).mark_circle(
                            size=620, color="#38bdf8", opacity=0.35
                        ).encode(x=x_enc, y=y_enc)
                    )

            scatter = alt.Chart(q_df).mark_circle(
                stroke="#ffffff", strokeWidth=1.8
            ).encode(
                x=x_enc,
                y=y_enc,
                size=alt.Size("원크기:Q", legend=None, scale=None),
                opacity=alt.Opacity("투명도:Q", legend=None, scale=None),
                color=level_color(show_legend=True),
                tooltip=[
                    alt.Tooltip("장소:N", title="장소"),
                    alt.Tooltip("분류:N", title="분류"),
                    alt.Tooltip("혼잡도:N", title="혼잡도"),
                    alt.Tooltip("추천점수:Q", title="추천점수"),
                    alt.Tooltip("추정인구_수:Q", title="추정인구(명)", format=","),
                    alt.Tooltip("미세먼지:N", title="미세먼지"),
                    alt.Tooltip("도로소통:N", title="도로소통"),
                ],
            ).add_params(point_sel)
            layers.append(scatter)

            slot_dy = {0: -14, 1: 17, 2: -28, 3: 31}
            align_dx = {"left": 10, "center": 0, "right": -10}
            for align_val in ("left", "center", "right"):
                for slot_val in (0, 1, 2, 3):
                    sub = q_df[(q_df["label_align"] == align_val) & (q_df["label_slot"] == slot_val)]
                    if sub.empty:
                        continue
                    layers.append(
                        alt.Chart(sub).mark_text(
                            align=align_val,
                            baseline="bottom" if slot_dy[slot_val] < 0 else "top",
                            dx=align_dx[align_val],
                            dy=slot_dy[slot_val],
                            fontSize=11.5,
                            fontWeight="bold",
                            clip=False,
                        ).encode(
                            x=x_enc,
                            y=y_enc,
                            text="라벨:N",
                            color=level_color(show_legend=False),
                            opacity=alt.Opacity("투명도:Q", legend=None, scale=None),
                        )
                    )

            chart = style_altair(alt.layer(*layers).properties(height=445))
            try:
                st.altair_chart(chart, width="stretch", on_select="rerun", key="quadrant_chart")
            except TypeError:
                st.altair_chart(chart, width="stretch")


def render_ranking(table: pd.DataFrame, fetched_at: str):
    st.caption("혼잡도 단계가 낮은 순이며, 같은 단계에서는 추정 인구가 적은 순으로 정렬됩니다. "
               "혼잡도는 장소 면적별 기준이 달라 인구수만으로 단정할 수 없습니다.")
    view = table.copy()
    view.insert(0, "한산순위", range(1, len(view) + 1))
    view["혼잡도표시"] = view["혼잡도"].map(
        lambda x: f"{LEVELS.get(x, UNKNOWN_LEVEL)[3]} {x}"
    )

    st.dataframe(
        view[["한산순위", "장소", "분류", "혼잡도표시", "추정인구",
              "추천점수", "기온", "미세먼지", "도로소통", "주차가능"]],
        hide_index=True,
        width="stretch",
        column_config={
            "혼잡도표시": "혼잡도",
            "추천점수": st.column_config.ProgressColumn("추천점수", min_value=0, max_value=100, format="%d점"),
            "기온": st.column_config.NumberColumn("기온(℃)", format="%.1f"),
            "주차가능": st.column_config.NumberColumn("주차가능(면)", format="%d"),
        },
    )

    csv_bytes = view[[
        "한산순위", "장소", "분류", "혼잡도", "추정인구",
        "추천점수", "기온", "강수", "미세먼지", "도로소통", "주차가능",
    ]].to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="📥 현재 실시간 순위 CSV 다운로드",
        data=csv_bytes,
        file_name=f"seoul_pick_{fetched_at.replace(':', '')}.csv",
        mime="text/csv",
    )

    chart_data = table.dropna(subset=["추정인구"]).copy()
    if not chart_data.empty:
        chart_data["추정인구_수"] = chart_data["추정인구"].astype(int)
        chart = style_altair(
            alt.Chart(chart_data).mark_bar(cornerRadiusEnd=7).encode(
                x=alt.X("추정인구_수:Q", title="실시간 추정 인구 (평균, 명)"),
                y=alt.Y("장소:N", sort="x", title=None, axis=alt.Axis(labelLimit=220)),
                color=level_color(show_legend=True),
                tooltip=["장소", "혼잡도", "추정인구_수", "추천점수"],
            ).properties(height=max(240, 32 * len(chart_data)))
        )
        st.altair_chart(chart, width="stretch")


def render_outing(table: pd.DataFrame, score_mode: str):
    ranked = table.sort_values(["추천점수", "추정인구"], ascending=[False, True])
    best = ranked.iloc[0]

    if best["강수"] not in ("-", "없음", "정보없음"):
        tip = "☔ 비·눈 소식이 있어 실내 활동이 가능한 곳에 가산점을 주었습니다."
    elif "나쁨" in best["미세먼지"]:
        tip = "😷 미세먼지가 나빠 실내 위주·한산한 곳을 우선 추천했습니다."
    elif pd.notna(best["기온"]) and best["기온"] < 10:
        tip = "🧣 날이 다소 쌀쌀합니다. 겉옷을 챙겨 쾌적한 나들이를 즐겨보세요."
    else:
        tip = "🚶 날씨와 혼잡도가 모두 좋아 지금 바로 출발하기 좋은 조건입니다!"

    st.markdown(f"""
<div class="best">
<div class="eyebrow">TODAY'S #1 SEOUL PICK · {html.escape(score_mode)}</div>
<div style="margin:6px 0 8px;">
<span class="pick">{html.escape(best['장소'])}</span>{badge(best['혼잡도'])}
</div>
<div>추천 점수 <b>{best['추천점수']}점</b> · 🌡️ {temp_text(best['기온'])}
 · 😷 미세먼지 {html.escape(best['미세먼지'])} · 🚗 도로 {html.escape(best['도로소통'])}</div>
<div style="margin-top:4px;color:#a7f3d0;font-weight:700;">✨ {html.escape(best['추천이유'])}</div>
<div style="margin-top:4px;opacity:0.92;">{tip}</div>
</div>""", unsafe_allow_html=True)

    st.dataframe(
        ranked[["장소", "분류", "추천점수", "혼잡도", "기온", "강수",
                "미세먼지", "초미세먼지", "주차가능", "추천이유"]],
        hide_index=True,
        width="stretch",
        column_config={
            "추천점수": st.column_config.ProgressColumn(
                "추천점수", min_value=0, max_value=100, format="%d점"
            ),
            "기온": st.column_config.NumberColumn("기온(℃)", format="%.1f"),
            "주차가능": st.column_config.NumberColumn("주차가능(면)", format="%d"),
        },
    )
    w_c, w_r, w_d, w_t, w_p = SCORE_MODES[score_mode]
    st.caption(
        f"현재 적용 가중치({score_mode}): 혼잡도 {w_c} + 강수 {w_r} + 미세먼지 {w_d} "
        f"+ 기온 {w_t} + 주차 {w_p} = 100점 (서울시 공식 지표가 아닌 앱 자체 나들이 지수)"
    )


def render_compare(table: pd.DataFrame):
    st.markdown("#### ⚔️ 고민되는 두 장소, 실시간 1:1 비교")
    places = table["장소"].tolist()
    if len(places) < 2:
        st.info("1:1 비교를 하려면 2곳 이상의 장소를 선택해 주세요.")
        return

    s1, s2 = st.columns(2)
    place_a = s1.selectbox("장소 A 선택", places, index=0, key="cmp_a")
    place_b = s2.selectbox("장소 B 선택", places, index=1, key="cmp_b")

    row_a = table[table["장소"] == place_a].iloc[0]
    row_b = table[table["장소"] == place_b].iloc[0]

    if place_a == place_b:
        st.warning("서로 다른 두 장소를 선택하면 실시간 승부를 비교해 드립니다.")
        return

    if row_a["추천점수"] > row_b["추천점수"]:
        winner = f"🏆 지금 더 추천하는 곳은 <u>{html.escape(place_a)}</u> (+{row_a['추천점수'] - row_b['추천점수']}점 우세)"
    elif row_b["추천점수"] > row_a["추천점수"]:
        winner = f"🏆 지금 더 추천하는 곳은 <u>{html.escape(place_b)}</u> (+{row_b['추천점수'] - row_a['추천점수']}점 우세)"
    else:
        pop_a = row_a["추정인구"] if pd.notna(row_a["추정인구"]) else 999999
        pop_b = row_b["추정인구"] if pd.notna(row_b["추정인구"]) else 999999
        if pop_a < pop_b:
            winner = f"🤝 동점({row_a['추천점수']}점)이지만 인구가 더 적은 <u>{html.escape(place_a)}</u> 쪽이 여유롭습니다!"
        elif pop_b < pop_a:
            winner = f"🤝 동점({row_a['추천점수']}점)이지만 인구가 더 적은 <u>{html.escape(place_b)}</u> 쪽이 여유롭습니다!"
        else:
            winner = f"🤝 두 장소 모두 추천 점수 {row_a['추천점수']}점으로 막상막하입니다!"

    st.markdown(f'<div class="vs-win">{winner}</div>', unsafe_allow_html=True)

    c_a, c_b = st.columns(2)
    for col, row, tag in [(c_a, row_a, "후보 A"), (c_b, row_b, "후보 B")]:
        people = "-" if pd.isna(row["추정인구"]) else f"약 {row['추정인구']:,}명"
        parking = "미제공" if pd.isna(row["주차가능"]) else f"약 {row['주차가능']:,}면"
        indoor_txt = "🏠 실내 가능" if row["실내가능"] else "🌳 야외 중심"
        col.markdown(f"""
<div class="card" style="--c:{color_of(row['혼잡도'])}">
<div class="card-top">
<span class="rank-pill">{tag} · {indoor_txt}</span>
<span class="cat-tag">{html.escape(row['분류'])}</span>
</div>
<div class="name">{html.escape(row['장소'])}</div>
<div class="reason">✨ {html.escape(row['추천이유'])}</div>
<div class="score-row">
<div><span class="score">{row['추천점수']}</span><span class="score-max">/ 100점</span></div>
{badge(row['혼잡도'])}
</div>
<div class="bar"><i style="width:{row['추천점수']}%"></i></div>
<div class="meta-grid">
<div class="meta-item"><span>👥 추정 인구</span><b>{people}</b></div>
<div class="meta-item"><span>🌡️ 기온 / 미세먼지</span><b>{temp_text(row['기온'])} · {html.escape(row['미세먼지'])}</b></div>
<div class="meta-item"><span>🚗 도로 소통</span><b>{html.escape(row['도로소통'])}</b></div>
<div class="meta-item"><span>🅿️ 주차 가능</span><b>{parking}</b></div>
</div>
<div class="nav-row">
<a class="nav-btn nav-naver" href="{naver_map_url(row['장소'])}" target="_blank">🗺️ 네이버 지도 ↗</a>
<a class="nav-btn nav-kakao" href="{kakao_map_url(row['장소'])}" target="_blank">📍 카카오맵 ↗</a>
</div>
</div>""", unsafe_allow_html=True)


def render_detail(data: dict, table: pd.DataFrame):
    place = st.selectbox("상세 정보를 확인할 장소를 선택하세요", table["장소"].tolist())
    d = data[place]
    live, w, road = d["live"], d["weather"], d["road"]
    level = live.get("AREA_CONGEST_LVL", "정보없음")
    low = to_float(live.get("AREA_PPLTN_MIN"))
    high = to_float(live.get("AREA_PPLTN_MAX"))
    people = "-" if low is None or high is None else f"{low:,.0f}~{high:,.0f}명"

    st.markdown(f"""
<div class="card" style="--c:{color_of(level)}">
<div class="card-top">
<span class="rank-pill">📍 실시간 상세 현황</span>
<span class="cat-tag">기준시각 {html.escape(live.get('PPLTN_TIME', '-'))}</span>
</div>
<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:8px 0 10px;">
<span style="font-size:24px;font-weight:900;">{html.escape(place)}</span>
{badge(level)}
<span style="font-size:18px;font-weight:800;color:#38bdf8;">👥 {people}</span>
</div>
<div style="font-size:14px;line-height:1.65;opacity:0.9;margin-bottom:14px;">{html.escape(live.get('AREA_CONGEST_MSG', ''))}</div>
<div class="nav-row" style="max-width:300px;">
<a class="nav-btn nav-naver" href="{naver_map_url(place)}" target="_blank">🗺️ 네이버 지도 ↗</a>
<a class="nav-btn nav-kakao" href="{kakao_map_url(place)}" target="_blank">📍 카카오맵 ↗</a>
</div>
</div>""", unsafe_allow_html=True)

    if live.get("REPLACE_YN") == "Y":
        st.warning("이 장소의 인구 데이터는 현재 대체 데이터로 제공 중입니다.")

    st.markdown("#### 🌤️ 실시간 날씨 · 대기질")
    c = st.columns(5)
    c[0].metric("기온", f"{w.get('TEMP') or '-'}℃")
    c[1].metric("체감온도", f"{w.get('SENSIBLE_TEMP') or '-'}℃")
    c[2].metric("습도", f"{w.get('HUMIDITY') or '-'}%")
    c[3].metric("미세먼지", w.get("PM10_INDEX") or "-")
    c[4].metric("초미세먼지", w.get("PM25_INDEX") or "-")
    if w.get("PCP_MSG"):
        st.info(w["PCP_MSG"])

    forecast = pd.DataFrame(d["forecast"])
    if {"FCST_TIME", "FCST_CONGEST_LVL", "FCST_PPLTN_MAX"} <= set(forecast.columns):
        st.markdown("#### ⏰ 앞으로의 시간대별 혼잡 예측")
        forecast["시각"] = pd.to_datetime(
            forecast["FCST_TIME"], errors="coerce"
        ).dt.strftime("%d일 %H시")
        forecast["예상인구"] = pd.to_numeric(forecast["FCST_PPLTN_MAX"], errors="coerce")
        forecast["혼잡도"] = forecast["FCST_CONGEST_LVL"]
        forecast = forecast.dropna(subset=["시각", "예상인구"])
        if not forecast.empty:
            chart = style_altair(
                alt.Chart(forecast).mark_bar(cornerRadiusEnd=6).encode(
                    x=alt.X("시각:N", sort=None, title=None),
                    y=alt.Y("예상인구:Q", title="예상 인구 (최댓값, 명)"),
                    color=level_color(show_legend=True),
                    tooltip=["시각", "혼잡도", "예상인구"],
                ).properties(height=270)
            )
            st.altair_chart(chart, width="stretch")

            best_t = forecast.assign(
                순서=forecast["혼잡도"].map(lambda x: LEVELS.get(x, UNKNOWN_LEVEL)[0])
            ).sort_values(["순서", "예상인구"]).iloc[0]
            st.success(f"💡 예측 구간 중 가장 한산한 추천 방문 시각: **{best_t['시각']}** ({best_t['혼잡도']})")

    st.markdown("#### 🚗 도로 교통 · 지하철 · 공영주차장")
    c1, c2 = st.columns(2)
    c1.metric("주변 도로 소통", road.get("ROAD_TRAFFIC_IDX") or "-")
    speed = road.get("ROAD_TRAFFIC_SPD")
    c2.metric("평균 속도", f"{speed} km/h" if speed else "-")
    if road.get("ROAD_MSG"):
        st.caption(road["ROAD_MSG"])
    if d["subway"]:
        st.write("🚇 가까운 지하철역: " + ", ".join(d["subway"]))

    rows = parking_rows(d["parking"])
    if rows:
        parking = pd.DataFrame(rows)
        parking["전체 면수"] = pd.to_numeric(parking["전체 면수"], errors="coerce").round().astype("Int64")
        parking["주차 가능 면수"] = pd.to_numeric(parking["주차 가능 면수"], errors="coerce").round().astype("Int64")
        st.dataframe(parking, hide_index=True, width="stretch")
        st.caption("서울시 실시간 도시데이터 기준 '주차 가능 면수'입니다. 빈칸은 실시간 연동 미제공 주차장입니다.")
    else:
        st.info("이 장소는 연동된 실시간 공영주차장 정보가 없습니다.")


# ─────────────────────────────────────────────────────────────
# 8. 메인 실행 흐름
# ─────────────────────────────────────────────────────────────
def main():
    st.set_page_config(
        page_title="SEOUL PICK – 오늘 어디가 한산할까?",
        page_icon="🌿",
        layout="wide",
    )
    st.markdown(CSS, unsafe_allow_html=True)

    st.markdown("""
<div class="hero">
<div class="hero-top">
<span class="brand">SEOUL PICK</span>
<span class="live-pill"><span class="live-dot"></span>LIVE · 서울 121곳 실시간 연동</span>
</div>
<div class="title">오늘 어디가 한산할까? 🌿</div>
<div class="subtitle">붐비는 곳은 피하고, 실시간 인구·날씨·도로·주차 현황까지 한눈에 비교해 지금 가장 여유로운 서울을 찾아보세요.</div>
<div class="hero-chips">
<span class="chip">🗺️ 인터랙티브 서울 지도</span>
<span class="chip">🎯 지도 ↔ 분포 자동 잠금</span>
<span class="chip">🌤️ 날씨·미세먼지 맞춤</span>
<span class="chip">⚔️ 1:1 장소 비교</span>
<span class="chip">⏰ 시간대별 혼잡 예측</span>
</div>
</div>""", unsafe_allow_html=True)

    with st.expander("📌 프로젝트 설명서 보기 (클릭해 보세요)"):
        st.markdown("""
**SEOUL PICK**은 서울 열린데이터광장(`data.seoul.go.kr`)의 **서울시 실시간 도시데이터 API**를 활용해
서울 121개 주요 관광지·번화가의 실시간 혼잡도, 날씨, 도로 소통, 공영주차장 현황을 비교·추천하는 웹 서비스입니다.

- **상황별 원클릭 테마**: 대표 명소·한강 공원·고궁·핫플·실내 코스 중 원하는 테마를 1초 만에 조회
- **내 취향 맞춤 추천**: 사이드바에서 한산함·날씨·주차 중시 모드를 바꾸면 추천 점수가 실시간 재계산
- **지도 ↔ 분포도 실시간 연동**: 장소를 선택하거나 분포도 점을 클릭하면 왼쪽 지도와 오른쪽 차트가 동시에 해당 구역으로 잠금
- **시간대별 예측 & 1:1 비교**: 앞으로 가장 한산한 방문 시각을 확인하고 네이버 지도·카카오맵으로 바로 이동
""")

    with st.sidebar:
        st.markdown("""
<div class="sidebar-brand">
<div class="sb-title">🌿 SEOUL PICK</div>
<div class="sb-sub">실시간 혼잡도 & 나들이 추천</div>
</div>""", unsafe_allow_html=True)

        score_mode = st.selectbox(
            "🎯 추천 기준 (가중치 선택)",
            options=list(SCORE_MODES.keys()),
            index=0,
        )
        place_filter = st.radio(
            "🏡 선호 나들이 유형",
            ["전체 보기", "실내 가능 장소만", "야외/공원 위주"],
        )
        st.divider()
        random_clicked = st.button("🎲 오늘 어디 갈지 랜덤 뽑기", type="primary", width="stretch")
        if st.button("🔄 실시간 데이터 새로고침", width="stretch"):
            fetch_many.clear()
        st.caption("서울시 실시간 데이터는 5분 간격으로 캐싱되어 쾌적하게 표시됩니다.")

    api_key = get_api_key()
    places = render_selector()

    if not places:
        st.info("위 테마 버튼을 누르거나 비교할 장소를 1곳 이상 선택해 주세요.")
        return

    with st.spinner(f"서울 {len(places)}곳의 실시간 도시데이터를 불러오는 중입니다..."):
        data, errors, fetched_at = fetch_many(api_key, tuple(places))

    if errors:
        with st.expander(f"⚠️ 불러오지 못한 장소 {len(errors)}곳"):
            for place, message in errors.items():
                st.write(f"- {place}: {message}")
    if not data:
        st.error("데이터를 가져오지 못했습니다. 인증키와 네트워크 상태를 확인한 뒤 새로고침해 주세요.")
        return

    table = build_table(data, score_mode=score_mode)
    if place_filter == "실내 가능 장소만":
        table = table[table["실내가능"]]
    elif place_filter == "야외/공원 위주":
        table = table[table["분류"].isin(["공원", "고궁·문화유산"])]

    if table.empty:
        st.info("선택한 유형 조건에 맞는 장소가 없습니다. 사이드바 필터나 테마를 바꿔 보세요.")
        return

    if random_clicked:
        calm_pool = table[table["혼잡도"].isin(["여유", "보통"])]
        pick_pool = calm_pool if not calm_pool.empty else table
        st.session_state["random_pick"] = random.choice(pick_pool["장소"].tolist())

    render_stats(table, fetched_at)
    render_random_banner(table)
    render_top3(table, score_mode)

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "🗺️ 지도·분포 한눈에",
        "📊 혼잡도 비교·순위",
        "🌤️ 날씨 + 맞춤 추천",
        "⚔️ 1:1 장소 비교",
        "🔍 상세·예측·주차",
    ])
    with tab1:
        render_map_and_quadrant(table)
    with tab2:
        render_ranking(table, fetched_at)
    with tab3:
        render_outing(table, score_mode)
    with tab4:
        render_compare(table)
    with tab5:
        render_detail(data, table)

    st.markdown("""
<div class="footer-bar">
데이터 출처: 서울 열린데이터광장 · 서울시 실시간 도시데이터 &nbsp;|&nbsp;
인구는 통신 데이터 기반 추정치로 실제 현장과 다를 수 있습니다.
</div>""", unsafe_allow_html=True)


if __name__ == "__main__":
    if streamlit_is_running():
        main()
    else:
        launch_from_ide()
