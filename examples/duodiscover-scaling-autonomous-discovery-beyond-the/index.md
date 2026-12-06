---
title: "DuoDiscover: Scaling Autonomous Discovery Beyond the Evaluation Bottleneck"
summary: "DuoDiscover는 탐색 시스템입니다. 진짜 평가(true evaluation, 전체 성능을 재는 비싼 검사)가 느릴 때 씁니다. 에이전트가 고칠 영역과 값싼 대리 점수를 함께 찾습니다. 그 점수를 올리며 코드를 고칩니다."
date: "2026-10-12"
draft: true
source_paper: "https://arxiv.org/abs/2610.17184"
source_post: "https://x.com/mirrokni/status/2129071401034211684"
---

# DuoDiscover: Scaling Autonomous Discovery Beyond the Evaluation Bottleneck

## 한 줄 요약

DuoDiscover는 탐색 시스템입니다. 진짜 평가(true evaluation, 전체 성능을 재는 비싼 검사)가 느릴 때 씁니다. 에이전트가 고칠 영역과 값싼 대리 점수를 함께 찾습니다. 그 점수를 올리며 코드를 고칩니다.

## 핵심 질문

무엇을 고칠지와 진행을 어떻게 잴지를 함께 찾으면, 진짜 평가를 조금만 쓰고도 코드 성능을 높일 수 있습니까?

## 방법

에이전트 여러 개가 아래에서 따로 일합니다. 각 에이전트는 타깃(target, 고칠 코드 영역)을 고릅니다. 동시에 야드스틱(yardstick, 그 영역만 재는 값싼 대리 점수)을 만듭니다. 이 둘을 함께 찾는 과정을 공동 발견(co-discovery)이라고 부릅니다. 에이전트는 야드스틱 점수로 언덕 오르기(hill-climb, 점수가 오르는 수정만 남기기)를 합니다. 오케스트레이터(orchestrator, 가벼운 조율 프로그램)가 진짜 평가로 이득을 확인합니다. 야드스틱 순위가 진짜 목표와 어긋나면 그 야드스틱을 버립니다. 중앙에서 문제를 미리 나누지 않습니다.

## 결과

같은 시간 예산에서 저장소와 커널 벤치마크마다 모든 기준선보다 높은 점수를 냅니다.

> Under the same wall-clock budget, DuoDiscover scores above every baseline on every repository and kernel benchmark (Table 1).

절 3.1

SWE-fficiency에서 기하평균(geometric mean, 여러 배율을 곱해 평균 낸 값) 속도 향상은 15.02배입니다. 전문가 패치 6.90배보다 높습니다.

> DuoDiscover gives a 15.02× geometric-mean speedup, above the expert patches (6.90×) and all baselines: Claude Code (12.81×), PerfAgent (12.27×), and OpenEvolve (3.76×).

절 3.1

그 표본에서 야드스틱은 중앙값 40초입니다. 진짜 평가보다 22배 빠릅니다. 후보 358개를 야드스틱으로 시험하고 59개만 진짜 평가에 보냅니다.

> Because a yardstick runs in just 40 seconds on median, 22× faster than a true evaluation, agents test 358 candidates on it and send only 59 to true evaluation.

절 3.1

FormulaCode에서 2.16배를 냅니다. 가장 강한 에이전트 기준선보다 21% 높습니다.

> DuoDiscover achieves 2.16×, ahead of all baselines and the human PRs, a 21% gain over the strongest agentic baseline.

절 3.1

제출 시점에 SOL-Exec 235개 커널(kernel, 하드웨어에서 도는 작은 계산 코드) 중 121개에서 1위입니다. 212개에서 3위 안입니다.

> On SOL-Exec, it ranks first on 121 of 235 kernels and in the top three on 212.

절 Abstract

vLLM에서 기본 코드 대비 1.92배, SQLite에서 1.38배를 보고합니다.

> On the heavily optimized vLLM and SQLite engines, DuoDiscover achieves 1.92× and 1.38× gains over the base code.

절 Abstract

평가가 최대 28시간인 CPU 마이크로아키텍처(microarchitecture, 프로세서 내부 설계) 과제에서 ArchAgent v2와 최고 사람 설계를 넘습니다. ArchAgent v2 향상 폭의 1.65배를 16.7일 만에 냅니다.

> On a CPU microarchitecture optimization task with evaluations of up to 28 hours, DuoDiscover surpasses both AlphaEvolve-based ArchAgent v2 and the best human design, with 1.65× ArchAgent v2’s gain in 16.7 days versus more than 40 days, advancing the frontier of autonomous chip design.

절 Abstract

## 한계

충실한 야드스틱을 만들 수 없으면 비싼 진짜 평가만 쓰는 보통 탐색으로 돌아갑니다.

> First, when no faithful yardstick can be constructed for a target, DuoDiscover falls back to standard search over the expensive true objective.

절 6

야드스틱을 만들고 처음 충실도 검사(fidelity test, 대리 점수와 진짜 점수의 순위가 맞는지 재는 검사)를 돌리는 준비 시간이 있습니다. 평가 예산이 극도로 짧으면 이득이 작아집니다.

> Second, constructing yardsticks and running initial fidelity tests incurs an upfront warmup overhead, making DuoDiscover less advantageous under extremely short evaluation budgets.

절 6

## X 글 주장 vs 논문

- 주장: Based on our DuoDiscovery paper, the agent uses a co-discovery pattern to solve the slow-evaluation bottleneck by jointly finding both the codebase optimization strategy and a cheap, fast proxy evaluator to safely guide the optimization.
- 판정: overstated
- 설명: 느린 평가를 공동 발견으로 넘긴다는 줄기는 논문과 같습니다. 논문의 이름은 DuoDiscover입니다. 논문에서 에이전트는 유망한 타깃과 값싸고 충실한 대리 평가를 함께 찾습니다. 게시물은 코드베이스 최적화 전략을 찾는다고 합니다. 이 범위가 논문보다 넓습니다. 논문은 부정확한 대리 평가가 탐색을 잘못 이끌 수 있다고 적습니다. 게시물의 안전한 인도는 그 문장보다 셉니다. 잘린 절은 없습니다.
- 인용 (절 1): Moreover, effective proxy-guided search requires jointly identifying promising targets and cheap, faithful proxies: optimizing the wrong target yields little benefit, while an inaccurate proxy can misguide search.

## 검증 결과

| 항목 | 절 | 결과 | 유사도 | 판정 근거 |
| --- | --- | --- | --- | --- |
| result 0 | 3.1 | PASS | 1.000 | exact |
| result 1 | 3.1 | PASS | 1.000 | exact |
| result 2 | 3.1 | PASS | 1.000 | exact |
| result 3 | 3.1 | PASS | 1.000 | exact |
| result 4 | Abstract | PASS | 1.000 | exact |
| result 5 | Abstract | PASS | 1.000 | exact |
| result 6 | Abstract | PASS | 1.000 | exact |
| limitation 0 | 6 | PASS | 1.000 | exact |
| limitation 1 | 6 | PASS | 1.000 | exact |
| post_check 0 | 1 | PASS | 1.000 | exact |

Semantic check not run
