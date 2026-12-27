"""Synthetic EdTech student profiles, course catalog, and prerequisite checker.

All helpers are pure and deterministic so the multi-agent workflow executes
reliably offline without external LLM API keys.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Optional, Sequence


COURSE_CATALOG: dict[str, dict[str, Any]] = {
    "CS101": {
        "course_id": "CS101",
        "title": "Introduction to Programming",
        "level": "beginner",
        "estimated_hours": 20,
        "prerequisites": [],
        "tags": ["python", "programming", "foundations"],
    },
    "MATH101": {
        "course_id": "MATH101",
        "title": "Discrete Mathematics & Linear Algebra",
        "level": "beginner",
        "estimated_hours": 24,
        "prerequisites": [],
        "tags": ["math", "linear-algebra", "logic"],
    },
    "CS102": {
        "course_id": "CS102",
        "title": "Data Structures & Algorithms",
        "level": "beginner",
        "estimated_hours": 28,
        "prerequisites": ["CS101"],
        "tags": ["algorithms", "data-structures"],
    },
    "DB201": {
        "course_id": "DB201",
        "title": "Databases & SQL Fundamentals",
        "level": "intermediate",
        "estimated_hours": 18,
        "prerequisites": ["CS101"],
        "tags": ["sql", "mysql", "data"],
    },
    "STAT201": {
        "course_id": "STAT201",
        "title": "Probability & Statistics for Computing",
        "level": "intermediate",
        "estimated_hours": 22,
        "prerequisites": ["MATH101"],
        "tags": ["probability", "statistics"],
    },
    "CS201": {
        "course_id": "CS201",
        "title": "Systems & Software Engineering",
        "level": "intermediate",
        "estimated_hours": 30,
        "prerequisites": ["CS102"],
        "tags": ["architecture", "testing", "apis"],
    },
    "ML250": {
        "course_id": "ML250",
        "title": "Applied Machine Learning",
        "level": "intermediate",
        "estimated_hours": 32,
        "prerequisites": ["CS102", "STAT201"],
        "tags": ["machine-learning", "evaluation"],
    },
    "AI301": {
        "course_id": "AI301",
        "title": "Artificial Intelligence Foundations",
        "level": "advanced",
        "estimated_hours": 36,
        "prerequisites": ["CS201", "MATH101"],
        "tags": ["ai", "search", "reasoning"],
    },
    "AI302": {
        "course_id": "AI302",
        "title": "Multi-Agent Systems & Trust Networks",
        "level": "advanced",
        "estimated_hours": 34,
        "prerequisites": ["AI301", "ML250"],
        "tags": ["multi-agent", "llm", "security"],
    },
    "SEC210": {
        "course_id": "SEC210",
        "title": "Cybersecurity & Cryptographic Trust",
        "level": "advanced",
        "estimated_hours": 26,
        "prerequisites": ["CS201", "DB201"],
        "tags": ["security", "jwt", "cryptography"],
    },
    "CLOUD301": {
        "course_id": "CLOUD301",
        "title": "Distributed Cloud Architectures",
        "level": "advanced",
        "estimated_hours": 28,
        "prerequisites": ["CS201", "DB201"],
        "tags": ["cloud", "distributed-systems"],
    },
}


STUDENT_PROFILES: dict[str, dict[str, Any]] = {
    "stu_1": {
        "student_id": "stu_1",
        "name": "Maya Lin",
        "tier": "beginner",
        "completed_courses": ["CS101"],
        "target_goal": "Build core engineering and AI foundations to reach AI301.",
        "target_courses": ["AI301"],
        "weekly_hours": 10,
    },
    "stu_2": {
        "student_id": "stu_2",
        "name": "Rohan Mehta",
        "tier": "intermediate",
        "completed_courses": ["CS101", "CS102", "MATH101"],
        "target_goal": "Become a Multi-Agent AI Specialist by completing AI302.",
        "target_courses": ["AI302"],
        "weekly_hours": 12,
    },
    "stu_3": {
        "student_id": "stu_3",
        "name": "Elena Torres",
        "tier": "accelerated",
        "completed_courses": [
            "CS101",
            "CS102",
            "MATH101",
            "CS201",
            "DB201",
            "STAT201",
        ],
        "target_goal": "Graduate as a Secure AI Cloud Architect (AI302, SEC210, CLOUD301).",
        "target_courses": ["AI302", "SEC210", "CLOUD301"],
        "weekly_hours": 15,
    },
}


def get_course_catalog() -> dict[str, dict[str, Any]]:
    """Return a copy of the course catalog keyed by course_id."""
    return deepcopy(COURSE_CATALOG)


def get_student_profile(student_id: str) -> Optional[dict[str, Any]]:
    """Return a copy of the requested student profile, or None if not found."""
    profile = STUDENT_PROFILES.get(student_id)
    return deepcopy(profile) if profile is not None else None


def list_student_profiles() -> list[dict[str, Any]]:
    """Return all synthetic student profiles."""
    return [deepcopy(profile) for profile in STUDENT_PROFILES.values()]


def build_ordered_roadmap(
    completed_courses: Sequence[str],
    target_courses: Sequence[str],
    catalog: Optional[dict[str, dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """Deterministically generate a prerequisite-ordered study roadmap.

    Uses depth-first topological traversal over the catalog's ``prerequisites``
    edges, skipping courses the student has already completed.
    """
    active_catalog = catalog if catalog is not None else COURSE_CATALOG
    completed = set(completed_courses)
    ordered_ids: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(course_id: str) -> None:
        if course_id in completed or course_id in visited:
            return
        if course_id in visiting:
            raise ValueError(f"Circular prerequisite detected involving {course_id}.")
        course = active_catalog.get(course_id)
        if course is None:
            raise ValueError(f"Unknown course_id in roadmap request: {course_id}.")

        visiting.add(course_id)
        for prereq in course.get("prerequisites", []):
            visit(prereq)
        visiting.remove(course_id)

        visited.add(course_id)
        ordered_ids.append(course_id)

    for target in target_courses:
        visit(target)

    target_set = set(target_courses)
    roadmap: list[dict[str, Any]] = []
    for idx, course_id in enumerate(ordered_ids, start=1):
        course = active_catalog[course_id]
        prereqs = list(course.get("prerequisites", []))
        if course_id in target_set:
            reason = f"Target goal course; prerequisites satisfied prior to step {idx}."
        else:
            reason = f"Required prerequisite unlocking target path."
        roadmap.append(
            {
                "step": idx,
                "course_id": course_id,
                "title": course["title"],
                "level": course["level"],
                "estimated_hours": course["estimated_hours"],
                "prerequisites": prereqs,
                "is_target": course_id in target_set,
                "reason": reason,
            }
        )
    return roadmap


def check_roadmap_prerequisites(
    roadmap: Sequence[dict[str, Any] | str],
    completed_courses: Sequence[str],
    catalog: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Deterministically verify every step in a roadmap satisfies its prerequisites.

    A course's prerequisites must already be in ``completed_courses`` or have
    been validly completed in an earlier step of ``roadmap``.
    """
    active_catalog = catalog if catalog is not None else COURSE_CATALOG
    satisfied: set[str] = set(completed_courses)
    violations: list[dict[str, Any]] = []
    checked_courses: list[str] = []

    for idx, item in enumerate(roadmap, start=1):
        course_id = item["course_id"] if isinstance(item, dict) else str(item)
        checked_courses.append(course_id)

        course = active_catalog.get(course_id)
        if course is None:
            violations.append(
                {
                    "step": idx,
                    "course_id": course_id,
                    "missing_prerequisites": [],
                    "reason": f"Course '{course_id}' does not exist in catalog.",
                }
            )
            continue

        prereqs = list(course.get("prerequisites", []))
        missing = [p for p in prereqs if p not in satisfied]
        if missing:
            violations.append(
                {
                    "step": idx,
                    "course_id": course_id,
                    "missing_prerequisites": missing,
                    "reason": (
                        f"Step {idx} ({course_id}) is missing prerequisite(s): "
                        + ", ".join(missing)
                        + "."
                    ),
                }
            )
            # Do not mark course as satisfied when its own prerequisites failed,
            # so downstream dependent courses are also flagged accurately.
            continue

        satisfied.add(course_id)

    passed = len(violations) == 0
    if passed:
        summary = (
            f"All {len(checked_courses)} roadmap step(s) passed prerequisite "
            "verification with zero violations."
        )
    else:
        summary = (
            f"Roadmap rejected: {len(violations)} prerequisite violation(s) "
            f"detected across {len(checked_courses)} step(s)."
        )

    return {
        "passed": passed,
        "total_steps": len(checked_courses),
        "checked_courses": checked_courses,
        "violations": violations,
        "summary": summary,
    }
