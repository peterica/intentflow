"""
Template Rendering Module (B4)

Renders reply templates with variable substitution.
Supports:
- {{now_hm}}: Current time (HH:MM)
- {{now_date}}: Current date (YYYY-MM-DD)
- {{variable}}: Custom variables

Author: IntentFlow Dev Team
Date: 2025-10-26
"""

import re
from datetime import datetime
from typing import Dict, Optional


def render_template(template: str, variables: Optional[Dict[str, str]] = None) -> str:
    """
    Render template string by replacing variables with actual values.

    Supports built-in variables:
    - {{now_hm}}: Current time in HH:MM format
    - {{now_date}}: Current date in YYYY-MM-DD format

    Custom variables can be provided via the variables parameter.

    Args:
        template: Template string with {{variable}} placeholders
                 Example: "지금 시각은 {{now_hm}}입니다"
        variables: Optional dictionary of custom variables
                  Example: {"user_name": "홍길동"}

    Returns:
        Rendered string with variables replaced
        Example: "지금 시각은 14:30입니다"

    Raises:
        ValueError: If template is None or empty

    Examples:
        >>> render_template("현재 시간: {{now_hm}}")
        '현재 시간: 14:30'

        >>> render_template("안녕하세요 {{name}}님", {"name": "홍길동"})
        '안녕하세요 홍길동님'

        >>> render_template("오늘은 {{now_date}}입니다")
        '오늘은 2025-10-26입니다'
    """
    if template is None or template == "":
        raise ValueError("Template cannot be None or empty")

    # Define built-in variables
    now = datetime.now()
    default_vars = {
        'now_hm': now.strftime('%H:%M'),
        'now_date': now.strftime('%Y-%m-%d')
    }

    # Merge with custom variables (custom variables override defaults if conflict)
    all_vars = {**default_vars, **(variables or {})}

    # Replace {{variable}} patterns
    def replace_var(match):
        var_name = match.group(1)
        if var_name in all_vars:
            return str(all_vars[var_name])
        else:
            # Keep undefined variables as-is (don't replace)
            return match.group(0)

    # Pattern: {{word_characters}}
    rendered = re.sub(r'\{\{(\w+)\}\}', replace_var, template)

    return rendered


def render_template_strict(template: str, variables: Optional[Dict[str, str]] = None) -> str:
    """
    Render template with strict mode - raises error for undefined variables.

    Args:
        template: Template string
        variables: Optional custom variables

    Returns:
        Rendered string

    Raises:
        ValueError: If template is None/empty or contains undefined variables
    """
    if template is None or template == "":
        raise ValueError("Template cannot be None or empty")

    now = datetime.now()
    default_vars = {
        'now_hm': now.strftime('%H:%M'),
        'now_date': now.strftime('%Y-%m-%d')
    }

    all_vars = {**default_vars, **(variables or {})}

    # Check for undefined variables first
    pattern = r'\{\{(\w+)\}\}'
    found_vars = re.findall(pattern, template)
    undefined_vars = [v for v in found_vars if v not in all_vars]

    if undefined_vars:
        raise ValueError(f"Undefined variables in template: {', '.join(undefined_vars)}")

    # Replace all variables
    def replace_var(match):
        var_name = match.group(1)
        return str(all_vars[var_name])

    rendered = re.sub(pattern, replace_var, template)

    return rendered


# Convenience alias
render = render_template
