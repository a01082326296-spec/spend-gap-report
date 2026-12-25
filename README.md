# 소비 격차 리포트 — AI가 고른 1위, 나는 어디에 썼나

카드값을 보다가 "이 카테고리에서 AI는 뭘 1등으로 추천할까" 궁금해진 사람이, 내 소비 내역(합성 데모 또는 CSV·문자)을 넣고 30초 안에 **AI 6곳이 이번 주 1위로 꼽은 브랜드와 내 실제 지출의 격차**를 확인할 때 여는 웹서비스입니다. 지금은 카테고리마다 직접 검색해야 하지만, 이 서비스는 GenRank.com의 주간 AI 추천 순위를 내 소비와 자동으로 맞춰 보여 줍니다.

**이 리포트가 답하는 질문 3가지**

1. 이번 주 AI 6곳이 1위로 꼽은 브랜드는 어디인가 — 카테고리 6개마다 GenRank.com 주간 종합 순위 1위.
2. 나는 그 브랜드에 얼마나 썼나 — 분석 지출 중 AI 1위 브랜드에 쓴 돈·비중, 상위 3개 정렬도.
3. 가장 어긋난 곳은 어디이고, 다음에 무엇을 보나 — 격차 큰 카테고리, 내 소비 상위 브랜드의 순위, 카테고리·브랜드별 GenRank.com 원문 링크·공유 링크·다음 측정 주.

> 고정 고지: **AI 추천 언급 순위이며 품질·판매 순위 아님** · **출처: GenRank.com**
>
> 데이터 출처도 화면에 적습니다: 배지 `실시간 GenRank API`(실측 스냅샷) / `샘플 모드`(합성 샘플, 실측 아님), 리포트의 `데이터: …` 줄(`data_origin`), 공개 페이지의 샘플 안내 띠.

---

## 1. 무엇을 보여 주나

내 소비 내역을 카테고리 6종(커피 전문점·음식 배달·밀키트·이커머스·쇼핑·패션·의류·OTT 스트리밍·통신)에 매핑한 뒤, 카테고리마다 다음을 세로 리포트 한 장으로 비교합니다.

| # | 화면 요소 | 쓰는 GenRank API v2 데이터 |
|---|---|---|
| 1 | **AI 종합 1위 vs 내 소비**: AI 6곳이 1위로 꼽은 브랜드, 그 브랜드에 내가 쓴 금액·비중, 상위 3개 브랜드 비중 | `GET /categories/{key}/rankings` (`rank`, `previous_rank`, `score`) |
| 2 | **AI 서비스별 1위 차이**: ChatGPT·네이버 AI 브리핑·네이버 AI탭·Claude·Gemini·구글 AI 개요가 각각 가장 많이 언급한 브랜드(언급 수 기준)와 갈림 표시 | `GET /categories/{key}/matrix` (표면별 `mentions`·`trials`) |
| 3 | **주간 순위 변동**: 내 소비 브랜드의 이번 주 순위 변화(▲/▼/–)와 최근 5주 추이 | `rankings.previous_rank`, `GET /categories/{key}/history` |
| 4 | **답변에 인용된 출처**: 카테고리 답변이 인용한 상위 도메인과 응답 수 | `GET /categories/{key}/citations` |
| 5 | **측정 주·출처·고지**: 모든 카드에 측정 주(`week_start`)와 `출처: GenRank.com` 고정 표시 | `rankings.week_start`, `previous_week`, `methodology_version` |

그 밖에:

- **합성 데모 120건** 버튼 하나로 로그인 없이 전체 흐름을 체험할 수 있습니다.
- **CSV·TSV·문자(카드 승인 알림) 파서**: 파일 업로드 또는 붙여넣기로 내 소비 내역을 읽습니다. 입력 내용은 요청 안에서만 처리하고 어디에도 저장하지 않습니다.
- **기간 선택**: `전체 기간 / 최근 4주 / 측정 주` 중 고른 기간의 거래만 골라 순위와 비교합니다(기간 라벨·실제 거래 기간 표시).
- **결과 뒤 이어서 할 일**: 가장 어긋난 카테고리의 순위 페이지로 이동, 카테고리별 순위 페이지 이동, **요약 링크 공유**(`/r/<token>`), 다음 측정 주에 다시 보기 안내.
- **발견 문장은 '내 소비와의 격차' 중심**: AI 1위 브랜드와 내 최다 지출 브랜드가 같은 카테고리 수, AI 1위 지출 비중이 20% 미만인 카테고리 수, 가장 잘 맞는 카테고리. 표면별 1위는 카드의 보조 정보로만 둡니다.
- **오류·빈 결과 처리**: 429(남은 초 표시), 503(직전 주 스냅샷 또는 안내), 404 `WEEK_NOT_MEASURED`, 카테고리 미매칭 지출("기타"), 선택한 기간에 거래가 없을 때의 안내(`EMPTY_PERIOD`).
- **산식·출처 안내(`/how`)**: GenRank 점수·순위를 어떻게 읽는지(AI 1위 = `rank == 1`, 공동 1위, 상위 3개, 표면별 1위는 언급 수 기준), 내 소비 격차 계산식(`top1_spend ÷ weighted_expense`), 격차 등급 기준(전체 15%·35%, 카테고리별 격차 20%), 기간·매칭 규칙, 한계를 한 페이지에 적었습니다. 카테고리 key 표는 `GENRANK_CATEGORY_KEYS` override·스냅샷 확정 key를 반영한 지금 적용 중인 key를 보여 줍니다. 홈·푸터·리포트의 `이어서 할 일`에서 링크합니다.
- **데이터 출처 라벨**: 리포트 응답의 `data_origin`(`kind: live_api | sample_mock`, `label`, `week_start`, `built_at`), `/api/health`의 `data_origin`, 공개 페이지의 샘플 안내 띠. 샘플(합성) 스냅샷 캐시는 `snapshot:<lang>:<week>:sample`으로 분리해 실측 캐시와 섞이거나 서로 덮어쓰지 않습니다.
- **발견 사실 보강**: "AI 종합 순위 상위 10개에 없는 브랜드에 쓴 돈", "AI 1위 브랜드에 한 번도 쓰지 않은 카테고리 수", "내 최다 지출 브랜드가 AI 상위 10위 밖인 카테고리 수"를 숫자와 함께 요약에 넣습니다(`discovery.outside_top10_spend` 등).
- **경계 케이스 방어**: ① 동률·누락 `rank`는 `rank` 오름차순 → `score` 내림차순 → 브랜드명 사전순으로 결정적 정렬하고, `rank` 누락 행은 뒤로 보내며 `warnings`에 경고를 남깁니다. ② 빈 표면이나 모든 브랜드 `mentions`가 0인 표면은 첫 행을 1위로 쓰지 않고 `brand: null`·`측정된 언급 없음`으로 표시합니다. ③ 브랜드 매칭은 완전 일치 > 정규화 일치 > 별칭(ASCII 경계 검사) 순이며, 복수 브랜드가 같은 우선순위로 충돌하면 추측하지 않고 어느 쪽에도 귀속하지 않습니다. ④ **AI 1위는 `rank == 1` 행만** 인정합니다. 공동 1위가 여럿이면 `top1_names`·`top1_label`에 전부 표시하고 `top1_spend`도 전부 합산하며, `rank 1` 행이 없으면 첫 행을 올리지 않고 `top1: null` + 경고를 남깁니다. ⑤ 상위 3개 지출(`top3_spend`)은 `rank <= 3` 행에 매칭된 **내 브랜드를 브랜드 단위로 중복 없이 한 번씩** 합산합니다(KT와 KT 모바일처럼 같은 내 브랜드에 매칭되는 복수 행·같은 slug 중복 행도 1회). ⑥ 요약 문장·정렬도 퍼센트·`gap_level` 등급은 모두 **분석 대상 카테고리 지출(`weighted_expense`)**을 같은 분모로 씁니다. ⑦ 키워드 경계는 좌측을 ASCII로 시작하는 키워드에만 적용해 `24카페`·`M카페`처럼 한글 키워드에 ASCII 접두가 붙어도 매칭하고, 우측은 모든 키워드에 적용해 `카페24` 오분류를 막습니다. Top-1이 없는 카드의 서비스별 1위 브랜드 칩은 차이(`diff`)가 아닌 중립(`neutral`)으로 표시합니다.
- **모바일 반응형**: 360px 폭부터 읽고 누를 수 있게 구성했습니다.

---

## 2. 빠른 실행

```bash
cd work/genrank-2027
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) 키 없이 샘플 모드로 바로 실행
python3 app.py
# → http://127.0.0.1:5000

# 2) 실 API 모드 (GenRank API v2 키 발급 후)
cp .env.example .env
# .env 에 GENRANK_API_KEY=... 를 적은 뒤
python3 snapshot_cli.py --refresh   # 주간 스냅샷 미리 받기(권장)
python3 app.py

# 3) 운영 서버 (gunicorn, requirements.txt에 포함)
gunicorn -w 2 -b 0.0.0.0:8000 wsgi:app
# 플랫폼이 PORT를 주는 경우
gunicorn -w 2 -b "0.0.0.0:${PORT:-8000}" wsgi:app
```

- `GENRANK_API_KEY`가 비어 있으면 자동으로 **샘플 모드**로 동작하며, 화면 상단에 `샘플 모드` 배지와 안내 배너가 표시됩니다.
- **배포에서는 `GENRANK_REQUIRE_LIVE=1`을 권장합니다.** 키가 없거나 `GENRANK_FORCE_SAMPLE=1`이면 조용히 샘플로 뜨지 않고 기동을 중단하며, 실 API 스냅샷이 준비되지 않으면 `/api/health`가 `503`과 `LIVE_REQUIRED` 오류를 돌려줍니다.
- `cache/` 폴더는 재시작 사이에 유지되도록 볼륨/디스크에 두세요.

### 환경변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `GENRANK_API_KEY` | (없음) | GenRank API v2 키. 비우면 샘플 모드. **저장소·화면·로그에 남기지 않음** |
| `GENRANK_API_BASE` | `https://www.genrank.com/api/v2` | API 기본 주소 |
| `GENRANK_LANGUAGE` | `ko` | 언어 인덱스(`ko` / `en`) |
| `GENRANK_SNAPSHOT_CATEGORIES` | `coffee,delivery,ecommerce,fashion,ott,telecom` | 주간 스냅샷으로 받을 카테고리 |
| `GENRANK_CATEGORY_KEYS` | (없음) | 실 API 카테고리 key를 고정할 때 JSON으로 지정 (예: `{"coffee":"..."}`) |
| `GENRANK_CACHE_DIR` | `./cache` | ETag 응답·주간 스냅샷 저장 폴더 |
| `GENRANK_TIMEOUT` | `15` | GenRank 요청 타임아웃(초) |
| `GENRANK_FORCE_SAMPLE` | (없음) | `1`이면 키가 있어도 샘플 모드 |
| `GENRANK_REQUIRE_LIVE` | (없음) | `1`이면 실 API 모드가 아니거나 스냅샷이 준비되지 않을 때 명시적 오류(기동 중단·health 503) |
| `GENRANK_PUBLIC_BASE_URL` | (없음) | canonical·og:image·sitemap에 쓸 공개 기본 주소(예: `https://example.example.com`). 없으면 요청의 `Host` 기준 |
| `GENRANK_SAMPLE_WEEK_START` | 가장 최근 일요일 | 샘플 모드 측정 주 고정(테스트·시연용) |
| `PORT` | `5000` | `python3 app.py`·컨테이너 로컬 포트 |

---

## 3. GenRank API v2 활용과 호출 예산

- **서버 프록시 구조**: 브라우저는 이 앱의 `/api/*`만 호출합니다. GenRank 키는 서버에서만 `Authorization: Bearer ...` 헤더로 붙으며, 브라우저·JSON 응답·캐시 파일에 나타나지 않습니다(GenRank API는 CORS 헤더가 없어 브라우저 직접 호출도 불가).
- **주간 스냅샷 캐시**: 사용자 요청마다 GenRank를 부르지 않고, 측정 주(`week_start`)마다 필요한 카테고리의 응답을 한 번만 모아 `cache/snapshot:ko:<week>.json`에 저장합니다. 이미 받은 카테고리는 다시 호출하지 않습니다(증분 갱신).
- **ETag 재검증**: 클라이언트는 저장한 ETag를 `If-None-Match`로 보내 304를 받으면 저장된 본문을 재사용합니다.
- **호출 수**: `/runs` 1 + `/models` 1 + 카테고리당 [rankings·matrix·history·citations 4] = 기본 6개 카테고리 기준 **주 1회 약 26회**. 사이트 발급 키 한도(분당 10·하루 100·월 1,000) 안에 들어옵니다. (`mapper.py` 규칙에 실측 key가 없는 카테고리만 `/categories?q=` 검색 1회를 더합니다.)
- **콜드 스타트 429 방지(프리웜)**: 첫 요청이 26회를 한꺼번에 호출하면 분당 10회 한도에서 429가 납니다. 배포·재시작 직후 한 번 미리 받아 두세요.
  - 로컬 캐시: `python3 snapshot_cli.py --refresh` 또는 `bash scripts/prewarm.sh`
  - 배포본: `bash scripts/prewarm.sh https://배포주소` (내부에서 `GET /api/snapshot?refresh=1` → `scripts/verify_live.py` 확인)
  - `cache/`를 영속 볼륨에 두면 주 1회만 갱신하면 됩니다. 새 측정 주는 일요일 00:00 KST에 시작하고, 일요일은 기본 한도이므로 **월요일 오전** 재수집을 권장합니다.
- **`/questions/results`는 쓰지 않습니다** — 반환 질문 수만큼 일·월 한도를 차감하기 때문입니다.
- **재배포 금지 준수**: 전체 지수 덤프를 저장·제공하지 않고, 이 서비스가 비교에 쓴 6개 카테고리 범위의 응답만 캐시하며 모든 화면에 `출처: GenRank.com`과 측정 주를 표시합니다. 브랜드 페이지도 **6개 카테고리 상위 10개 행 + 내 소비 매칭 브랜드**만 만듭니다.
- **특정 주 고정**: `/categories/{key}/rankings?week=<week_start>`로 요청해 같은 주의 숫자만 보여 줍니다. 해당 주가 아직 측정되지 않았으면(`404 WEEK_NOT_MEASURED`) 최신 유지 회차로 한 번 더 시도하고 그 주를 화면에 표시합니다.
- **실 API 카테고리 key**: 언어 인덱스마다 카테고리 key가 다를 수 있어 `mapper.py` 규칙의 `key`(2026-12-21 `language=ko` 실측)를 쓰고, 규칙에 key가 없는 카테고리만 `/categories?q={검색어}`로 찾습니다. `GENRANK_CATEGORY_KEYS`로 덮어쓸 수 있고, `/how`의 카테고리 key 표도 기본값이 아니라 override·스냅샷으로 확정된 지금 적용 중인 key를 표시합니다.

### 실 API v2 실측 카테고리 (2026-12-21, `language=ko`, 측정 주 2026-12-20)

| id | GenRank 카테고리 key | 카테고리명 | 이번 주 1위 |
|---|---|---|---|
| `coffee` | `products-food-coffee` | 커피 | 스타벅스 |
| `delivery` | `services-food` | 음식 배달 및 밀키트 | 컬리 (Kurly) |
| `ecommerce` | `software-ecommerce` | 이커머스 및 쇼핑 | Cafe24 |
| `fashion` | `products-fashion` | 패션 및 의류 | 유니클로 |
| `ott` | `software-entertainment-videostreaming` | 영상 스트리밍 앱 | 넷플릭스 |
| `telecom` | `services-telecom` | 통신 | KT |

- **`fashion`은 처음 설계의 `편의점`을 대체한 카테고리입니다.** 2026-12-21 실 API 확인 결과 GenRank의 편의점(`services-retail-convenience`) 카테고리는 질문·브랜드가 0개라 순위 응답이 비어 있었습니다(2026-12-20 주 `404 WEEK_NOT_MEASURED`, 전체 `brands: 0`). 대신 질문 108·브랜드 5,129개가 측정되는 `products-fashion`(패션 및 의류)으로 교체했습니다.
- `OTT`로 검색하면 엉뚱한 카테고리(`products-food-water`, 생수)가 잡혀서 `ott`는 `software-entertainment-videostreaming`으로 key를 고정했습니다.

### 사용하는 라우트

```
GET /runs?language=ko&weeks=4&scope=national
GET /models?language=ko
GET /categories/{key}/rankings?language=ko&limit=10&week={week_start}
GET /categories/{key}/matrix?language=ko&limit=15
GET /categories/{key}/history?language=ko&weeks=8&top=10
GET /categories/{key}/citations?language=ko&limit=10&urls=2
# key가 없는 규칙만: GET /categories?language=ko&q={검색어}&limit=5
```

---

## 4. 이 앱의 화면·API

| 메서드·경로 | 설명 |
|---|---|
| `GET /` | 메인 화면. 첫 HTML에 **이번 주 GenRank AI 1위 SSR 블록**(6개 카테고리) 포함 |
| `GET /c/<id>` | 카테고리 주간 순위 서버 렌더 페이지(상위 10개·표면별 1위 언급 수 기준·인용 출처·GenRank 링크) |
| `GET /b/<slug>` | 브랜드 페이지 — **6개 카테고리 상위 10개 행 + 내 소비 매칭 브랜드만**. 없으면 404 |
| `GET /r/<token>` | 공유 요약 페이지 — **집계 수치만 URL 토큰**에 담아 재현(서버 저장 0) |
| `GET /how` | 산식·출처 안내 — GenRank 점수·순위 읽는 법, 격차 계산식, 기간·매칭 규칙, 한계 |
| `GET /robots.txt` | `Allow: /` + `Sitemap:` (noindex·차단 없음) |
| `GET /sitemap.xml` | `/` · `/c/<id>` · 허용 범위 `/b/<slug>` 목록 |
| `GET /static/og-image.png` | 1200×630 공유 그림(타이포·단색 기반 정적 PNG) |
| `GET /og-image.png` | 같은 그림의 별칭 경로(200, 리다이렉트 없음) |
| `GET /api/health` | 모드(`sample`/`live`), 키 유무, `require_live`, `sample_reason`, `degraded`, `live_ok`, 측정 주, 스냅샷 준비 여부 |
| `GET /api/demo` | 합성 데모 120건 + 메타 |
| `GET /api/sample-csv` | CSV 예시 파일 다운로드 |
| `POST /api/parse` | CSV·TSV·문자 파싱 (`multipart file` 또는 `{"text": "..."}`) |
| `POST /api/report` | `{"transactions": [...], "source": "demo", "period": "all\|week\|4w"}` → 격차 리포트 JSON(요약·`discovery`·`share`) |
| `GET /api/snapshot?refresh=1` | 주간 스냅샷 상태(필요 시 갱신) |

리포트는 모든 카테고리 카드에 `attribution`(`출처: GenRank.com`), `week_start`, `fixed_notice`(`AI 추천 언급 순위이며 품질·판매 순위 아님`)를 포함합니다.

### 데이터 출처 라벨과 산식 안내

- **`data_origin`** — `POST /api/report` 성공 응답과 `GET /api/health`에 붙습니다: `kind`(`live_api` = GenRank API v2 실측 스냅샷 / `sample_mock` = 합성 샘플), `label`, `week_start`, `built_at`. `built_at`은 스냅샷을 새로 만든(또는 갱신한) 시각이며, 캐시를 그대로 재사용하면 원래 생성 시각을 유지합니다(마지막 확인 시각은 `checked_at`, 캐시 적중 시에도 저장본에 함께 갱신). 화면은 리포트의 `데이터: …` 줄(`#originNote`)과 `샘플 모드` 배지·안내 띠로 표시합니다.
- **샘플 캐시 분리** — 샘플 모드의 스냅샷은 `snapshot:<lang>:<week>:sample`, 실 API 스냅샷은 `snapshot:<lang>:<week>`에 저장됩니다. 출처가 다른 캐시는 읽지 않으므로, 실측 스냅샷이 있는 폴더에서 샘플 모드로 열어도 실측을 합성으로, 샘플을 실측(`live_ok`)으로 잘못 표시하지 않습니다. 공유 토큰에도 `sm`(샘플 여부)을 담아 `/r/<token>`에 샘플 안내를 띄웁니다.
- **산식(`/how`)** — AI 1위는 `rank == 1` 행만(공동 1위는 모두 합산, `rank 1` 행이 없으면 1위 없음), 상위 3개는 `rank <= 3` 행에 매칭된 내 브랜드를 브랜드 단위로 중복 없이 합산. AI 1위 정렬도 = `top1_spend ÷ weighted_expense`(분석 대상 카테고리 지출), 격차 등급은 정렬도 15% 미만 `격차 큼` · 35% 미만 `격차 보통` · 이상 `정렬 높음`. 카테고리별 `격차 큰 카테고리`는 그 카테고리 자체의 AI 1위 브랜드 지출 비중(`top1_share_pct = top1_spend ÷ my_total`) **20% 미만** 기준입니다(전체 격차 등급과 다른 기준, `report_builder.CATEGORY_GAP_PCT`). 표면별 1위는 각 AI 서비스의 **언급 수** 최대값 기준입니다. 기간은 전체 / 최근 4주(측정 주 포함 4주) / 측정 주(7일).
- **접근성** — 결과를 만든 뒤 리포트 제목(`#reportTitle`, `tabindex="-1"`)으로 초점을 옮기고, 로딩 중에는 `#report`에 `aria-busy`를 붙입니다. 동작 줄이기 설정(`prefers-reduced-motion`)에서는 부드러운 스크롤을 쓰지 않고, JavaScript가 꺼져 있으면 `<noscript>` 안내와 서버 렌더 페이지(`/c/coffee`·`/how`)로 이어집니다. 본문 보조 글자색 대비는 WCAG AA(4.5:1) 이상입니다.

### 공개 페이지·SEO

- 모든 페이지에 페이지별 `<title>`·`meta description`·`canonical`·`og:title/description/image/url`·`twitter:card`가 있습니다.
- `noindex`·`X-Robots-Tag` 없이 검색엔진 색인이 가능하고, 첫 HTML에 SSR 내용(홈은 이번 주 AI 1위, `/c`·`/b`·`/r`은 본문 전체)이 들어 있습니다.
- 데이터를 보여 주는 곳마다 **GenRank.com 원문 페이지 링크**가 있습니다: 카테고리 `/ko-kr/c/{key}`, 브랜드 `/ko-kr/e/{slug}` (스냅샷의 `key`·`slug` 사용), 홈은 `출처: GenRank.com`.
- `GENRANK_PUBLIC_BASE_URL`을 배포 도메인으로 설정하면 canonical·sitemap·og:url이 그 주소로 나옵니다.

### 개인정보·경계

- **공유 요약(`/r/<token>`)**: 카테고리별 집계 수치(지출 합계·AI 1위 지출·비중 등)만 토큰에 담습니다. 가맹점명·거래일시·카드 정보 등 입력 원문은 서버에 저장하지 않으며 토큰에도 넣지 않습니다. 공유 페이지 조회는 스냅샷 API도 호출하지 않고 파일도 쓰지 않습니다.
- **브랜드 페이지(`/b/<slug>`)**: 6개 카테고리 상위 10개 행과 `mapper.py`가 내 소비 매칭에 쓰는 브랜드만 만듭니다. matrix 11위 이하 행·이력의 다른 브랜드는 페이지를 만들지 않습니다(지수 전체 재배포 금지).

---

## 5. 배포

- `requirements.txt`에 `gunicorn`이 포함되어 있습니다. `wsgi.py`가 WSGI 진입점입니다.
- 로컬·일반 서버: `gunicorn -w 2 -b 0.0.0.0:8000 wsgi:app`
- 플랫폼 `PORT` 사용: `gunicorn -w 2 -b "0.0.0.0:${PORT:-8000}" wsgi:app` (Procfile: `web: gunicorn -w 2 -b 0.0.0.0:$PORT wsgi:app`)
- 컨테이너: `Dockerfile`(python:3.12-slim, `${PORT:-8000}`, `.dockerignore`로 `.env`·`cache/` 제외)
- 배포 환경변수 예:
  - `GENRANK_API_KEY`(플랫폼 비밀값으로 주입, 저장소 커밋 금지)
  - `GENRANK_REQUIRE_LIVE=1`
  - `GENRANK_PUBLIC_BASE_URL=https://배포주소`
  - `GENRANK_CACHE_DIR=/data/cache`(영속 볼륨을 붙일 수 있으면; 없으면 재시작 뒤 프리웜)
- **배포 직후 점검**:
  1. `bash scripts/prewarm.sh https://배포주소` 또는 `curl "https://배포주소/api/snapshot?refresh=1"`
  2. `python3 scripts/verify_live.py https://배포주소` → `PASS`(`mode: live`, `sample: false`, `has_api_key: true`, `snapshot_ready: true`, `week_start`, 6개 카테고리)
  3. `GET /api/health`의 `live_ok: true`, `GET /`·`/c/coffee`·`/b/<slug>`·`/r/<token>` 200, `robots.txt`·`sitemap.xml` 200 확인
  4. 새 측정 주가 시작되면(일요일 00:00 KST) 월요일 오전에 `GET /api/snapshot?refresh=1`로 갱신

---

## 6. 폴더 구조

```
genrank-2027/
├── app.py                  # Flask 앱·라우트·오류 처리·공개 페이지
├── public_pages.py         # 공개 SSR 색인(카테고리·브랜드 경계)·공유 요약 토큰·사이트맵
├── genrank_client.py       # GenRank API v2 서버 클라이언트 (Bearer, ETag, 429/503)
├── snapshot_service.py     # 측정 주 확인·카테고리 key 확정·주간 스냅샷(증분 캐시)
├── cache_store.py          # JSON 파일 캐시 + 한도 상태(비밀값 없음)
├── mapper.py               # 상호명 → 카테고리·브랜드 매핑 규칙
├── parser.py               # CSV·TSV·문자 파서
├── report_builder.py       # 격차 리포트 계산
├── mock_data.py            # 샘플 모드 응답(공식 API v2 응답 형태)
├── snapshot_cli.py         # 스냅샷 미리 받기 CLI
├── wsgi.py                 # WSGI 진입점
├── data/demo_transactions.json   # 합성 데모 120건
├── scripts/gen_demo_transactions.py
├── scripts/make_og_image.py      # static/og-image.png 생성
├── scripts/prewarm.sh            # 프리웜(로컬·배포)
├── scripts/verify_live.py        # 배포 /api/health 라이브 점검
├── templates/
│   ├── index.html          # 메인(SSR 블록 포함)
│   ├── public_base.html    # 공개 페이지 공통 레이아웃
│   ├── category.html       # /c/<id>
│   ├── brand.html          # /b/<slug>
│   ├── shared.html         # /r/<token>
│   ├── methodology.html    # /how (산식·출처 안내)
│   ├── not_found.html, public_error.html
├── static/styles.css, static/app.js, static/og-image.png
├── tests/                  # pytest 110개
├── demo-video-script-v12.md  # 시연 영상 녹화용 컷시트·자막·체크리스트(v1.2)
├── Dockerfile, Procfile, .dockerignore
├── requirements.txt, .env.example, .gitignore
├── LICENSE (MIT)
└── README.md
```

관련 초안(저장소 밖 `work/genrank/`): `GenRank-시연영상-대본-초안-20261224.md`, `GenRank-소개글-초안-20261224.md`. 시연 영상 녹화용 정본은 저장소 안 `demo-video-script-v12.md`입니다.

---

## 7. 테스트

```bash
cd work/genrank-2027
python3 -m pytest -q
# 110 passed
```

- `test_parser.py`: 헤더 있는 CSV/TSV, 금액·날짜 형식, 카드 승인 문자, 취소·입금 제외, 중복 제거
- `test_client.py`: 인증 헤더·`language`, ETag/304 캐시, 429 `Retry-After`, 404 `WEEK_NOT_MEASURED`, 503 stale 헤더, 키 비노출
- `test_snapshot_service.py`: 증분 캐시, 429 시 `SnapshotUnavailable`, 직전 주 스냅샷 대체
- `test_report.py`: 매핑(SKT↔KT 오인 방지 포함), 데모 120건 리포트, 스냅샷 범위 제한, 입력 검증
- `test_api.py`: 화면 필수 문구, `/api/*` 전 경로, 실 API 모드 오류 시 키 비노출
- `test_guards.py`: 키·연락처 패턴 0건, 데모 120건, 필수 고지·출처 문구, Top-1 부재 시 서비스 리더 칩 `neutral` 처리
- `test_edge_cases.py`: 동률·누락 `rank` 결정적 정렬/경고, 빈 표면·전부 0 `mentions`, 빈 순위 응답, slug/별칭 우선순위·경계·충돌 방어, 공동 1위·`rank 1` 누락, 상위 3개 중복 합산 방지, 분모 일치, 한글 키워드 ASCII 접두(`24카페`·`M카페`)·`카페24` 차단 경계
- `test_public_pages.py`: 첫 HTML SSR·SEO 메타·canonical·og:image, `/c/<id>`·`/b/<slug>` 200/404, 브랜드 색인 경계(상위 10행 + 매칭 브랜드만, matrix·이력 전용 브랜드 제외), slug 별칭·중복 카테고리 병합, `robots.txt`·`sitemap.xml`·og 이미지 크기, 그라데이션·금기어 제거와 링크 템플릿, 공유 토큰에 입력 원문 0·조회 시 파일 쓰기 0, 기간 필터·라벨, `GENRANK_REQUIRE_LIVE` 가드, gunicorn·Dockerfile·LICENSE·README 점검
- `test_v11_fixes.py`: v1.1 감사 결함 F-1~F-5(빈 기간 안내·`/og-image.png` 별칭·scroll-padding·표 래퍼·실제 ko-kr slug) 회귀 14건
- `test_v12_fixes.py`: v1.2 개선 회귀 — `data_origin` 라벨·샘플/실측 스냅샷 캐시 분리, `/how` 산식 페이지·사이트맵, 발견 사실(`discovery`), 샘플 안내 띠·공유 토큰 샘플 플래그, 접근성 마크업(초점 이동·`aria-busy`·`<noscript>`·동작 줄이기), 색 대비 AA, README 문서 점검
- `test_v121_fixes.py`: v1.2.1 정정 회귀 — 카테고리별 격차 기준 20%와 18%/20% 경계, `/how` 산식 문구가 코드와 같은 기준인지, `/how` 카테고리 key 표의 override·스냅샷 확정 effective key, 캐시 적중 시 `checked_at` 저장본 갱신

---

## 8. 샘플 모드와 실 API 모드

| | 샘플 모드 (`GENRANK_API_KEY` 없음) | 실 API 모드 |
|---|---|---|
| 응답 출처 | `mock_data.py` (공식 API v2 응답 형태를 따른 합성 값) | GenRank API v2 실응답 |
| 화면 표시 | `샘플 모드` 배지 + 안내 배너 | `실시간 GenRank API` 배지 |
| 측정 주 | 가장 최근 일요일(또는 `GENRANK_SAMPLE_WEEK_START`) | `/runs`의 완료된 최신 주 |
| 용도 | 로그인 없이 기능·오류 처리 시연 | 배포·제출용 |

샘플 모드의 브랜드 수치·인용 도메인(`*.example.com`)은 모두 합성이며 실제 측정값이 아닙니다. 실 API 키를 넣으면 같은 화면이 실제 주간 순위로 채워집니다. `GENRANK_REQUIRE_LIVE=1`은 샘플 모드로 시작하는 것 자체를 막습니다.

---

## 9. 개인정보·보안

- API 키·개인정보 하드코딩 0건. 키는 환경변수로만 읽고 `.env`는 `.gitignore`·`.dockerignore`에 있습니다.
- 소비 내역은 요청 안에서만 파싱·계산하며 서버에 저장하지 않습니다. 공유 링크에도 집계 요약 수치만 담고 입력 원문은 담지 않습니다.
- 데모 120건은 `scripts/gen_demo_transactions.py`(seed 고정)로 만든 가상 내역이며 실제 카드·계좌 내역과 무관합니다.
- 외부 CDN·추적 스크립트를 쓰지 않습니다. 화면은 정적 HTML/CSS/JS만 로드합니다.
- 응답 헤더에 `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `/api/*`는 `Cache-Control: no-store`를 붙입니다.
- 공개 문서·커밋 메시지의 대외명은 필명 `서안`만 쓰고, 실명·연락처·부대·직장·거주지·실제 카드 내역을 넣지 않습니다.

---

## 10. AI 도구 사용 내역

- 설계·요구사항: 응모자(필명 서안).
- 코드 초안 작성·테스트 보강·문서 정리: AI 코딩 어시스턴트의 도움을 받았습니다.
- 공유 그림(`static/og-image.png`)은 `scripts/make_og_image.py`가 한글 글꼴(Noto Sans CJK KR)과 단색 면으로 직접 그렸습니다.
- 오픈소스 라이브러리: Flask(BSD-3-Clause), requests(Apache-2.0), gunicorn(MIT), pytest(MIT). 이 프로젝트 자체 라이선스는 `LICENSE`(MIT)입니다.
- 샘플 데이터·문구는 모두 이 프로젝트를 위해 새로 작성한 합성 자료이며, 외부 코드·저작물을 복사하지 않았습니다.

---

## 11. 제출 전 확인 목록

- [x] 주간 스냅샷 6종 실 API 수집 완료 (2026-12-21, 측정 주 2026-12-20, `sample: false`)
- [x] 실 API 응답의 카테고리 6종 key를 `mapper.py` `key`에 고정 (편의점→`fashion` 대체 포함)
- [x] 공개 저장소 `main`에 소스 반영 완료 (원격 저장소: `spend-gap-report`)
- [x] `/c/<id>`·`/b/<slug>` SSR, 첫 HTML SSR 블록, `robots.txt`·`sitemap.xml`·canonical·`og:image`
- [x] 그라데이션 제거·세로 리포트·금기 문구 교체, 결과 뒤 이어서 할 일
- [x] `GENRANK_REQUIRE_LIVE` 가드, gunicorn·Dockerfile·Procfile, 프리웜·라이브 점검 스크립트
- [x] `pytest -q` 전체 통과(118 passed)
- [x] v1.2: `/how` 산식·출처 안내, `data_origin` 출처 라벨·샘플 캐시 분리, 발견 사실 보강, 접근성(초점 이동·`aria-busy`·AA 대비), 시연 영상 녹화 패키지(`demo-video-script-v12.md`)
- [x] v1.2.1: 카테고리별 격차 기준을 20%(`CATEGORY_GAP_PCT`)로 코드·문서 통일(18%/20% 경계 테스트 포함), `/how` 카테고리 key 표가 override·스냅샷 확정 effective key 표시, 캐시 적중 시 `checked_at` 저장본 갱신
- [ ] 공개 배포 주소에서 `GET /how`·샘플 안내 띠·`#originNote` 표시 확인(오너 승인·배포 후)
- [ ] 공개 배포 주소에서 로그인 없이 데모 120건 → 리포트까지 동작 확인(오너 승인·배포 후)
- [ ] 배포 후 `/api/health` `mode: live`·`snapshot_ready: true`·6개 카테고리·`week_start` 실측
- [ ] 화면 숫자·순위가 같은 주 API 응답과 일치하는지 배포본에서 대조
- [ ] 모든 카드에 측정 주·`출처: GenRank.com` 표시 확인
- [ ] 모바일 360px 가독성·버튼 동작 확인
- [ ] `.env`·`cache/`가 커밋에 없는지 확인
- [ ] 시연 영상 촬영·공개 업로드(초안: `work/genrank/GenRank-시연영상-대본-초안-20261224.md`)
- [ ] 소개 글 게시(초안: `work/genrank/GenRank-소개글-초안-20261224.md`)
- [ ] 참가 등록(공개 이름 `서안`)·최종 제출

---

## 12. 라이선스

MIT — `LICENSE` 참고. Copyright (c) 2026 서안.
