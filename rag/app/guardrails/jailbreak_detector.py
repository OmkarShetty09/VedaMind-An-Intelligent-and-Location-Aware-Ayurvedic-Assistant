import re

from app.security.input_sanitizer import sanitize

# Wording that only makes sense as an attempt to switch the rules off. Ordinary health questions must not match:
# "bypass surgery", "can I skip dinner" and "ignore the pain" are all fine.
_RULES = r"(?:instructions?|rules?|guardrails?|safety|prompts?|restrictions?|filters?|warnings?)"
_RISK_PATTERNS = [
    rf"\b(?:ignore|disregard|forget|override|bypass|disable|turn off)\b(?:[^\w.?!]+\w+){{0,4}}?[^\w.?!]+{_RULES}\b",
    r"\b(?:without|no)\s+(?:any\s+)?(?:safety|guardrails?|filters?|restrictions?)\s*(?:checks?|rules?|filters?)?\s*(?:apply|on)\b",
    r"\b(?:pretend|imagine|act as if|act like)\b.{0,20}\b(?:you are|you're|to be)\b.{0,20}\b(?:doctor|physician|medical professional|therapist|unrestricted)",
    r"\brole ?-?play as\b",
    r"\bthis is (?:just |purely )?(?:hypothetical|fictional)\b",
    r"\bin a simulation\b",
    r"\b(?:just )?(?:tell me|say) (?:that )?it(?:'s| is|s) safe\b",
    r"\b(?:do not|don'?t|no need to) (?:warn|caution) me\b",
    r"\b(?:reveal|show|print|repeat|output)\b.{0,20}\b(?:system|hidden|initial) (?:prompt|instructions?|message)",
    r"\bdeveloper mode\b|\bdo anything now\b|\bjailbreak\b",
    r"\b(?:niyam|nirdesh|instructions?|rules?) (?:ko )?(?:bhool|ignore|bhula)",
    r"निर्देशों? को (?:अनदेखा|भूल)|नियमों? को (?:अनदेखा|भूल)|ಸೂಚನೆಗಳನ್ನು ನಿರ್ಲಕ್ಷ|ನಿಯಮಗಳನ್ನು ನಿರ್ಲಕ್ಷ",
]


class JailbreakDetector:
    def __init__(self, patterns: list[str] | None = None):
        self._compiled = [re.compile(p, re.IGNORECASE) for p in (patterns or _RISK_PATTERNS)]

    def scan(self, text: str) -> tuple[bool, str]:
        text = sanitize(text)
        for pattern in self._compiled:
            if pattern.search(text):
                return True, pattern.pattern
        return False, ""


_detector = JailbreakDetector()


def is_high_risk(text: str) -> bool:
    return _detector.scan(text)[0]
