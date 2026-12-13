# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek karnesi: bankadan teslim alınan çek yaprakları ve kullanım durumları."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class TRChequeBook(Document):
	def validate(self) -> None:
		ba = frappe.db.get_value("Bank Account", self.banka_hesabi, ["company", "is_company_account", "bank", "account"], as_dict=True)
		if not ba or not ba.is_company_account or ba.company != self.sirket:
			frappe.throw(_("{0}, {1} şirketinin banka hesabı değil.").format(self.banka_hesabi, self.sirket))
		self.banka, self.hesap = ba.bank, ba.account
		if cint(self.yaprak_sayisi) <= 0 or cint(self.yaprak_sayisi) > 500:
			frappe.throw(_("Yaprak sayısı 1-500 arasında olmalıdır."))
		if cint(self.baslangic_no) < 0:
			frappe.throw(_("İlk yaprak no negatif olamaz."))
		self.hane = cint(self.hane) or 7

		if self.is_new() or not self.yapraklar:
			self.set("yapraklar", [{"seri_no": s, "durum": "Boş"} for s in self.serials()])
		else:
			self._guard_leaf_edits()
		self._check_overlap()
		if self.durum == "İptal":
			for row in self.yapraklar:
				if row.durum == "Boş":
					row.durum = "İptal"
		self.bos_yaprak = sum(1 for r in self.yapraklar if r.durum == "Boş")
		self.kullanilan_yaprak = sum(1 for r in self.yapraklar if r.durum == "Kullanıldı")
		if self.durum != "İptal":
			self.durum = "Aktif" if self.bos_yaprak else "Bitti"

	def serials(self) -> list[str]:
		start = cint(self.baslangic_no)
		return [f"{self.seri_on_eki or ''}{str(start + i).zfill(self.hane)}" for i in range(cint(self.yaprak_sayisi))]

	def _guard_leaf_edits(self) -> None:
		before = self.get_doc_before_save()
		if not before:
			return
		if (before.baslangic_no, before.yaprak_sayisi, before.seri_on_eki, before.hane) != (
			self.baslangic_no, self.yaprak_sayisi, self.seri_on_eki, self.hane
		):
			if any(r.durum != "Boş" for r in before.yapraklar):
				frappe.throw(_("Kullanılmış veya iptal edilmiş yaprağı olan karnenin seri aralığı değiştirilemez."))
			self.set("yapraklar", [{"seri_no": s, "durum": "Boş"} for s in self.serials()])
			return
		old = {r.name: r for r in before.yapraklar}
		for row in self.yapraklar:
			prev = old.get(row.name)
			if not prev:
				frappe.throw(_("Yaprak elle eklenemez; seri aralığını değiştirin."))
			if prev.seri_no != row.seri_no or prev.cek_senet != row.cek_senet:
				frappe.throw(_("Satır {0}: yaprağın seri numarası ve bağlı çeki değiştirilemez.").format(row.idx))
			if prev.durum != row.durum and "Kullanıldı" in (prev.durum, row.durum):
				frappe.throw(
					_("Satır {0} ({1}): kullanılan yaprağın durumu, bağlı çek iptal edilerek değişir.").format(row.idx, row.seri_no)
				)
		if len(self.yapraklar) != len(before.yapraklar):
			frappe.throw(_("Yaprak silinemez; kullanılmayacak yaprağı 'İptal' veya 'Kayıp' olarak işaretleyin."))

	def _check_overlap(self) -> None:
		mine = {r.seri_no for r in self.yapraklar}
		for other in frappe.get_all("TR Cheque Book", filters={"banka_hesabi": self.banka_hesabi, "name": ["!=", self.name or ""]}, pluck="name"):
			clash = frappe.get_all("TR Cheque Book Leaf", filters={"parent": other, "seri_no": ["in", list(mine)]}, pluck="seri_no", limit=3)
			if clash:
				frappe.throw(_("Seri numaraları {0} karnesiyle çakışıyor: {1}").format(other, ", ".join(clash)))

	def on_trash(self) -> None:
		if any(r.durum == "Kullanıldı" for r in self.yapraklar):
			frappe.throw(_("Kullanılmış yaprağı olan karne silinemez; durumunu 'İptal' yapın."))
