"""Charging a compensation to the call-centre employee («موظف الكول سنتر»), on the recording form and on the complaint's
page: the names and codes to pick from, and checking what was typed (the name, the code, the reason and who asked).
Offered for the responsibles ticked «على موظف كول سنتر» in «إعدادات الشكاوى». Like the delivery employee's, it isn't
counted in the compensation paid (models: company_paid)."""
from ..accounts import tidy_code
from ..models import Complaint
from .driver_charge import by_job, department_people, names_in
from .drivers import name_key
from .telling import full_name


def lists():
    """{"agents": [{name, code}], "askers": [(job, [names])]}. The agents: the call centre's people with accounts, then
    the ones typed on earlier complaints (their last code)."""
    people = department_people("asks_agent")
    agents = {name_key(full_name(u)): {"name": full_name(u), "code": u.profile.employee_code} for u in people}
    typed = (Complaint.objects.exclude(charge_agent="").order_by("charge_at", "pk")
             .values_list("charge_agent", "charge_agent_code"))
    for name, code in typed:
        known = agents.setdefault(name_key(name), {"name": name, "code": ""})
        known["code"] = code or known["code"]
    for u in people:   # the code on the person's own account wins
        if u.profile.employee_code:
            agents[name_key(full_name(u))]["code"] = u.profile.employee_code
    return {"agents": sorted(agents.values(), key=lambda a: a["name"]), "askers": by_job(people)}


def typed(P, saved_asker=""):
    """The employee's details from the form `P`: ({field of the complaint: value}, [(input, what is wrong)]). A known
    code is enough to find the name, and a known name brings its code.
    `saved_asker`: the one saved earlier, still allowed when the list has changed since."""
    text = lambda name, most: " ".join(P.get(name, "").split())[:most]
    known = lists()
    name, code = text("charge_agent", 120), tidy_code(P.get("agent_code"))[:30]
    if code and not name:
        name = next((a["name"] for a in known["agents"] if a["code"].casefold() == code.casefold()), "")
    if name and not code:
        code = next((a["code"] for a in known["agents"] if name_key(a["name"]) == name_key(name)), "")
    details = {"charge_agent": name, "charge_agent_code": code, "charge_reason": text("agent_reason", 200),
               "charge_asked_by": P.get("agent_asked_by", "").strip()}
    wrong = []
    if not name:
        wrong.append(("charge_agent", "الكود ده مش متسجل لحد: اكتب اسم الموظف معاه." if code
                      else "اكتب اسم موظف الكول سنتر اللي هيتحمّل التعويض، أو كوده."))
    if not details["charge_reason"]:
        wrong.append(("agent_reason", "اكتب سبب التحميل على الموظف."))
    askers = {*names_in(known["askers"]), saved_asker} - {""}
    if askers and details["charge_asked_by"] not in askers:   # a department with no accounts has nobody to pick
        wrong.append(("agent_asked_by", "اختار مين من الكول سنتر طلب التحميل من القايمة."))
    return details, wrong
