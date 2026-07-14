# Manual Transcript Sample

This file records a sample manual test for the Summer 2026 CoursePlan agent.

## Scenario
User asks: "Build me a four-course Summer 2026 schedule with one CS class and one math class, no Friday classes, and nothing before 11 AM. I have completed COMS W3134 and MATH UN1102."

## Expected Agent Behavior
- Search the CSV-backed catalog for matching Summer 2026 courses.
- Filter out Friday and pre-11:00am meetings.
- Check listed prerequisites for selected courses.
- Detect time conflicts.
- Return a schedule or explain which constraints prevented a complete one.
- Avoid workload estimates because workload data is not in the catalog.
