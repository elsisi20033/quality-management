"""The app's data (the database tables), one file per part of the app:

- reports.py: the kinds of report (quality, maintenance, visits, ...) and their settings
- branches.py: branches, items and how items are rated
- evaluations.py: the reports filled in, their lines and photos, and their change history
- notifications.py: notifications, push subscriptions, reminders already sent and the alerts' settings
- departments.py: the company's departments (الجودة، التشغيل، الدليفري، الكول سنتر...)
- accounts.py: jobs, people's profiles, API keys and the Claude (OAuth) connection
- passkeys.py: the devices people sign in from with a finger or a face
- tracking.py: shifts and the phone's location during a shift
- approval.py: corrective actions, the cause types and the approval settings
- owned.py: the corrective action of an item another department answers for (e.g. delivery)
- planning.py: the visit plan and the targets
- periodic.py: the weekly and monthly reports for management
- suppliers.py: receiving goods from suppliers
- complaints.py: customer complaints and the lists of the complaint screen
- complaint_depts.py: the corrective action a department owes on a complaint put on it, and its replies
- system.py: the server, the system log and protection against attacks
- errors.py: «الأخطاء»: what broke in the app
- exports.py: the PDF and Excel reports people asked for, made in the background
- general.py: «الإعدادات العامة»: grades, weekend, night visits, photos, location, plan, server limits
- early.py: the early warnings (a branch's rating dropped, its complaints rose) and their settings
- absent.py: people who don't open the app, the work stopped at them, and their settings
- spelling.py: the settings of the AI spelling correction
- claims.py: «البلاغات»: faults reported to maintenance before a visit, their photos, log and settings
- bakery.py: «أوردرات العيش»: the breads, the times and deadlines, the fixed schedule, what each branch asked for, the settings
- legal.py: «المحاضر» of the legal affairs: the records, their rulings and the lists of penalties and endings
- stoppages.py: «توقف العمل»: each time a branch or the call centre stopped working and why, the reasons and the settings
- stockouts.py: «لاست المنتجات»: the products, when each ran out in a branch and was back, and the settings
- guides.py: «فيديوهات الشرح»: the explainer videos, who watched each one, and the settings
- builder.py: reports people build themselves in «صانع التقارير», saved and shared
- deleted.py: what was deleted (other than reports), kept so it can be restored from «المحذوفات»

Everything is imported here, so the rest of the app keeps writing `from .models import Branch`."""
from .reports import (
    RATING_CHOICES, LOCATION_TYPES, BUILTIN_REPORTS, BUILTIN_SCALES, BUILTIN_DEFAULTS, tone, report_of, any_report,
    week_start, PERIODS, AUDIENCES, WEEKDAYS, WEEK_ORDER, MODES, ReportType, _types, forget_report_types,
    report_types, rtype, report_label, _Labels, REPORT_LABELS,
)
from .branches import (
    Branch, Item, _num, range_label, ItemScope, items_for_type, RatingScale, Scales, default_scale,
)
from .evaluations import (
    VISIT_STATUSES, OPEN_STATUSES, is_night_time, LiveEvaluations, Evaluation,
    EvaluationLine, photo_path, LinePhoto, _delete_photo_file, EvaluationChange,
)
from .notifications import (
    NotificationQuerySet, Notification, PushKey, PushSubscription, ReminderSent, SubmissionReceipt,
    AlertSetting,
)
from .departments import Department
from .accounts import ApiToken, Role, _roles_changed, Profile, OAuthClient, OAuthCode, OAuthToken
from .passkeys import Passkey
from .tracking import Shift, LocationPing
from .approval import (
    CauseType, CorrectiveAction, ActionPhoto, _delete_action_photo_file, ApprovalPolicy, Delegation,
)
from .owned import DeptAction
from .planning import PlannedVisit, Target
from .early import EarlySettings, EarlyWarning
from .absent import AbsentPerson, AbsentSettings
from .spelling import SpellingSettings
from .claims import (Claim, ClaimBatch, ClaimEvent, ClaimPhoto, ClaimPolicy, ClaimSettings, ClaimStaffProblem,
                     ClaimUrgency, MaintenanceType)
from .legal import LegalCase, LegalEnding, LegalPenalty
from .hr import HealthCheck, HrBranch, HrEmployee, HrSettings
from .periodic import (
    DigestSettings, digest_path, WeeklyDigest, _delete_digest_file, _monthly_roles, _monthly_branch_roles,
    MonthlySettings, monthly_path, MonthlyReport, _delete_monthly_file, MonthlySummary,
)
from .suppliers import (
    Product, Supplier, REASON_GROUPS, REJECT_GROUPS, RejectReason, SupplierReport, supplier_photo_path,
    SupplierPhoto,
)
from .complaints import (
    COMPLAINT_OPTION_KINDS, COMPLAINT_OPTION_FLAGS, ComplaintOption, ComplaintResponsible,
    ComplaintType, ComplaintCause, Complaint, complaint_photo_path, ComplaintPhoto, ComplaintEvent, CHARGE_CHOICES,
    complaint_video_path, ComplaintVideo, company_paid, CARE_CENTRE, EMPLOYEE_PAYERS, VERIFIED_CHOICES, UNVERIFIED_LABEL,
    SAFETY_STAFF_NOTE, COMPLAINT_TIME_CHOICES, COMPLAINT_BAND_CHOICES, ComplaintTimeSettings,
)
from .complaint_depts import ComplaintDeptAction, ComplaintReply
from .general import GeneralSettings
from .exports import EXPORT_FORMATS, EXPORT_STATUSES, export_path, ReportExport, _delete_export_file
from .system import ResourceSample, ClockBeat, AuditEntry, SecuritySettings, LoginEvent, PageHit, BlockedIP
from .errors import AppError
from .bakery import (
    BakeryBatch, BakeryRound, BakerySettings, BreadGroup, BreadOrder, BreadOrderLine, BreadStanding, BreadType,
)
from .stockouts import MenuProduct, ProductGroup, Stockout, StockoutSettings
from .guides import GuideSettings, GuideVideo, GuideView
from .stoppages import Stoppage, StoppageReason, StoppageSettings
from .builder import SavedReport
from .deleted import DeletedRecord
