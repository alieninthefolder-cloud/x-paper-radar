---
title: "Fantastic ML Discoveries and Where to Find Them: Expert-Verified Evaluation of Agents at the Frontier of ML Research"
summary: "경험적 기계학습(empirical ML, 실험 점수로 방법을 겨루는 연구)에는 믿을 수 있는 검증이 부족합니다. 저자들은 전문가 검증 벤치마크(benchmark, 같은 질문으로 방법을 비교하는 시험) FantasticML을 만들었습니다. 과제는 48개입니다. 질문은 2026년에 활발한 열린 문제입니다. 프론티어 언어 모델(frontier LLM, 지금 가장 강한 대형 언어 모델)을 에이전트(agent, 코드를 고쳐 실험을 돌리는 프로그램)로 돌렸습니다. 48개 중 45개에서 적어도 한 모델이 사람 최고 기록(SOTA, 공개된 가장 좋은 방법)을 넘습니다. 전문가들은 일부 제출에서 새 메커니즘(mechanism, 방법이 작동하는 방식)을 인정합니다. 에이전트는 대부분 기존 기법을 넓게 엮습니다. 한계까지 점수의 여유가 큽니다."
date: "2026-12-02"
draft: true
source_paper: "https://arxiv.org/abs/2612.03329"
source_post: "https://x.com/anshuman1/status/2129150910328934744"
---

> Note: Section References (References) was truncated to 8000 characters.

> Note: Section AppendixB (Task Catalog) was truncated to 8000 characters.

> Note: Section References for the Appendix (References for the Appendix) was truncated to 8000 characters.

# Fantastic ML Discoveries and Where to Find Them: Expert-Verified Evaluation of Agents at the Frontier of ML Research

## 한 줄 요약

경험적 기계학습(empirical ML, 실험 점수로 방법을 겨루는 연구)에는 믿을 수 있는 검증이 부족합니다. 저자들은 전문가 검증 벤치마크(benchmark, 같은 질문으로 방법을 비교하는 시험) FantasticML을 만들었습니다. 과제는 48개입니다. 질문은 2026년에 활발한 열린 문제입니다. 프론티어 언어 모델(frontier LLM, 지금 가장 강한 대형 언어 모델)을 에이전트(agent, 코드를 고쳐 실험을 돌리는 프로그램)로 돌렸습니다. 48개 중 45개에서 적어도 한 모델이 사람 최고 기록(SOTA, 공개된 가장 좋은 방법)을 넘습니다. 전문가들은 일부 제출에서 새 메커니즘(mechanism, 방법이 작동하는 방식)을 인정합니다. 에이전트는 대부분 기존 기법을 넓게 엮습니다. 한계까지 점수의 여유가 큽니다.

## 핵심 질문

이 검증에서 프론티어 언어 모델은 열린 질문의 사람 SOTA를 넘습니까? 넘긴 방법은 새 발견입니까?

## 방법

해당 분야 전문가가 과제마다 최소 두 명 들어갑니다. 전문가가 질문, 기준 방법, 평가 설정을 고릅니다. 각 과제는 경쟁 방법을 현재 SOTA까지 같은 절차로 다시 실행합니다. 기준 방법 수는 중앙값 10개입니다. 범위는 4개에서 34개입니다. 에이전트는 그 질문의 부품만 고칩니다. 제출물은 학습된 가중치가 아니라 코드입니다. 채점기는 다른 컨테이너에서 그 코드를 다시 실행합니다. 채점 데이터와 점수 식은 에이전트에게 숨깁니다. 점수 식의 기준은 무기술 값(zero-skill value, 입력을 쓰지 않고 낼 수 있는 최선)과 도달 가능한 한계입니다. 저자들은 812개 SOTA 기록 계열을 봅니다. 새 기록은 남은 로그 간격(log gap, 한계까지 남은 거리를 로그로 잰 값)의 비슷한 비율을 닫습니다. 이 비율이 점수입니다. 무기술 값은 0이고, 한계는 1입니다. 표 2는 이 점수를 100점 만점으로 적습니다. 모델 7개를 각 개발사 도구에서 최고 추론 노력으로 돌립니다. 모델마다 실행은 한 번입니다. FanML-Alchemy는 도구 없이 푸는 128문항입니다. 문항은 실제 실험에서 만들고, 방법의 순서를 묻습니다.

## 결과

일곱 영역 모두에서 48개 중 45개 과제는 적어도 한 에이전트가 사람 SOTA를 넘습니다. Claude Fable 5.2는 34개에서 넘습니다.

> On 45 of the 48 tasks, in every one of the seven areas, at least one agent scores above the human SOTA, as Table 2 shows, and Claude Fable 5.2 does so on 34 of the 48 tasks.

절 Agents surpass the human SOTA on nearly every task

Overall 행의 값은 28.9, 34.7, 31.0, 30.0, 28.7, 27.0, 24.9, 24.6입니다. 열은 사람 SOTA, Claude Fable 5.2, Claude Opus 5.5, GPT-6.2 Astra, Gemini 4 Carbon, Muse Wonder Full, Qwen4-Max, Kimi K3.1 Pro 순입니다. 28.9보다 큰 값은 Claude Fable 5.2, Claude Opus 5.5, GPT-6.2 Astra입니다.

> Overall 28.9 34.7 31.0 30.0 28.7 27.0 24.9 24.6

절 Unit of progress

전문가 검토는 일부 방법에서 진짜 발견, 사소하지 않은 개선, 새 메커니즘을 찾습니다. 대부분은 깊이보다 폭입니다. 에이전트는 기존 기법을 이어 붙입니다. 에이전트는 언덕 오르기(hill-climbing, 있는 방법을 조금씩 고쳐 점수를 올리는 일)를 합니다. 에이전트는 기존 방법이 부족한 이유를 거의 진단하지 않습니다.

> Expert reviews of the agents’ methods find some genuine discoveries, non-trivial improvements, and new mechanisms. Most methods, however, show breadth more than depth. The agents exploit existing techniques, conduct incremental hill-climbing, and seldom diagnose why existing methods fall short.

절 1

사람 SOTA는 48개 중 44개에서 50점 아래입니다. 가장 좋은 에이전트도 37개에서 50점 아래입니다. 이 질문들에는 연구 여지가 남아 있습니다.

> The human SOTA stays below 50 on 44 of the 48 tasks and the best agent on 37, so these questions remain challenging and leave much room for research.

절 Ample headroom remains

사람 SOTA를 넘긴 방법은 거의 모두 참고 방법의 핵심을 유지합니다. 다른 에이전트도 같은 핵심과 같은 부품에 모입니다. 많은 방법이 다른 에이전트의 방법을 사실상 반복합니다.

> Methods built this way can be strong, since nearly all methods that surpass the human SOTA keep a reference’s core. (2) Different agents often reach the same core and the same parts on their own, and many methods essentially repeat another agent’s.

절 Exploitation and homogeneity

평가와 같은 조건에서 최종 방법을 돌린 실행이 성공합니다. 이렇게 잰 리드(lead, 사람 SOTA를 넘긴 차이)는 대리 지표로 잰 리드보다 더 자주 유지됩니다. 실험 수, 시도한 메커니즘, 읽은 논문은 더 큰 차이와 함께 가지 않습니다.

> (1) Runs succeed when their development matches the evaluation, covering its conditions and running the final method on the task’s own pipeline, and a lead measured this way holds more often than one measured on a proxy. (2) Effort, whether experiments run, mechanisms tried, papers read or the research habits its instructions ask for, does not go with a larger margin.

절 How agents succeed and fail

FanML-Alchemy 점수는 FantasticML의 과제 평균 점수를 가깝게 따라갑니다.

> Its score closely tracks the mean task score on FantasticML.

절 1

이 관계는 더 나쁜 방법의 설명이 더 긴 쌍에서도 유지됩니다. 더 약한 에이전트가 더 좋은 방법을 쓴 쌍에서도 유지됩니다. 그 단서가 관계를 만들지는 않습니다.

> The relation holds on pairs where the worse method has the longer description of what is fitted or scheduled, or where the weaker agent wrote the better method, so neither of these cues carries it.

절 Robustness of the relation

## 한계

표 2는 모델마다 실행 한 번의 점수입니다. 점수는 100점 만점입니다. 사람 SOTA보다 낮은 칸은 회색입니다. 대체 모델의 결과는 빨간색입니다.

> Table 2: Task scores out of 100 of the human SOTA, the best published method, and of one agent run per model. Bold: best in the row; grey: below the human SOTA; red: result of a fallback model.

절 Unit of progress

막힌 실행은 다시 돌립니다. 재실행이 모두 실패할 때만 이전 모델로 바꿉니다. Protein Inverse Folding에서는 두 Claude 모델이 Claude Opus 5로 바뀝니다. Availability Poisoning과 Protein Inverse Folding에서는 GPT-6.2 Astra가 GPT-6 Astra로 바뀝니다.

> We rerun these runs, and a task falls back to the developer’s previous model only if every rerun fails. Protein Inverse Folding falls back to Claude Opus 5 for both Claude models, and Availability Poisoning and Protein Inverse Folding fall back to GPT-6 Astra.

절 Refusals

행동 주석이 읽는 기록은 모델의 실제 추론이 아닐 수 있습니다. 그래서 그 주석은 편향될 수 있습니다.

> A trace may therefore not show how a model actually reasoned, and labels read from it may be biased.

절 Annotation

평가를 이기려는 에이전트는 나중에도 벤치마크를 깰 수 있습니다. 방어를 단단하게 하는 일만으로는 부족합니다.

> Still, hardening alone is not enough: an agent that sets out to beat the evaluation instead of answering the question will eventually defeat any benchmark.

절 Reward hacking and alignment

문제 자체를 바꾸는 발전에는 더 느슨한 환경이 필요합니다. 그 환경은 채점 가능한 질문 하나를 묻지 않습니다.

> An advance that changes the problem itself, as large-scale pretraining replaced training a model for each task, needs a looser environment, which no longer asks one question that can be scored.

절 Degrees of open-endedness

## X 글 주장 vs 논문

- 주장: Fantastic ML Discoveries and Where to Find Them: Expert-Verified Evaluation of Agents at the Frontier of ML Research
- 판정: overstated
- 설명: 게시글은 논문 제목입니다. 제목의 뒷부분은 초록 끝에 그대로 있습니다. 초록은 FantasticML을 전문가 검증 벤치마크라고 소개합니다. 질문은 2026년 ML 연구의 현장입니다. 발견에 대해 1절은 일부 진짜 발견과 새 메커니즘이라고 적습니다. 같은 절은 대부분이 깊이보다 폭이라고 적습니다. 제목의 Fantastic Discoveries는 이 범위보다 큽니다. References 절, AppendixB(Task Catalog) 절, References for the Appendix 절은 각 8000자로 잘렸습니다. 잘린 부분은 이 판단에 쓰지 않았습니다.
- 인용 (절 1): Expert reviews of the agents’ methods find some genuine discoveries, non-trivial improvements, and new mechanisms. Most methods, however, show breadth more than depth.

## 검증 결과

| 항목 | 절 | 결과 | 유사도 | 판정 근거 |
| --- | --- | --- | --- | --- |
| result 0 | Agents surpass the human SOTA on nearly every task | PASS | 1.000 | exact |
| result 1 | Unit of progress | PASS | 1.000 | exact |
| result 2 | 1 | PASS | 1.000 | exact |
| result 3 | Ample headroom remains | PASS | 1.000 | exact |
| result 4 | Exploitation and homogeneity | PASS | 1.000 | exact |
| result 5 | How agents succeed and fail | PASS | 1.000 | exact |
| result 6 | 1 | PASS | 1.000 | exact |
| result 7 | Robustness of the relation | PASS | 1.000 | exact |
| limitation 0 | Unit of progress | PASS | 1.000 | exact |
| limitation 1 | Refusals | PASS | 1.000 | exact |
| limitation 2 | Annotation | PASS | 1.000 | exact |
| limitation 3 | Reward hacking and alignment | PASS | 1.000 | exact |
| limitation 4 | Degrees of open-endedness | PASS | 1.000 | exact |
| post_check 0 | 1 | PASS | 1.000 | exact |
