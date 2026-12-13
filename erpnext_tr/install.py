# Copyright (c) 2026, Framras and contributors
# License: MIT

from __future__ import annotations

from erpnext_tr.setup import after_install as _after_install


def after_install() -> None:
	_after_install()


def after_migrate() -> None:
	"""Migrate sonrası alanlar / zincirler / şablonlar (idempotent)."""
	from erpnext_tr.setup import (
		load_tax_offices_from_csv,
		setup_closing_chains,
		setup_custom_fields,
		setup_kdv_templates,
		setup_tevkifat_rates,
		setup_vuk_report_templates,
	)

	from erpnext_tr.banks import sync_banks

	setup_custom_fields()
	sync_banks()
	load_tax_offices_from_csv()
	setup_tevkifat_rates()
	setup_closing_chains()
	setup_kdv_templates()
	setup_vuk_report_templates()
