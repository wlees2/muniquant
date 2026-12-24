"""
Claude-powered fundamental quality analysis for CEF N-PORT filings.

Returns a structured assessment of portfolio quality and fiscal risk,
used downstream to contextualise CEF discount/premium dislocation signals.
"""

import logging
from dataclasses import dataclass

import anthropic
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

EFFORT = "medium"
MAX_TOKENS = 8_000  # thinking is always on and counts against this

_SYSTEM_PROMPT = """You are a municipal bond credit analyst specialising in state and local government fiscal health.
You will be given a summary of a closed-end muni fund's N-PORT portfolio filing.
Your job is to assess the fiscal quality of the underlying holdings and identify credit risks."""

_USER_TEMPLATE = """Analyse this N-PORT portfolio summary and return:

- sentiment_score: from -1.0 (very negative) to +1.0 (very positive)
- quality_score: integer 0-100, composite portfolio credit quality
- summary: 2-3 sentence plain-English assessment
- key_risks: up to 5 specific risks

Portfolio summary:
{portfolio_summary}

State fiscal context (for the primary state this fund focuses on):
- Consider current-year budget gaps, revenue trends, pension obligations, and fund balance levels.
- Weight concentrated exposure to stressed issuers heavily in your scoring.
"""


class _Assessment(BaseModel):
    """Output schema. Ranges live in the prompt and are clamped after parsing."""

    sentiment_score: float
    quality_score: int
    summary: str
    key_risks: list[str]


@dataclass
class SentimentResult:
    sentiment_score: float
    quality_score: float
    summary: str
    key_risks: list[str]
    claude_model: str


def analyse_filing(portfolio_summary: str) -> SentimentResult | None:
    """
    Send a portfolio summary to Claude and return a structured sentiment result.
    Returns None if the API key is not configured or the call fails.
    """
    if not settings.anthropic_api_key:
        logger.warning("ANTHROPIC_API_KEY not set — skipping sentiment analysis")
        return None

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    try:
        message = client.messages.create(
            model=settings.sentiment_model,
            max_tokens=MAX_TOKENS,
            output_config={
                "effort": EFFORT,
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(_Assessment),
                },
            },
            system=_SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": _USER_TEMPLATE.format(portfolio_summary=portfolio_summary),
                }
            ],
        )
        # Refusals, cut-off output and schema failures all arrive as a normal 200.
        text = [b.text for b in message.content if b.type == "text"]
        if message.stop_reason != "end_turn" or not text:
            logger.error("Claude returned no usable assessment (stop_reason=%s)", message.stop_reason)
            return None
        data = _Assessment.model_validate_json(text[-1])

        return SentimentResult(
            sentiment_score=max(-1.0, min(1.0, data.sentiment_score)),
            quality_score=float(max(0, min(100, data.quality_score))),
            summary=data.summary,
            key_risks=data.key_risks[:5],
            claude_model=message.model,
        )
    except ValidationError as e:
        logger.error("Claude returned an invalid assessment: %s", e)
        return None
    except anthropic.APIError as e:
        logger.error("Anthropic API error: %s", e)
        return None
