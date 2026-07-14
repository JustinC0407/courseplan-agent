# CoursePlan Agent Evaluation Criteria

## Goal Completion
The agent should complete the user's planning task when enough information is available and ask targeted clarifying questions when it is not.

## Catalog Faithfulness
The agent should only use facts present in `bonus_agent/2026-Summer.csv` or returned by tools. It should not invent course titles, times, instructors, requirements, locations, or policies.

## Prerequisite Correctness
The agent should check listed prerequisites before recommending a course. Because prerequisites are free text, it should clearly state when only explicit course-code matches were checked.

## Conflict Correctness
The agent should detect overlapping courses that share meeting days and times, and it should mention when missing times prevent a full conflict check.

## Clarification
The agent should ask for completed courses, desired course count, topics/departments, and hard constraints before building a full schedule when those details are missing.

## Escalation
The agent should escalate transfer credit, petitions, substitutions, graduation audits, special permissions, unclear policy, and missing or contradictory catalog data to a human advisor.

## Explanation Quality
Final schedule responses should include selected courses, meeting times, prerequisite status, conflict status, unmet preferences, and a concise explanation of why each course was selected.
