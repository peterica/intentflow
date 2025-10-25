# 의도 설계 가이드

## 의도 정의 구조

### 기본 구조
```yaml
intent_id: unique_identifier
utterances: ["발화 예시 1", "발화 예시 2"]
reply_template: "응답 템플릿"
action:
  name: "액션 이름"
  params_schema: {}
```

### 템플릿 문법
- `{{variable}}`: 동적 변수 치환
- `{{now_hm}}`: 현재 시간 (HH:MM)
- `{{now_date}}`: 현재 날짜

### 액션 스키마
```yaml
action:
  name: "get_time"
  params_schema:
    type: "object"
    properties:
      timezone:
        type: "string"
        default: "Asia/Seoul"
```

## 의도 설계 원칙
1. **명확성**: 각 의도는 명확하고 구분 가능해야 함
2. **다양성**: 다양한 발화 패턴을 포함
3. **일관성**: 응답 템플릿은 일관된 톤 유지
4. **확장성**: 새로운 의도 추가가 용이하도록 설계
