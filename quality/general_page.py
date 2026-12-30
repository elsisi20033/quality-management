"""The page «الإعدادات › الإعدادات العامة»: the numbers the whole app works with, in sections (GeneralSettings; read
through general.py)."""
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from . import updating
from .images import InvalidImage, shrink
from .complaints.videos import KIND_CHOICES as VIDEO_KIND_CHOICES
from .models import WEEKDAYS, GeneralSettings
from .models.general import _server_limits
from .order_list import OrderListField
from .permissions import can, require

# (key, icon, title, the fields people change, the ones under «اختيارات أكتر»). The key is the section's anchor on the
# page (#gen-<key>), and ?s=<key>,<key> opens the page with these sections only (the cards of «الإعدادات», hub/)
SECTIONS = [
    ("brand", "🏷", "اسم البرنامج واللوجو", ["app_name", "logo"], ["theme_color"]),
    ("motion", "👆", "حركة الواجهة", ["motion", "sheets"], ["instant", "skeletons", "haptics"]),
    ("easier", "⚡", "تسهيل الاستخدام", ["easy_next", "easy_approve", "easy_undo", "easy_search", "easy_changes",
                                         "easy_last_time", "easy_answers", "easy_draw", "easy_live", "easy_goal"],
     ["undo_seconds", "search_rows", "note_tips", "note_tips_days", "live_seconds", "pages_ahead"]),
    ("grades", "🎯", "الدرجات والأهداف", ["grade_good", "grade_mid"], ["target_near"]),
    ("ontime", "⏱", "الإجراءات التصحيحية في وقتها", ["ontime_good", "ontime_mid"], []),
    ("suppliers", "🚚", "نسبة رفض الموردين", ["reject_good", "reject_mid"], []),
    ("week", "📅", "أيام الإجازة والزيارة الليلية", ["weekend", "night_from", "night_to"], []),
    ("photos", "📷", "الصور والفيديو", ["photos_item", "photos_action", "photos_complaint", "videos_complaint"],
     ["photos_supplier", "photos_report", "image_side", "image_quality", "upload_mb", "video_mb", "video_kinds"]),
    ("geo", "📍", "مكان الموبايل والاتصال", ["geo_accuracy_m"],
     ["geo_stale_min", "geo_same_place_m", "online_minutes"]),
    ("analysis", "📊", "الخطة واللوحة والتحليل", ["dashboard_period", "analysis_period", "plan_days"],
     ["analysis_top", "problem_branches", "procedure_rate", "capa_suggestions", "dash_capa", "dash_capa_rows", "dash_days"]),
    ("dashboard", "🧩", "ترتيب لوحة المتابعة", ["dash_order"], []),
    ("menu", "☰", "ترتيب القايمة الرئيسية", ["menu_order", "menu_phone", "menu_own"], []),
    ("followup", "🧭", "الشكاوى في الزيارات واقتراحات الخطة", ["complaint_days", "plan_suggest"],
     ["plan_per_branch", "plan_per_day", "plan_w_recurring", "plan_w_complaint", "plan_w_grade", "plan_w_days"]),
    ("builder", "📐", "صانع التقارير", ["builder_sources"],
     ["builder_days", "builder_rows", "builder_pdf_rows", "builder_screen", "builder_chart"]),
    ("offline", "📴", "الفتح من غير نت", ["offline_visits", "offline_capa", "offline_hours"], ["offline_days"]),
    ("exports", "📄", "تقارير PDF والإكسيل", ["export_background", "export_keep_days"],
     ["export_parallel", "export_stuck_min", "export_reports", "export_waiting"]),
    ("updating", "🔄", "رسالة وقت التحديث", ["update_title", "update_text"], ["update_sent_text", "update_seconds"]),
    ("errors", "🐞", "أخطاء البرنامج", ["errors_keep_days"], []),
]
# the sections that set where green and yellow start: (the green field, the yellow field, whether less is better).
# The page draws the colours under them as they are typed (settings/_scale.html, settings.js)
SCALES = {"grades": ("grade_good", "grade_mid", False), "ontime": ("ontime_good", "ontime_mid", False),
          "suppliers": ("reject_good", "reject_mid", True)}
SERVER = ("server", "🖥", "حدود موارد الجهاز")

# the most one request may carry (deploy/nginx/default.conf: client_max_body_size 300m), with room for the rest of the form
UPLOAD_LIMIT_MB = 290

# the readings of «موارد الجهاز» and their names, for the server section
SERVER_READINGS = [("cpu", "المعالج (%)"), ("load", "الحمل لكل نواة"), ("mem", "الذاكرة (%)"), ("swap", "الـSwap (%)"),
                   ("disk", "المساحة (%)"), ("temp", "الحرارة (°)"), ("db_ms", "رد قاعدة البيانات (ملّي ثانية)"),
                   ("backup", "عمر آخر نسخة احتياطية (ساعة)"),
                   ("restore_test", "آخر تجربة استرجاع للنسخة (يوم)")]


def _periods(presets):
    return [(k, v) for k, v in presets.items() if k != "custom"]


class GeneralForm(forms.ModelForm):
    weekend = forms.TypedMultipleChoiceField(
        label="أيام الإجازة", required=False, coerce=int, widget=forms.CheckboxSelectMultiple,
        choices=list(enumerate(WEEKDAYS)),
        help_text="الأيام دي مش بتتحسب في مدد الاعتماد لما «أيام العمل بس» تكون شغالة.")
    video_kinds = forms.MultipleChoiceField(
        label="أنواع الفيديو المسموحة في الشكوى", required=False, widget=forms.CheckboxSelectMultiple,
        choices=VIDEO_KIND_CHOICES, help_text="الآيفون بيصوّر MOV، والأندرويد MP4 أو 3GP.")

    class Meta:
        model = GeneralSettings
        exclude = ["server_limits", "updated_at"]

    def __init__(self, *args, only=None, **kwargs):
        """`only`: the keys of the sections on the page (None = all). The other fields are left out of the form, so
        saving keeps them as they are."""
        from .analysis import PRESETS as ANALYSIS
        from .builder import SOURCES
        from .dashboard_layout import BLOCKS
        from .dashboard import PRESETS as DASHBOARD
        from .main_menu import LINKS
        super().__init__(*args, **kwargs)
        self.fields["dashboard_period"] = forms.ChoiceField(label="فترة اللوحة لما تتفتح", choices=_periods(DASHBOARD))
        self.fields["analysis_period"] = forms.ChoiceField(label="فترة التحليل لما يتفتح", choices=_periods(ANALYSIS))
        self.fields["builder_sources"] = forms.MultipleChoiceField(
            label="البيانات اللي تتاخد في صانع التقارير", required=False, widget=forms.CheckboxSelectMultiple,
            choices=[(key, s.label) for key, s in SOURCES.items()],
            help_text="اللي مش متعلّم مبيظهرش في صانع التقارير لحد.")
        self.fields["dash_order"] = OrderListField(
            label="ترتيب أجزاء لوحة المتابعة", required=False, choices=[(key, name) for key, name, _ in BLOCKS],
            help_text="اسحب الجزء أو استخدم الأسهم، وبعدين احفظ. الأجزاء اللي جنب بعض في الشاشة الكبيرة: "
                      "اتجاه النسبة وترتيب الفروع والبنود والأقسام، لو اتنين منهم ورا بعض.")
        self.fields["menu_order"] = OrderListField(
            label="ترتيب أيقونات القايمة", required=False, choices=LINKS,
            help_text="ده الترتيب اللي بيبدأ بيه كل الناس. كل واحد بيشوف الأيقونات اللي صلاحياته تسمح بيها بس، "
                      "فلو ناقصه أيقونة اللي بعدها بتاخد مكانها.")
        for name, field in self.fields.items():
            if isinstance(field, forms.IntegerField):
                field.widget.attrs.update({"class": "input num", "inputmode": "numeric"})
            elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.MultipleChoiceField):
                field.widget.attrs.update({"class": "input"})
            elif isinstance(field, forms.CharField) and not isinstance(field, forms.MultipleChoiceField):
                field.widget.attrs.update({"class": "input"})
        self.fields["theme_color"].widget.input_type = "color"   # the phone's colour picker
        self.fields["logo"].widget.attrs.update({"class": "input", "accept": "image/png,image/jpeg,image/webp"})
        # two boxes per reading of the server: yellow from / red from
        saved = (self.instance.server_limits or {}) if self.instance else {}
        for key, label in SERVER_READINGS:
            warn, crit = saved.get(key) or _server_limits()[key]
            for part, value, word in (("warn", warn, "أصفر من"), ("crit", crit, "أحمر من")):
                self.fields[f"lim_{key}_{part}"] = forms.DecimalField(
                    label=f"{label}: {word}", initial=value, min_value=0, max_digits=8, decimal_places=2,
                    widget=forms.NumberInput(attrs={"class": "input num", "step": "any"}))
        self.only = only
        shown = {name for _, _, _, basic, more in self._sections() for name in (*basic, *more)}
        for name in [n for n in self.fields if n not in shown]:
            del self.fields[name]

    def _sections(self):
        """The sections of SECTIONS on this page, the server's limits last (names, not fields)."""
        limits = [f"lim_{key}_{part}" for key, _ in SERVER_READINGS for part in ("warn", "crit")]
        return [s for s in [*SECTIONS, (*SERVER, [], limits)] if self.only is None or s[0] in self.only]

    def sections(self):
        """The sections for the page: {"key", "icon", "title", "basic", "more", "wrong"}, with the bound fields."""
        out = []
        for key, icon, title, basic, more in self._sections():
            basic, more = [self[n] for n in basic], [self[n] for n in more]
            out.append({"key": key, "icon": icon, "title": title, "basic": basic, "more": more, "scale": self._scale(key),
                        "wrong": any(f.errors for f in basic + more), "more_wrong": any(f.errors for f in more)})
        return out

    def _scale(self, key):
        """The colours drawn under a section of SCALES: its two boxes and which way is better (None for the others)."""
        if key not in SCALES:
            return None
        good, mid, less_is_better = SCALES[key]
        return {"good": self[good], "mid": self[mid], "less": less_is_better}

    def clean_logo(self):
        """A new logo is opened whole: a damaged one would break every page that shows it."""
        logo = self.cleaned_data.get("logo")
        if logo and "logo" in self.changed_data:
            try:
                shrink(logo)
            except InvalidImage as e:
                raise forms.ValidationError(str(e)) from e
            logo.seek(0)
        return logo

    def clean(self):
        data = super().clean()
        good, mid = data.get("grade_good"), data.get("grade_mid")
        if good is not None and mid is not None and mid >= good:
            self.add_error("grade_mid", "لازم تكون أقل من «ممتاز من».")
        good, mid = data.get("ontime_good"), data.get("ontime_mid")
        if good is not None and mid is not None and mid >= good:
            self.add_error("ontime_mid", "لازم تكون أقل من الأخضر.")
        good, mid = data.get("reject_good"), data.get("reject_mid")
        if good is not None and mid is not None and mid <= good:
            self.add_error("reject_mid", "لازم تكون أكبر من الأخضر.")
        if len(data.get("weekend") or []) >= 7:
            self.add_error("weekend", "لازم يفضل يوم شغل واحد على الأقل.")
        videos, video_mb = data.get("videos_complaint"), data.get("video_mb")
        if videos and not data.get("video_kinds"):
            self.add_error("video_kinds", "اختار نوع واحد على الأقل، أو خلّي «أقصى فيديوهات» 0.")
        photos, photo_mb = data.get("photos_complaint"), data.get("upload_mb")
        if None not in (videos, video_mb, photos, photo_mb) and videos * video_mb + photos * photo_mb > UPLOAD_LIMIT_MB:
            self.add_error("video_mb", f"الشكوى بكل صورها وفيديوهاتها لازم تكون أقل من {UPLOAD_LIMIT_MB} ميجا "
                                       f"(دلوقتي {videos * video_mb + photos * photo_mb}). قلّل الحجم أو العدد.")
        for key, label in SERVER_READINGS:
            warn, crit = data.get(f"lim_{key}_warn"), data.get(f"lim_{key}_crit")
            if warn is not None and crit is not None and warn >= crit:
                self.add_error(f"lim_{key}_crit", "لازم يكون أكبر من الأصفر.")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        if "lim_cpu_warn" in self.fields:
            obj.server_limits = {key: [_plain(self.cleaned_data[f"lim_{key}_warn"]),
                                       _plain(self.cleaned_data[f"lim_{key}_crit"])] for key, _ in SERVER_READINGS}
        if commit:
            obj.save()
        return obj


def _plain(value):
    """A Decimal as a JSON number: 90 stays 90, 1.5 stays 1.5."""
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else float(value)


def _chosen_sections(request):
    """The sections asked for with ?s=grades,week (None = every section)."""
    keys = {s[0] for s in SECTIONS} | {SERVER[0]}
    return [k for k in request.GET.get("s", "").split(",") if k in keys] or None


@require("general.view")
def general_settings(request):
    s = GeneralSettings.get()
    if request.method == "POST" and not can(request.user, "general.edit"):
        raise PermissionDenied
    only = _chosen_sections(request)
    sent = request.method == "POST"   # a section with only a switch, turned off, sends no field at all
    form = GeneralForm(request.POST if sent else None, request.FILES if sent else None, instance=s, only=only)
    if request.method == "POST" and form.is_valid():
        form.save()
        updating.write()   # its words, the app's name and the logo are written inside it
        messages.success(request, "اتحفظت الإعدادات.")
        return redirect(request.get_full_path())
    return render(request, "quality/general.html", {"form": form, "only": only, "sections": form.sections(),
                                                    "can_edit": can(request.user, "general.edit")})
