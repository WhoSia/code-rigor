# code-rigor — CS 기초 게이트 한국어 요약

> 이 파일은 `SKILL.md`의 한국어 요약입니다. 규범 원문은 `SKILL.md`(영어)이며, 게이트 규칙은 `gates/code_rigor.py`가 단일 진실입니다.

## 무엇인가

"바이브 코딩"을 막는 **결정론적 0토큰 게이트**. 컴퓨터과학 8기둥(자료구조·알고리즘 / 관계 이론·SQL / Hoare 계약·형식기법 / 모듈성·설계 / 컴파일러·파싱 / 분산 일관성 / 계산·정보 이론 / 보안·신뢰성)을 8개 실행 게이트(소스 게이트 `G1`~`G7` + 디렉터리/아카이브 트리 게이트 `G8_TREE_ENTROPY`)로 바꿔, 줄 번호·1줄 수정 지시·근거 원전을 함께 출력한다.

## 5단계 루프

1. **계약 먼저** — docstring(사전·사후조건·불변식·최악 복잡도) + 타입 힌트 + `assert`/`raise`. *(Hoare 1969 · Meyer 1992)*
2. **구조 선택** — 쓰기 전에 자료구조와 비용(dict/set, 힙, 정렬+투포인터, 인덱스)을 말로 적는다. *(Dijkstra 1959 · Codd 1970)*
3. **작은 슬라이스 하나** — 정보 은닉 경계로 함수 분해. *(Parnas 1972)*
4. **게이트 실행 → 최상단 finding 수정 → 재실행.**
   ```bash
   python3 gates/code_rigor.py check <경로>          # 요약 + NEXT 한 줄
   python3 gates/code_rigor.py check <경로> --brief  # 상위 5건만
   python3 gates/code_rigor.py check <경로> --format json
   python3 gates/code_rigor.py check-tree <디렉터리|manifest.json>   # G8_TREE_ENTROPY
   ```
   종료코드: `0` 통과, `1` 오류(또는 `--strict` 경고), `2` 사용 오류.
5. **검증 후 완료 선언** — 테스트와 게이트가 모두 통과하기 전에는 "완료"라고 말하지 않는다.

## 7개 게이트

| 게이트 | 잡는 것 | 고치는 법 |
|---|---|---|
| `G1_NESTED_SCAN` | 중첩 루프, 루프 안 `in name`, 루프 안 문자열 `+=` — 작은 상수 그리드·바깥 루프 원소 순회는 제외(v0.2.0) | set/dict 조회, 정렬+투포인터, `''.join` |
| `G2_ERROR_SWALLOW` | `except: pass/continue`, 맨 `except:` | 좁게 잡고 로그·재던지기 또는 명시적 실패 반환 |
| `G3_REGEX_NESTED` | 수량자 포함 그룹에 수량자(`(a+)+`) | 스택 파서, 선형 패턴, 원자/소유 수량자 |
| `G4_SQL_UNSAFE` | 문자열 보간 SQL, WHERE 없는 DELETE/UPDATE, `SELECT *`, PK 없는 테이블 | 파라미터 바인딩, 명시적 WHERE, 컬럼 나열 |
| `G5_SECRET_OR_UNSAFE` | 비밀 하드코딩, `verify=False`, 홈 절대경로, 동적 `eval/exec`, `0o777`, `shell=True` | env/vault, TLS 유지, 설정 경로, 리터럴 파서, 최소 권한 |
| `G6_CONTRACT_MISSING` | docstring·가드·타입 없는 공개 함수 | 계약 먼저 작성 |
| `G7_COMPLEXITY_BUDGET` | 50줄 초과 함수, 중첩 4단 초과, 매개변수 6개 초과 | 경계로 분해, 가드 절, 파라미터 객체 |
| `G8_TREE_ENTROPY` | `check-tree` 전용: 루트 팬아웃 >15, 진입점 부재, 아카이브 버킷 2개 이상 병존, NFD 자모 파일명, 같은 디렉터리 대소문자/NFC 충돌, 중복 파일명, 같은 쪽수·유사 제목인데 md5가 다른 스캔본 후보(매니페스트) | 00-90 버킷, `00_INDEX.md`, 단일 `90_ARCHIVE`, NFC로 개명, `page_count + perceptual_hash + sample_ocr_digest` 교차 검증 |

임계값은 `--config thresholds.json`으로 조정한다(추가: `constant_loop_max` 기본 64, `max_fanout` 기본 15, `tree_title_similarity` 기본 0.85). 디렉토리 모드는 `.py .sql .js .jsx .mjs .cjs .ts .tsx .mts .cts .go .rs .java .kt .rb .c .h .cpp .hpp .cs .sh`를 검사한다.

## G8_TREE_ENTROPY — 디렉터리/아카이브 트리 게이트

`check`는 소스 코드를, `check-tree`는 **디렉터리나 트리 JSON 매니페스트**의 구조를 검사한다(읽기 전용). finding 계약은 같다: `file:1 SEVERITY G8_TREE_ENTROPY: message` + `FIX:` + `classic` + `NEXT:`(경로에는 줄이 없으므로 line=1). 종료코드 `0` 통과, `1` 오류(또는 `--strict` 경고), `2` 사용 오류.

| 하위 검사 | 심각도 | 발화 조건 | 수정 |
|---|---|---|---|
| `root_fanout` | error | 루트 직계 항목 > `max_fanout`(기본 15) — 평면 난립은 조회 O(n) | 00-90 버킷으로 묶고 오래된 것은 `90_ARCHIVE/{YYYY 또는 버전}` |
| `missing_entry` | error | 루트에 `00_INDEX.*`·`README.*`·`00_START_HERE.*` 부재 | 버킷을 잇는 `00_INDEX.md` 추가 |
| `dup_archive` | error | 루트에 아카이브 버킷 2개 이상 병존(`80_ARCHIVE` + `90_OLD_ARCHIVE`) | `90_ARCHIVE` 하나만 두고 안에 년도/버전으로 중첩 |
| `nfd_drift` | error | 경로 요소가 NFD 자모로 저장됨(`NFC(name) != name`) | NFC 철자로 개명 후 인덱스 재동기화 |
| `name_collision` | error | 한 디렉터리에서 두 이름이 같은 NFC+casefold 키로 합쳐짐(`Report.pdf` vs `report.pdf`) | 키가 달라지게 개명 |
| `dup_filename` | warning | 같은 NFC+casefold 파일명이 서로 다른 디렉터리에 >1개(정규 진입점 이름은 제외) | 정본 하나만 남기고 날짜·버전·출처로 개명, 내용 해시(md5)로 색인 |
| `scan_dup_candidate` | warning | 매니페스트 메타데이터: `md5`는 다른데 `page_count`가 같거나 제목이 유사 | **아직 합치지 말 것**: `page_count` + `perceptual_hash`(dHash/pHash) + `sample_ocr_digest`를 교차 검증. 셋 다 같으면 같은 스캔, 아니면 둘 다 보존 |

### 00-90 랩 트리 규약 (자료구조형 디렉터리)

```text
LAB/
├── 00_INDEX.md          # 정규 진입점(README.md / 00_START_HERE.md도 허용): 버킷 링크·소유자·갱신일
├── 01_ACTIVE/           # 현재 작업(날짜 하위 버킷: 01_ACTIVE/2026-12/)
├── 02_EVIDENCE/         # 노트·추출 데이터·검토 근거
├── 03_DATA_IMMUTABLE/   # 원본 데이터 + 매니페스트, 제자리 수정 금지(md5 기록)
└── 90_ARCHIVE/          # 유일한 아카이브 버킷; 년도/버전으로 중첩(90_ARCHIVE/2025/)
```

- **진입점 하나**: 루트의 `00_INDEX.md`(우선) / `README.md` / `00_START_HERE.md`.
- **아카이브 하나**: 대체된 판은 `90_ARCHIVE/{YYYY 또는 버전}`으로. 형제 `*_ARCHIVE` 폴더를 새로 만들지 않는다.
- **팬아웃 <= 15** (`max_fanout`): B-트리 노드처럼 인덱스 폭을 제한한다.
- **파일명은 NFC**: macOS/Drive가 한글을 NFD 자모(`미적`)로 저장하면 같은 글자라도 바이트가 달라 두 행으로 갈라진다 → `nfd_drift`.
- **스캔본 중복 계약**: `md5`나 제목만으로 합치지 않는다. 쪽수 + 지각 해시(dHash/pHash) + 1쪽 OCR 다이제스트 세 가지를 교차 검증하고, `perceptual_hash`와 `sample_ocr_digest`가 둘 다 다르면 다른 문서로 본다(경고하지 않음).

## 피드백 기반 하네스 강화 루프

1. **실패 관찰** — 파일명·해시·ID 같은 구체 사례를 먼저 기록한다.
2. **결정론적 게이트+테스트로 인코딩** — 실패를 0토큰 검사로 바꾸고, 실패 픽스처와 정상 픽스처를 함께 둔 뒤 게이트와 테스트를 같이 실행한다. 실제 사례: 다른 스캔본을 md5만으로 중복 처리하던 오탐(→ `scan_dup_candidate` 3단 교차 검증), Drive 이동 전 참조 ID 미확인(RITHM 2.9 사고 → 이동 전 ID 참조 체크), NFD 한글 파일명(→ `nfd_drift`).
3. **0토큰 경로 재사용** — 비용 없이 찾은 경로(예: 공개 `/preview.do` → `/view/acpt/*.pdf` 다운로드 경로, 이미 만들어 둔 매니페스트)를 근거와 함께 기록해 다음 실행이 탐색 비용을 다시 내지 않게 한다. 인코딩하지 않은 실패는 반복되고, 기록하지 않은 수정은 두 번 값을 치른다.

## v0.2.0 요약

- 실전 버그 수리: `.mjs/.cjs/.mts/.cts` 기본 검사, 한 줄 루프 `for (...) { ... }` 중괄호 깊이 누수 수정, 상수 그리드·`O(V+E)` 인접 순회 오탐 제거(진짜 `O(n²)`는 그대로 오류), 바깥 루프 헤더의 인라인 `ignore[GATE]` 주석이 내부 루프 라인 finding까지 적용.
- `jev-router` 추가: `node tools/jev-router/dist/src/cli.js route candidates.json [--format json] [--max-active N]`. 고정 순서 `P0 게이트 → Pareto 비지배 → Minimax regret → Pruning-First 상한 → M37 3역할 법정`. `null` 축은 0으로 바꾸지 않고 보존하며, 단일 가중 합산 점수 필드가 있으면 거부한다. 레코드 스키마는 `schemas/decision_ledger.schema.json`.

## slop_gate v1.2.1 — 산문 게이트 (번들)

`slop_gate/`는 한·영 산문용 결정론적 0토큰 게이트다. `python3 slop_gate/slop_gate.py <파일> --mode paper|novel|email|shorts` · `python3 slop_gate/verify_gates.py --before <원문> --after <윤문본>`. v1.2.1 신규 규칙 7개(모두 warn 전용, 자동 수정 없음): `ko_em_dash_density`·`ko_long_sentence_deficit`·`ko_comma_density`·`ko_discourse_opener_tick`·`ko_paper_excess_verb`·`en_slop_phrase`·`en_contrastive_struct`. 근거 앵커 3개(`~에 대해`·`~를 통해` paper 문단 3회+ 밀집만 warn, `ko_ai_sisa` skip_quotes, `ko_trans_double`), `--mode shorts` 초안, `--mode novel` v2(서사 평탄화), 퇴고 1회 상한·의미표지 8종 diff·과잉 편집 30% 가드. 근거 URL·규칙 매핑은 `slop_gate/sources_registry.json`, 요약표는 `references/slop_gate.md`.

## 절대 금지

- 게이트를 끄려고 계약을 지우거나, `except BaseException`으로 좁히거나, 빈 `try/except: pass`를 넣지 않는다.
- 중첩 구분자(HTML/JSON/코드 블록)를 정규식으로 파싱하지 않는다.
- 비밀·개인 경로를 "잠깐만"이라도 하드코딩하지 않는다.
- 게이트와 테스트가 모두 통과하지 않았는데 완료라고 하지 않는다.

## 라이선스·출처

MIT. 채택한 아이디어의 출처와 저작권 고지는 `THIRD_PARTY_NOTICES.md`.
