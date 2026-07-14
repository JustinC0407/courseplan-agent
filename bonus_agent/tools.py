"""CSV-backed tools for the Summer 2026 CoursePlan agent.

The helpers in this module intentionally do deterministic interpretation before
the LLM sees results. That keeps department aliases, topic shorthands, course
references, and hard schedule constraints grounded in the local CSV catalog.
"""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("2026-Summer.csv")
SEMESTER = "Summer 2026"

DAY_NAMES = {
    "M": "Monday",
    "T": "Tuesday",
    "W": "Wednesday",
    "R": "Thursday",
    "F": "Friday",
    "S": "Saturday",
    "U": "Sunday",
}

DEPARTMENT_ALIASES = {
    "cs": "COMS",
    "comp sci": "COMS",
    "compsci": "COMS",
    "computer science": "COMS",
    "computing": "COMS",
    "coms": "COMS",
    "math": "MATH",
    "mathematics": "MATH",
    "maths": "MATH",
    "stats": "STAT",
    "statistics": "STAT",
    "stat": "STAT",
    "ee": "ELEN",
    "electrical engineering": "ELEN",
    "elen": "ELEN",
}

TOPIC_ALIASES = {
    "ai": [
        "artificial intelligence",
        "natural language processing",
        "machine learning",
        "ethical and responsible ai",
        "robotics",
        "intelligent systems",
    ],
    "artificial intelligence": [
        "artificial intelligence",
        "natural language processing",
        "machine learning",
        "ethical and responsible ai",
        "robotics",
        "intelligent systems",
    ],
    "nlp": ["natural language processing"],
    "natural language processing": ["natural language processing"],
    "ml": ["machine learning", "statistical learning"],
    "machine learning": ["machine learning", "statistical learning"],
    "systems": ["operating systems", "distributed systems", "computer systems", "systems"],
}

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "class",
    "classes",
    "course",
    "courses",
    "do",
    "for",
    "give",
    "i",
    "in",
    "level",
    "list",
    "me",
    "of",
    "one",
    "show",
    "summer",
    "take",
    "the",
    "then",
    "to",
    "upper",
    "want",
    "with",
}

COURSE_CODE_RE = re.compile(r"\b[A-Z]{2,5}\s?[A-Z]{0,2}\d{4}\b")
COURSE_NUMBER_RE = re.compile(r"([A-Z]{0,2})(\d{4})")


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", _clean(value).lower())


def _tokens(value: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9]+", _normalize_text(value)) if token not in STOPWORDS]


def _parse_time(value: str) -> int | None:
    value = _clean(value).lower().replace(" ", "")
    if not value:
        return None
    if re.fullmatch(r"\d{1,2}", value):
        hour = int(value)
        if 1 <= hour <= 7:
            hour += 12
        return hour * 60
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(am|pm)", value)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or "0")
    meridiem = match.group(3)
    if meridiem == "am":
        if hour == 12:
            hour = 0
    elif hour != 12:
        hour += 12
    return hour * 60 + minute


def _format_minutes(value: int | None) -> str | None:
    if value is None:
        return None
    hour, minute = divmod(value, 60)
    meridiem = "am" if hour < 12 else "pm"
    display_hour = hour % 12 or 12
    return f"{display_hour}:{minute:02d}{meridiem}"


def _format_days(days: str) -> list[str]:
    return [DAY_NAMES.get(day, day) for day in _clean(days)]


def _course_tokens(value: str) -> set[str]:
    tokens = set()
    for match in COURSE_CODE_RE.findall(value.upper()):
        compact = match.replace(" ", "")
        tokens.add(compact)
        tokens.add(match)
    return tokens


def normalize_department_alias(text: str | None) -> str | None:
    """Map common department names and abbreviations to CSV department codes."""
    normalized = _normalize_text(text or "")
    if not normalized:
        return None
    compact = normalized.replace(" ", "")
    for alias, code in DEPARTMENT_ALIASES.items():
        if normalized == alias or compact == alias.replace(" ", ""):
            return code
    for alias, code in sorted(DEPARTMENT_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            return code
    upper = _clean(text).upper()
    catalog_departments = {course["department_code"] for course in load_catalog()}
    return upper if upper in catalog_departments else None


def expand_topic_aliases(text: str | None) -> list[str]:
    """Expand user topic shorthand into phrases found in title/description text."""
    normalized = _normalize_text(text or "")
    expansions: list[str] = []
    for alias, phrases in TOPIC_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            expansions.extend(phrases)
    if not expansions:
        significant = " ".join(_tokens(normalized))
        if significant:
            expansions.append(significant)
    deduped = []
    for phrase in expansions:
        if phrase not in deduped:
            deduped.append(phrase)
    return deduped


def extract_course_number(course_or_identifier: dict[str, Any] | str) -> int | None:
    """Extract the 4-digit Columbia-style course number."""
    if isinstance(course_or_identifier, dict):
        candidates = [course_or_identifier.get("course_code", ""), course_or_identifier.get("section_key", "")]
    else:
        candidates = [course_or_identifier]
    for candidate in candidates:
        match = COURSE_NUMBER_RE.search(_clean(candidate).upper())
        if match:
            return int(match.group(2))
    return None


def is_upper_level(course_or_identifier: dict[str, Any] | str) -> bool:
    """Treat 3000-level and above as upper-level."""
    number = extract_course_number(course_or_identifier)
    return number is not None and number >= 3000


def parse_time_constraints(text: str | None) -> dict[str, str | None]:
    """Normalize common user time phrases into hard earliest/latest constraints."""
    normalized = _normalize_text(text or "")
    result: dict[str, str | None] = {"earliest_time": None, "latest_time": None}
    if not normalized:
        return result

    if "morning only" in normalized or "only morning" in normalized:
        result["latest_time"] = "12:00pm"
    if any(phrase in normalized for phrase in ["no evening", "avoid evening", "not evening", "nothing after 5"]):
        result["latest_time"] = "5:00pm"
    elif "evening classes" in normalized or "evening class" in normalized:
        result["earliest_time"] = "5:00pm"

    earliest_patterns = [
        r"(?:after|past|not before|no earlier than|nothing before)\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
    ]
    latest_patterns = [
        r"(?:by|ending before|end before|nothing after|not after|no later than)\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
        r"(?<!not )(?<!nothing )\bbefore\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
    ]

    for pattern in earliest_patterns:
        match = re.search(pattern, normalized)
        if match:
            minutes = _parse_time(match.group(1))
            result["earliest_time"] = _format_minutes(minutes)
            break
    for pattern in latest_patterns:
        match = re.search(pattern, normalized)
        if match:
            minutes = _parse_time(match.group(1))
            result["latest_time"] = _format_minutes(minutes)
            break
    return result


def _normalize_row(row: dict[str, str]) -> dict[str, Any]:
    start_minutes = _parse_time(row.get("scheduled_time_start", ""))
    end_minutes = _parse_time(row.get("scheduled_time_end", ""))
    course_code = _clean(row.get("course_code") or row.get("3course_code")).upper()
    title = _clean(row.get("course_title"))
    subtitle = _clean(row.get("course_subtitle"))
    description = _clean(row.get("course_descr"))
    title_text = " ".join([title, subtitle]).lower()
    description_text = description.lower()
    return {
        "semester": SEMESTER,
        "course_code": course_code,
        "course_title": title,
        "title": title,
        "course_descr": description,
        "course_subtitle": subtitle,
        "instructor": _clean(row.get("instructor")),
        "scheduled_time_start": _clean(row.get("scheduled_time_start")),
        "scheduled_time_end": _clean(row.get("scheduled_time_end")),
        "scheduled_days": _clean(row.get("scheduled_days")),
        "days": _format_days(row.get("scheduled_days", "")),
        "start_minutes": start_minutes,
        "end_minutes": end_minutes,
        "call_number": _clean(row.get("call_number")),
        "campus": _clean(row.get("campus")),
        "class_id": _clean(row.get("class_id")),
        "department": _clean(row.get("department")),
        "department_code": _clean(row.get("department_code")).upper(),
        "link": _clean(row.get("link")),
        "location": _clean(row.get("location")),
        "method_of_instruction": _clean(row.get("method_of_instruction")),
        "open_to": _clean(row.get("open_to")),
        "points": _clean(row.get("points")),
        "prerequisites": _clean(row.get("prerequisites")),
        "section_key": _clean(row.get("section_key")),
        "type": _clean(row.get("type")),
        "course_number": extract_course_number(course_code),
        "title_text": title_text,
        "description_text": description_text,
        "title_tokens": set(_tokens(title_text)),
        "description_tokens": set(_tokens(description_text)),
        "search_text": " ".join(
            [
                course_code,
                title,
                subtitle,
                description,
                _clean(row.get("department")),
                _clean(row.get("department_code")).upper(),
                _clean(row.get("instructor")),
                _clean(row.get("open_to")),
                _clean(row.get("type")),
            ]
        ).lower(),
    }


@lru_cache(maxsize=1)
def load_catalog() -> list[dict[str, Any]]:
    """Load and normalize the Summer 2026 CSV catalog."""
    with CATALOG_PATH.open(newline="", encoding="utf-8-sig") as handle:
        return [_normalize_row(row) for row in csv.DictReader(handle)]


def _public_course(course: dict[str, Any], include_description: bool = False) -> dict[str, Any]:
    result = {
        "semester": course["semester"],
        "course_code": course["course_code"],
        "title": course["course_title"],
        "section_key": course["section_key"],
        "department": course["department"],
        "department_code": course["department_code"],
        "instructor": course["instructor"] or "Not listed",
        "days": course["days"],
        "scheduled_days": course["scheduled_days"],
        "start_time": course["scheduled_time_start"] or "Not listed",
        "end_time": course["scheduled_time_end"] or "Not listed",
        "location": course["location"] or "Not listed",
        "method_of_instruction": course["method_of_instruction"] or "Not listed",
        "open_to": course["open_to"] or "Not listed",
        "points": course["points"] or "Not listed",
        "type": course["type"] or "Not listed",
        "prerequisites": course["prerequisites"] or "None listed",
        "call_number": course["call_number"] or "Not listed",
        "link": course["link"],
        "upper_level": is_upper_level(course),
    }
    if include_description:
        result["description"] = course["course_descr"] or "No description listed"
        result["subtitle"] = course["course_subtitle"] or ""
    return result


def _find_courses(identifier: str) -> list[dict[str, Any]]:
    needle = _clean(identifier).upper()
    compact = needle.replace(" ", "")
    if not needle:
        return []
    matches = []
    for course in load_catalog():
        if course["section_key"].upper() == needle:
            return [course]
        if course["course_code"].upper() == needle:
            matches.append(course)
        elif course["course_code"].replace(" ", "").upper() == compact:
            matches.append(course)
    return matches


def _pick_course(identifier: str) -> dict[str, Any] | None:
    matches = _find_courses(identifier)
    return matches[0] if matches else None


def _course_key(course: dict[str, Any]) -> str:
    return course["section_key"] or course["course_code"]


def _course_from_public(course: dict[str, Any]) -> dict[str, Any] | None:
    return _pick_course(course.get("section_key") or course.get("course_code") or "")


def resolve_course_reference(
    mention: str,
    prior_results: list[dict[str, Any]] | None = None,
    prior_schedule: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve vague user mentions against exact IDs, titles, aliases, and prior context."""
    text = _normalize_text(mention)
    direct = _find_courses(mention)
    if direct:
        return {"found": True, "course": _public_course(direct[0], include_description=True), "source": "exact"}

    prior_courses = []
    for item in prior_results or []:
        course = _course_from_public(item) if isinstance(item, dict) else None
        if course:
            prior_courses.append(course)
    for item in prior_schedule or []:
        course = _course_from_public(item) if isinstance(item, dict) else None
        if course and _course_key(course) not in {_course_key(existing) for existing in prior_courses}:
            prior_courses.append(course)

    ordinal_match = re.search(r"\b(first|second|third|fourth|1st|2nd|3rd|4th)\b", text)
    ordinals = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3}
    if ordinal_match and prior_courses:
        index = ordinals[ordinal_match.group(1)]
        if index < len(prior_courses):
            return {"found": True, "course": _public_course(prior_courses[index], include_description=True), "source": "prior_ordinal"}

    dept = normalize_department_alias(text)
    if dept and prior_courses:
        dept_matches = [course for course in prior_courses if course["department_code"] == dept]
        if dept_matches:
            return {"found": True, "course": _public_course(dept_matches[0], include_description=True), "source": "prior_department"}

    expanded_topics = expand_topic_aliases(text)
    candidates = prior_courses + load_catalog()
    seen = set()
    ranked = []
    for course in candidates:
        key = _course_key(course)
        if key in seen:
            continue
        seen.add(key)
        title = course["title_text"]
        score = 0
        source = ""
        if text and text in title:
            score += 160
            source = "title_substring"
        for topic in expanded_topics:
            if topic in title:
                score += 140
                source = "topic_alias_title"
            elif topic in course["description_text"]:
                score += 35
                source = source or "topic_alias_description"
        if course in prior_courses:
            score += 20
        if score > 0:
            ranked.append((score, course["course_code"], course["course_title"], course, source))

    if ranked:
        ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
        _score, _code, _title, course, source = ranked[0]
        return {"found": True, "course": _public_course(course, include_description=True), "source": source}

    return {"found": False, "message": f"No Summer 2026 course could be resolved from {mention!r}."}


def _requested_upper_level(query: str, upper_level: bool | None) -> bool:
    if upper_level is not None:
        return upper_level
    return bool(re.search(r"\b(upper[- ]?level|advanced|3000|4000|graduate)\b", _normalize_text(query)))


def _phrase_match_score(phrases: list[str], course: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    matched = []
    for phrase in phrases:
        phrase_tokens = set(_tokens(phrase))
        if not phrase_tokens:
            continue
        title_has_phrase = phrase in course["title_text"]
        desc_has_phrase = phrase in course["description_text"]
        title_overlap = len(phrase_tokens & course["title_tokens"])
        desc_overlap = len(phrase_tokens & course["description_tokens"])
        if title_has_phrase:
            score += 80
            matched.append(phrase)
        elif desc_has_phrase:
            score += 45
            matched.append(phrase)
        elif title_overlap:
            score += 18 * title_overlap
            matched.append(phrase)
        elif desc_overlap:
            score += 7 * desc_overlap
            matched.append(phrase)
    return score, matched


def _constraint_violations(
    course: dict[str, Any],
    no_friday: bool = False,
    earliest_time: str | None = None,
    latest_time: str | None = None,
) -> list[str]:
    reasons = []
    earliest = _parse_time(earliest_time or "") if earliest_time else None
    latest = _parse_time(latest_time or "") if latest_time else None
    if no_friday and "F" in course["scheduled_days"]:
        reasons.append("meets on Friday")
    if earliest is not None and course["start_minutes"] is not None and course["start_minutes"] < earliest:
        reasons.append(f"starts before {earliest_time}")
    if latest is not None and course["end_minutes"] is not None and course["end_minutes"] > latest:
        reasons.append(f"ends after {latest_time}")
    return reasons


def _score_course(
    course: dict[str, Any],
    query: str,
    department: str | None,
    expanded_topics: list[str],
    upper_level_requested: bool,
    no_friday: bool,
    earliest_time: str | None,
    latest_time: str | None,
) -> tuple[int, dict[str, Any]]:
    normalized_query = _normalize_text(query)
    query_tokens = set(_tokens(normalized_query))
    score = 0
    reasons = []

    if department and course["department_code"] == department:
        score += 120
        reasons.append(f"department {department}")
    elif department:
        score -= 80

    if normalized_query and normalized_query == course["title_text"]:
        score += 120
        reasons.append("exact title")

    topic_score, matched_topics = _phrase_match_score(expanded_topics, course)
    score += topic_score
    if matched_topics:
        reasons.append(f"topic match: {', '.join(matched_topics[:3])}")

    title_overlap = len(query_tokens & course["title_tokens"])
    desc_overlap = len(query_tokens & course["description_tokens"])
    score += title_overlap * 20 + desc_overlap * 4
    if title_overlap:
        reasons.append("title token overlap")
    if desc_overlap:
        reasons.append("description token overlap")

    if upper_level_requested:
        if is_upper_level(course):
            score += 55
            reasons.append("upper-level")
        else:
            score -= 120

    violations = _constraint_violations(course, no_friday, earliest_time, latest_time)
    if violations:
        score -= 90 * len(violations)
    elif no_friday or earliest_time or latest_time:
        score += 20
        reasons.append("matches time/day constraints")

    if course["scheduled_time_start"] and course["scheduled_time_end"]:
        score += 3

    return score, {"score": score, "match_reasons": reasons, "constraint_violations": violations}


def search_courses(
    query: str,
    semester: str = SEMESTER,
    department: str | None = None,
    limit: int = 10,
    upper_level: bool | None = None,
    earliest_time: str | None = None,
    latest_time: str | None = None,
    no_friday: bool = False,
) -> dict[str, Any]:
    """Search and rank courses by aliases, topics, title/description overlap, and constraints."""
    if semester and _clean(semester).lower() not in {SEMESTER.lower(), "summer", "2026", "summer 2026"}:
        return {"query": query, "semester": SEMESTER, "count": 0, "results": [], "note": "Only Summer 2026 is loaded."}

    time_constraints = parse_time_constraints(query)
    earliest_time = earliest_time or time_constraints["earliest_time"]
    latest_time = latest_time or time_constraints["latest_time"]
    normalized_department = normalize_department_alias(department) or normalize_department_alias(query)
    upper_level_requested = _requested_upper_level(query, upper_level)
    expanded_topics = expand_topic_aliases(query)
    query_tokens = set(_tokens(query))

    ranked = []
    for course in load_catalog():
        score, metadata = _score_course(
            course,
            query,
            normalized_department,
            expanded_topics,
            upper_level_requested,
            no_friday,
            earliest_time,
            latest_time,
        )
        direct_code_match = _clean(query).upper().replace(" ", "") in {
            course["course_code"].replace(" ", "").upper(),
            course["section_key"].upper(),
        }
        has_any_signal = (
            direct_code_match
            or score > 0
            or bool(query_tokens & course["title_tokens"])
            or bool(query_tokens & course["description_tokens"])
            or bool(expanded_topics and metadata["match_reasons"])
        )
        if direct_code_match:
            score += 300
            metadata["match_reasons"].append("exact course code")
            has_any_signal = True
        if normalized_department and course["department_code"] != normalized_department:
            if not metadata["match_reasons"] or score < 45:
                continue
        if upper_level_requested and not is_upper_level(course):
            continue
        if has_any_signal:
            ranked.append((score, course["course_code"], course["course_title"], course, metadata))

    ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
    limited = ranked[: max(1, min(int(limit or 10), 50))]
    results = []
    for score, _code, _title, course, metadata in limited:
        public = _public_course(course)
        public["score"] = score
        public["match_reasons"] = metadata["match_reasons"]
        public["constraint_violations"] = metadata["constraint_violations"]
        results.append(public)

    return {
        "query": query,
        "semester": SEMESTER,
        "department": normalized_department,
        "count": len(results),
        "results": results,
        "expanded_topics": expanded_topics,
        "upper_level_requested": upper_level_requested,
        "constraint_summary": {
            "no_friday": no_friday,
            "earliest_time": earliest_time,
            "latest_time": latest_time,
        },
        "note": "Results are ranked from bonus_agent/2026-Summer.csv only.",
    }


def get_course_details(section_key_or_course_code: str) -> dict[str, Any]:
    """Return catalog details for an exact or resolved course reference."""
    matches = _find_courses(section_key_or_course_code)
    if not matches:
        resolved = resolve_course_reference(section_key_or_course_code)
        if resolved.get("found"):
            return {"found": True, "match_count": 1, "courses": [resolved["course"]], "note": "Resolved from title/topic alias."}
        return {
            "found": False,
            "message": f"No Summer 2026 course found for {section_key_or_course_code!r}.",
        }
    return {
        "found": True,
        "match_count": len(matches),
        "courses": [_public_course(course, include_description=True) for course in matches[:20]],
        "note": "Multiple sections may exist; use section_key for an exact section.",
    }


def check_prerequisites(completed_courses: list[str], section_key_or_course_code: str) -> dict[str, Any]:
    """Conservatively check explicit course-code prerequisites against completed courses."""
    resolved = resolve_course_reference(section_key_or_course_code)
    course = _course_from_public(resolved["course"]) if resolved.get("found") else _pick_course(section_key_or_course_code)
    if not course:
        return {"found": False, "eligible": False, "message": "Course not found in the Summer 2026 catalog."}

    prereq_text = course["prerequisites"]
    if not prereq_text:
        return {
            "found": True,
            "course": course["course_code"],
            "title": course["course_title"],
            "eligible": True,
            "prerequisites": "None listed",
            "missing": [],
            "note": "The catalog lists no prerequisites for this section.",
        }

    required_tokens = _course_tokens(prereq_text)
    completed_tokens = set()
    for completed in completed_courses or []:
        completed_tokens.update(_course_tokens(completed))
        completed_tokens.add(_clean(completed).upper().replace(" ", ""))

    completed_compact = {item.replace(" ", "") for item in completed_tokens}
    missing = sorted(
        token
        for token in required_tokens
        if token.replace(" ", "") not in completed_compact and " " in token
    )
    eligible = bool(required_tokens) and not missing
    ambiguous = not required_tokens

    return {
        "found": True,
        "course": course["course_code"],
        "title": course["course_title"],
        "eligible": eligible if not ambiguous else None,
        "prerequisites": prereq_text,
        "completed_courses": completed_courses or [],
        "missing": missing,
        "note": (
            "Prerequisites are free text in the CSV; only explicit course-code matches are checked. "
            "Ask an advisor or instructor about ambiguous prerequisite prose."
        ),
    }


def _meeting(course: dict[str, Any]) -> dict[str, Any]:
    return {
        "course_code": course["course_code"],
        "section_key": course["section_key"],
        "title": course["course_title"],
        "days": course["days"],
        "scheduled_days": course["scheduled_days"],
        "start_time": course["scheduled_time_start"] or "Not listed",
        "end_time": course["scheduled_time_end"] or "Not listed",
        "start_minutes": course["start_minutes"],
        "end_minutes": course["end_minutes"],
    }


def detect_schedule_conflicts(section_keys_or_course_codes: list[str]) -> dict[str, Any]:
    """Detect overlapping meeting times on shared days."""
    selected = []
    missing = []
    for identifier in section_keys_or_course_codes or []:
        resolved = resolve_course_reference(identifier)
        course = _course_from_public(resolved["course"]) if resolved.get("found") else None
        if course:
            selected.append(course)
        else:
            missing.append(identifier)

    conflicts = []
    unchecked = []
    for i, first in enumerate(selected):
        if first["start_minutes"] is None or first["end_minutes"] is None or not first["scheduled_days"]:
            unchecked.append(_meeting(first))
            continue
        for second in selected[i + 1 :]:
            if second["start_minutes"] is None or second["end_minutes"] is None or not second["scheduled_days"]:
                continue
            shared_days = sorted(set(first["scheduled_days"]) & set(second["scheduled_days"]))
            overlaps = first["start_minutes"] < second["end_minutes"] and second["start_minutes"] < first["end_minutes"]
            if shared_days and overlaps:
                conflicts.append(
                    {
                        "courses": [_meeting(first), _meeting(second)],
                        "shared_days": _format_days("".join(shared_days)),
                    }
                )

    return {
        "has_conflicts": bool(conflicts),
        "conflicts": conflicts,
        "checked_courses": [_meeting(course) for course in selected],
        "missing": missing,
        "unchecked": unchecked,
        "note": "Courses with missing days or times cannot be fully conflict-checked.",
    }


def filter_by_constraints(
    section_keys_or_course_codes: list[str],
    no_friday: bool = False,
    earliest_time: str | None = None,
    latest_time: str | None = None,
) -> dict[str, Any]:
    """Filter selected courses by meeting-day and time preferences."""
    kept = []
    removed = []
    missing = []

    for identifier in section_keys_or_course_codes or []:
        resolved = resolve_course_reference(identifier)
        course = _course_from_public(resolved["course"]) if resolved.get("found") else None
        if not course:
            missing.append(identifier)
            continue
        reasons = _constraint_violations(course, no_friday, earliest_time, latest_time)
        if reasons:
            removed.append({"course": _public_course(course), "reasons": reasons})
        else:
            kept.append(_public_course(course))

    return {"kept": kept, "removed": removed, "missing": missing}


def _requirement_profile(requirements: list[str]) -> dict[str, Any]:
    text = " ".join(requirements or [])
    return {
        "raw": requirements or [],
        "text": text,
        "department": normalize_department_alias(text),
        "expanded_topics": expand_topic_aliases(text),
        "upper_level": _requested_upper_level(text, None),
    }


def _matches_requirement(course: dict[str, Any], requirement: str) -> bool:
    profile = _requirement_profile([requirement])
    if profile["department"] and course["department_code"] != profile["department"]:
        return False
    if profile["upper_level"] and not is_upper_level(course):
        return False
    if profile["expanded_topics"]:
        topic_score, _matched = _phrase_match_score(profile["expanded_topics"], course)
        if topic_score <= 0:
            return False
    elif not profile["department"]:
        req_tokens = set(_tokens(requirement))
        if req_tokens and not (req_tokens & course["title_tokens"] or req_tokens & course["description_tokens"]):
            return False
    return True


def _violates_preferences(course: dict[str, Any], preferences: dict[str, Any]) -> list[str]:
    return _constraint_violations(
        course,
        bool(preferences.get("no_friday")),
        preferences.get("earliest_time"),
        preferences.get("latest_time"),
    )


def _course_candidate_score(course: dict[str, Any], profile: dict[str, Any], preferences: dict[str, Any]) -> int:
    score, _metadata = _score_course(
        course,
        profile["text"],
        profile["department"],
        profile["expanded_topics"],
        profile["upper_level"],
        bool(preferences.get("no_friday")),
        preferences.get("earliest_time"),
        preferences.get("latest_time"),
    )
    return score


def build_candidate_schedule(
    requirements: list[str],
    preferences: dict[str, Any],
    completed_courses: list[str],
    max_courses: int = 4,
) -> dict[str, Any]:
    """Build a conflict-free schedule, returning the best partial schedule when needed."""
    selected: list[dict[str, Any]] = []
    skipped = []
    preferences = preferences or {}
    combined_text = " ".join(requirements or [])
    parsed_times = parse_time_constraints(combined_text)
    preferences.setdefault("earliest_time", parsed_times["earliest_time"])
    preferences.setdefault("latest_time", parsed_times["latest_time"])
    profile = _requirement_profile(requirements or [])

    candidates = []
    for course in load_catalog():
        if profile["department"] and course["department_code"] != profile["department"]:
            continue
        if profile["upper_level"] and not is_upper_level(course):
            continue
        if profile["expanded_topics"]:
            topic_score, _matched = _phrase_match_score(profile["expanded_topics"], course)
            if topic_score <= 0:
                continue
        candidates.append(course)

    if not candidates:
        for requirement in requirements or []:
            candidates.extend([course for course in load_catalog() if _matches_requirement(course, requirement)])

    candidates = sorted(
        {course["section_key"]: course for course in candidates}.values(),
        key=lambda course: (-_course_candidate_score(course, profile, preferences), course["course_code"]),
    )

    for course in candidates:
        if len(selected) >= max_courses:
            break
        reasons = _violates_preferences(course, preferences)
        prereq = check_prerequisites(completed_courses or [], course["section_key"])
        conflicts = detect_schedule_conflicts([item["section_key"] for item in selected] + [course["section_key"]])
        if prereq["eligible"] is False:
            reasons.append("missing prerequisites")
        if conflicts["has_conflicts"]:
            reasons.append("time conflict")
        if reasons:
            skipped.append({"course": course["course_code"], "title": course["course_title"], "reasons": reasons})
            continue
        selected.append(course)

    unmet = []
    if len(selected) < max_courses:
        unmet.append(f"Only {len(selected)} of {max_courses} requested courses fit all hard constraints.")

    return {
        "semester": SEMESTER,
        "requested_requirements": requirements or [],
        "normalized_department": profile["department"],
        "expanded_topics": profile["expanded_topics"],
        "upper_level_requested": profile["upper_level"],
        "preferences": preferences,
        "completed_courses": completed_courses or [],
        "schedule": [_public_course(course) for course in selected],
        "conflict_check": detect_schedule_conflicts([course["section_key"] for course in selected]),
        "prerequisite_checks": [
            check_prerequisites(completed_courses or [], course["section_key"]) for course in selected
        ],
        "unmet_requirements": unmet,
        "skipped_examples": skipped[:15],
        "note": "Schedule construction is deterministic and based only on the local Summer 2026 CSV catalog.",
    }


def escalate_to_human_advisor(reason: str) -> dict[str, str]:
    """Return a standard escalation message for advisor-only questions."""
    return {
        "escalate": "true",
        "reason": _clean(reason) or "This request requires official academic judgment.",
        "message": (
            "This needs a human academic advisor or program office. The local catalog can help identify "
            "courses and listed prerequisites, but it cannot approve transfer credit, petitions, substitutions, "
            "special permissions, or graduation audits."
        ),
    }
