<div align="center">

<img src="../media/banner.svg" alt="OntologyEX는 결제, 환불, 정산 흐름을 의존 서비스 및 외부 공급업체와 소스 코드 라인 단위로 연결합니다." width="100%">

**코드베이스에서 비즈니스가 작동하는 방식을 지도화하세요 — 모든 근거를 정확한 소스 라인으로 인용하고 5단계 검증으로 증명합니다.**

[English](../../README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja-JP.md) · **한국어**

**[Next.js + Stripe 라이브 예제 열기](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html)** ·
**[Saleor 커머스 라이브 예제 열기](https://new1direction.github.io/OntologyEX/docs/examples/saleor.html)** ·
**[문서 홈](../README.md)**

</div>

---

## 왜 단순 `grep`이나 AST 전용 코드 그래프로는 부족할까요?

<img src="../media/before-after.svg" alt="기존 grep / AST 전용 그래프 vs OntologyEX 비즈니스 및 정책 그래프 비교" width="100%">

기존 코드 그래프는 "어떤 파일이 어떤 함수를 호출하는가"만 보여줄 뿐, 실제 운영에서 중요한 질문에는 답하지 못합니다.
- **돈과 고객 여정이 어떻게 흐르는가?** Stripe 웹훅부터 DB 반영, UI 버튼 전환까지 어디서 흐름이 끊길 수 있는가?
- **에이전트의 도구 호출이 비즈니스 정책을 위반하지 않는가?** 건당 환불 한도가 `2,000`에서 `1,000`으로 바뀌었을 때 `PreToolUse` 가드레일이 정책 위반 호출을 사전 차단합니다.
- **소스에 정의되지 않은 빈틈은 무엇인가?** `check_answerable`이 추측성 환각 대신 정확한 라인(`requirements.md:23`)과 함께 `OPEN_QUESTION`을 반환합니다.
- **승인된 아키텍처·컴플라이언스 매핑이 코드 변경으로 낡지 않았는가?** 모든 사람의 승인은 근거 파일의 **SHA-256 워터마크**를 기록하며, 코드가 바뀌는 즉시 `CONFIRMED`에서 `INFERRED`로 자동 강등됩니다.

## 30초 빠른 시작

### 1. 코딩 에이전트에 프롬프트 한 줄 전달 (Claude Code / Cursor / Codex / Windsurf)

> Use https://github.com/New1Direction/OntologyEX to give me an overview of this repository and the business behind it.

대상 애플리케이션을 실행하지 않고 읽기 전용으로 스캔하여 고객, 자금 흐름, 핵심 여정, 장애 지점, 미해결 질문을 단일 오프라인 HTML 페이지로 생성합니다.

### 2. 두 줄로 로컬 Control Room 실행 및 멀티 에이전트 스킬 설치

Python 3.11+ 필요:

```bash
uv tool install git+https://github.com/New1Direction/OntologyEX.git
ontologyex up --repo /path/to/your/repo
ontologyex install --project /path/to/your/repo --hosts all
```

- **`/business` & `/twin`**: 비즈니스 액션이 의존하는 서비스·외부 공급업체 맵 및 장애 파급 시뮬레이션.
- **`/command` & `/digest`**: 근거와 반증 조건을 포함한 우선순위 랭킹 및 주간 드리프트 요약.
- **`/compliance` & `/owners`**: SOC 2, PCI DSS, HIPAA, GDPR 통제 항목의 코드 라인 매핑 및 `CODEOWNERS` 공백 탐지.
- **`/impact`**: 라우트 핸들러 범위까지 정밀하게 좁힌 변경 폭발 반경(Blast Radius) 추적.

### 3. MCP 서버 (19개 도구) & GitHub Action

```bash
ontologyex mcp --control-room http://127.0.0.1:8765 --agent claude --operator "Your Name"
```

Pull Request마다 비즈니스 및 컴플라이언스 변경 영향 리포트를 자동 생성:

```yaml
- uses: New1Direction/OntologyEX@main
  with:
    base-ref: origin/main
    head-ref: HEAD
```

## 5중 교차 검증 (Verified Five Ways)

| 검증 계층 | 검증 내용 |
|---|---|
| **Golden 픽스처** | 고정된 Git 히스토리를 가진 3개 저장소의 19개 출력을 고정하여 의도치 않은 응답 변경을 CI에서 즉시 차단. |
| **Rust ≡ Python 차분 패리티** | 저장소 탐색, 실시간 OTLP 트레이스 수집(Rust **초당 231만 spans**), 3,000개 시드 결정 배치의 동일성 검증. |
| **Lean 4 형식 증명** | **122개 정리**로 상태 롤업, 증거 등급 사다리(G0–G4), 워터마크 강등, 오래된 뷰 거부 규칙을 증명하고 Python과 행 단위로 대조. |
| **Bend 비즈니스 법칙** | Bend 증명기로 핵심 상태 집계 및 결정 불변식을 독립 검증. |
| **Rattle + AnTT 듀얼 커널 검증** | AnTT `judge` + Aeneas/Lean 검증 `proved` 듀얼 커널(무공리, 3,976개 커널 항목), `rattle-gate` 5단계 변이 적대 검증 및 **1,781행 정규형 적합성 대조**([`proofs/rattle/`](../../proofs/rattle/README.md)). |

## 라이선스

[MIT](../../LICENSE) © 2026 New1Direction
