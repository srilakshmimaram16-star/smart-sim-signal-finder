"""RAG-grounded multilingual AI assistant with honest local FAQ fallback."""

from __future__ import annotations

from typing import Any

from providers.llm_provider import LLMError, build_llm_provider
from services.geolocation import normalize_language, normalize_operator
from services.i18n_data import FAQ_TEXT
from services.operator_plans import get_operator_plans, load_official_sources

LANG_NAMES = {"en": "English", "te": "Telugu (తెలుగు)", "hi": "Hindi (हिन्दी)"}


def _detect_operator_in_text(text: str, default_operator: str | None) -> str | None:
    low = text.lower()
    for token, canonical in (
        ("jio", "Jio"),
        ("airtel", "Airtel"),
        ("vodafone", "Vi"),
        ("bsnl", "BSNL"),
    ):
        if token in low:
            return canonical
    # Word-boundary-safe check for "vi"
    words = [w.strip(".,?!;:'\"()[]{}") for w in low.split()]
    if "vi" in words:
        return "Vi"
    return normalize_operator(default_operator)


def _build_sources(operator: str | None, plans_payload: dict[str, Any]) -> list[dict[str, str]]:
    all_ops = load_official_sources().get("operators", {})
    sources: list[dict[str, str]] = []
    targets = [operator] if operator and operator in all_ops else list(all_ops.keys())
    for op in targets:
        info = all_ops[op]
        sources.append(
            {
                "label": f"{op} Official Prepaid Plans",
                "url": info["prepaid_plans_url"],
                "last_verified": "Verify on official site",
            }
        )
    for plan in plans_payload.get("plans", [])[:6]:
        if plan.get("last_verified_at"):
            sources.append(
                {
                    "label": f"{plan['operator']} — {plan['plan_name']} ({plan['verification_status']})",
                    "url": plan["source_url"],
                    "last_verified": plan["last_verified_at"],
                }
            )
    return sources


def _local_faq_reply(
    message: str,
    lang: str,
    operator: str | None,
    coverage_context: dict[str, Any] | None,
    nav_context: dict[str, Any] | None,
    plans_payload: dict[str, Any],
) -> str:
    t = FAQ_TEXT[lang]
    low = message.lower()

    # 1. Navigation direction / next instruction questions
    if any(
        k in low
        for k in ("direction", "next instruction", "am i walking", "off route", "where am i", "దిశ", "తదుపరి", "दिशा", "अगला")
    ):
        if nav_context and nav_context.get("active"):
            instr = nav_context.get("next_instruction") or "Continue following the map."
            rem_m = nav_context.get("remaining_distance_m")
            off_route = nav_context.get("off_route")
            parts = [f"{instr}"]
            if rem_m is not None:
                parts.append(f"Remaining distance: {round(float(rem_m))} m.")
            if off_route:
                parts.append("Warning: You appear to be moving away from the route.")
            parts.append("Remember: GPS arrival does not guarantee live cellular service.")
            return " ".join(parts)
        return (
            "No active walking navigation is running right now. Select a coverage candidate and tap "
            "'Start Navigation' to track your direction."
        )

    # 2. Coverage / where should I walk questions
    if any(k in low for k in ("no signal", "where should i walk", "coverage", "tower", "సిగ్నల్", "ఎక్కడికి", "कहाँ", "सिग्नल")):
        candidates = (coverage_context or {}).get("candidates") or []
        if candidates:
            top = candidates[0]
            landmark = f" near {top['landmark']}" if top.get("landmark") else ""
            demo_warn = " [DEMO POINT — NOT REAL]" if top.get("is_demo") else ""
            return (
                f"Top current candidate for {top.get('operator', operator or 'your SIM')}{demo_warn}: "
                f"{top.get('confidence_label', top.get('coverage_type'))}{landmark}, "
                f"{round(float(top.get('straight_line_distance_m', 0)))} m straight-line ({top.get('direction', '')}). "
                f"Source: {top.get('source', 'unknown')}. "
                f"Limitation: {top.get('limitations', 'Check live signal upon arrival.')}\n\n"
                f"{t['browser_limit']}"
            )
        return f"{t['no_coverage']}\n\n{t['troubleshoot']}"

    # 3. Plans / recharge / validity / price questions
    if any(k in low for k in ("plan", "recharge", "price", "validity", "data", "prepaid", "postpaid", "ప్లాన్", "రీఛార్జ్", "प्लान", "रिचार्ज", "कीमत")):
        verified_plans = [
            p
            for p in plans_payload.get("plans", [])
            if p.get("price_inr") is not None and not p.get("is_stale")
        ]
        if verified_plans:
            lines = [f"Verified stored plans for {operator or 'operators'}:"]
            for p in verified_plans[:5]:
                lines.append(
                    f"- {p['operator']} {p['plan_name']} ({p['circle']}, {p['plan_type']}): "
                    f"₹{p['price_inr']} / {p.get('validity_days', '?')} days "
                    f"(verified {p.get('last_verified_at', 'unknown')})"
                )
            lines.append("Please confirm your telecom circle and current price on the official link below.")
            return "\n".join(lines)
        return t["plan_disclaimer"]

    # 4. Browser / live SIM limitations
    if any(k in low for k in ("signal detected", "live sim", "browser", "android", "gps")):
        return t["browser_limit"]

    # 5. How to use
    if any(k in low for k in ("how to use", "help", "guide", "ఎలా", "कैसे")):
        return t["how_to_use"]

    # 6. SIM activation / troubleshooting
    if any(k in low for k in ("sim", "activation", "roaming", "volte", "5g", "4g", "call", "sms")):
        return t["troubleshoot"]

    return f"{t['greeting']}\n\n{t['how_to_use']}"


def handle_chat(
    app_config,
    message: str,
    language: str = "en",
    selected_operator: str | None = None,
    circle: str | None = None,
    coverage_context: dict[str, Any] | None = None,
    nav_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Answer user query with RAG context, LLM if configured, else honest FAQ fallback."""
    lang = normalize_language(language)
    detected_op = _detect_operator_in_text(message, selected_operator)
    stale_days = int(app_config.get("PLAN_STALE_DAYS", 14))
    plans_payload = get_operator_plans(operator=detected_op, circle=circle, stale_days=stale_days)
    sources = _build_sources(detected_op, plans_payload)

    # Compact verified context sent to LLM (NEVER invent data!)
    verified_plan_lines = []
    for p in plans_payload.get("plans", [])[:8]:
        verified_plan_lines.append(
            f"{p['operator']} | {p['plan_type']} | {p['circle']} | {p['plan_name']} | "
            f"price_inr={p['price_inr']} | validity_days={p['validity_days']} | "
            f"daily_data_gb={p['daily_data_gb']} | status={p['verification_status']} | "
            f"last_verified={p['last_verified_at']} | url={p['source_url']}"
        )

    cov_candidates = (coverage_context or {}).get("candidates") or []
    cov_lines = []
    for c in cov_candidates[:5]:
        cov_lines.append(
            f"{c.get('operator')} | type={c.get('coverage_type')} | is_demo={c.get('is_demo')} | "
            f"straight_m={c.get('straight_line_distance_m')} | dir={c.get('direction')} | "
            f"source={c.get('source')} | date={c.get('recorded_at')} | landmark={c.get('landmark')}"
        )

    system_prompt = (
        f"You are the Smart SIM Signal Finder assistant for India (Jio, Airtel, Vi, BSNL).\n"
        f"Respond strictly in {LANG_NAMES[lang]}.\n"
        f"SAFETY & HONESTY RULES:\n"
        f"- NEVER invent recharge prices, plan benefits, validity, coverage points, destinations, routes, or signal readings.\n"
        f"- Distinguish 'Predicted coverage', 'Previously measured coverage', 'Tower reference only', and 'Live signal detected'.\n"
        f"- A browser cannot read live cellular signal; GPS/Wi-Fi does NOT prove cellular service.\n"
        f"- If plan prices are null or stale or needs_verification, say current prices cannot be verified and ask the user for telecom circle and prepaid/postpaid status, pointing them to the official URL.\n"
        f"- If no coverage candidates are provided below, say no verified coverage data is available.\n"
        f"- Keep answers concise, clear, and easy for beginners to listen to aloud.\n\n"
        f"VERIFIED OPERATOR PLAN RECORDS:\n"
        f"{chr(10).join(verified_plan_lines) or 'None loaded'}\n\n"
        f"CURRENT SEARCH COVERAGE CANDIDATES:\n"
        f"{chr(10).join(cov_lines) or 'No candidates found'}\n\n"
        f"CURRENT NAVIGATION STATE:\n"
        f"{nav_context if nav_context else 'No active navigation'}\n"
    )

    llm = build_llm_provider(app_config)
    fallback_used = False
    llm_notice = None

    try:
        reply_text = llm.generate(system_prompt=system_prompt, user_message=message)
    except LLMError as exc:
        fallback_used = True
        llm_notice = str(exc)
        reply_text = _local_faq_reply(
            message=message,
            lang=lang,
            operator=detected_op,
            coverage_context=coverage_context,
            nav_context=nav_context,
            plans_payload=plans_payload,
        )

    return {
        "reply": reply_text,
        "language": lang,
        "operator_context": detected_op,
        "provider": llm.name if not fallback_used else "local_faq_fallback",
        "fallback_used": fallback_used,
        "notice": FAQ_TEXT[lang]["fallback_note"] if fallback_used else llm_notice,
        "sources": sources,
        "authoritative_warning": (
            "AI responses are informational only and separate from authoritative coverage, routing, and native SIM status."
        ),
    }
