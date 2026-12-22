"""Moving old data into one place: the complaint departments into the company's departments (migrations 0082-0084), and
who gets a copy of each approval alert into the alert's settings (0085-0086)."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

BEFORE, AFTER = "0081_complaint_time_settings", "0086_drop_rejects_to"


class OnePlaceMigrationTests(TransactionTestCase):
    serialized_rollback = True   # put the data the migrations add back for the tests after this one

    def migrate(self, name):
        executor = MigrationExecutor(connection)
        executor.migrate([("quality", name)])
        return MigrationExecutor(connection).loader.project_state([("quality", name)]).apps

    def setUp(self):
        self.old = self.migrate(BEFORE)
        self.addCleanup(self.to_the_newest)

    def to_the_newest(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def model(self, name):
        return self.old.get_model("quality", name)

    def complaint(self, dept, **more):
        import datetime
        branch, _ = self.model("Branch").objects.get_or_create(name="البحر")
        return self.model("Complaint").objects.create(
            branch=branch, date=datetime.date(2026, 12, 1), phone="1", channel="x", type="x", cause="x",
            responsible="x", details="x", action="x", reply="x", department=dept.name, department_ref=dept, **more)

    def test_complaint_departments(self):
        Old, Department = self.model("ComplaintDepartment"), self.model("Department")
        for name in ("ComplaintResponsible", "SavedReport", "DeletedRecord"):   # what the tests' lists added
            self.model(name).objects.all().delete()
        Old.objects.all().delete()
        Department.objects.all().delete()
        quality, ops, calls, delivery = [Department.objects.create(name=n, order=i) for i, n in enumerate(
            ("الجودة", "التشغيل", "الكول سنتر", "الدليفري"))]
        whole = f"dept:{delivery.pk}"
        olds = [Old.objects.create(name=name, roles=roles, order=i) for i, (name, roles) in enumerate((
            ("إدارة التشغيل", ["@branch", "@ops"]), ("إدارة التوصيل", ["delivery_manager", whole]),
            ("إدارة الكول سنتر", ["cs_manager", f"dept:{calls.pk}"]), ("إرضاء العملاء", ["cs_manager"])))]
        complaints = [self.complaint(o) for o in olds]
        self.model("ComplaintResponsible").objects.create(name="الطيار", department=olds[1])
        self.model("SavedReport").objects.create(name="r", source="complaints", query=(
            "data=complaints&fk=type&fo=eq&fv=%D8%A5&fk=department&fo=eq&fv="
            "%D8%A5%D8%AF%D8%A7%D8%B1%D8%A9+%D8%A7%D9%84%D8%AA%D8%B4%D8%BA%D9%8A%D9%84&c=date"))
        self.model("DeletedRecord").objects.create(
            model="شكوى عميل", relinks=[{"model": "quality.ComplaintResponsible", "field": "department_id",
                                         "set_to": None, "rows": [[5, olds[1].pk]]}],
            objects_data=[{"model": "quality.complaint", "pk": 900, "fields": {
                "department": "إدارة التوصيل", "department_ref": olds[1].pk}},
                {"model": "quality.complaintdepartment", "pk": 77, "fields": {"name": "قديمة", "roles": ["x"]}}])

        new = self.migrate(AFTER)
        get = lambda name: new.get_model("quality", name)
        Department = get("Department")
        care = Department.objects.get(name="إرضاء العملاء")   # none of the company's: a new one, its costs stay its own
        self.assertEqual(care.complaint_roles, ["cs_manager"])
        self.assertEqual(Department.objects.count(), 5)
        want = [(ops.pk, "التشغيل"), (delivery.pk, "الدليفري"), (calls.pk, "الكول سنتر"), (care.pk, "إرضاء العملاء")]
        for c, pair in zip(complaints, want):
            self.assertEqual(get("Complaint").objects.values_list("department_ref_id", "department").get(pk=c.pk), pair)
        self.assertEqual(Department.objects.get(pk=ops.pk).complaint_roles, ["@branch", "@ops"])
        self.assertEqual(Department.objects.get(pk=delivery.pk).complaint_roles, ["delivery_manager", whole])
        self.assertFalse(Department.objects.get(pk=quality.pk).takes_complaints)
        self.assertEqual(get("ComplaintResponsible").objects.get(name="الطيار").department_id, delivery.pk)
        from urllib.parse import parse_qs
        self.assertEqual(parse_qs(get("SavedReport").objects.get().query)["fv"], ["إ", "التشغيل"])
        record = get("DeletedRecord").objects.get()
        kept, gone = record.objects_data
        self.assertEqual((kept["fields"]["department"], kept["fields"]["department_ref"]), ("الدليفري", delivery.pk))
        self.assertEqual((gone["model"], gone["fields"]["complaint_roles"]), ("quality.department", ["x"]))
        self.assertEqual(record.relinks[0]["rows"], [[5, delivery.pk]])

    def test_who_gets_a_copy_stays_the_same(self):
        Policy = self.model("ApprovalPolicy")
        Policy.objects.all().delete()
        Policy.objects.create(kind="quality", enabled=True, rejects_to=["ops"],
                              routes={"closed": ["author"], "overdue": ["approvers"]})
        Policy.objects.create(kind="maintenance", enabled=True, rejects_to=["ops"], routes={"closed": []})
        Policy.objects.create(kind="visit", enabled=False, rejects_to=["sector"], routes={})
        self.model("AlertSetting").objects.create(key="workflow.closed", on=False, text="نص")

        new = self.migrate(AFTER)
        get = lambda name: new.get_model("quality", name)
        rows = {r.key: r for r in get("AlertSetting").objects.all()}
        self.assertEqual({k: r.to for k, r in rows.items()},
                         {"workflow.closed": ["author"], "workflow.rejects_escalation": ["ops"]})
        self.assertEqual((rows["workflow.closed"].on, rows["workflow.closed"].text), (False, "نص"))
        self.assertEqual({p.kind: p.routes for p in get("ApprovalPolicy").objects.all()},
                         {"quality": {}, "maintenance": {"closed": []}, "visit": {}})
