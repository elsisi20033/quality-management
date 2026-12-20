"""«صانع التقارير» (report builder): people build their own reports from any data they may see. One file per job:

- fields.py: what a column is (`Field`), what a kind of data is (`Source`), showing values and grouping dates
- src_reports.py: the reports' data: one row per report, per rated item and per corrective action
- src_other.py: complaints, receiving from suppliers and the visit plan
- sources.py: every kind of data offered (`SOURCES`) and which a person may use (`available`)
- spec.py: one report's choices, read from the page's address and written back (`Spec`)
- run.py: running a report: reading the rows, filtering, listing or grouping with totals, the chart
- export.py: the report as an Excel file or a PDF, made in the background (the «builder» source of quality/exports/)
- saved.py: saved reports and who sees them
- pages.py: the page, the Excel download, saving and deleting

Its numbers (rows read, rows shown, bars, the period it opens on, which data is offered) are in
«الإعدادات العامة › صانع التقارير»."""
from .fields import Field, Source
from .pages import builder, builder_delete, builder_pdf, builder_save, builder_xlsx
from .run import run
from .sources import SOURCES, available
from .spec import Spec
