"""Drop the receiving place and the single reasons list of supplier evaluations (copied by 0032). Kept apart from
0032 so PostgreSQL doesn't alter the table in the same transaction that updated its rows."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("quality", "0032_supplier_reason_groups"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="supplierreport",
            name="branch",
        ),
        migrations.RemoveField(
            model_name="supplierreport",
            name="reasons",
        ),
    ]
