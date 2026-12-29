"""The products under their groups («الأساسي», «العيش» …), and adding, changing and deleting both from the settings page."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404

from .. import undo
from ..models import MenuProduct, ProductGroup

NO_GROUP = "من غير مجموعة"
BIGGEST_ORDER = 9999


def grouped(products):
    """[{"group", "name", "products"}] in the groups' order. Products in no group come last; a group with none of these
    products is left out."""
    by_group = {}
    for product in products:
        by_group.setdefault(product.group_id, []).append(product)
    found = [{"group": group, "name": group.name, "products": by_group[group.pk]}
             for group in ProductGroup.objects.all() if group.pk in by_group]
    if None in by_group:
        found.append({"group": None, "name": NO_GROUP, "products": by_group[None]})
    return found


def _clean_name(text, model):
    return " ".join(text.split())[:model._meta.get_field("name").max_length]


def last_order(model):
    return model.objects.aggregate(last=Max("order"))["last"] or 0


def _chosen_group(request):
    """The group picked in the form, or None."""
    pk = request.POST.get("group", "")
    return ProductGroup.objects.filter(pk=pk).first() if pk.isdecimal() else None


def save_row(request, row):
    """Keep the name and the order written in the form, unless another one has this name."""
    name, order = _clean_name(request.POST.get("name", ""), type(row)), request.POST.get("order", "")
    if not name:
        messages.error(request, "الاسم مطلوب.")
        return
    row.name = name
    if order.isdecimal():
        row.order = min(int(order), BIGGEST_ORDER)
    try:
        with transaction.atomic():
            row.save()
        messages.success(request, f"اتحفظ «{name}».")
    except IntegrityError:
        messages.error(request, f"«{name}» موجود قبل كده.")


def delete_row(request, row):
    row.delete()   # the log keeps a product's name; a group's products stay, in no group
    undo.deleted(request, f"اتمسح «{row.name}».")


def add_products(request):
    """Every line of the box is a product; the ones there already are left as they are."""
    lines = request.POST.get("names", "").splitlines()
    names = list(dict.fromkeys(filter(None, (_clean_name(line, MenuProduct) for line in lines))))
    there = set(MenuProduct.objects.filter(name__in=names).values_list("name", flat=True))
    new = [name for name in names if name not in there]
    group = _chosen_group(request)
    for place, name in enumerate(new, last_order(MenuProduct) + 1):
        MenuProduct.objects.create(name=name, order=place, group=group)
    if not names:
        messages.error(request, "اكتب اسم منتج واحد على الأقل.")
    elif new:
        kept = f" و{len(there)} كانوا موجودين قبل كده" if there else ""
        messages.success(request, f"اتضاف {len(new)} منتج{kept}.")
    else:
        messages.info(request, "المنتجات دي موجودة قبل كده.")


def save_product(request):
    product = get_object_or_404(MenuProduct, pk=request.POST.get("pk"))
    product.active, product.group = bool(request.POST.get("active")), _chosen_group(request)
    save_row(request, product)


def delete_product(request):
    delete_row(request, get_object_or_404(MenuProduct, pk=request.POST.get("pk")))


def add_group(request):
    save_row(request, ProductGroup(order=last_order(ProductGroup) + 1))


def save_group(request):
    save_row(request, get_object_or_404(ProductGroup, pk=request.POST.get("pk")))


def delete_group(request):
    delete_row(request, get_object_or_404(ProductGroup, pk=request.POST.get("pk")))


# the buttons of the settings page: what the form sends → (what it does, its place in the page)
ACTIONS = {"add": (add_products, "products"), "save": (save_product, "products"), "delete": (delete_product, "products"),
           "group_add": (add_group, "groups"), "group_save": (save_group, "groups"), "group_delete": (delete_group, "groups")}
