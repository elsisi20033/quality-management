"""Changing one's own password."""
from axes.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import redirect

from ..models import Profile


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
        """Whoever finds an open session can't guess the password here: signed out after as many wrong tries as the
        login page allows."""
        if "old_password" in form.errors and form.data.get("old_password"):
            tries = self.request.session.get("wrong_passwords", 0) + 1
            if tries >= settings.AXES_FAILURE_LIMIT:
                logout(self.request)
                messages.error(self.request, "كلمة السر الحالية اتكتبت غلط كذا مرة. ادخل تاني.")
                return redirect("login")
            self.request.session["wrong_passwords"] = tries
        return super().form_invalid(form)

    def form_valid(self, form):
        from ..push import SESSION_KEY
        self.request.session.pop("wrong_passwords", None)
        form.user.keep_push = self.request.session.get(SESSION_KEY) or ()   # this phone stays (see access.py)
        response = super().form_valid(form)
        if getattr(form.user, "keys_stopped", 0):
            messages.warning(self.request, "مفاتيح الـAPI بتاعتك اتوقفت مع كلمة السر القديمة. شغّل اللي محتاجه من صفحة الـAPI.")
        Profile.objects.filter(user=self.request.user, must_change_password=True).update(must_change_password=False)
        return response
