# Copyright (c) 2026, Framras and contributors
# License: MIT

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from erpnext_tr.cek_senet import ACCOUNT_FIELDS, EXPENSE_FIELDS, _norm


class TRChequeNoteSettings(Document):
	def validate(self) -> None:
		for field, (label, prefixes) in ACCOUNT_FIELDS.items():
			self._check_account(field, _(label), prefixes, karsiliksiz=field.startswith(("karsiliksiz", "protestolu")))
		for field, label in EXPENSE_FIELDS.items():
			acc = self.get(field)
			if not acc:
				continue
			a = self._account(acc, _(label))
			if a.root_type != "Expense":
				frappe.throw(_("{0}: {1} bir gider hesabı olmalıdır.").format(_(label), acc))
		if (self.risk_kapanis_gun or 0) < 0:
			frappe.throw(_("Otomatik risk kapatma günü negatif olamaz."))
		frappe.flags.pop("tr_cek_senet_cache", None)

	def _account(self, acc, label):
		a = frappe.get_cached_value(
			"Account", acc, ["company", "is_group", "account_type", "account_number", "root_type", "disabled"], as_dict=True
		)
		if not a:
			frappe.throw(_("{0}: hesap bulunamadı ({1}).").format(label, acc))
		if a.company != self.sirket:
			frappe.throw(_("{0}: {1} hesabı {2} şirketine ait değil.").format(label, acc, self.sirket))
		if a.is_group:
			frappe.throw(_("{0}: {1} bir grup hesaptır; kayıt atılabilen bir alt hesap seçin.").format(label, acc))
		if a.disabled:
			frappe.throw(_("{0}: {1} hesabı devre dışı.").format(label, acc))
		return a

	def _check_account(self, field, label, prefixes, karsiliksiz=False):
		acc = self.get(field)
		if not acc:
			return
		a = self._account(acc, label)
		allowed = ("", None, "Receivable") if karsiliksiz else ("", None)
		if a.account_type not in allowed:
			frappe.throw(
				_(
					"{0}: {1} hesabının türü '{2}'. Çek/senet hesaplarının yevmiyede cari taşıyabilmesi için "
					"Hesap Türü boş olmalıdır (ERPNext, Banka/Kasa türlü hesaplara cari yazılmasına izin vermez)."
				).format(label, acc, _(a.account_type))
			)
		if prefixes:
			num = _norm(a.account_number)
			if not num:
				frappe.msgprint(
					_("{0}: {1} hesabının numarası yok; {2} grubunda olduğu doğrulanamadı.").format(label, acc, "/".join(prefixes)),
					indicator="orange",
					alert=True,
				)
			elif not num.startswith(prefixes):
				frappe.throw(
					_("{0}: {1} hesabı {2} grubunda olmalıdır (Tek Düzen Hesap Planı).").format(label, acc, "/".join(prefixes))
				)
