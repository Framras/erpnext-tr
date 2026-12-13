# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Cari Hesap Mutabakat yazdırma biçimleri artık standart (uygulama dosyasından gelir, migrate'de
kullanıcı düzenlemesini ezmez). Eski standart dışı kayıtlar '- Yedek' adıyla saklanır."""

import frappe

NAMES = {
	"Cari Hesap Mutabakat": "cari_hesap_mutabakat",
	"Cari Hesap Mutabakat (Supplier)": "cari_hesap_mutabakat_(supplier)",
}


def execute():
	for name, folder in NAMES.items():
		if frappe.db.get_value("Print Format", name, "standard") == "No":
			backup = f"{name} - Yedek"
			if frappe.db.exists("Print Format", backup):
				frappe.delete_doc("Print Format", backup, force=1, ignore_permissions=True)
			frappe.rename_doc("Print Format", name, backup, force=True)
			frappe.db.set_value("Print Format", backup, "disabled", 1)
		frappe.reload_doc("türkiye_paketi", "print_format", folder, force=True)
