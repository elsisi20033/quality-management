"""Changing one's own password."""
from axes.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import redirect

from ..models import Passkey, Profile


def wrong_password(request):
    """A signed-in person got their own password wrong. Whoever finds an open session can't guess it: after as many
    wrong tries as the login page allows they are signed out. Returns whether that happened."""
    tries = request.session.get("wrong_passwords", 0) + 1
    if tries < settings.AXES_FAILURE_LIMIT:
        request.session["wrong_passwords"] = tries
        return False
    logout(request)
    messages.error(request, "كلمة السر الحالية اتكتبت غلط كذا مرة. ادخل تاني.")
    return True


class PasswordChange(SuccessMessageMixin, auth_views.PasswordChangeView):
    template_name = "quality/password.html"
    success_url = "/"
    success_message = "تم تغيير كلمة السر."

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        p = getattr(self.request.user, "profile", None)
        ctx["forced"] = bool(p and p.must_change_password)
        return ctx

    def form_invalid(self, form):
        if "old_password" in form.errors and form.data.get("old_password") and wrong_password(self.request):
            return redirect("login")
        return super().form_invalid(form)

    def form_valid(self, form):
        from ..passkeys.mine import THIS_DEVICE
        from ..push import SESSION_KEY
        self.request.session.pop("wrong_passwords", None)
        form.user.keep_push = self.request.session.get(SESSION_KEY) or ()   # this phone stays (see access.py)
        this_one = Passkey.objects.filter(user=form.user, pk=self.request.session.get(THIS_DEVICE))
        kept = form.user.keep_passkeys = list(this_one.values_list("pk", flat=True))
        removed = form.user.passkeys.exclude(pk__in=kept).exists()
        response = super().form_valid(form)
        if removed:
            which = "الأجهزة التانية" if kept else "أجهزتك"
            messages.warning(self.request, f"{which} مبقتش تدخل بالبصمة مع كلمة السر الجديدة. ضيف كل جهاز من جديد من عليه.")
        if getattr(form.user, "keys_stopped", 0):
            messages.warning(self.request, "مفاتيح الـAPI بتاعتك اتوقفت مع كلمة السر القديمة. شغّل اللي محتاجه من صفحة الـAPI.")
        Profile.objects.filter(user=self.request.user, must_change_password=True).update(must_change_password=False)
        return response
