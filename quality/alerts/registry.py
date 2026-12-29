"""The parts of the app that send alerts, and the Alert class each part uses to list its alerts."""
from importlib import import_module

# where each part keeps the list of its alerts (a module with PARTS = [...]), in the order of the settings page
PART_MODULES = [
    "quality.workflow.alert_list",
    "quality.complaints.alerts",
    "quality.alerts.reports_list",
    "quality.alerts.plan_list",
    "quality.alerts.periodic_list",
    "quality.early.alert_list",
    "quality.absent.alert_list",
    "quality.claims.alert_list",
    "quality.bakery.alert_list",
    "quality.stockouts.alert_list",
    "quality.guides.alert_list",
    "quality.stoppages.alert_list",
    "quality.alerts.exports_list",
    "quality.alerts.security_list",
    "quality.errors.alert_list",
]


class Alert:
    """One alert: its code (unique in its part), name, when it's sent and its default text. `fields` are the
    {fields} the text may use, as (field, what it is). `to` is who gets it by default, as codes of the part's
    `who` list (and «role:<job>» when the part allows jobs); None when who gets it is fixed. `who` says in words who
    always gets it (besides `to`, when both are given). `set_in`: where that is chosen, when it is on another
    settings page: (URL name, what follows the address, the page's name)."""

    def __init__(self, code, name, when, text, fields=(), to=None, who="", set_in=None):
        self.code, self.name, self.when, self.text = code, name, when, text
        self.fields, self.to, self.who = list(fields), to, who
        self.set_in = set_in
        self.key = ""   # «part.code», set by parts()


def parts():
    """Every part, in order: a dict with key, title, icon, help, view / edit (the permissions to see / change its
    alerts; «admin» = system admins only), who (the people its alerts may go to), jobs (may also go to any job),
    own (optional: a class that keeps other people for one report, as workflow/report_copies.py), page (its own settings page) and alerts (its Alert list)."""
    out = []
    for path in PART_MODULES:
        for p in import_module(path).PARTS:
            for a in p["alerts"]:
                a.key = f"{p['key']}.{a.code}"
            out.append(p)
    return out


def part(key):
    return next((p for p in parts() if p["key"] == key), None)


def alert(key):
    """The Alert of «part.code» (KeyError when there's none: a typo in the code that sends it)."""
    part_key, _, code = key.partition(".")
    p = part(part_key)
    found = next((a for a in p["alerts"] if a.code == code), None) if p else None
    if found is None:
        raise KeyError(f"no alert {key}")
    return found


def may(user, perm):
    """`user` has this permission («admin» = a system admin)."""
    from ..permissions import can, role_of
    if perm == "admin":
        return role_of(user) == "admin"
    return can(user, perm)
