# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek / Senet kaydı: tek bir kıymetli evrakın portföy kartı ve hareket geçmişi."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import cint, flt, getdate

from erpnext_tr import cek_senet as cs

SERIES = {
	(cs.CEK, cs.ALINAN): "ACK-.YYYY.-.#####",
	(cs.CEK, cs.VERILEN): "VCK-.YYYY.-.#####",
	(cs.SENET, cs.ALINAN): "ASN-.YYYY.-.#####",
	(cs.SENET, cs.VERILEN): "BSN-.YYYY.-.#####",
}


class TRChequeNote(Document):
	def autoname(self) -> None:
		self.name = make_autoname(SERIES[(self.belge_turu, self.yon)], doc=self)

	# ------------------------------------------------------------------ validate
	def validate(self) -> None:
		company_ccy = frappe.get_cached_value("Company", self.sirket, "default_currency")
		self.para_birimi = self.para_birimi or company_ccy
		if self.para_birimi == company_ccy:
			self.kur = 1
		elif flt(self.kur) <= 0 or flt(self.kur) == 1:
			from erpnext.setup.utils import get_exchange_rate

			self.kur = flt(get_exchange_rate(self.para_birimi, company_ccy, self.kayit_tarihi)) or self.kur
			if flt(self.kur) <= 0:
				frappe.throw(_("{0} için kur bulunamadı; Kur alanını doldurun.").format(self.para_birimi))
		if flt(self.tutar) <= 0:
			frappe.throw(_("Tutar sıfırdan büyük olmalıdır."))
		self.tutar_tl = flt(self.tutar) * flt(self.kur)
		if self.docstatus == 0:
			self.acik_tutar = self.tutar
			self.durum = cs.TASLAK

		self.cari_adi = self._party_name()
		self._validate_party_account()
		self._validate_invoice()
		self._validate_dates()
		self._apply_karekod()
		self._validate_cheque_book()
		self._validate_bank()
		for field, label in (("kesideci_vkn", _("Keşideci VKN/TCKN")), ("kefil_vkn", _("Avalist VKN/TCKN"))):
			if self.get(field):
				self.set(field, str(self.get(field)).strip())
				try:
					from erpnext_tr.validations import validate_tax_id_value

					validate_tax_id_value(self.get(field))
				except frappe.ValidationError:
					frappe.throw(_("{0} geçersiz: {1}").format(label, self.get(field)))
		if self.kesideci_mersis:
			from erpnext_tr.validations import validate_mersis_no

			self.kesideci_mersis = str(self.kesideci_mersis).strip()
			validate_mersis_no(self.kesideci_mersis)
		if self.yon == cs.VERILEN and not self.kesideci:
			self.kesideci = frappe.get_cached_value("Company", self.sirket, "company_name")
		if self.belge_turu == cs.SENET:
			self.iban = self.banka = self.sube_adi = self.sube_kodu = self.hesap_no = self.karekod = None
		self._check_duplicate()

	def _party_name(self) -> str:
		field = "customer_name" if self.cari_tipi == "Customer" else "supplier_name"
		return frappe.db.get_value(self.cari_tipi, self.cari, field) or self.cari

	def _validate_party_account(self) -> None:
		if not self.cari_hesabi:
			return
		a = frappe.get_cached_value("Account", self.cari_hesabi, ["company", "account_type"], as_dict=True)
		need = "Receivable" if self.cari_tipi == "Customer" else "Payable"
		if not a or a.company != self.sirket or a.account_type != need:
			frappe.throw(_("Cari hesap {0}, {1} şirketinde '{2}' türünde olmalıdır.").format(self.cari_hesabi, self.sirket, _(need)))

	def _validate_invoice(self) -> None:
		if not self.fatura:
			return
		if not self.fatura_turu:
			frappe.throw(_("Fatura Türü seçin."))
		inv = frappe.db.get_value(
			self.fatura_turu, self.fatura, ["docstatus", "company", "customer" if self.fatura_turu == "Sales Invoice" else "supplier"],
			as_dict=True,
		)
		party_field = "customer" if self.fatura_turu == "Sales Invoice" else "supplier"
		expected_type = "Customer" if self.fatura_turu == "Sales Invoice" else "Supplier"
		if not inv or inv.docstatus != 1 or inv.company != self.sirket:
			frappe.throw(_("{0} gönderilmiş bir fatura değil veya şirket farklı.").format(self.fatura))
		if self.cari_tipi != expected_type or inv.get(party_field) != self.cari:
			frappe.throw(_("{0} faturası {1} carisine ait değil.").format(self.fatura, self.cari))

	def _validate_dates(self) -> None:
		if self.belge_turu == cs.CEK:
			self.keside_tarihi = self.keside_tarihi or self.vade_tarihi
			self.ibraz_son_tarihi = cs.ibraz_son_tarihi(self.keside_tarihi, self.ayni_yer)
		else:
			self.ibraz_son_tarihi = None
		if self.keside_tarihi and self.belge_turu == cs.SENET and getdate(self.vade_tarihi) < getdate(self.keside_tarihi):
			frappe.throw(_("Senedin vadesi düzenleme tarihinden önce olamaz."))

	def _validate_bank(self) -> None:
		if self.belge_turu != cs.CEK:
			return
		if self.iban:
			self.iban = cs.validate_iban(self.iban)
			bank = cs.find_bank_by_code(cs.bank_code_from_iban(self.iban))
			if bank and not self.banka:
				self.banka = bank
			elif bank and self.banka != bank:
				frappe.throw(_("IBAN {0} bankasına ait, seçilen banka {1}.").format(bank, self.banka))
		if self.banka:
			self.banka_kodu = frappe.db.get_value("Bank", self.banka, "custom_tcmb_banka_kodu")
		if self.yon == cs.VERILEN and self.sirket_banka_hesabi:
			ba = frappe.db.get_value("Bank Account", self.sirket_banka_hesabi, ["company", "is_company_account", "bank"], as_dict=True)
			if not ba or not ba.is_company_account or ba.company != self.sirket:
				frappe.throw(_("{0} şirketin banka hesabı değil.").format(self.sirket_banka_hesabi))
			self.banka = self.banka or ba.bank

	def _apply_karekod(self) -> None:
		"""Karekod girildiyse/değiştiyse boş alanları doldurur; dolu alanla çelişirse uyarır."""
		if self.belge_turu != cs.CEK or not self.karekod:
			return
		before = self.get_doc_before_save()
		if before and before.karekod == self.karekod and not self.is_new():
			return
		data = cs.karekod_ayristir(self.karekod, self.sirket)
		mapping = {
			"seri_no": "seri_no", "iban": "iban", "banka": "banka", "sube_kodu": "sube_kodu",
			"hesap_no": "hesap_no", "mersis": "kesideci_mersis",
		}
		vkn = data.get("vkn") or data.get("tckn")
		if vkn:
			mapping_v = ("kesideci_vkn", vkn)
		else:
			mapping_v = None
		conflicts = []
		for src, dst in mapping.items():
			val = data.get(src)
			if not val:
				continue
			if not self.get(dst):
				self.set(dst, val)
			elif str(self.get(dst)).replace(" ", "") != str(val).replace(" ", ""):
				conflicts.append(f"{dst}: {self.get(dst)} ≠ {val}")
		if mapping_v:
			if not self.kesideci_vkn:
				self.kesideci_vkn = mapping_v[1]
			elif self.kesideci_vkn != mapping_v[1]:
				conflicts.append(f"kesideci_vkn: {self.kesideci_vkn} ≠ {mapping_v[1]}")
		if conflicts:
			frappe.msgprint(
				_("Karekod ({0}) ile girilen bilgiler uyuşmuyor: {1}").format(data.get("kaynak"), "; ".join(conflicts)),
				indicator="orange",
				title=_("Karekod Uyuşmazlığı"),
			)

	def _validate_cheque_book(self) -> None:
		if not self.cek_karnesi:
			return
		if self.yon != cs.VERILEN or self.belge_turu != cs.CEK:
			self.cek_karnesi = None
			return
		book = frappe.db.get_value(cs.BOOK, self.cek_karnesi, ["sirket", "banka_hesabi", "durum"], as_dict=True)
		if not book or book.sirket != self.sirket:
			frappe.throw(_("Çek karnesi {0} bu şirkete ait değil.").format(self.cek_karnesi))
		if book.durum == "İptal":
			frappe.throw(_("Çek karnesi {0} iptal edilmiş.").format(self.cek_karnesi))
		self.sirket_banka_hesabi = book.banka_hesabi
		leaf = cs.find_leaf(self.cek_karnesi, self.seri_no)
		if not leaf:
			frappe.throw(
				_("{0} karnesinde {1} yok.").format(
					self.cek_karnesi, _("{0} seri numaralı yaprak").format(self.seri_no) if self.seri_no else _("boş yaprak")
				)
			)
		if leaf.durum != "Boş" and leaf.cek_senet != self.name:
			frappe.throw(_("{0} seri numaralı yaprak {1} ({2}).").format(leaf.seri_no, leaf.durum, leaf.cek_senet or ""))
		self.seri_no = leaf.seri_no

	def _check_duplicate(self) -> None:
		if not self.seri_no:
			return
		filters = {
			"sirket": self.sirket,
			"belge_turu": self.belge_turu,
			"yon": self.yon,
			"seri_no": self.seri_no,
			"docstatus": ["<", 2],
			"name": ["!=", self.name or ""],
		}
		if self.belge_turu == cs.CEK:
			filters["banka"] = self.banka or ""
		dup = frappe.db.get_value("TR Cheque Note", filters, "name")
		if dup:
			frappe.throw(_("Bu {0} zaten kayıtlı: {1}").format(self.belge_turu.lower(), frappe.get_desk_link("TR Cheque Note", dup)))

	# ------------------------------------------------------------------ submit / cancel
	def before_submit(self) -> None:
		settings = cs.get_settings(self.sirket)
		if self.yon == cs.VERILEN and self.belge_turu == cs.CEK and cint(settings.get("karne_zorunlu")) and not self.cek_karnesi:
			frappe.throw(_("Ayarlar gereği verilen çek bir çek karnesi yaprağından seçilmelidir."), title=_("Çek Karnesi"))
		self.son_sorgu = cs.check_inquiry_rule(self, settings)
		pacc = cs.party_account(self.sirket, self.cari_tipi, self.cari, self.cari_hesabi)
		durum = cs.PORTFOY if self.yon == cs.ALINAN else cs.VERILDI
		acc = cs.status_account(settings, self.belge_turu, self.yon, durum, pacc)

		je = None
		self.damga_vergisi = 0
		if not cint(self.acilis_kaydi):
			legs = self._entry_legs(acc, pacc)
			self.damga_vergisi = cs.damga_vergisi_tutari(settings, self.belge_turu, self.yon, self.tutar_tl)
			if self.damga_vergisi:
				ccy = frappe.get_cached_value("Company", self.sirket, "default_currency")
				legs += [
					cs.leg(cs.required_account(settings, "dv_gider_hesabi"), "dr", self.damga_vergisi, ccy, 1, remark=_("Damga vergisi")),
					cs.leg(cs.required_account(settings, "dv_borc_hesabi"), "cr", self.damga_vergisi, ccy, 1, remark=_("Damga vergisi")),
				]
			je = cs.make_journal_entry(
				self.sirket,
				self.kayit_tarihi,
				legs,
				_("{0} {1} girişi: {2} ({3})").format(self.yon, self.belge_turu.lower(), self.cari_adi, self.name),
				cheque_no=self.seri_no,
				cheque_date=self.vade_tarihi,
			)
		self.acik_tutar = self.tutar
		cs.add_movement(
			self, _("Açılış") if cint(self.acilis_kaydi) else _("Giriş"), durum, self.kayit_tarihi,
			self.tutar, kalan=self.tutar, hesap=acc, yevmiye=je,
		)
		self.durum = durum
		self.hesap = acc
		self.giris_yevmiye = je
		self.son_islem_tarihi = self.kayit_tarihi
		if self.cek_karnesi:
			cs.use_leaf(self.cek_karnesi, self.seri_no, self.name)

	def _entry_legs(self, acc, pacc):
		ccy, rate = self.para_birimi, flt(self.kur) or 1
		P = {"party_type": self.cari_tipi, "party": self.cari}
		remark = f"{self.belge_turu} {self.seri_no or self.name}"
		party_leg = cs.leg(pacc, "cr" if self.yon == cs.ALINAN else "dr", self.tutar, ccy, rate, remark=remark, **P)
		if self.fatura:
			party_leg.reference_type, party_leg.reference_name = self.fatura_turu, self.fatura
		elif (self.cari_tipi == "Customer") == (self.yon == cs.ALINAN):
			party_leg.is_advance = "Yes"
		inst_leg = cs.leg(acc, "dr" if self.yon == cs.ALINAN else "cr", self.tutar, ccy, rate, remark=remark, **P)
		return [inst_leg, party_leg]

	def before_cancel(self) -> None:
		active = [r for r in self.hareketler if not cint(r.iptal)]
		if len(active) > 1:
			last = active[-1]
			frappe.throw(
				_("Bu belgenin giriş sonrası hareketleri var (son: {0} — {1}). Önce ilgili bordroları iptal edin.").format(
					last.islem, last.islem_belgesi or ""
				)
			)
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry")

	def on_cancel(self) -> None:
		cs.cancel_journal_entry(self.giris_yevmiye)
		if self.cek_karnesi:
			cs.release_leaf(self.cek_karnesi, self.name)
		for r in self.hareketler:
			if not cint(r.iptal):
				r.db_set("iptal", 1)
		self.db_set({"durum": cs.IPTAL, "hesap": None})

