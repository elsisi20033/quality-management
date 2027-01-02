"""What the test files share: the settings every test file starts from, a logged-in test case, making items and
photos, and a branch with everyone the approval needs."""
import datetime
import io
import tempfile
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .. import push  # noqa: E402
from ..deleted import for_good
from ..models import (
    Branch,
    Evaluation,
    Item,
    ItemScope,
    Profile,
)


def setUpModule():
    # tests written before the approval procedure save problems without photos: the photo rule is off for them
    # (ApprovalTests clears this row and checks the rule itself)
    from ..models import ApprovalPolicy
    with for_good():   # the tests' own setup: nothing for «المحذوفات»
        ApprovalPolicy.objects.all().delete()
    ApprovalPolicy.objects.create(require_photo=False)
    # tests open many pages in a second and log one user in on several clients: the bot guard is off for them
    # (SecurityTests turns it on)
    from ..models import SecuritySettings
    from ..security import _cache
    SecuritySettings.objects.all().delete()
    SecuritySettings.objects.create(single_session=False, alert_new_device=False, bot_guard=False)
    _cache["s"] = None
    # the made-up complaint and supplier lists the tests work with (a real install starts with none)
    from .starter_lists import seed
    seed()


def tearDownModule():
    from ..models import ApprovalPolicy
    with for_good():
        ApprovalPolicy.objects.all().delete()


class LoggedIn(TestCase):
    """Runs every test logged in as a system admin (role-specific tests log in as others)."""

    def _pre_setup(self):
        super()._pre_setup()
        self.admin_user = User.objects.create_superuser("boss", "", "x")
        self.client.force_login(self.admin_user)


def make_user(name, role, password="Old-pass-123", **profile):
    """A user in the job `role` (its own permissions unless `caps` is given)."""
    from ..models import Profile
    user = User.objects.create_user(name, password=password)
    Profile.objects.create(user=user, role=role, **profile)
    return user


def set_general(**values):
    """Changes «الإعدادات العامة». A test that uses it forgets them after it: `self.addCleanup(general.forget)`."""
    from ..models import GeneralSettings
    s = GeneralSettings.get()
    for name, value in values.items():
        setattr(s, name, value)
    s.save()


def legacy(old, role="", has_team=False):
    """The permissions a job / user with the old permission list `old` gets in the matrix (as migration 0029)."""
    import importlib

    from ..models import ReportType
    convert = importlib.import_module("quality.migrations.0029_permission_matrix").convert
    types = {"quality": ("branch", "evaluate", []), "maintenance": ("branch", "evaluate", []),
             "visit": ("chain", "visit", [])}
    for t in ReportType.objects.exclude(key__in=types):
        types[t.key] = (t.audience, "evaluate", [])
    return convert(old, role, {"types": types, "has_team": {role} if has_team else set(),
                               "approver_roles": {}, "capa_roles": {}})


def make_item(name, score=1, section="", order=0, types=("sales",), kind="quality"):
    item = Item.objects.create(name=name, section=section, order=order, kind=kind)
    for t in types:
        ItemScope.objects.create(item=item, location_type=t, max_score=Decimal(str(score)))
    return item


TMP_MEDIA = tempfile.mkdtemp(prefix="quality-test-media-")


def big_photo(name="p.png", size=(4000, 3000)):
    buf = io.BytesIO()
    # noisy-ish gradient so the PNG is genuinely large
    img = Image.radial_gradient("L").resize(size).convert("RGB")
    img.save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def _jpeg(name="p.jpg"):
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


class ApprovalSetup(TestCase):
    """A branch with a quality inspector, branch manager, quality manager, operations and sector managers, and the
    steps of the approval procedure (no tests of its own: shared by ApprovalTests and the classes after it)."""

    def setUp(self):
        from ..models import ApprovalPolicy, Role
        from ..permissions import forget_roles
        ApprovalPolicy.objects.all().delete()   # the procedure's defaults (photo required)
        Item.objects.filter(kind="maintenance").delete()
        self.branch = Branch.objects.create(name="البستان")
        self.a = make_item("نظافة الثلاجة", "10", "نظافة", 1)
        self.b = make_item("درجة الحرارة", "10", "تخزين", 2)
        sector = Role.objects.create(code="sector", name="مدير قطاع التشغيل",
                                     caps=legacy(["view_all"], "sector", has_team=True),
                                     parent=Role.objects.get(code="admin"))
        ops = Role.objects.create(code="ops", name="مدير التشغيل", caps=legacy(["view_all"], "ops", has_team=True),
                                  parent=sector)
        bm_role = Role.objects.get(code="branch_manager")
        bm_role.parent = ops
        bm_role.save()
        forget_roles()
        self.qm = self.user("qm", "quality_manager")
        self.insp = self.user("insp", "inspector", [self.branch])
        self.bm = self.user("bm", "branch_manager", [self.branch])
        self.ops = self.user("ops1", "ops")
        self.sector = self.user("sec1", "sector")
        self.date = timezone.localdate() - datetime.timedelta(days=1)

    def tearDown(self):
        # the jobs made above go when the test's data is rolled back: drop them from the jobs kept in memory too,
        # or the test files after this one see jobs that aren't there
        from ..permissions import forget_roles
        forget_roles()
        super().tearDown()

    def user(self, name, role, branches=()):
        u = User.objects.create_user(name, password="x", first_name=name)
        Profile.objects.create(user=u, role=role).branches.set(branches)
        return u

    def save_visit(self, ra=0, rb=2, who=None, photo=True, date=None, **extra):
        self.client.force_login(who or self.insp)
        data = {"branch": self.branch.pk, "date": (date or self.date).isoformat(),
                f"item_{self.a.pk}": str(ra), f"item_{self.b.pk}": str(rb), **extra}
        for item, r in ((self.a, ra), (self.b, rb)):
            if r < 2:
                data[f"note_{item.pk}"] = "مش نضيفة"
                if photo:
                    data[f"photo_{item.pk}"] = _jpeg()
        return self.client.post(reverse("entry"), data)

    def notes(self, user):
        return list(user.notifications.values_list("text", flat=True))

    def visit(self):
        return Evaluation.objects.get(date=self.date)

    def approve(self, e):
        self.client.force_login(self.qm)
        return self.client.post(reverse("evaluation_decide", args=[e.pk]), {"action": "approve"})

    def write_capa(self, e, action="submit", preventive="جدول تنظيف يومي موقّع من الوردية", photo=True):
        self.client.force_login(self.bm)
        data = {"action": action}
        for a in e.actions.all():
            data.update({f"cause_{a.pk}": "مفيش جدول تنظيف", f"immediate_{a.pk}": "اتنضفت",
                         f"preventive_{a.pk}": preventive, f"owner_{a.pk}": "مشرف الوردية",
                         f"due_{a.pk}": (self.date + datetime.timedelta(days=3)).isoformat()})
            if photo:
                data[f"aphoto_{a.pk}"] = _jpeg()
        return self.client.post(reverse("capa", args=[e.pk]), data)


def _ua_keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, push.b64u(pub), push.b64u(b"0123456789abcdef")
