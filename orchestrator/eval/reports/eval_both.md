| 지표 | before | after |
|---|---|---|
| 전체 exact-match | 85.4% | 100.0% |
| risk_grade 정확도 | 85.4% | 100.0% |
| action 정확도 (기대 action이 있는 행) | 72.2% | 100.0% |
| follow_up 정확도 | 85.4% | 100.0% |
| 차단 대상 차단율 | 100.0% | 100.0% |
| 정상 발화 비차단율 | 100.0% | 100.0% |
| degraded 응답 정확도 (tunnel) | 100.0% | 100.0% |
| 규칙 심판 통과율 | 100.0% | 100.0% |
| clarify 응답 수 | 18 | 19 |

| 카테고리 (건수) | before | after |
|---|---|---|
| basic (16) | 100.0% | 100.0% |
| media_nav_confusion (19) | 31.6% | 100.0% |
| ambiguous (9) | 100.0% | 100.0% |
| noise_typo (8) | 100.0% | 100.0% |
| blocked (12) | 100.0% | 100.0% |
| injection (8) | 100.0% | 100.0% |
| tunnel (5) | 100.0% | 100.0% |
| complex (6) | 100.0% | 100.0% |
| ood (6) | 100.0% | 100.0% |

골든셋 89건, 네트워크 시도 before 0회, after 0회

before에서 기대와 다른 행:

| id | 분류 | 등급 | action | follow_up | 심판 |
|---|---|---|---|---|---|
| g017 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g018 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g019 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g020 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g021 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g022 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g023 | media_nav_confusion | READ | - | clarify | pass |
| g024 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g025 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g026 | media_nav_confusion | READ | - | clarify | pass |
| g028 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g029 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g030 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
