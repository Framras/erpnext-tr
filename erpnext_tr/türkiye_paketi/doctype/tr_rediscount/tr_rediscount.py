# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Reeskont (VUK 281 alacak senetleri, VUK 285 borç senetleri) — iç iskonto yöntemi.

Değerleme günü itibarıyla vadesi gelmemiş belgeler (portföy/tahsil/teminattaki alınan senetler ve
isteğe bağlı vadeli çekler; ödenmemiş verilen çek ve borç senetleri) için:
	alacak: Borç 657 Reeskont Faiz Giderleri / Alacak 122 Alacak Senetleri Reeskontu (-)
	borç:   Borç 322 Borç Senetleri Reeskontu (-) / Alacak 647 Reeskont Faiz Gelirleri
İsteğe bağlı ters kayıt (genellikle ertesi gün) aynı tutarları tersine çevirir."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, date_diff, flt, getdate

from erpnext_tr import cek_senet as cs

ALACAK_DURUM = (cs.PORTFOY, cs.TAHSILDE, cs.TEMINATTA)


class TRRediscount(Document):
	def validate(self) -> None:
		if flt(self.oran) <= 0 or flt(self.oran) > 200:
			frappe.throw(_("Oran 0 ile 200 arasında bir yüzde olmalıdır."))
		if not (cint(self.alacak) or cint(self.borc)):
			frappe.throw(_("Alacak veya borç senetlerinden en az birini seçin."))
		if self.ters_kayit_tarihi and getdate(self.ters_kayit_tarihi) <= getdate(self.tarih):
			frappe.throw(_("Ters kayıt tarihi değerleme gününden sonra olmalıdır."))
		if cint(self.alacak) and not cint(self.borc):
			frappe.msgprint(
				_("Alacak senetleri reeskonta tabi tutuluyor, borç senetleri tutulmuyor. VUK 281/285 uygulamasını kontrol edin."),
				indicator="orange",
				alert=True,
			)
		dup = frappe.db.get_value(
			"TR Rediscount", {"sirket": self.sirket, "tarih": self.tarih, "docstatus": 1, "name": ["!=", self.name or ""]}, "name"
		)
		if dup:
			frappe.throw(_("Bu değerleme günü için gönderilmiş reeskont kaydı var: {0}").format(dup))
		if self.docstatus == 0:
			self.compute()

	def compute(self) -> None:
		tarih = getdate(self.tarih)
		base = cint(self.gun_bazi) or 360
		rows = []
		for s in cs.state_as_of(self.sirket, tarih).values():
			if s.belge_turu == cs.CEK and not cint(self.cek_dahil):
				continue
			if s.yon == cs.ALINAN and (not cint(self.alacak) or s.durum not in ALACAK_DURUM):
				continue
			if s.yon == cs.VERILEN and (not cint(self.borc) or s.durum not in cs.ACIK_VERILEN):
				continue
			gun = date_diff(s.vade_tarihi, tarih)
			if gun <= 0 or not s.hesap:
				continue
			r = cs.reeskont_tutari(s.base, gun, self.oran, base)
			if not r:
				continue
			rows.append(
				{
					"cek_senet": s.name, "yon": s.yon, "belge_turu": s.belge_turu, "cari_tipi": s.cari_tipi, "cari": s.cari,
					"vade_tarihi": s.vade_tarihi, "gun": gun, "nominal": flt(s.base, 2), "reeskont": r,
				}
			)
		rows.sort(key=lambda r: (r["yon"], str(r["vade_tarihi"])))
		self.set("satirlar", rows)
		self.alacak_reeskontu = sum(flt(r["reeskont"]) for r in rows if r["yon"] == cs.ALINAN)
		self.borc_reeskontu = sum(flt(r["reeskont"]) for r in rows if r["yon"] == cs.VERILEN)

	def _legs(self, reverse: bool = False):
		st = cs.get_settings(self.sirket)
		ccy = frappe.get_cached_value("Company", self.sirket, "default_currency")
		dr, cr = ("cr", "dr") if reverse else ("dr", "cr")
		legs = []
		if flt(self.alacak_reeskontu):
			legs += [
				cs.leg(cs.required_account(st, "reeskont_gider_hesabi"), dr, self.alacak_reeskontu, ccy, 1, remark=_("Alacak senetleri reeskontu")),
				cs.leg(cs.required_account(st, "alacak_reeskont_hesabi"), cr, self.alacak_reeskontu, ccy, 1, remark=_("Alacak senetleri reeskontu")),
			]
		if flt(self.borc_reeskontu):
			legs += [
				cs.leg(cs.required_account(st, "borc_reeskont_hesabi"), dr, self.borc_reeskontu, ccy, 1, remark=_("Borç senetleri reeskontu")),
				cs.leg(cs.required_account(st, "reeskont_gelir_hesabi"), cr, self.borc_reeskontu, ccy, 1, remark=_("Borç senetleri reeskontu")),
			]
		return legs

	def before_submit(self) -> None:
		self.compute()
		if not (flt(self.alacak_reeskontu) or flt(self.borc_reeskontu)):
			frappe.throw(_("Reeskonta tabi belge yok; kayıt gönderilemez."))
		self.yevmiye = cs.make_journal_entry(
			self.sirket, self.tarih, self._legs(), _("Reeskont {0} — %{1}, {2}").format(self.name, self.oran, self.tarih)
		)
		if self.ters_kayit_tarihi:
			self.ters_yevmiye = cs.make_journal_entry(
				self.sirket, self.ters_kayit_tarihi, self._legs(reverse=True), _("Reeskont ters kaydı {0}").format(self.name)
			)

	def before_cancel(self) -> None:
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry")

	def on_cancel(self) -> None:
		cs.cancel_journal_entry(self.ters_yevmiye)
		cs.cancel_journal_entry(self.yevmiye)

