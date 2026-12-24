# تطبيق تقييم الجودة — نسخة مبدئية (MVP-0)


التشغيل على Docker (PostgreSQL + nginx) وبيئة الـ staging والـ CI: [docs/DOCKER.md](docs/DOCKER.md)

## التشغيل
```bash
cd ~/quality-app
.venv/bin/python manage.py runserver        # this computer only; for the network: ./run-lan.sh
```
- تقييم جديد: http://127.0.0.1:8000/
- سجل التقييمات: http://127.0.0.1:8000/evaluations/
- الفروع والبنود (لصق من الإكسيل): http://127.0.0.1:8000/setup/  ← محتاجة دخول admin
- لوحة الإدارة: http://127.0.0.1:8000/admin/

كلمة سر admin في `.admin-password.txt` — غيّرها: `.venv/bin/python manage.py changepassword admin`

## التشغيل على الشبكة الداخلية
```bash
./run-lan.sh
```
بيطبع اللينك (مثلاً http://192.168.1.10:8000/). لو الأجهزة التانية مش شايفاه، افتح البورت في الـ firewall للشبكة الداخلية بس:
```bash
sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp
```

## قاعدة الحساب
درجة البند = الدرجة العظمى × (2 → 100% ، 1 → 50% ، 0 → 0). نسبة الفرع = مجموع الدرجات ÷ مجموع الدرجات العظمى.

## الاختبارات
```bash
.venv/bin/python manage.py test quality
```

## تقارير PDF
من صفحة «التقييمات» → اختار الفرع والفترة → «تقرير PDF».
بيستخدم WeasyPrint، ومحتاج على السيرفر: مكتبة Pango + خطوط عربي (Noto Sans Arabic / Noto Kufi Arabic).
على Ubuntu/Debian: `sudo apt install libpango-1.0-0 libpangoft2-1.0-0 fonts-noto-core`

## التشغيل الحالي: Docker + PostgreSQL
من 2026-11-30 التطبيق شغال على Docker (`deploy/docker.sh prod ps`). التفاصيل والرجوع: [docs/DOCKER.md](docs/DOCKER.md).
الـ systemd اللي تحت متوقف، ومتسيب كطريقة رجوع بس.

## التشغيل كـ Service (الطريقة القديمة — متوقفة)
```bash
./deploy/install-service.sh            # تثبيت/تحديث وتشغيل
systemctl --user status quality-app    # الحالة
systemctl --user restart quality-app   # إعادة تشغيل (بعد أي تعديل في الكود أو اللوجو)
journalctl --user -u quality-app -f    # اللوج
```
الإعدادات في `.env` (اتعمل تلقائي). السيرفر gunicorn على البورت 8000.

## Tailscale Funnel (فتح التطبيق على الإنترنت)
```bash
./deploy/funnel-on.sh --docker   # (Docker) https://<اسم-الجهاز>.<tailnet>.ts.net:8443
./deploy/funnel-off.sh    # قفله من على الإنترنت
```
- بورت 443 مستخدم في `tailscale serve` تاني على الجهاز، علشان كده التطبيق على 8443.
- على العنوان العام: `/admin/` مقفول، وبعد 5 محاولات دخول غلط الحساب بيتقفل 15 دقيقة.
- لوحة `/admin/` متاحة من الشبكة الداخلية بس: http://192.168.1.10:8000/admin/

## إضافة موظف ومشاركة بياناته على واتساب
المستخدمين ← «+ مستخدم جديد» ← «🎲 اعمل كلمة سر مؤقتة» ← حفظ ← «إرسال على واتساب».
- كلمة السر المؤقتة بتظهر مرة واحدة بس (مش متخزنة)، وأول ما الموظف يدخل لازم يغيّرها.
- رقم الموبايل (01xxxxxxxxx) بيتحوّل لرقم واتساب تلقائي؛ لو فاضي واتساب بيسألك تبعت لمين.
- نسيان كلمة السر: افتح المستخدم واكتب/ولّد كلمة سر جديدة واحفظ → نفس صفحة المشاركة.

## كارت الـ QR للفروع
`.venv/bin/python deploy/make_qr_card.py --url https://<عنوان البرنامج>/ [--short <لينك مختصر>] [--logo <صورة>]`
بيعمل `docs/qr/quality-qr-card.pdf` (A4، كارتين للقص). الفولدر ده مش بيترفع على GitHub.
