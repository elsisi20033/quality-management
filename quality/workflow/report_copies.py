"""«مختلف في تقرير معيّن»: who gets a copy of an approval alert is chosen once for all the reports, in the alert's
settings (quality/alerts/). A report that needs other people keeps its own choice for that alert, in its approval
settings (ApprovalPolicy.routes: {alert code: [who]}). This file reads and saves these choices for the alert's card;
telling.py `route` is what uses them when the alert is sent."""


class ReportCopies:
    """The reports' own choices, read once for all the alerts on a page."""

    def __init__(self):
        from ..models import ApprovalPolicy, report_types
        types = report_types()
        saved = {p.kind: p for p in ApprovalPolicy.objects.all()}
        self.policies = [saved.get(kind) or ApprovalPolicy.get(kind) for kind in types]
        self.labels = {key: t.label for key, t in types.items()}

    def rows(self, code):
        """The reports with their own choice for alert `code`: [{"kind", "label", "to"}]."""
        return [{"kind": p.kind, "label": self.labels[p.kind], "to": p.routes[code]}
                for p in self.policies if code in (p.routes or {})]

    def others(self, code):
        """The reports that may be given one: [(kind, label)]. None when only one report goes through approval: the
        choice for all the reports is its own."""
        on = [p for p in self.policies if p.enabled]
        if len(on) < 2:
            return []
        return [(p.kind, self.labels[p.kind]) for p in on if code not in (p.routes or {})]

    def save(self, code, post, valid, general):
        """What was chosen on the card: «to_<report>» for a report with its own choice, «same_<report>» to follow the
        others again, «own_report» to give another report its own (it starts as `general`, then it is changed)."""
        for p in self.policies:
            routes = dict(p.routes or {})
            if code in routes:
                if post.get(f"same_{p.kind}"):
                    del routes[code]
                elif post.get(f"has_{p.kind}"):   # its boxes were on the page that was sent
                    routes[code] = [c for c in post.getlist(f"to_{p.kind}") if c in valid]
            elif post.get("own_report") == p.kind:
                routes[code] = list(general)
            self._keep(p, routes)

    def reset(self, code):
        """Every report follows the choice for all the reports again."""
        for p in self.policies:
            self._keep(p, {k: v for k, v in (p.routes or {}).items() if k != code})

    def _keep(self, policy, routes):
        if routes != (policy.routes or {}):
            policy.routes = routes
            policy.save()
