"""Claims («البلاغات»): staff claims for human resources, the steps of each kind of claim (its approval, late, the
branch's word), and claims sent together. The hours chosen before are kept. The quickest urgency starts as «عاجل», which
lets a maintenance claim skip its approval."""
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


PROBLEMS = ["نقص عدد", "غياب وتأخير", "محتاج تدريب", "سلوك", "حاجة تانية"]


def start(apps, schema_editor):
    get = lambda name: apps.get_model("quality", name).objects
    old = get("ClaimSettings").order_by("pk").first()
    hours = {"approve_hours": old.approve_hours, "escalate_hours": old.escalate_hours} if old else {}
    for kind in ("maintenance", "operations", "staff"):
        get("ClaimPolicy").create(kind=kind, urgent_skips=kind == "maintenance", **hours)
    quickest = get("ClaimUrgency").filter(active=True).order_by("hours", "pk").first()
    if quickest:
        quickest.urgent = True
        quickest.save(update_fields=["urgent"])
    for order, name in enumerate(PROBLEMS, 1):
        get("ClaimStaffProblem").create(name=name, order=order)


class Migration(migrations.Migration):

    dependencies = [
        ('quality', '0105_security_limits'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ClaimPolicy',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('maintenance', 'صيانة'), ('operations', 'تشغيل'), ('staff', 'عمالة')], max_length=12, unique=True, verbose_name='النوع')),
                ('approve', models.BooleanField(default=True, help_text='لو مقفول، بيروح للإدارة المسؤولة على طول.', verbose_name='البلاغ يستنى اعتماد')),
                ('urgent_skips', models.BooleanField(default=False, help_text='بيوصل للإدارة فوراً، والمعتمد بيوصله تنبيه.', verbose_name='العاجل يعدّي من غير اعتماد')),
                ('jobs', models.JSONField(blank=True, default=list, help_text='لو مااخترتش، كل اللي معاه صلاحية «البلاغات: يعتمد» في الفرع.', verbose_name='مين بيعتمد')),
                ('approve_hours', models.PositiveIntegerField(default=24, help_text='البلاغ العاجل بياخد مدته الأقصر.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(2000)], verbose_name='الاعتماد خلال (ساعة)')),
                ('escalate_hours', models.PositiveIntegerField(default=24, help_text='من وقت ما الميعاد يعدي.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(2000)], verbose_name='تصعيد لو فضل متأخر (ساعة)')),
                ('photo_after', models.BooleanField(default=False, help_text='لازم قبل ما المشكلة تتعلّم إنها اتحلت.', verbose_name='صورة بعد الحل')),
                ('branch_confirms', models.BooleanField(default=True, help_text='لو مقفول، البلاغ بيتقفل أول ما الإدارة تحل المشكلة.', verbose_name='الفرع يأكد إن المشكلة اتحلت')),
            ],
            options={
                'verbose_name': 'خطوات اعتماد البلاغات',
                'verbose_name_plural': 'خطوات اعتماد البلاغات',
            },
        ),
        migrations.CreateModel(
            name='ClaimStaffProblem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=40, unique=True, verbose_name='الاسم')),
                ('order', models.PositiveSmallIntegerField(default=0, verbose_name='الترتيب')),
                ('active', models.BooleanField(default=True, verbose_name='شغّال')),
            ],
            options={
                'verbose_name': 'نوع مشكلة عمالة (البلاغات)',
                'verbose_name_plural': 'أنواع مشاكل العمالة (البلاغات)',
                'ordering': ['order', 'id'],
            },
        ),
        migrations.AddField(
            model_name='claim',
            name='staff_count',
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='العدد المطلوب'),
        ),
        migrations.AddField(
            model_name='claim',
            name='staff_shift',
            field=models.CharField(blank=True, max_length=40, verbose_name='الشيفت'),
        ),
        migrations.AddField(
            model_name='claimsettings',
            name='hr_department',
            field=models.ForeignKey(blank=True, help_text='من غيرها بلاغ العمالة مش بيظهر للفروع.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='quality.department', verbose_name='إدارة الموارد البشرية'),
        ),
        migrations.AddField(
            model_name='claimsettings',
            name='max_problems',
            field=models.PositiveIntegerField(default=10, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(30)], verbose_name='أقصى عدد مشاكل في البلاغ المجمع'),
        ),
        migrations.AddField(
            model_name='claimsettings',
            name='staff_on',
            field=models.BooleanField(default=True, help_text='بيشوفها الفرع، واللي بيوافق عليها، والموارد البشرية بس.', verbose_name='بلاغات العمالة شغالة'),
        ),
        migrations.AddField(
            model_name='claimurgency',
            name='urgent',
            field=models.BooleanField(default=False, verbose_name='عاجل'),
        ),
        migrations.AlterField(
            model_name='claim',
            name='kind',
            field=models.CharField(choices=[('maintenance', 'صيانة'), ('operations', 'تشغيل'), ('staff', 'عمالة')], default='maintenance', max_length=12, verbose_name='النوع'),
        ),
        migrations.CreateModel(
            name='ClaimBatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('opened_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='اتفتح')),
                ('branch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='quality.branch', verbose_name='الفرع')),
                ('opened_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'بلاغ مجمع',
                'verbose_name_plural': 'البلاغات المجمعة',
            },
        ),
        migrations.AddField(
            model_name='claim',
            name='batch',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='claims', to='quality.claimbatch', verbose_name='البلاغ المجمع'),
        ),
        migrations.RunPython(start, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='claimsettings',
            name='approve_hours',
        ),
        migrations.RemoveField(
            model_name='claimsettings',
            name='escalate_hours',
        ),
    ]
