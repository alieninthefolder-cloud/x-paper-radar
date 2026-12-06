---
title: "Fantastic ML Discoveries and Where to Find Them: Expert-Verified Evaluation of Agents at the Frontier of ML Research"
summary: "FantasticML은 전문가 검증 벤치마크(성능을 재는 시험)입니다. 48개 과제 중 45개에서 적어도 하나의 최신 언어 모델이 사람 최고 방법을 이겼습니다. 다만 그 방법은 깊이보다 폭이 큽니다. 모든 과제 위에는 아직 여유가 남아 있습니다."
date: "2026-12-02"
draft: true
source_paper: "https://arxiv.org/abs/2612.03329"
source_post: "https://x.com/anshuman1/status/2129150910328934744"
---

# Fantastic ML Discoveries and Where to Find Them: Expert-Verified Evaluation of Agents at the Frontier of ML Research

## 한 줄 요약

FantasticML은 전문가 검증 벤치마크(성능을 재는 시험)입니다. 48개 과제 중 45개에서 적어도 하나의 최신 언어 모델이 사람 최고 방법을 이겼습니다. 다만 그 방법은 깊이보다 폭이 큽니다. 모든 과제 위에는 아직 여유가 남아 있습니다.

## 핵심 질문

엄격히 검증한 환경에서 언어 모델 에이전트(코드를 짜 실험을 수행하는 프로그램)는 2026년 기계학습의 핵심 문제를 사람 최고 방법보다 잘 푸는가?

## 방법

여러 분야 연구자가 FantasticML 과제 48개를 만들었습니다. 과제마다 그 분야 전문가 두 명 이상이 만들고 검토합니다. 각 과제는 같은 질문의 경쟁 방법을 같은 조건에서 다시 실행합니다. 이로써 현재 최고 수준(SOTA, 그 질문에서 사람이 낸 가장 좋은 방법)을 다시 세웁니다. 평가는 일반화(개발 때 못 본 데이터에서도 이득이 남음)를 확인합니다. 전이(모델이나 데이터가 바뀌어도 이득이 남음)도 확인합니다. 규모가 커져도 이득이 유지되는지도 확인합니다. 채점 데이터는 제출 코드와 분리된 컨테이너에만 둡니다. 모든 과제를 공격 시험했습니다. 당시 가장 강한 모델의 공격이 통하지 않을 때까지 고쳤습니다. 점수 규칙은 수백 개 벤치마크의 최고 기록 역사를 따릅니다. 점수는 분야가 실제로 나아간 한 걸음을 나타냅니다. 언어 모델 7개를 코딩 에이전트로 평가했습니다. 추론 노력은 각 모델의 가장 높은 설정입니다. FanML-Alchemy는 가벼운 질문-답 데이터입니다. 에이전트 실행 없이 성능을 예측하는 데 씁니다.

## 결과

48개 과제 중 45개에서 적어도 한 모델이 사람의 최고 방법을 이겼습니다.

> Our results show that on 45 out of 48 tasks, at least one model outperforms the best human method.

절 1

분야 전문가가 에이전트 방법을 검토했습니다. 일부 진짜 발견, 사소하지 않은 개선, 새 메커니즘(작동 원리)이 나왔습니다.

> Expert reviews of the agents’ methods find some genuine discoveries, non-trivial improvements, and new mechanisms.

절 1

일곱 모델에서 이 점수는, 폴백 모델(대신 쓰는 모델)이 필요 없는 46개 과제의 평균 점수와 상관(같이 움직이는 정도) 0.92를 보입니다. 정확 순열 검정의 p값(우연으로 이 상관 이상이 나오는 비율)은 0.0006입니다.

> Across the seven models, it correlates at 0.92 with the mean task score over the 46 tasks that need no fallback model, with an exact permutation p of 0.0006, as Figure 16 shows.

절 Results

## 한계

대부분 방법은 깊이보다 폭을 보입니다. 에이전트는 기존 기법을 활용합니다. 기존 방법이 부족한 이유는 거의 진단하지 않습니다.

> Most methods, however, show breadth more than depth, exploiting existing techniques without diagnosing why existing methods fall short.

절 Abstract

모든 과제에서 이 방법들 위로 아직 큰 여유가 남아 있습니다.

> All tasks still leave ample headroom above these methods, and we will maintain FantasticML as an open, living benchmark that tracks progress on each research question.

절 Abstract

서로 다른 에이전트도 같은 설계로 자주 모입니다.

> Different agents also often converge on the same designs.

절 1

## X 글 주장 vs 논문

No checkable claim in the post.

- 주장: 게시물은 논문 제목을 그대로 보여 줄 뿐, 검증할 주장이 없습니다.
- 판정: no_claim

## 검증 결과

| 항목 | 절 | 결과 | 유사도 | 판정 근거 |
| --- | --- | --- | --- | --- |
| result 0 | 1 Introduction | PASS | 1.000 | exact |
| result 1 | 1 Introduction | PASS | 1.000 | exact |
| result 2 | Results | PASS | 1.000 | exact ambiguous_label |
| limitation 0 | Abstract | PASS | 1.000 | exact |
| limitation 1 | Abstract | PASS | 1.000 | exact |
| limitation 2 | 1 Introduction | PASS | 1.000 | exact |
| post_check 0 |  | PASS | - | no_claim |

| 항목 | support | author_limitation |
| --- | --- | --- |
| result 0 | supports | - |
| result 1 | supports | - |
| result 2 | supports | - |
| limitation 0 | supports | true |
| limitation 1 | supports | true |
| limitation 2 | supports | true |
| post_check 0 | n/a | - |
