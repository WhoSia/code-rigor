# code-rigor — CS 기초 게이트 한국어 요약

> 이 파일은 `SKILL.md`의 한국어 요약입니다. 규범 원문은 `SKILL.md`(영어)이며, 게이트 규칙은 `gates/code_rigor.py`가 단일 진실입니다.

## 무엇인가

"바이브 코딩"을 막는 **결정론적 0토큰 게이트**. 컴퓨터과학 8기둥(자료구조·알고리즘 / 관계 이론·SQL / Hoare 계약·형식기법 / 모듈성·설계 / 컴파일러·파싱 / 분산 일관성 / 계산·정보 이론 / 보안·신뢰성)을 7개 실행 검사로 바꿔, 줄 번호·1줄 수정 지시·근거 원전을 함께 출력한다.

## 5단계 루프

1. **계약 먼저** — docstring(사전·사후조건·불변식·최악 복잡도) + 타입 힌트 + `assert`/`raise`. *(Hoare 1969 · Meyer 1992)*
2. **구조 선택** — 쓰기 전에 자료구조와 비용(dict/set, 힙, 정렬+투포인터, 인덱스)을 말로 적는다. *(Dijkstra 1959 · Codd 1970)*
3. **작은 슬라이스 하나** — 정보 은닉 경계로 함수 분해. *(Parnas 1972)*
4. **게이트 실행 → 최상단 finding 수정 → 재실행.**
   ```bash
   python3 gates/code_rigor.py check <경로>          # 요약 + NEXT 한 줄
   python3 gates/code_rigor.py check <경로> --brief  # 상위 5건만
   python3 gates/code_rigor.py check <경로> --format json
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

임계값은 `--config thresholds.json`으로 조정한다(추가: `constant_loop_max`, 기본 64). 디렉토리 모드는 `.py .sql .js .jsx .mjs .cjs .ts .tsx .mts .cts .go .rs .java .kt .rb .c .h .cpp .hpp .cs .sh`를 검사한다.

## v0.2.0 요약

- 실전 버그 수리: `.mjs/.cjs/.mts/.cts` 기본 검사, 한 줄 루프 `for (...) { ... }` 중괄호 깊이 누수 수정, 상수 그리드·`O(V+E)` 인접 순회 오탐 제거(진짜 `O(n²)`는 그대로 오류), 바깥 루프 헤더의 인라인 `ignore[GATE]` 주석이 내부 루프 라인 finding까지 적용.
- `jev-router` 추가: `node tools/jev-router/dist/src/cli.js route candidates.json [--format json] [--max-active N]`. 고정 순서 `P0 게이트 → Pareto 비지배 → Minimax regret → Pruning-First 상한 → M37 3역할 법정`. `null` 축은 0으로 바꾸지 않고 보존하며, 단일 가중 합산 점수 필드가 있으면 거부한다. 레코드 스키마는 `schemas/decision_ledger.schema.json`.

## 절대 금지

- 게이트를 끄려고 계약을 지우거나, `except BaseException`으로 좁히거나, 빈 `try/except: pass`를 넣지 않는다.
- 중첩 구분자(HTML/JSON/코드 블록)를 정규식으로 파싱하지 않는다.
- 비밀·개인 경로를 "잠깐만"이라도 하드코딩하지 않는다.
- 게이트와 테스트가 모두 통과하지 않았는데 완료라고 하지 않는다.

## 라이선스·출처

MIT. 채택한 아이디어의 출처와 저작권 고지는 `THIRD_PARTY_NOTICES.md`.
