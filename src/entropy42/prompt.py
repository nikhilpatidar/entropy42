"""The prompt assembly used by every comprehension experiment.

This module is the single source of truth for how a representation is presented to a model.
The benchmarks and every experiment import it, so a token count reported by the SDK is the
same count that the research protocol measured.

The template is intentionally fixed. Changing it changes every historical measurement, so it
is versioned here rather than inlined in the campaign code.
"""

from __future__ import annotations

PROMPT_TEMPLATE = """You are given a dataset in a specific textual format.

<data>
{payload}
</data>
{legend_note}
Answer this question using only the data above.

Question: {question}

Reply with reasoning (brief) and then a final line in exactly this form:
ANSWER: <value>
"""


def assemble_prompt(payload: str, legend: str, question: str) -> str:
    """Render the E3 comprehension prompt around ``payload`` and its optional ``legend``."""
    legend_note = ""
    if legend:
        legend_note = f"\nFormat explanation: {legend}\n"
    return PROMPT_TEMPLATE.format(payload=payload, legend_note=legend_note, question=question)
