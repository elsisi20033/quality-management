# التشغيل على Docker (PostgreSQL + nginx) وبيئة الـ Staging

## المكونات (`docker-compose.yml`)
| الخدمة | الدور |
|---|---|
| `db` | PostgreSQL 17 (volume `pgdata`) |
| `web` | Django + gunicorn، بيعمل `migrate` لوحده مع كل تشغيل |
| `mcp` | الـ MCP لـ Claude (نفس الـ image) |
| `clock` | المهام اللي بميعاد كل دقيقة: مواعيد الاعتماد والتصعيد، التذكيرات، التقرير الأسبوعي والشهري (`quality/clock.py`). لو وقفت، الصفحات بتعمل الشغل ده لما حد يفتحها، و«موارد الجهاز» بتقول إنها واقفة |
| `nginx` | الواجهة: `/` للتطبيق، `/mcp` للـ MCP، والصور (volume `media`) |

**الصور محمية:** Django يتأكد إن المستخدم داخل وإن الفرع من صلاحياته، وبعدها nginx يبعت الملف
(`X-Accel-Redirect`). أي مسار مش صورة مسجّلة في قاعدة البيانات بيرجع 404.

## بيئتين على نفس الجهاز
| البيئة | ملف الإعدادات | البورت | مفتوحة لمين |
|---|---|---|---|
| `prod` | `.env.prod` | 8000 | الشبكة + Tailscale Funnel |
| `staging` | `.env.staging` | 8100 | الشبكة الداخلية / tailnet بس (من غير Funnel) |

**البورت مقفول على الجهاز نفسه** (`HTTP_BIND=127.0.0.1` في الملف الجديد) والدخول من لينك https بتاع Tailscale، علشان
الباسوردات متتقريش على الشبكة. لو لازم تفتحه للشبكة الداخلية بـ http: خلّيها `HTTP_BIND=0.0.0.0`.

كل بيئة ليها containers وقاعدة بيانات وصور منفصلة تماماً.

**Staging بـ HTTPS (للموبايل):** الموبايل مش بيدي الموقع (الشيفت وخريطة الفريق) غير على لينك https، فالـ staging متاح كمان على
`https://<اسم-الجهاز>.<tailnet>.ts.net:8101/` (جوه الـ tailnet بس — لازم Tailscale على الموبايل):
`tailscale serve --bg --https=8101 http://127.0.0.1:8100` (مش 8100 نفسه، لأن الـ Docker ماسك البورت ده على كل الكروت)،
واللينك ده مكتوب في `DJANGO_CSRF_TRUSTED_ORIGINS` في `.env.staging`.
لو الـ `web` اتعمله recreate لوحده (تغيير في `.env.staging`) وفضلت صفحة «جاري التحديث» ظاهرة: `deploy/docker.sh staging exec nginx nginx -s reload`.

```bash
deploy/make-docker-env.sh staging          # مرة واحدة: بيكتب .env.staging (كلمات سر عشوائية)
deploy/docker.sh staging up -d --build     # تشغيل / تحديث بعد أي تعديل في الكود
deploy/docker.sh staging ps                # الحالة
deploy/docker.sh staging logs -f web       # اللوج
deploy/docker.sh staging down              # إيقاف (البيانات بتفضل)
deploy/docker.sh staging down -v           # إيقاف ومسح البيانات خالص
```

نسخ البيانات الحالية (SQLite + الصور) لبيئة فاضية، مع مقارنة عدد الصفوف في الآخر:
```bash
deploy/sqlite-to-docker.sh staging
```
ملف SQLite بيتقري بس ومش بيتعدّل. التصدير نفسه بيتمسح لما عدد الصفوف يطلع واحد.

## الانتقال من الـ systemd للـ Docker (prod) — خطوة بخطوة
1. جرّب على staging الأول (اللي فات) وافتح http://127.0.0.1:8100/ على السيرفر (أو لينك الـ https) وراجع.
2. `deploy/make-docker-env.sh prod` ← بياخد أسماء الهوستات والمفتاح السري من `.env` الحالي، فمحدش بيتعمله خروج.
3. وقّف الخدمة القديمة: `systemctl --user disable --now quality-app quality-mcp`
4. `deploy/docker.sh prod up -d --build` ثم `deploy/sqlite-to-docker.sh prod`
5. `deploy/funnel-on.sh --docker` (الـ `/mcp` بقى بيعدّي من nginx على 8000)
6. جرّب الدخول والصور والتقرير من الموبايل.

**الرجوع لو فيه مشكلة:** `deploy/docker.sh prod down` ← `systemctl --user enable --now quality-app quality-mcp` ← `deploy/funnel-on.sh`.
ملف `db.sqlite3` مالوش أي علاقة بالـ Docker، فالرجوع ليه آمن. بس أي تقييمات اتسجلت على Docker بعد النقل مش هتكون فيه.

**حد الطلبات في nginx:** العنوان الواحد لحد 50 طلب في الثانية (و 500 مرة واحدة)، والزيادة بترجع 429. واسع عن قصد لأن الفرع كله
بيدخل من عنوان واحد. الرقم في `deploy/nginx/default.conf`. حد كل مفتاح API وكل ربط Claude من «الحماية وسجل الدخول».

**وقت التحديث:** والـ `web` واقف، nginx بيبعت صفحة «جاري تحديث البرنامج» بدل 502 بتاعته، وبتفتح البرنامج لوحدها أول ما يرد.
التطبيق بيكتب الصفحة دي بنفسه (`quality/updating.py`) في `media/updating/page.html` مع كل تشغيل ومع حفظ الإعدادات، وكلامها من
«الإعدادات › رسالة وقت التحديث». آخر خطوة في الـ deploy هي `nginx -s reload` مش restart، علشان nginx نفسه ميقفش.

**ضغط الصفحات في nginx:** الصفحات وملفات الشكل بتتبعت مضغوطة (`gzip` في `deploy/nginx/default.conf`)، فصفحة فيها بنود كتير بتنزل لحوالي عُشر
حجمها. الصور وملفات PDF والإكسيل مضغوطة أصلًا، وصفحات الدخول والدعوة والـ OAuth مستثنية لأن فيها أكواد بتتستخدم مرة واحدة.

## الرجوع للنسخة السابقة من البرنامج
من GitHub: **Actions ← Rollback ← Run workflow**، واختار `prod` أو `staging`. بيرجّع النسخة اللي كانت شغّالة قبل آخر نشر من غير بناء
(الـ image بتاعتها محفوظة على السيرفر)، وبياخد نسخة احتياطية من prod الأول. **البيانات بتفضل زي ما هي.**
- محفوظ آخر 3 نسخ اشتغلت كويس قبل الحالية. كل دوسة بترجّع نسخة كمان. النسخة اللي مقامتش مابتتحسبش.
- أول رجوع متاح بعد ما نسختين يتنشروا بالسكربت الجديد (اللي قبل كده الـ image بتاعتها مش محفوظة).
- **لو النسخة الجديدة غيّرت جداول قاعدة البيانات** بيقف ومابيعملش حاجة، ويكتب أسماء الملفات. حد يراجعها: لو كلها إضافة جداول أو أعمدة
  بتقبل الفراغ، شغّله تاني وعلّم على `reviewed`. لو فيها عمود جديد إجباري أو حاجة اتمسحت، صلّح العيب وانشر بدل ما ترجع.
- على السيرفر بالإيد: `deploy/remote-deploy.sh prod rollback` (وبعد المراجعة: `deploy/remote-deploy.sh prod rollback reviewed`).
- النسخة اللي رجعت منها لسه على `main`: صلّحها قبل النشر الجاي.

## النسخ الاحتياطي التلقائي (قاعدة البيانات + الصور)
`deploy/backup.sh prod` بياخد نسخة من PostgreSQL (`pg_dump`) ومن فولدر الصور، ويتأكد إن النسخة سليمة قبل ما يحتفظ بيها،
ويمسح القديم. النسخ بتتحفظ في `backups/auto/<env>/`:

| المسار | فيه إيه |
|---|---|
| `db/db-YYYYmmdd-HHMMSS.dump` | قاعدة البيانات كاملة (بتتراجع بـ `pg_restore -l` قبل ما تتحفظ) |
| `media/YYYYmmdd-HHMMSS/` | كل الصور. الصور اللي ما اتغيرتش بتبقى hard link للنسخة اللي قبلها، فكل نسخة بتاخد مساحة الصور الجديدة بس |
| `LAST_OK` / `backup.log` | ميعاد آخر نسخة ناجحة، وسطر لكل تشغيل |

**المواعيد:** كل 6 ساعات (3:30 و 9:30 الصبح وبالليل)، وقبل كل نشر على prod.
**الاحتفاظ:** كل نسخ آخر 3 أيام + أول نسخة من كل يوم لآخر 14 يوم + أول نسخة من كل شهر لآخر 6 شهور (`BACKUP_KEEP_ALL` و `BACKUP_KEEP_DAILY` و `BACKUP_KEEP_MONTHLY` في `.env.prod`).
**نسخة برا الجهاز (اختياري):** `BACKUP_COPY_TO=user@host:/path` في `.env.prod` ← بعد كل نسخة بيعمل `rsync` ليها.

**نسخة على جوجل درايف (بعد كل نسخة):** `deploy/setup-gdrive.sh` مرة واحدة على السيرفر. بيسطّب `rclone` لو مش موجود،
ويطلب تشغيل سطر `rclone authorize "drive" "eyJzY29wZSI6ImRyaXZlLmZpbGUifQ"` على جهاز فيه متصفح (ويندوز: `rclone.exe` من
https://rclone.org/downloads/)، تسجّل دخول بحساب جوجل اللي هيشيل النسخ وتلزق السطر اللي يطلع. بعدها بيكتب
`BACKUP_GDRIVE=gdrive:quality-backups/prod` في `.env.prod` ويرفع آخر نسخة كتجربة.
- على الدرايف في فولدر `quality-backups/prod`: ‏`db/` نفس ملفات قاعدة البيانات اللي على الجهاز (نفس الاحتفاظ)،
  و `media/` نسخة واحدة حالية من الصور (بيرفع الصور الجديدة بس؛ اللي اتمسح بيروح سلة مهملات الدرايف 30 يوم).
- الصلاحية `drive.file`: ‏rclone يشوف الملفات اللي هو عملها بس، مش باقي الدرايف.
- لو الرفع فشل النسخة اللي على الجهاز بتفضل سليمة؛ بيتكتب `DRIVE_FAILED` وتظهر في «موارد الجهاز» (جوجل درايف: الرفع فشل).
- رفع آخر نسخة تاني من غير نسخة جديدة: `deploy/backup.sh prod --drive-only`. ‏إيقافه: امسح سطر `BACKUP_GDRIVE` من `.env.prod`.
- **تطبيق جوجل في وضع Testing؟** جوجل بيلغي الربط كل 7 أيام. إعادة الربط: `rclone authorize "drive" "<client_id>" "<client_secret>"`
  على جهاز فيه متصفح، وبعدين `deploy/gdrive-relink.sh prod < token.json` على السيرفر. السكربت بيكتب `DRIVE_LINK_EXPIRES`،
  ولوحة المتابعة و«موارد الجهاز» بيحذّروا قبل ما الربط يخلص بيومين. بعد نشر التطبيق (Publish app، محتاج رابط
  `/privacy/` العام كسياسة خصوصية): `BACKUP_GDRIVE_LINK_DAYS=0` في `.env.prod` وإعادة ربط مرة أخيرة.
- الاسترجاع من الدرايف: `rclone copy gdrive:quality-backups/prod/db/db-<time>.dump backups/` و
  `rclone copy gdrive:quality-backups/prod/media backups/media-from-drive`، وبعدين `deploy/restore.sh` زي تحت.

```bash
deploy/install-backup-timer.sh                     # مرة واحدة، وتاني لو المواعيد اتغيّرت: نسخة كل 6 ساعات وتجربة استرجاع كل شهر
systemctl --user list-timers 'quality-backup@*'    # الميعاد الجاي واللي فات
systemctl --user start quality-backup@prod         # نسخة دلوقتي
journalctl --user -u quality-backup@prod           # اللوج
cat backups/auto/prod/LAST_OK
```

**تجربة الاسترجاع كل شهر** (`deploy/restore-test.sh`، يوم 1 الساعة 5 الصبح): بترجّع آخر نسخة في قاعدة بيانات مؤقتة لوحدها، وتتأكد إن الجداول
والناس والفروع رجعت وإن الصور موجودة في النسخة، وتمسح المؤقتة. مابتلمسش البرنامج ولا بتوقّفه. النتيجة في «موارد الجهاز»، ولو فشلت أو
بقالها كتير متعملتش بيظهر تنبيه في لوحة المتابعة. تجربة دلوقتي: `systemctl --user start quality-restore-test@prod`.

**الاسترجاع** (`deploy/restore.sh`): بيحفظ قاعدة البيانات الحالية الأول في `backups/before-restore-…dump`، يوقف التطبيق،
يرجّع النسخة، ويشغّل التطبيق تاني. جرّبه على staging بنسخة من prod:
```bash
deploy/restore.sh staging backups/auto/prod/db/db-<time>.dump backups/auto/prod/media/<time> --yes
deploy/restore.sh prod    backups/auto/prod/db/db-<time>.dump --yes-prod     # prod محتاج --yes-prod
```

## موارد الجهاز (الإعدادات ← موارد الجهاز)
صفحة لمدير النظام (صلاحية «🖥 موارد الجهاز» في جدول الصلاحيات، ومش متعلّمة لحد غيره) فيها: المعالج والحمل، الذاكرة والـ Swap،
مساحة كل قرص، الحرارة والكهربا لو الجهاز بيبيّنها، حجم قاعدة البيانات والصور والنسخ الاحتياطية، حالة الخدمات (قاعدة البيانات و MCP و nginx)،
وآخر نسخة احتياطية تلقائية. ولو فيه ضغط بيظهر تنبيه فوق لوحة المتابعة.
- مفيش حاجة تتسطّب على الجهاز: من جوه الـ container ‏`/proc` و `/sys` بيورّوا أرقام الجهاز كله. فولدر `backups/` متوصّل للـ web للقراءة بس.
- قراءة كل 5 دقايق في thread جوه واحد من عمّال gunicorn، ونحتفظ بآخر 72 ساعة بس (حوالي 860 سطر). أحجام الفولدرات بتتحسب كل ساعة.
- الإعدادات (في `.env.<env>`، اختياري): `MONITOR_INTERVAL=300`، `MONITOR_KEEP_HOURS=72`، `MONITOR_OFF=1` يوقف القراءات،
  `MONITOR_SERVICES=host:port=اسم,…` الخدمات اللي تتشيك.
- لو «النسخ الاحتياطية: مش متاحة»: الفولدر `backups/` مقفول على يوزر تاني غير uid 1000 اللي التطبيق شغّال بيه.
- لوحة المتابعة بتنبّه مدير النظام لو فولدر النسخ مش بيتفتح، أو مفيش ولا نسخة، أو آخر نسخة قديمة (الحدود من «الإعدادات العامة › حدود الجهاز»).
- `mcp` شغّال في container لوحده ومش شايف فولدر `backups/` (عن قصد): بيجيب حالة النسخ من آخر قراءة سجّلها الـ web (`read_at`).

## CI (GitHub Actions)
`.github/workflows/ci.yml` بيشتغل مع كل push على `main` ومع كل Pull Request:
- الاختبارات على PostgreSQL وعلى SQLite.
- `makemigrations --check` (مفيش migration ناقصة).
- بناء الـ Docker image والتأكد إن إعدادات nginx سليمة.
