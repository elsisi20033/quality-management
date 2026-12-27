"""Starting list of «لاست المنتجات»: the main ingredients of the menu (each is in several dishes), not the dishes
themselves. Changed afterwards from «الإعدادات › لاست المنتجات»."""
from django.db import migrations

PRODUCTS = [
    # the main food
    "فول", "فلافل (طعمية)", "بطاطس", "بيوريه", "شيبسي", "بيض", "مسقعة", "باذنجان", "بابا غنوج",
    # meat
    "شاورما لحمة", "شاورما فراخ", "سجق", "بسطرمة", "رومي",
    # cheese
    "جبنة قريش", "جبنة مقلية", "ميكس تشيز", "كيري",
    # bread
    "عيش شامي", "عيش فينو", "عيش رول", "عيش كايزر", "عيش باجيت",
    # vegetables and pickles
    "طماطم", "سلطة", "سلطة تحابيش", "مخلل", "طماطم مخللة", "ليمون معصفر", "حشو الفلافل",
    # sauces and oils
    "طحينة", "تومية", "كاتشب", "مايونيز", "رانش", "باربكيو", "صلصة", "زيت حار", "زيت زيتون", "زبدة",
    # sweet
    "حلاوة", "قشطة", "مربى", "نوتيلا",
    # drinks
    "مانجو", "سوبيا", "V Cola", "مياه معدنية", "رايب باشون فروت", "رايب بلوبيري", "رايب بينك جوافة",
]


def start(apps, schema_editor):
    """Add the ones that aren't there. A name somebody already added stays as they wrote it."""
    MenuProduct = apps.get_model("quality", "MenuProduct")
    for order, name in enumerate(PRODUCTS, 1):
        MenuProduct.objects.get_or_create(name=name, defaults={"order": order})


class Migration(migrations.Migration):

    dependencies = [("quality", "0138_stockout_until")]

    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
