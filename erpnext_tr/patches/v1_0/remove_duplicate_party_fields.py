# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Cari kartında başka bir uygulamanın vergi dairesi / MERSİS alanı varsa paketin eklediği
ikinci alanı kaldırır. Yalnızca paketin alanı boşsa silinir; dolu kayıt varsa dokunulmaz."""

import frappe

from erpnext_tr.setup import _party_field_owner


def execute():
	for doctype in ("Customer", "Supplier"):
		for ours in ("custom_vergi_dairesi", "custom_mersis_no"):
			if not _party_field_owner(doctype, ours):
				continue
			# Kayıt adına değil alan adına göre: başka uygulamanın kaydı aynı adı taşıyabilir.
			names = frappe.get_all("Custom Field", filters={"dt": doctype, "fieldname": ours}, pluck="name")
			if not names:
				continue
			if frappe.db.has_column(doctype, ours) and frappe.db.count(doctype, {ours: ["is", "set"]}):
				print(f"erpnext_tr: {doctype}.{ours} dolu kayıt içeriyor, kaldırılmadı.")
				continue
			for name in names:
				frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
			frappe.clear_cache(doctype=doctype)
