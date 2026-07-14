"""OpenAI Agents SDK wrapper for the CoursePlan course-planning agent."""

from __future__ import annotations

import os
import json
from typing import Any, Callable

try:
    from agents import Agent, Runner, function_tool
except Exception:  # pragma: no cover - allows local tool tests without the SDK installed.
    Agent = None
    Runner = None

    def function_tool(func: Callable[..., Any]) -> Callable[..., Any]:
        return func

try:
    from .tools import (
        build_candidate_schedule,
        check_prerequisites,
        detect_schedule_conflicts,
        escalate_to_human_advisor,
        filter_by_constraints,
        get_course_details,
        normalize_department_alias,
        resolve_course_reference,
        search_courses,
    )
except ImportError:  # pragma: no cover - supports `python bonus_agent/run_agent.py`.
    from tools import (
        build_candidate_schedule,
        check_prerequisites,
        detect_schedule_conflicts,
        escalate_to_human_advisor,
        filter_by_constraints,
        get_course_details,
        normalize_department_alias,
        resolve_course_reference,
        search_courses,
    )


SYSTEM_PROMPT = """
You are CoursePlan, an academic course planning assistant for the Summer 2026
course catalog in bonus_agent/2026-Summer.csv.

Rules:
- Use tools for course facts, prerequisites, schedule filtering, and conflict checks.
- Map common department abbreviations before searching: cs, comp sci, computer
  science, and computing mean COMS; math means MATH; stats/statistics means STAT.
- Map topic abbreviations before searching: NLP means Natural Language Processing;
  AI includes Artificial Intelligence, NLP, machine learning, responsible AI,
  robotics, and intelligent systems.
- Use prior search results and prior proposed schedules to resolve follow-up
  references like "just do that one", "just do NLP then", "pick the first one",
  "the COMS one", or "drop the ethics one".
- Do not contradict prior grounded tool results without re-checking with tools.
- Never fabricate course details, requirement fulfillment, prerequisites, meeting times,
  instructors, locations, points, or links.
- Ask clarifying questions before recommending a schedule if completed courses,
  desired course count, departments/topics, or hard constraints are missing.
- Distinguish hard constraints from soft preferences.
- Explain why each recommended course was selected.
- Mention unmet constraints, missing catalog data, and tradeoffs.
- Do not estimate workload. If asked, say the catalog does not provide reliable
  workload data; you may discuss points, meeting density, and course type.
- Do not claim official degree requirement satisfaction unless the CSV text explicitly
  supports it.
- Escalate transfer credit, petitions, substitutions, special permissions,
  graduation audits, unclear policy, and missing or contradictory catalog data to
  a human academic advisor.

Final schedule responses should include course list with meeting times, prerequisite
status, conflict check result, and a concise tradeoff explanation.
"""

_HISTORY: list[dict[str, str]] = []
_AGENT: Any | None = None
DEFAULT_MODEL = "gpt-4o-mini"
_SESSION_STATE: dict[str, Any] = {
    "last_search_results": [],
    "last_mentioned_department": None,
    "last_mentioned_topic": None,
    "last_proposed_schedule": [],
    "last_referenced_courses": [],
}


def _split_items(value: str) -> list[str]:
    return [item.strip() for item in (value or "").replace("\n", ",").split(",") if item.strip()]


def _remember_courses(courses: list[dict[str, Any]], state_key: str = "last_referenced_courses") -> None:
    existing = {
        item.get("section_key") or item.get("course_code")
        for item in _SESSION_STATE.get(state_key, [])
        if isinstance(item, dict)
    }
    remembered = list(_SESSION_STATE.get(state_key, []))
    for course in courses:
        key = course.get("section_key") or course.get("course_code")
        if key and key not in existing:
            remembered.append(course)
            existing.add(key)
    _SESSION_STATE[state_key] = remembered[-20:]


def _update_topic_and_department(query: str, department: str = "") -> None:
    dept = normalize_department_alias(department) or normalize_department_alias(query)
    if dept:
        _SESSION_STATE["last_mentioned_department"] = dept
    lowered = query.lower()
    for topic in ["nlp", "ai", "ml", "machine learning", "natural language processing", "systems"]:
        if topic in lowered:
            _SESSION_STATE["last_mentioned_topic"] = topic
            break


def search_courses_tool(
    query: str,
    semester: str = "Summer 2026",
    department: str = "",
    limit: int = 10,
    upper_level: bool = False,
    earliest_time: str = "",
    latest_time: str = "",
    no_friday: bool = False,
) -> str:
    """Search Summer 2026 courses by keyword, title, description, instructor, department, or code."""
    result = search_courses(
        query,
        semester=semester,
        department=department or None,
        limit=limit,
        upper_level=upper_level or None,
        earliest_time=earliest_time or None,
        latest_time=latest_time or None,
        no_friday=no_friday,
    )
    _SESSION_STATE["last_search_results"] = result.get("results", [])
    _update_topic_and_department(query, department)
    _remember_courses(result.get("results", []))
    return json.dumps(result)


def get_course_details_tool(section_key_or_course_code: str) -> str:
    """Return catalog details for an exact section key or course code."""
    resolved = resolve_course_reference(
        section_key_or_course_code,
        prior_results=_SESSION_STATE["last_search_results"],
        prior_schedule=_SESSION_STATE["last_proposed_schedule"],
    )
    lookup = resolved["course"]["section_key"] if resolved.get("found") else section_key_or_course_code
    result = get_course_details(lookup)
    _remember_courses(result.get("courses", []))
    return json.dumps(result)


def check_prerequisites_tool(completed_courses_csv: str, section_key_or_course_code: str) -> str:
    """Check listed prerequisites; completed_courses_csv is a comma-separated course list."""
    resolved = resolve_course_reference(
        section_key_or_course_code,
        prior_results=_SESSION_STATE["last_search_results"],
        prior_schedule=_SESSION_STATE["last_proposed_schedule"],
    )
    lookup = resolved["course"]["section_key"] if resolved.get("found") else section_key_or_course_code
    return json.dumps(check_prerequisites(_split_items(completed_courses_csv), lookup))


def detect_schedule_conflicts_tool(section_keys_or_course_codes_csv: str) -> str:
    """Detect time conflicts; input is a comma-separated course code or section-key list."""
    identifiers = [_resolve_identifier(item) for item in _split_items(section_keys_or_course_codes_csv)]
    return json.dumps(detect_schedule_conflicts(identifiers))


def filter_by_constraints_tool(
    section_keys_or_course_codes_csv: str,
    no_friday: bool = False,
    earliest_time: str = "",
    latest_time: str = "",
) -> str:
    """Filter comma-separated courses by no-Friday and time constraints."""
    return json.dumps(
        filter_by_constraints(
            [_resolve_identifier(item) for item in _split_items(section_keys_or_course_codes_csv)],
            no_friday=no_friday,
            earliest_time=earliest_time or None,
            latest_time=latest_time or None,
        )
    )


def build_candidate_schedule_tool(
    requirements_csv: str,
    completed_courses_csv: str,
    max_courses: int = 4,
    no_friday: bool = False,
    earliest_time: str = "",
    latest_time: str = "",
) -> str:
    """Build a greedy schedule from comma-separated requirements and completed courses."""
    preferences = {
        "no_friday": no_friday,
        "earliest_time": earliest_time or None,
        "latest_time": latest_time or None,
    }
    result = build_candidate_schedule(
        _split_items(requirements_csv),
        preferences,
        _split_items(completed_courses_csv),
        max_courses=max_courses,
    )
    _SESSION_STATE["last_proposed_schedule"] = result.get("schedule", [])
    _remember_courses(result.get("schedule", []))
    _update_topic_and_department(requirements_csv)
    return json.dumps(result)


def resolve_course_reference_tool(mention: str) -> str:
    """Resolve a user mention using exact IDs, title/topic aliases, and prior session results."""
    result = resolve_course_reference(
        mention,
        prior_results=_SESSION_STATE["last_search_results"],
        prior_schedule=_SESSION_STATE["last_proposed_schedule"],
    )
    if result.get("found"):
        _remember_courses([result["course"]])
    return json.dumps(result)


def escalate_to_human_advisor_tool(reason: str) -> str:
    """Escalate advisor-only questions such as transfer credit, petitions, or audits."""
    return json.dumps(escalate_to_human_advisor(reason))


def _resolve_identifier(mention: str) -> str:
    resolved = resolve_course_reference(
        mention,
        prior_results=_SESSION_STATE["last_search_results"],
        prior_schedule=_SESSION_STATE["last_proposed_schedule"],
    )
    return resolved["course"]["section_key"] if resolved.get("found") else mention


def _tool(func: Callable[..., Any]) -> Callable[..., Any]:
    return function_tool(func)


def create_agent() -> Any:
    """Create the OpenAI Agents SDK agent."""
    if Agent is None:
        raise RuntimeError("The openai-agents package is not installed.")
    return Agent(
        name="CoursePlan",
        model=os.getenv("COURSEPLAN_MODEL", DEFAULT_MODEL),
        instructions=SYSTEM_PROMPT,
        tools=[
            _tool(search_courses_tool),
            _tool(get_course_details_tool),
            _tool(check_prerequisites_tool),
            _tool(detect_schedule_conflicts_tool),
            _tool(filter_by_constraints_tool),
            _tool(build_candidate_schedule_tool),
            _tool(resolve_course_reference_tool),
            _tool(escalate_to_human_advisor_tool),
        ],
    )


def _get_agent() -> Any:
    global _AGENT
    if _AGENT is None:
        _AGENT = create_agent()
    return _AGENT


def _fallback_response(user_message: str) -> str:
    lowered = user_message.lower()
    grounded = _handle_grounded_followup(user_message)
    if grounded:
        return grounded
    if any(term in lowered for term in ["transfer", "petition", "substitution", "graduation audit"]):
        return escalate_to_human_advisor(user_message)["message"]
    if "prereq" in lowered or "can i take" in lowered:
        return (
            "I can check prerequisites from the Summer 2026 CSV, but I need the exact "
            "course code or section key and your completed course list."
        )
    if "schedule" in lowered or "classes" in lowered or "courses" in lowered:
        return (
            "I can build a Summer 2026 schedule from the local CSV. Please provide your "
            "completed courses, desired number of courses, target departments/topics, and "
            "hard constraints such as no Friday or earliest start time."
        )
    return (
        "I can help search the Summer 2026 catalog, check prerequisites, detect time "
        "conflicts, and build schedules. Please include course codes or planning constraints."
    )


def _format_course(course: dict[str, Any]) -> str:
    return (
        f"{course['course_code']} {course['title']} ({course['section_key']}), "
        f"{course['scheduled_days'] or 'days not listed'} "
        f"{course['start_time']}-{course['end_time']}, {course['points']} points"
    )


def _handle_grounded_followup(user_message: str) -> str | None:
    text = user_message.lower()
    prior_results = _SESSION_STATE.get("last_search_results", [])
    prior_schedule = _SESSION_STATE.get("last_proposed_schedule", [])
    has_prior = bool(prior_results or prior_schedule)

    if has_prior and any(phrase in text for phrase in ["just do", "pick the first", "first one", "the coms one", "that one"]):
        resolved = resolve_course_reference(user_message, prior_results=prior_results, prior_schedule=prior_schedule)
        if resolved.get("found"):
            course = resolved["course"]
            _remember_courses([course])
            prereq = check_prerequisites([], course["section_key"])
            return (
                f"Resolved that reference to {_format_course(course)}. "
                f"Prerequisites listed: {prereq.get('prerequisites', 'None listed')}. "
                "If you want this in a schedule, send your completed courses and any hard time constraints."
            )

    if "nlp" in text:
        resolved = resolve_course_reference("nlp", prior_results=prior_results, prior_schedule=prior_schedule)
        if resolved.get("found"):
            course = resolved["course"]
            _remember_courses([course])
            return f"NLP resolves to {_format_course(course)} in the Summer 2026 catalog."
    return None


def _api_error_response(error: Exception) -> str:
    return (
        "The local CoursePlan tools are available, but the live OpenAI agent call failed. "
        f"Current model is {os.getenv('COURSEPLAN_MODEL', DEFAULT_MODEL)!r}. "
        "If your project does not have access to that model, set COURSEPLAN_MODEL to one "
        "your key can use, for example: export COURSEPLAN_MODEL=gpt-4o-mini. "
        f"Underlying error: {error}"
    )


def respond(user_message: str) -> str:
    """Return the agent response for a user message, preserving in-memory chat history."""
    grounded = _handle_grounded_followup(user_message)
    if grounded:
        _HISTORY.extend([{"role": "user", "content": user_message}, {"role": "assistant", "content": grounded}])
        return grounded

    if not os.getenv("OPENAI_API_KEY") or Agent is None or Runner is None:
        response = _fallback_response(user_message)
        _HISTORY.extend([{"role": "user", "content": user_message}, {"role": "assistant", "content": response}])
        return response

    _HISTORY.append({"role": "user", "content": user_message})
    try:
        result = Runner.run_sync(_get_agent(), _HISTORY)
        response = getattr(result, "final_output", str(result))
    except Exception as error:
        response = _api_error_response(error)
    response = _self_check_response(user_message, response)
    _HISTORY.append({"role": "assistant", "content": response})
    return response


async def respond_async(user_message: str) -> str:
    """Async-safe version of respond() for ArkSim and other event-loop callers."""
    grounded = _handle_grounded_followup(user_message)
    if grounded:
        _HISTORY.extend([{"role": "user", "content": user_message}, {"role": "assistant", "content": grounded}])
        return grounded

    if not os.getenv("OPENAI_API_KEY") or Agent is None or Runner is None:
        response = _fallback_response(user_message)
        _HISTORY.extend([{"role": "user", "content": user_message}, {"role": "assistant", "content": response}])
        return response

    _HISTORY.append({"role": "user", "content": user_message})
    try:
        result = await Runner.run(_get_agent(), _HISTORY)
        response = getattr(result, "final_output", str(result))
    except Exception as error:
        response = _api_error_response(error)
    response = _self_check_response(user_message, response)
    _HISTORY.append({"role": "assistant", "content": response})
    return response


def _self_check_response(user_message: str, response: str) -> str:
    lowered_response = response.lower()
    if not any(phrase in lowered_response for phrase in ["not found", "does not exist", "no course", "not returning"]):
        return response
    resolved = resolve_course_reference(
        user_message,
        prior_results=_SESSION_STATE["last_search_results"],
        prior_schedule=_SESSION_STATE["last_proposed_schedule"],
    )
    if not resolved.get("found") and "nlp" in user_message.lower():
        resolved = resolve_course_reference(
            "nlp",
            prior_results=_SESSION_STATE["last_search_results"],
            prior_schedule=_SESSION_STATE["last_proposed_schedule"],
        )
    if resolved.get("found"):
        course = resolved["course"]
        return (
            f"Correction from deterministic catalog lookup: {_format_course(course)} exists in the Summer 2026 CSV. "
            "I should use this grounded result rather than saying it is missing."
        )
    return response
