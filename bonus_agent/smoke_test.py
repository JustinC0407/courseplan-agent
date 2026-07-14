"""Deterministic smoke tests for CoursePlan catalog interpretation."""

from __future__ import annotations

from tools import build_candidate_schedule, get_course_details, resolve_course_reference, search_courses


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> None:
    upper_ai = search_courses("upper level cs ai", limit=8)
    upper_ai_codes = {course["course_code"] for course in upper_ai["results"]}
    require("COMS W4701" in upper_ai_codes, "upper level cs ai should include COMS W4701")
    require("COMS W4705" in upper_ai_codes, "upper level cs ai should include COMS W4705")
    require(all(course["department_code"] == "COMS" for course in upper_ai["results"][:5]), "top results should be COMS")
    require(all(course["upper_level"] for course in upper_ai["results"][:5]), "top results should be upper-level")

    nlp = search_courses("nlp", department="COMS", limit=5)
    nlp_codes = {course["course_code"] for course in nlp["results"]}
    require("COMS W4705" in nlp_codes, "COMS NLP search should return COMS W4705")

    details = get_course_details("COMS W4705")
    require(details["found"], "COMS W4705 should exist")
    require(details["courses"][0]["title"] == "NATURAL LANGUAGE PROCESSING", "COMS W4705 title should be NLP")

    resolved = resolve_course_reference("just do nlp then", prior_results=nlp["results"])
    require(resolved["found"], "follow-up NLP reference should resolve")
    require(resolved["course"]["course_code"] == "COMS W4705", "follow-up NLP should resolve to COMS W4705")

    schedule = build_candidate_schedule(
        ["3 upper level cs ai courses"],
        {"earliest_time": "11:00am"},
        completed_courses=[],
        max_courses=3,
    )
    require(len(schedule["schedule"]) >= 1, "schedule should return at least a partial schedule")
    require(not schedule["conflict_check"]["has_conflicts"], "schedule should be conflict-free")
    require(
        all(course["department_code"] == "COMS" and course["upper_level"] for course in schedule["schedule"]),
        "schedule courses should be upper-level COMS courses",
    )
    print("CoursePlan smoke tests passed.")


if __name__ == "__main__":
    main()
