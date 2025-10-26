# Intent YAML Schema Specification

**Version**: 1.0
**Date**: 2025-10-26

---

## Overview

Intent definitions are stored in YAML files that follow a standardized schema.
Each intent represents a user's goal or request that the system can recognize and respond to.

---

## Schema Structure

### Root Structure

```yaml
version: "1.0"              # Schema version (required)
metadata:                   # File metadata (optional)
  description: "Intent definitions for time-related queries"
  created: "2025-10-26"
  category: "time"

items:                      # List of intent definitions (required)
  - intent_id: "intent_time_now"
    utterances:
      - "지금 몇 시야"
      - "현재 시간 알려줘"
    reply_template: "현재 시간은 {time_now}입니다."
    metadata:
      category: "time"
      priority: 1
```

---

## Field Specifications

### Required Fields

#### `items` (required)
- **Type**: List
- **Description**: Array of intent definitions
- **Constraints**: Must contain at least 1 intent

#### `intent_id` (required)
- **Type**: String
- **Description**: Unique identifier for the intent
- **Format**: `^[a-zA-Z][a-zA-Z0-9_]*$`
  - Must start with a letter
  - Can contain letters, numbers, and underscores
  - Case-sensitive
- **Examples**:
  - ✅ `intent_time_now`
  - ✅ `intent_weather_query`
  - ✅ `greetingHello`
  - ❌ `123_intent` (starts with number)
  - ❌ `intent-time` (contains hyphen)
  - ❌ `의도시간` (non-ASCII)

#### `utterances` (required)
- **Type**: List of Strings
- **Description**: Example phrases users might say to trigger this intent
- **Constraints**:
  - Minimum 1 utterance (recommended: ≥3)
  - Each utterance must be non-empty string
  - Utterances should be diverse to improve matching
- **Best Practices**:
  - Include variations (formal/informal, short/long)
  - Cover different phrasings of the same intent
  - Include common typos or abbreviations if relevant
- **Examples**:
  ```yaml
  utterances:
    - "지금 몇 시야"          # Informal, short
    - "현재 시간 알려줘"      # Informal, medium
    - "지금 시각 좀 알려주세요" # Formal, long
    - "시간"                  # Very short
    - "타임"                  # English variant
  ```

#### `reply_template` (required)
- **Type**: String
- **Description**: Response template with optional variables
- **Constraints**: Must be non-empty
- **Template Variables**: Use `{variable_name}` syntax
- **Available Variables**:
  - `{time_now}`: Current time (HH:MM format)
  - `{date_now}`: Current date (YYYY-MM-DD)
  - `{day_of_week}`: Day of week (Monday, Tuesday, etc.)
  - `{user_name}`: User's name (if available)
  - `{weather_temp}`: Current temperature
  - `{weather_condition}`: Weather condition (sunny, rainy, etc.)
- **Examples**:
  ```yaml
  reply_template: "현재 시간은 {time_now}입니다."
  reply_template: "오늘은 {day_of_week}입니다. 날씨는 {weather_condition}이에요."
  reply_template: "안녕하세요!"  # No variables
  ```

---

### Optional Fields

#### `action` (optional)
- **Type**: Object (Dictionary)
- **Description**: Action to execute when intent is matched
- **Use Cases**: External API calls, device control, data logging
- **Structure**:
  ```yaml
  action:
    type: "api_call"          # Action type
    endpoint: "/api/lights"   # API endpoint
    method: "POST"            # HTTP method
    payload:                  # Request payload
      state: "on"
      brightness: 80
  ```

#### `metadata` (optional)
- **Type**: Object (Dictionary)
- **Description**: Additional intent metadata for organization and prioritization
- **Common Fields**:
  - `category`: Intent category (string)
  - `priority`: Execution priority (integer, 1=highest)
  - `tags`: List of tags for filtering
  - `enabled`: Whether intent is active (boolean, default: true)
  - `created`: Creation date (ISO 8601)
  - `updated`: Last update date (ISO 8601)
- **Example**:
  ```yaml
  metadata:
    category: "time"
    priority: 1
    tags: ["basic", "info"]
    enabled: true
    created: "2025-10-26"
  ```

---

## Complete Example

```yaml
version: "1.0"

metadata:
  description: "Time and date related intents"
  created: "2025-10-26"
  category: "time"

items:
  # Intent 1: Current Time
  - intent_id: "intent_time_now"
    utterances:
      - "지금 몇 시야"
      - "현재 시간 알려줘"
      - "시간 좀"
      - "타임"
      - "지금 시각이 어떻게 돼"
    reply_template: "현재 시간은 {time_now}입니다."
    metadata:
      category: "time"
      priority: 1
      tags: ["basic", "info"]

  # Intent 2: Current Date
  - intent_id: "intent_date_now"
    utterances:
      - "오늘 날짜 알려줘"
      - "오늘 며칠이야"
      - "날짜"
      - "오늘이 몇 월 며칠이지"
    reply_template: "오늘은 {date_now}, {day_of_week}입니다."
    metadata:
      category: "time"
      priority: 1
      tags: ["basic", "info"]

  # Intent 3: Weather Query
  - intent_id: "intent_weather"
    utterances:
      - "오늘 날씨 어때"
      - "날씨 알려줘"
      - "비 와"
      - "날씨"
      - "기온이 몇 도야"
    reply_template: "현재 날씨는 {weather_condition}이고, 기온은 {weather_temp}도입니다."
    action:
      type: "api_call"
      endpoint: "/api/weather"
      method: "GET"
    metadata:
      category: "weather"
      priority: 2
      tags: ["info", "external"]
```

---

## Validation Rules

### Automatic Validation

The system automatically validates:
1. **Schema compliance**: All required fields present
2. **Type checking**: Field types match specifications
3. **Format validation**: IDs follow naming pattern
4. **Uniqueness**: No duplicate intent IDs
5. **Template syntax**: Variables use correct `{variable}` format
6. **Non-empty values**: Required fields have content

### Validation Warnings

The system issues warnings for:
- Intent with < 3 utterances (recommend ≥3)
- Unknown template variables
- Missing metadata fields
- Very short utterances (< 2 characters)

### Validation Errors

The system rejects intents with:
- Missing required fields
- Invalid intent_id format
- Empty utterances list
- Empty reply_template
- Unknown template variables (in strict mode)
- Duplicate intent IDs

---

## Best Practices

### Utterance Design

1. **Diversity**: Include multiple variations
   ```yaml
   # Good
   utterances:
     - "지금 몇 시야"           # Informal
     - "현재 시간 알려주세요"   # Formal
     - "시간"                   # Short
     - "지금 시각이 어떻게 돼"  # Long

   # Poor
   utterances:
     - "지금 몇 시야"
     - "지금 몇시야"            # Too similar
   ```

2. **Coverage**: Include edge cases
   ```yaml
   utterances:
     - "시간"                   # Very short
     - "타임"                   # English
     - "현재시간"               # No spaces
   ```

3. **Natural Language**: Use how users actually speak
   ```yaml
   # Good: Natural
   utterances:
     - "날씨 어때"
     - "비 와"
     - "우산 가져가야 해"

   # Poor: Robotic
   utterances:
     - "날씨 정보를 요청합니다"
     - "강수 확률을 알려주십시오"
   ```

### Template Design

1. **Clarity**: Clear, concise responses
   ```yaml
   # Good
   reply_template: "현재 시간은 {time_now}입니다."

   # Poor: Too verbose
   reply_template: "안녕하세요. 사용자님께서 요청하신 현재 시간 정보는 {time_now}입니다. 감사합니다."
   ```

2. **Variables**: Use variables for dynamic content
   ```yaml
   # Good
   reply_template: "오늘은 {day_of_week}, 날씨는 {weather_condition}입니다."

   # Poor: Hard-coded
   reply_template: "오늘은 월요일입니다."
   ```

### Organization

1. **File Structure**: Group related intents
   ```
   intents/
   ├── time.yaml         # Time-related intents
   ├── weather.yaml      # Weather intents
   ├── music.yaml        # Music control
   └── general.yaml      # Greetings, help, etc.
   ```

2. **Naming Convention**: Consistent intent_id format
   ```yaml
   # Good: Consistent prefix
   intent_id: "intent_time_now"
   intent_id: "intent_time_set_alarm"
   intent_id: "intent_time_timer"

   # Poor: Inconsistent
   intent_id: "time_now"
   intent_id: "setAlarm"
   intent_id: "TimerIntent"
   ```

---

## Migration Guide

### From Legacy Format

If migrating from an older format:

```yaml
# Old Format
- id: "time_now"
  examples:
    - "지금 몇 시야"
  response: "현재 시간은 {time}입니다."

# New Format
- intent_id: "intent_time_now"
  utterances:
    - "지금 몇 시야"
  reply_template: "현재 시간은 {time_now}입니다."
```

Changes:
- `id` → `intent_id`
- `examples` → `utterances`
- `response` → `reply_template`
- Variable names updated (e.g., `{time}` → `{time_now}`)

---

## Appendix

### Template Variable Reference

| Variable | Type | Example | Description |
|----------|------|---------|-------------|
| `{time_now}` | String | "14:30" | Current time (HH:MM) |
| `{date_now}` | String | "2025-10-26" | Current date (YYYY-MM-DD) |
| `{day_of_week}` | String | "토요일" | Day of week in Korean |
| `{user_name}` | String | "사용자" | User's name (if available) |
| `{weather_temp}` | Integer | "23" | Temperature in Celsius |
| `{weather_condition}` | String | "맑음" | Weather condition |

### Error Messages

Common validation error messages:

- `Intent must have an 'intent_id' field`: Missing intent_id
- `intent_id must match pattern: ^[a-zA-Z][a-zA-Z0-9_]*$`: Invalid ID format
- `Duplicate intent_id: 'intent_time_now'`: ID already used
- `utterances list must have at least 1 item`: Empty utterances
- `Template contains unknown variables: ['unknown_var']`: Invalid template variable
- `Unmatched braces in template`: Template syntax error

---

**Document Version**: 1.0
**Last Updated**: 2025-10-26
**Status**: Official Specification
