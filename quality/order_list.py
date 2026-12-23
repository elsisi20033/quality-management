"""A form field for putting a list of things in order (drag them, or the ▲ ▼ buttons), as «ترتيب لوحة المتابعة»
in «الإعدادات العامة». The page sends the keys back in their new order; the script is static/quality/order-list.js."""
from django import forms


def put_in_shape(saved, keys):
    """The saved order without unknown or repeated keys, then any of `keys` missing from it (added after the save)."""
    order = []
    for key in saved or []:
        if key in keys and key not in order:
            order.append(key)
    return order + [key for key in keys if key not in order]


class OrderListWidget(forms.Widget):
    """One row per choice, in the saved order, each with a hidden input carrying its key."""
    template_name = "quality/widgets/order_list.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        names = dict(self.choices)
        saved = [key for key in (value or []) if key in names]
        keys = saved + [key for key in names if key not in saved]   # a choice missing from the saved list: at the end
        context["widget"]["rows"] = [(key, names[key]) for key in keys]
        return context

    def value_from_datadict(self, data, files, name):
        # every row sends the same name, in the order the rows are on the page
        return data.getlist(name) if hasattr(data, "getlist") else data.get(name)


class OrderListField(forms.MultipleChoiceField):
    """The keys in the order chosen; any choice left out is put back at the end."""
    widget = OrderListWidget

    def clean(self, value):
        return put_in_shape(super().clean(value), [str(key) for key, _ in self.choices])
