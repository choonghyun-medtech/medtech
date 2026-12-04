#!/usr/bin/env python3
"""
네이버 검색 API(뉴스)로 국내 트래킹 기업의 최근 뉴스를 가져와 news.json의
"domestic" 섹션을 자동 갱신한다. "global"(해외) 섹션은 scrape_news_global.py가
관리하므로 이 스크립트는 건드리지 않고 그대로 보존한다.

- 인증: 환경변수 NAVER_CLIENT_ID / NAVER_CLIENT_SECRET (GitHub Actions 시크릿으로 주입,
  이 스크립트나 워크플로 파일에 실제 키 값을 하드코딩하지 않는다).
- 엔드포인트: https://openapi.naver.com/v1/search/news.json
  (공식 문서: https://developers.naver.com/docs/serviceapi/search/news/news.md)
- 회사명 -> 카테고리 매핑은 NEWS_COMPANY_CATEGORY에서 관리. 뉴스클리핑_가이드라인.md
  (2026-08-18 사용자 제공 최신본)의 10개 카테고리 틀을 기반으로 하되(2026-09-17: 카테고리
  라벨을 index.html/scrape_news_global.py와 맞춰 전부 한글로 통일하고, tickers.json에 있는
  실제 메드텍 기업은 주가 Performance/기업 스냅샷과 같은 마스터 섹터로 재배치 —
  "Bio-Processing"이 "생명공학"에 흡수되며 11개로 늘었다):
  디지털헬스 / 미용 / 로보틱스 / 휴머노이드 / 산업용·서비스 로봇 /
  로보틱스 밸류체인 / 치료제 / 체외진단 / 생명공학 / 의료기기 / 치과.
  (2026-10-12 로보틱스→수술로봇으로 이름 변경, 2026-10-14 치료제 폐지(시지바이오→의료기기) — 현재 10개)
  md가 갱신되면 NEWS_COMPANY_CATEGORY/CATEGORY_ORDER만 그대로 옮겨 적으면 된다.
- 수집 기간은 뉴스클리핑_가이드라인.md 규칙(직전 영업일 마감 이후~현재)을 최대한 따른다:
  평일(화~금) 실행이면 24시간 이내, 월요일 실행이면 72시간 이내(주말 포함). 다만 공휴일까지
  반영한 완전한 "직전 영업일" 계산(예: 월요일+직전 금요일 공휴일=96시간)은 한국 공휴일 달력이
  필요해 이 스크립트에는 아직 없다 — 필요하면 연도별 공휴일 목록을 하드코딩해서 추가하면 된다.
- 회사명 매칭은 단순 substring이 아니라 단어 경계 정규식으로 한다("스튜디오"/"오디오" 안에
  우연히 들어있는 "디오" 같은 오매칭 방지).
- COMPANY_SEARCH_ALIASES: 사명 변경 등으로 검색어를 여러 개 시도해야 하는 회사(예: GC메디아이
  ← 유비케어).
- CONTEXT_REQUIRED: 회사명이 흔한 단어/인명/초대형 지주사명과 겹쳐 무관한 기사가 섞이는 경우,
  업종 관련 키워드가 함께 있어야만 채택하도록 하는 안전장치. 예: "디오"(임플란트 회사)는
  아이돌 D.O.(도경수)의 애칭 표기와 같아 무관한 연예 기사가 섞여 들어오는 걸 사용자가 실제로
  확인했다("제주대출신 이주성 작곡가", "도경수 콘서트" 등) — 임플란트/치과 등 키워드가 있어야
  채택. "현대차그룹"/"삼성전자"/"HL홀딩스"는 회사명만으로는 자동차·반도체 등 무관 뉴스가
  압도적으로 많이 잡혀서 로봇 관련 키워드가 있어야 채택한다.
- 중복 처리: 뉴스클리핑_가이드라인.md의 "동일 내용 기사는 가장 신뢰도 높은 매체 1개만 선택"
  규칙을 반영해, 제목이 유사한 기사는 하나만 남기고(TRUSTED_SOURCE_DOMAINS에 있는 매체를
  우선) 나머지는 버린다.
- 수집 결과가 0건이면 기존 news.json을 그대로 보존하고 실패로 종료한다(빈 데이터로 덮어쓰지 않음).
- 콘텐츠 품질 필터(2026-08-28 추가/강화, 2026-09-02 EXCLUDE_KEYWORDS 추가, 사용자 상세 기준 반영):
  회사명이 매칭돼도 passes_content_filter()가 아래 순서로 최종 판단한다 (구현/키워드는 코드 상단
  "콘텐츠 품질 필터" 섹션 참고).
  1) 기사 유형 배제 — "공매도 브리핑"/"MVP 상위 20선"/"오늘의 메모"/"브랜드평판" 같은 특정 코너물
     (EXCLUDE_KEYWORDS), 특징주/상한가 종목/테마주/장마감 종목/증시브리핑/마감시황 같은 단순 종목
     나열 칼럼, "목표주가 하향 순위" 같은 랭킹형 기사, 해시태그 남발·"무조건 사"·주식추천/급등주/
     추천주/리딩방/눌림목/단타/세력 등 홍보성·추천 콘텐츠는 통째로 제외.
  2) 포함 카테고리 화이트리스트 — 계약/인허가/실적·IR/주총·거버넌스/신제품·기술/해외 진출/M&A·투자
     중 하나 이상 매칭돼야 채택.
  3) 카테고리에 하나도 안 걸리면, "주가 등락"(강세/급등/상한가/신고가 등)을 다루는 기사에 한해
     이유·배경 신호(때문/영향/덕분/전망/분석/호조/부진/목표주가/증권가 상향·하향 등)가 있을 때만
     예외로 채택 — 등락도 다루지 않고 카테고리도 없는 기사는 채택하지 않는다.
  정규식/키워드 기반 휴리스틱이라 완벽하지 않다 — 예를 들어 회사 자체의 IPO 뉴스도 "IPO 시장 냉각"
  같은 업종 전체 기사에 낀 경우와 100% 구분되진 않는다.

사용법:
    NAVER_CLIENT_ID=xxx NAVER_CLIENT_SECRET=yyy python scrape_news.py --out news.json
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import requests

NAVER_NEWS_URL = "https://openapi.naver.com/v1/search/news.json"
# 회사·카테고리 상한은 news_select.py로 옮겼다(2026-10-21, 국내·해외 공통 — 같은 사안 묶기 전 후보는
# 회사 5 · 카테고리 12, 최종 표시는 회사당 사안 3 · 카테고리 6).
from news_select import COMPANY_POOL, CATEGORY_POOL, order, build_pool, fallback_show
REQUEST_TIMEOUT = 15

# 회사명 -> 뉴스 카테고리. 뉴스클리핑_가이드라인.md의 "분류 체계 및 트래킹 기업" 표를 그대로 반영
# (2026-08-18 사용자 제공 최신본, 로보틱스 3개 카테고리 신규 추가).
# 2026-09-17: tickers.json에 있는 실제 메드텍 기업은 주가 Performance/기업 스냅샷과 같은
# 마스터 섹터로 맞췄다(예: 넥스트바이오메디컬 치료제→의료기기, 아이센스 디지털헬스→의료기기).
# 휴머노이드/산업용·서비스 로봇/로보틱스 밸류체인(tickers.json에 없는 로보틱스 비교군)과
# tickers.json에 없는 소형/비상장 회사는 맞춰볼 마스터 기준이 없어 기존 카테고리 유지.
NEWS_COMPANY_CATEGORY = {
    # 1. 디지털헬스
    "씨어스": "디지털헬스",
    "메쥬": "디지털헬스",
    "메디아나": "디지털헬스",
    "루닛": "디지털헬스",
    "인바디": "디지털헬스",
    "뉴로핏": "디지털헬스",
    "GC메디아이": "디지털헬스",  # 구 유비케어, COMPANY_SEARCH_ALIASES에서 옛 이름도 함께 검색
    "에어스메디컬": "디지털헬스",
    "스카이랩스": "디지털헬스",
    "카카오헬스케어": "디지털헬스",
    # 2. 미용
    "클래시스": "미용",
    "휴젤": "미용",
    "파마리서치": "미용",
    "시지메드텍": "미용",
    "한스바이오메드": "미용",
    "엘앤씨바이오": "미용",
    "에이피알": "미용",
    "메디톡스": "미용",
    "리센스메디컬": "미용",
    # 3. 수술로봇 — 2026-10-12 "로보틱스"에서 이름 변경: 아래 Robotics 트랙(휴머노이드 등)과
    # 혼동돼서, 글로벌 대시보드 세부 섹터 이름(해당 기업은 모두 "수술로봇")에 맞췄다.
    "고영": "수술로봇",
    "큐렉소": "수술로봇",
    "리브스메드": "수술로봇",  # 2026-10-12 의료기기→수술로봇(대시보드 세부 섹터 기준)
    # 4. 휴머노이드
    "현대차그룹": "휴머노이드",
    "레인보우로보틱스": "휴머노이드",
    "삼성전자": "휴머노이드",
    # 5. 산업용·서비스 로봇
    "두산로보틱스": "산업용·서비스 로봇",
    "HL홀딩스": "산업용·서비스 로봇",
    # 6. 로보틱스 밸류체인
    "로보티즈": "로보틱스 밸류체인",
    "에스비비테크": "로보틱스 밸류체인",
    "에스피지": "로보틱스 밸류체인",
    "나우로보틱스": "로보틱스 밸류체인",
    # (구 7. 치료제 — 2026-10-14 폐지: 소속 기업이 시지바이오 하나뿐이라 의료기기로 옮김)
    "시지바이오": "의료기기",
    # 8. 체외진단
    "씨젠": "체외진단",
    "에스디바이오센서": "체외진단",
    "바이오다인": "체외진단",
    "바디텍메드": "체외진단",
    # 9. 생명공학
    "지노믹트리": "생명공학",
    "큐리오시스": "생명공학",
    "토모큐브": "생명공학",
    "큐리옥스바이오시스템즈": "생명공학",
    # 2026-12-04 편입. 글로벌 대시보드 세부 섹터는 "AI 신약개발"이지만 뉴스 탭엔 해당 카테고리가
    # 없고 국내 소속 기업이 하나뿐이라(치료제 폐지와 같은 이유) 가장 가까운 생명공학으로 둔다.
    "프로티나": "생명공학",
    # 10. 의료기기
    "아이센스": "의료기기",
    "넥스트바이오메디컬": "의료기기",
    "로킷헬스케어": "의료기기",
    "뷰웍스": "의료기기",
    # 11. 치과
    "그래피": "치과",
    "바텍": "치과",
    "디오": "치과",
    "덴티움": "치과",
}

CATEGORY_ORDER = [
    "디지털헬스", "미용", "수술로봇", "휴머노이드",
    "산업용·서비스 로봇", "로보틱스 밸류체인", "체외진단",
    "생명공학", "의료기기", "치과",
]

# 사명 변경 등으로 검색어를 여러 개 시도해야 하는 회사. 표시는 NEWS_COMPANY_CATEGORY의
# 키(새 이름)로 하되, 검색과 회사명 매칭은 별칭 전부를 시도한다.
COMPANY_SEARCH_ALIASES = {
    "GC메디아이": ["GC메디아이", "유비케어"],
    "현대차그룹": ["현대차그룹", "보스턴다이내믹스"],
}

# 회사명이 흔한 단어·인명·초대형 지주사명과 겹쳐 무관한 기사가 섞이는 걸 막는 안전장치.
# 아래 회사는 회사명이 매칭돼도 이 키워드 중 하나 이상이 함께 있어야만 채택한다.
CONTEXT_REQUIRED = {
    "디오": ["임플란트", "치과", "덴탈", "디오임플란트", "코스닥", "공시", "실적", "주가", "수주", "계약", "식약처"],
    "현대차그룹": ["로봇", "보스턴다이내믹스", "휴머노이드", "아틀라스", "Atlas"],
    "삼성전자": ["로봇", "휴머노이드"],
    "HL홀딩스": ["로봇"],
    # "고영"은 SMT 검사장비 회사명이면서 흔한 한국인 이름이라, 연예 기사에 동명이인으로 자주
    # 오매칭됐다(2026-08-28, 배우 남윤수 앨범 소식 기사에 "고영"이 우연히 매칭된 사례로 확인).
    "고영": ["로봇", "SMT", "검사장비", "코스닥", "공시", "실적", "주가", "수주", "계약", "반도체", "자동화"],
    # "인바디"는 체성분 분석기 회사명이면서 "인바디로 재봤더니 체지방률 OO%"처럼 일반명사화돼
    # 다이어트/몸매 연예 기사에 그냥 측정 도구 이름으로 스쳐 지나가듯 언급되는 경우가 많다
    # (2026-09-03, 연예인 다이어트 기사에 "인바디"만 우연히 언급된 사례로 확인 — 기사 자체에
    # 회사 관련 실질 내용이 전혀 없었음). "체성분"/"체지방" 같은 측정 관련 단어는 일반 기사에도
    # 흔히 같이 나와 안전장치가 안 되므로 뺐고, 실제 비즈니스 맥락 단어만 요구한다.
    "인바디": ["코스닥", "공시", "실적", "주가", "수주", "계약", "식약처", "FDA", "의료기기", "웨어러블", "체성분 분석기"],
}

# 뉴스클리핑_가이드라인.md의 "주요 매체" 예시 목록 — 중복 기사가 있을 때 이 매체를 우선한다
# (완전한 화이트리스트 필터는 아님. md 자체가 "등"으로 열어둔 예시 목록이라, 이 목록에 없는
# 매체라도 기사 자체는 채택하고 dedup 시 우선순위로만 사용한다).
TRUSTED_SOURCE_DOMAINS = {
    "edaily.co.kr": "이데일리",
    "hankyung.com": "한국경제",
    "mk.co.kr": "매일경제",
    "yna.co.kr": "연합뉴스",
    "heraldcorp.com": "헤럴드경제",
    "asiae.co.kr": "아시아경제",
    "etnews.com": "전자신문",
    "medigatenews.com": "메디게이트뉴스",
    "medifonews.com": "메디포뉴스",
}

TAG_RE = re.compile(r"<[^>]+>")
NON_WORD_RE = re.compile(r"[^0-9A-Za-z가-힣\s]")

# --- 콘텐츠 품질 필터 (2026-08-28 추가, 2026-08-28 사용자 상세 기준으로 강화) -------
#
# 회사명이 매칭돼도 아래 순서로 걸러낸다.
# 1) 기사 유형 배제: 단순 종목 나열/시황 칼럼(특징주·상한가 종목·테마주·장마감 종목·
#    증시브리핑·마감시황), 랭킹형(목표가 상향/하향 순위 등), 홍보성/추천 콘텐츠
#    (해시태그 남발, "무조건 사", 주식추천/급등주/추천주/리딩방/눌림목/단타/세력 등).
# 2) 포함 카테고리 화이트리스트: 계약/인허가/실적·IR/주총·거버넌스/신제품·기술/
#    해외 진출/M&A·투자 중 하나 이상 매칭돼야 채택.
# 3) 카테고리에 하나도 안 걸리면, "주가 등락"을 다루는 기사에 한해 이유·배경 신호
#    (때문/영향/덕분/전망/분석/호조/부진/목표주가/증권가 상향·하향 등)가 있을 때만 예외로 채택.
#    등락도 다루지 않고 카테고리도 없는 기사는 채택하지 않는다.

# 1-a) 단순 종목 나열/시황 칼럼 — 매체가 반복 사용하는 코너/칼럼명이라 부분일치로도 오탐 위험이 낮다.
LIST_COLUMN_PATTERNS = ["특징주", "상한가 종목", "상한가종목", "테마주", "장마감 종목", "증시브리핑", "증시 브리핑", "마감시황"]

# 1-b) 랭킹/리스트형 시황 기사 제목 패턴 — 우리 추적 기업이 목록에 스쳐 지나갈 뿐 기사 주제가
#      아닌 경우가 대부분이라 회사명 매칭 여부와 무관하게 통째로 제외한다.
RANKING_TITLE_PATTERNS = [
    re.compile(r"목표\s*(주가|가).{0,8}(상향|하향).{0,12}(순위|랭킹|\d+\s*위|top)", re.IGNORECASE),
    re.compile(r"(상승률|하락률|등락률).{0,8}(상위|하위|순위|랭킹|top)", re.IGNORECASE),
    re.compile(r"(급등|급락)주.{0,8}(top|톱|순위|베스트)", re.IGNORECASE),
    re.compile(r"관심\s*종목.{0,8}(순위|랭킹|top)", re.IGNORECASE),
    re.compile(r"(매수|매도)\s*상위.{0,8}(순위|랭킹|top)", re.IGNORECASE),
]

# 1-c) 홍보성/종목 추천 콘텐츠
PROMO_KEYWORDS = ["무조건 사", "지금 사야", "주식추천", "급등주", "추천주", "리딩방", "눌림목", "단타", "세력"]
PROMO_PHRASE_PATTERNS = [re.compile(r"무조건\s*사"), re.compile(r"지금\s*사야")]

# 1-d) 특정 코너/포맷 기사 — 회사명이 우연히 목록에 끼어도 기사 자체가 코너물이라 통째로 제외
#      (2026-09-02 사용자 요청).
EXCLUDE_KEYWORDS = ["공매도 브리핑", "MVP 상위 20선", "오늘의 메모", "브랜드평판"]

# 2) 포함 카테고리 화이트리스트
# 2026-08-28: 키워드가 너무 좁아 "공략"(해외 진출)/"상용화"(신제품·기술)/"목표 달성"(실적·IR)처럼
# 의미상 명백히 해당 카테고리인데 정확한 단어가 없어 걸러지던 사례를 보완(사용자 피드백,
# "우선 애매하게 걸러진 건 포함시키고 추후 파인튜닝" — 계속 넓혀갈 예정).
CATEGORY_KEYWORDS = {
    "계약": ["계약", "수주", "공급", "파트너십", "MOU", "협약", "납품", "체결"],
    "인허가": ["인허가", "허가", "승인", "인증", "식약처", "FDA", "CE인증", "CE 인증", "510(k)", "de novo", "de-novo"],
    "실적·IR": ["실적", "매출", "영업이익", "IR", "컨퍼런스콜", "가이던스", "상장", "공모", "IPO", "목표 달성"],
    "주총·거버넌스": ["주주총회", "이사회", "배당", "자사주", "액면분할"],
    "신제품·기술": ["출시", "신제품", "개발", "임상", "특허", "양산", "launch", "clinical", "patent", "상용화", "국산화"],
    "해외 진출": ["수출", "해외", "진출", "글로벌", "전시회", "학회", "참가", "공략"],
    "M&A·투자": ["인수", "합병", "지분", "투자유치", "유상증자", "acquisition", "funding", "M&A"],
}

# 3) 주가 등락 단어 + 이유·배경 신호
PRICE_MOOD_KEYWORDS = [
    "급등", "급락", "폭등", "폭락", "강세", "약세", "상승", "하락",
    "출렁", "들썩", "요동", "상한가", "하한가", "신고가", "신저가", "반등", "널뛰기",
]
REASON_SIGNAL_KEYWORDS = ["때문", "영향", "덕분", "전망", "분석", "호조", "부진", "목표주가", "목표가", "증권가", "상향", "하향"]


def is_excluded_article_type(title: str, desc: str) -> bool:
    """단순 종목 나열/시황 칼럼, 랭킹형, 홍보성/추천 콘텐츠인지 판별(회사명 매칭과 무관하게 제외)."""
    hay = f"{title} {desc}"
    if any(kw in hay for kw in EXCLUDE_KEYWORDS):
        return True
    if any(p in title for p in LIST_COLUMN_PATTERNS):
        return True
    if any(p.search(title) for p in RANKING_TITLE_PATTERNS):
        return True
    if hay.count("#") >= 3:
        return True
    if any(kw in hay for kw in PROMO_KEYWORDS):
        return True
    if any(p.search(hay) for p in PROMO_PHRASE_PATTERNS):
        return True
    return False


def matched_category(title: str, desc: str):
    """제목+요약이 포함 카테고리 화이트리스트에 하나라도 해당하면 그 카테고리명, 아니면 None."""
    hay = f"{title} {desc}".lower()
    for cat, kws in CATEGORY_KEYWORDS.items():
        if any(kw.lower() in hay for kw in kws):
            return cat
    return None


def passes_content_filter(title: str, desc: str) -> bool:
    """기사 유형 배제 → 카테고리 화이트리스트 → (카테고리 없으면) 이유 있는 주가 등락만 예외 허용."""
    if is_excluded_article_type(title, desc):
        return False
    if matched_category(title, desc):
        return True
    if any(kw in title for kw in PRICE_MOOD_KEYWORDS):
        hay = f"{title} {desc}"
        return any(kw in hay for kw in REASON_SIGNAL_KEYWORDS)
    return False


def clean_text(s: str) -> str:
    return html.unescape(TAG_RE.sub("", s or "")).strip()


def recency_hours_for_today(today: datetime.date) -> int:
    """뉴스클리핑_가이드라인.md의 기준시간 규칙(단순화 버전).
    월요일(주말 포함)은 72시간, 그 외 평일은 24시간.
    공휴일까지 반영한 '직전 영업일' 계산은 하지 않는다 — 한국 공휴일 달력이 필요하고
    해마다 갱신해야 해서 아직 하드코딩하지 않았다(연휴 낀 주는 과소 수집될 수 있음)."""
    if today.weekday() == 0:  # Monday
        return 72
    return 24


def parse_pubdate(pub_date: str):
    """RFC822 형식('Tue, 18 Aug 2026 09:00:00 +0900')을 YYYY-MM-DD로 변환."""
    try:
        dt = parsedate_to_datetime(pub_date)
        return dt.strftime("%Y-%m-%d"), dt
    except (TypeError, ValueError):
        return None, None


def _word_boundary_pattern(term: str):
    """단순 substring이 아니라 앞뒤로 한글/영문/숫자가 붙어있지 않은 경우만 매칭.
    "스튜디오"/"오디오" 안의 "디오", "그래피티" 안의 "그래피" 같은 오매칭을 막는다."""
    return re.compile(rf"(?<![0-9A-Za-z가-힣]){re.escape(term)}(?![0-9A-Za-z가-힣])")


def company_mentioned(company: str, title: str, desc: str) -> bool:
    for alias in COMPANY_SEARCH_ALIASES.get(company, [company]):
        pat = _word_boundary_pattern(alias)
        if pat.search(title) or pat.search(desc):
            return True
    return False


def context_ok(company: str, title: str, desc: str) -> bool:
    required = CONTEXT_REQUIRED.get(company)
    if not required:
        return True
    hay = f"{title} {desc}".lower()
    return any(kw.lower() in hay for kw in required)


def domain_of(url: str) -> str:
    try:
        netloc = urlparse(url).netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def source_label(url: str):
    """(표시용 매체명, 신뢰매체 여부) 반환. 모르는 도메인이면 도메인 자체를 표시명으로 쓴다
    (예전처럼 무조건 '네이버뉴스'라고 부정확하게 표기하지 않는다)."""
    dom = domain_of(url)
    for known, label in TRUSTED_SOURCE_DOMAINS.items():
        if dom == known or dom.endswith("." + known):
            return label, True
    return (dom or "네이버뉴스"), False


def _title_tokens(title: str):
    return set(NON_WORD_RE.sub(" ", title).split())


def is_duplicate_title(a: str, b: str) -> bool:
    """제목 단어 집합의 겹침 비율이 높으면 동일 내용 기사로 간주(신디케이션/보도자료 재배포 등)."""
    wa, wb = _title_tokens(a), _title_tokens(b)
    if not wa or not wb:
        return False
    overlap = len(wa & wb) / max(1, min(len(wa), len(wb)))
    return overlap >= 0.6


def fetch_news_for_company(client_id: str, client_secret: str, company: str, cutoff_hours: int, debug=False):
    headers = {
        "X-Naver-Client-Id": client_id,
        "X-Naver-Client-Secret": client_secret,
    }
    now = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(hours=cutoff_hours)

    seen_urls = set()
    candidates = []
    for query in COMPANY_SEARCH_ALIASES.get(company, [company]):
        params = {"query": query, "display": 10, "start": 1, "sort": "date"}
        try:
            resp = requests.get(NAVER_NEWS_URL, headers=headers, params=params, timeout=REQUEST_TIMEOUT)
            if debug:
                print(f"[DEBUG] {company}(검색어={query}): HTTP {resp.status_code}", file=sys.stderr)
            resp.raise_for_status()
        except Exception as e:
            print(f"[WARN] {company}(검색어={query}): API 호출 실패 ({e})", file=sys.stderr)
            continue

        for it in resp.json().get("items", []):
            title = clean_text(it.get("title", ""))
            desc = clean_text(it.get("description", ""))
            date_str, dt = parse_pubdate(it.get("pubDate", ""))
            if date_str is None or dt is None or dt < cutoff:
                continue
            # 검색어가 실제로 제목/요약에 "단어" 단위로 포함된 것만 채택 — 네이버 뉴스 API는
            # 종종 관련성 낮은 결과도 섞어 주고, 짧은 회사명은 다른 단어 안에 우연히 포함되거나
            # (스튜디오/오디오 안의 "디오") 동명이인·동명 지주사와 겹칠 수 있어 이중으로 거른다.
            if not company_mentioned(company, title, desc):
                continue
            if not context_ok(company, title, desc):
                continue
            if not passes_content_filter(title, desc):
                continue
            url = it.get("originallink") or it.get("link")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            candidates.append({"date_str": date_str, "dt": dt, "title": title, "desc": desc, "url": url})

    candidates.sort(key=lambda c: c["dt"], reverse=True)

    # 동일 내용 기사(신디케이션/보도자료 재배포 등) 중복 제거 — 신뢰 매체를 우선하고,
    # 그 외에는 먼저 나온(=더 최신) 기사를 유지한다.
    kept = []
    for c in candidates:
        dup_idx = next((i for i, k in enumerate(kept) if is_duplicate_title(c["title"], k["title"])), None)
        if dup_idx is None:
            kept.append(c)
            continue
        _, c_trusted = source_label(c["url"])
        _, k_trusted = source_label(kept[dup_idx]["url"])
        if c_trusted and not k_trusted:
            kept[dup_idx] = c

    out = []
    for c in kept:
        src, trusted = source_label(c["url"])
        out.append({
            "co": company,
            "ctx": "뉴스",
            "t": c["title"],
            "src": src,
            "date": c["date_str"],
            "url": c["url"],
            "desc": c["desc"],  # summarize_news.py가 [맥락] ~했음. 요약을 생성할 때 참고용.
                                # 최종 화면에는 노출하지 않는 내부 필드.
            # 고르는 순서(news_select.order)용 — 신뢰 매체 1등급, 그 외 3등급(해외 SOURCE_TIERS와 같은 눈금) · 정확한 시각
            "tier": 1 if trusted else 3,
            "ts": c["dt"].isoformat(),
        })
    # 회사당 후보 상한 — 매체 등급 → 최신순으로 COMPANY_POOL건(2026-10-21: 최신순 3건 → 묶기 전 후보 5건)
    return order(out)[:COMPANY_POOL]


def merge_cross_company_duplicates(items):
    """서로 다른 회사 검색에서 각각 채택됐지만 실은 같은 기사(예: "K바이오 M&A 지형도" 같은
    업종 전체를 다루는 기사가 클래시스 검색에서도, 휴젤 검색에서도 걸리는 경우)를 하나로 합친다.
    URL이 같으면 무조건 동일 기사, URL이 달라도 제목이 유사하면(신디케이션 등) 동일 기사로 보고
    co 필드를 "클래시스, 휴젤"처럼 콤마로 합쳐서 하나의 항목으로 표시한다.

    2026-09-02: 반드시 카테고리 구분 없이 "전체 기사"에 대해 한 번에 호출해야 한다 — 카테고리별로
    나눈 뒤에 호출하면(예전 버그) 서로 다른 카테고리 회사가 함께 언급된 기사(예: 미용의
    "엘앤씨바이오"와 치료제의 "시지바이오"가 같이 나오는 기사)가 두 카테고리 모두에
    중복으로 남는다 — 사용자가 "기사 개수가 너무 많다"고 보고해서 확인해보니 실제로 같은
    URL이 서로 다른 카테고리에 두 번씩 들어가 있었다(엘앤씨바이오 특허 기사가 미용·
    치료제 둘 다에, 유한양행 공급계약 기사가 미용·로보틱스·치료제 셋 다에
    중복 노출). merge 결과 항목은 먼저 발견된(=회사 순회 순서상 앞선) 항목의 카테고리를 그대로
    유지한다."""
    merged = []
    for it in items:
        dup_idx = next(
            (i for i, m in enumerate(merged)
             if m["url"] == it["url"] or is_duplicate_title(it["t"], m["t"])),
            None,
        )
        if dup_idx is None:
            merged.append(dict(it))
            continue
        existing = merged[dup_idx]
        cos = [c.strip() for c in existing["co"].split(",")]
        if it["co"] not in cos:
            cos.append(it["co"])
            existing["co"] = ", ".join(cos)
    return merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="news.json")
    args = ap.parse_args()

    client_id = os.environ.get("NAVER_CLIENT_ID")
    client_secret = os.environ.get("NAVER_CLIENT_SECRET")
    if not client_id or not client_secret:
        print("[ERROR] NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 환경변수가 설정되어 있지 않습니다.", file=sys.stderr)
        sys.exit(1)

    # 기존 파일 로드 — global(해외) 섹션은 이 스크립트가 건드리지 않고 그대로 보존한다.
    try:
        with open(args.out, encoding="utf-8") as f:
            existing = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        existing = {}
    existing_global = existing.get("global", [])

    cutoff_hours = recency_hours_for_today(datetime.datetime.now(datetime.timezone.utc).astimezone().date())
    print(f"[INFO] 오늘 기준 수집 윈도우: 최근 {cutoff_hours}시간 이내", file=sys.stderr)

    all_items = []
    ok_companies = 0
    debug_budget = 3
    for company, category in NEWS_COMPANY_CATEGORY.items():
        try:
            items = fetch_news_for_company(client_id, client_secret, company, cutoff_hours, debug=debug_budget > 0)
            debug_budget -= 1
        except Exception as e:
            print(f"[WARN] {company}: 수집 실패 ({e})", file=sys.stderr)
            continue
        if items:
            ok_companies += 1
            for it in items:
                it["cat"] = category
            all_items.extend(items)
            print(f"{company} ({category}): {len(items)}건")
        else:
            print(f"[INFO] {company}: 최근 {cutoff_hours}시간 내 관련 기사 없음", file=sys.stderr)

    if ok_companies == 0:
        print("[ERROR] 수집된 회사가 0개라 기존 news.json을 보존하고 종료합니다.", file=sys.stderr)
        sys.exit(1)

    # 카테고리로 나누기 전에 전체 기사를 대상으로 한 번에 중복 제거 — 서로 다른 카테고리의
    # 회사가 같이 언급된 기사가 양쪽 카테고리에 중복으로 남는 것을 방지한다(위 함수 docstring 참고).
    all_items = merge_cross_company_duplicates(all_items)

    by_category = {cat: [] for cat in CATEGORY_ORDER}
    for it in all_items:
        by_category.setdefault(it.pop("cat"), []).append(it)

    # pool = 같은 사안 묶기(group_news.py)용 후보(회사 5 · 카테고리 12), items = 묶기 전/실패 시 보여줄
    # 기본 목록(회사 3 · 카테고리 6). 고르는 순서는 둘 다 매체 등급 → 최신순(news_select.py).
    domestic = []
    cut = 0
    for cat in CATEGORY_ORDER:
        pool, dropped = build_pool(by_category.get(cat, []))
        cut += dropped
        domestic.append({"cat": cat, "items": fallback_show(pool), "pool": pool})
    if cut:
        print(f"[INFO] 카테고리 후보 상한({CATEGORY_POOL}건) 때문에 빠진 기사 {cut}건", file=sys.stderr)

    payload = {
        "updated": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "네이버 뉴스검색 API(국내, 자동) + medtech/헬스케어/로보틱스 매체 RSS(해외, 자동) · 뉴스클리핑 가이드라인 카테고리 기준",
        "domestic": domestic,
        "global": existing_global,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    total = sum(len(g["items"]) for g in domestic)
    print(f"저장 완료: {args.out} (국내 {ok_companies}개 기업, {total}건 / 해외는 기존 값 {len(existing_global)}개 카테고리 유지)")


if __name__ == "__main__":
    main()
