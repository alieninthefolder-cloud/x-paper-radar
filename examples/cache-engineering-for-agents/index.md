---
title: "Cache Engineering for Agents"
summary: "저자들은 문장 기록은 그대로 두고 KV 캐시(이미 계산해 둔 키·값)만 조절합니다. 오래된 도구 응답의 캐시부터 뺍니다. 그러면 평균 비용이 27.7% 줍니다. 평균 점수는 1.7점 오릅니다. 비교 기준은 길이가 임계값에 닿으면 요약하는 기존 방식입니다. 이 수치는 세 개 언어 모델과 네 개 벤치마크의 평균입니다."
date: "2026-10-20"
draft: true
source_paper: "https://arxiv.org/abs/2610.28577"
source_post: "https://x.com/jiqizhixin/status/2129111529945743591"
---

> Note: Section References (References) was truncated to 8000 characters.

# Cache Engineering for Agents

## 한 줄 요약

저자들은 문장 기록은 그대로 두고 KV 캐시(이미 계산해 둔 키·값)만 조절합니다. 오래된 도구 응답의 캐시부터 뺍니다. 그러면 평균 비용이 27.7% 줍니다. 평균 점수는 1.7점 오릅니다. 비교 기준은 길이가 임계값에 닿으면 요약하는 기존 방식입니다. 이 수치는 세 개 언어 모델과 네 개 벤치마크의 평균입니다.

## 핵심 질문

에이전트의 긴 기록에서, 앞부분 문장을 고치지 않고 실제로 보는 캐시만 줄일 수 있습니까?

## 방법

캐시 엔지니어링(활성 캐시를 직접 바꾸는 방식)은 append, drop, repos 세 연산을 씁니다. append는 새 토큰의 캐시를 뒤에 붙입니다. drop은 고른 캐시를 이후 어텐션(이전 토큰을 얼마나 볼지 정하는 계산)에서 뺍니다. repos는 남은 키의 위치 번호를 RoPE(위치를 회전으로 넣는 방식)로 0부터 다시 매깁니다. 원문 토큰 열은 바뀌지 않습니다. 남은 캐시는 다시 계산하지 않습니다. AKV 서버는 메시지와 연산 기록을 한 요청으로 받습니다. 서버는 확장 기수 트리(같은 앞부분 캐시를 나누어 찾는 구조)로 연산 기록까지 맞춰 재사용합니다. 서버는 세그먼트 배치 어텐션으로 빠진 상태를 한 번의 순방향 계산에서 복원합니다. 기본 정책은 최근 도구 응답 12개의 캐시만 남깁니다.

## 결과

도구 응답을 오래된 것부터 빼는 정책은 평균 비용을 27.7% 줄입니다. 평균 점수는 1.7점 오릅니다. 범위는 세 개 모델과 네 개 벤치마크입니다.

> Across three LLMs and four agent benchmarks, a simple tool-response rolling-drop cache policy reduces average cost by 27.7% and improves average benchmark scores by 1.7 points, compared with conventional threshold-triggered summarization.

절 1

비용 27.7% 감소는 Standard 대비입니다. Text Engineering 대비 감소는 21.9%입니다.

> AKV also reduces inference cost by 27.7% relative to Standard and 21.9% relative to Text Engineering, averaged across all three models and four benchmarks.

절 5.2

처리량이 가장 높은 설정에서 입력 처리량은 Standard의 1.53배입니다. 출력 처리량은 1.18배입니다.

> Input and output throughput are 1.53× and 1.18× those of Standard.

절 5.3

같은 비교에서 평균 요청 지연은 1.36배 짧아집니다. P95 지연은 1.51배 짧아집니다.

> At their respective peak-throughput settings, AKV (C=14) achieves 1.36× and 1.51× speedups in mean and P95 request latency over Standard (C=12), respectively.

절 5.3

repos를 켜면 BCP 통과율이 55%에서 62%로 오릅니다.

> Adding \operatorname{repos} raises BCP’s pass rate from 55% to 62%, allowing exploration beyond the position limit that would otherwise halt execution.

절 5.4

캐시 정책을 재귀적으로 고치면 전문가 설계보다 비용이 7.1% 더 줍니다.

> Recursive self-improvement of cache policies further reduces cost by 7.1% over expert design.

절 Abstract

3회차와 6회차 정책은 Standard 대비 과제당 비용을 15.6%와 17.8% 줄입니다.

> The policies from iterations 3 and 6 reduce per-task cost by 15.6% and 17.8% relative to Standard, respectively.

절 5.4

## 한계

캐시 정책을 더 찾는 일, 이 방식으로 에이전트를 학습하는 일, 선형 어텐션 모델(어텐션을 선형 연산으로 바꾼 모델) 지원은 남은 과제입니다.

> Further exploration of cache engineering strategies, training agents under this scheme, and extending serving support to linear attention models remain future work.

절 6

키를 회전하면 유한 정밀도 때문에 반올림 오차가 생길 수 있습니다. 이 정확성 논증은 재계산과 비트가 같기를 요구하지 않습니다.

> Finite-precision transformations may introduce rounding error; this correctness argument does not require bitwise equivalence to recomputation.

절 A.1.2

도구 응답 캐시를 빼도 추론 쪽 캐시는 남습니다. 추론이 쌓이면 활성 문맥 길이는 계속 늘어납니다.

> The active context therefore continues to grow as reasoning accumulates, but at a substantially slower rate.

절 A.4.2

동시 요청이 많은 Standard 두 측정은 한 시간 구간만 보고합니다. 구간이 끝날 때 끝나지 않은 요청이 남아 있습니다.

> We therefore report these two runs over a fixed one-hour window, with some requests still unfinished at the cutoff.

절 A.1.4

## X 글 주장 vs 논문

- 주장: An agent cache policy cuts average cost by 27.7% while improving benchmark scores by 1.7 percentage points over conventional threshold-triggered summarization, across three language models and four agent benchmarks.
- 판정: supported
- 설명: 게시글의 27.7%와 1.7은 논문이 적은 평균과 같습니다. 1절은 세 개 LLM과 네 개 벤치마크에서 평균 비용 27.7% 감소와 평균 점수 1.7점 상승을 적습니다. 비교 기준은 임계값에서 요약하는 기존 방식입니다. 5.2절의 표 1은 점수를 통과율(%)로 적습니다. 그래서 1.7점은 1.7퍼센트포인트입니다. 같은 절은 27.7%가 Standard 대비라고 적습니다. 표의 일부 칸에서는 점수가 내려갑니다. 1.7점은 그 칸들의 평균입니다. References 절은 8000자로 잘렸습니다. 잘린 참고문헌은 이 판단에 쓰지 않았습니다.
- 인용 (절 1): Across three LLMs and four agent benchmarks, a simple tool-response rolling-drop cache policy reduces average cost by 27.7% and improves average benchmark scores by 1.7 points, compared with conventional threshold-triggered summarization.

## 검증 결과

| 항목 | 절 | 결과 | 유사도 | 판정 근거 |
| --- | --- | --- | --- | --- |
| result 0 | 1 | PASS | 1.000 | exact |
| result 1 | 5.2 | PASS | 1.000 | exact |
| result 2 | 5.3 | PASS | 1.000 | exact |
| result 3 | 5.3 | PASS | 1.000 | exact |
| result 4 | 5.4 | PASS | 1.000 | exact |
| result 5 | Abstract | PASS | 1.000 | exact |
| result 6 | 5.4 | PASS | 1.000 | exact |
| limitation 0 | 6 | PASS | 1.000 | exact |
| limitation 1 | A.1.2 | PASS | 1.000 | exact |
| limitation 2 | A.4.2 | PASS | 1.000 | exact |
| limitation 3 | A.1.4 | PASS | 1.000 | exact |
| post_check 0 | 1 | PASS | 1.000 | exact |
