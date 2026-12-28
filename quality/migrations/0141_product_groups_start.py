"""Puts the products there now in the starting groups: the shawarma, the breads and the drinks, and the rest in
«الأساسي». Changed afterwards from «الإعدادات › لاست المنتجات»."""
from django.db import migrations

BASIC, SHAWARMA, BREAD, DRINKS = GROUPS = ["الأساسي", "الشاورما", "العيش", "المشروبات"]
# what a product's name starts with → its group; anything else is «الأساسي»
STARTS = [("شاورما", SHAWARMA), ("عيش", BREAD), ("رايب", DRINKS), ("مانجو", DRINKS), ("سوبيا", DRINKS),
          ("V Cola", DRINKS), ("مياه", DRINKS)]


def group_of(name):
    return next((group for start, group in STARTS if name.startswith(start)), BASIC)


def start(apps, schema_editor):
    Group, Product = apps.get_model("quality", "ProductGroup"), apps.get_model("quality", "MenuProduct")
    groups = {name: Group.objects.get_or_create(name=name, defaults={"order": order})[0]
              for order, name in enumerate(GROUPS, 1)}
    for product in Product.objects.filter(group=None):
        product.group = groups[group_of(product.name)]
        product.save(update_fields=["group"])


class Migration(migrations.Migration):

    dependencies = [("quality", "0140_product_groups")]

    operations = [migrations.RunPython(start, migrations.RunPython.noop)]
