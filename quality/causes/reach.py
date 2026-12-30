"""Which branches' items reach the people of a department.

An item goes to the people of its department who follow its branch (a delivery supervisor hears of their own branches
only). When nobody in the department follows that branch (the warehouse, purchasing and production have no sales
branches), it goes to everyone in the department: they see the item and answer it, but nothing else of the branch.

A job of another department that answers this one's items too (Role.also_answers) gets those of its people's own
branches only, on top of the department's people: it never takes an item away from them."""
from django.db.models import Q, prefetch_related_objects

from ..models import Branch
from ..page_memo import once
from ..permissions import allowed_branches, allowed_ids, jobs_also_answering, own_jobs


def _jobs_of(dept):
    """The jobs that answer for `dept`: its own, or the bigger department's while it has none (as in
    inbox_page.answers_for)."""
    jobs = own_jobs(dept.pk) or own_jobs(dept.parent_id or dept.pk)
    return [f"role:{code}" for code in jobs]


def dept_people(dept, branch):
    """The active people who hear of an item sent to `dept` from `branch`. (See the top of the file.)"""
    from ..alerts import job_people
    jobs = _jobs_of(dept)
    people = job_people(jobs, branch) or job_people(jobs)
    also = [f"role:{code}" for code in jobs_also_answering(dept.pk)]
    return people + [u for u in (job_people(also, branch) if also else []) if u not in people]


def _unfollowed_branches(dept):
    """The ids of the branches nobody in `dept` follows."""
    from ..alerts import job_people

    def read():
        people = job_people(_jobs_of(dept))
        prefetch_related_objects(people, "profile__branches")   # so allowed_ids asks nothing per person
        followed = set().union(*(allowed_ids(person) for person in people))
        return set(Branch.objects.exclude(pk__in=followed).values_list("pk", flat=True))
    return once(("unfollowed_branches", dept.pk), read)


def items_reaching(user, items):
    """The ones of `items` (CorrectiveAction or DeptAction rows) that this person may see: of the branches they
    follow, and of the branches nobody in the department they answer for follows."""
    from ..models import Department
    from .inbox_page import answers_for
    reach = Q(evaluation__branch__in=allowed_branches(user))
    depts = once(("answered_departments", user.pk), lambda: list(Department.objects.filter(pk__in=answers_for(user))))
    for dept in depts:
        reach |= Q(dept=dept, evaluation__branch__in=_unfollowed_branches(dept))
    return items.filter(reach)
