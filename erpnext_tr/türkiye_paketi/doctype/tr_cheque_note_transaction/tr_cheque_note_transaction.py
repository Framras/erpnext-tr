# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek / Senet Bordrosu: bir işlemi (tahsile verme, ciro, tahsil, karşılıksız…) birden çok belgeye
uygular, tek yevmiye oluşturur ve her belgenin durumunu/hareket geçmişini günceller."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from erpnext_tr import cek_senet as cs


class TRChequeNoteTransaction(Document):
	# ------------------------------------------------------------------ validate
	def validate(self) -> None:
		spec = cs.ISLEMLER.get(self.islem_turu)
		if not spec:
			frappe.throw(_("Geçersiz işlem türü: {0}").format(self.islem_turu))
		if not self.kalemler:
			frappe.throw(_("En az bir çek/senet ekleyin."))

		seen = set()
		insts = []
		for row in self.kalemler:
			if row.cek_senet in seen:
				frappe.throw(_("Satır {0}: {1} bordroda birden fazla kez var.").format(row.idx, row.cek_senet))
			seen.add(row.cek_senet)
			inst = frappe.get_doc(cs.INSTRUMENT, row.cek_senet)
			self._validate_item(row, inst, spec)
			insts.append(inst)

		self._validate_bank(spec, insts)
		self._validate_counterparty(spec)
		self._validate_fx(insts)
		self._validate_charges(insts)
		self.toplam = sum(flt(r.tutar) * (flt(i.kur) or 1) for r, i in zip(self.kalemler, insts, strict=True))

	def _validate_item(self, row, inst, spec) -> None:
		label = _("Satır {0} ({1})").format(row.idx, inst.name)
		if inst.docstatus != 1:
			frappe.throw(_("{0}: belge gönderilmemiş veya iptal.").format(label))
		if inst.sirket != self.sirket:
			frappe.throw(_("{0}: belge başka şirkete ait.").format(label))
		if inst.yon != spec["yon"]:
			frappe.throw(_("{0}: '{1}' işlemi yalnızca {2} belgelerde yapılır.").format(label, self.islem_turu, spec["yon"].lower()))
		if inst.durum not in spec["from"]:
			frappe.throw(
				_("{0}: belge '{1}' durumunda; '{2}' için durum {3} olmalı.").format(
					label, inst.durum, self.islem_turu, " / ".join(spec["from"])
				)
			)
		if self.belge_turu and inst.belge_turu != self.belge_turu:
			frappe.throw(_("{0}: bordro {1} bordrosu.").format(label, self.belge_turu.lower()))
		if inst.son_islem_tarihi and getdate(self.tarih) < getdate(inst.son_islem_tarihi):
			frappe.throw(_("{0}: işlem tarihi belgenin son işlem tarihinden ({1}) önce olamaz.").format(label, inst.son_islem_tarihi))
		row.tutar = inst.acik_tutar
		row.mevcut_durum = inst.durum
		row.para_birimi = inst.para_birimi
		bo = flt(row.banka_odemesi)
		if bo:
			if self.islem_turu != "Karşılıksız / Protestolu" or inst.belge_turu != cs.CEK or inst.durum in (cs.ISKONTODA, cs.CIRO):
				frappe.throw(_("{0}: 'Bankanın Ödediği' yalnızca portföy/tahsil/teminattaki karşılıksız çekte girilir.").format(label))
			if bo < 0 or bo >= flt(inst.acik_tutar):
				frappe.throw(_("{0}: bankanın ödediği tutar 0 ile belge tutarı arasında olmalı.").format(label))

	def _validate_bank(self, spec, insts) -> None:
		need = spec.get("banka") or flt(self.masraf_tutari) or flt(self.iskonto_faizi) or any(flt(r.banka_odemesi) for r in self.kalemler)
		if self.islem_turu == "Karşılıksız / Protestolu" and any(i.durum == cs.ISKONTODA for i in insts):
			need = True
		if not self.banka_hesabi:
			if need:
				frappe.throw(_("'{0}' işlemi için Banka / Kasa Hesabı zorunludur.").format(self.islem_turu))
			return
		a = frappe.get_cached_value("Account", self.banka_hesabi, ["company", "account_type", "is_group"], as_dict=True)
		if not a or a.company != self.sirket or a.is_group or a.account_type not in ("Bank", "Cash"):
			frappe.throw(_("{0}, {1} şirketinin Banka veya Kasa türünde bir alt hesabı olmalıdır.").format(self.banka_hesabi, self.sirket))

	def _validate_counterparty(self, spec) -> None:
		if not spec.get("karsi_cari"):
			self.karsi_cari_tipi = self.karsi_cari = self.karsi_cari_hesabi = None
			return
		if not (self.karsi_cari_tipi and self.karsi_cari):
			frappe.throw(_("Ciro edilecek cariyi seçin."))
		if self.karsi_cari_hesabi:
			need = "Receivable" if self.karsi_cari_tipi == "Customer" else "Payable"
			a = frappe.get_cached_value("Account", self.karsi_cari_hesabi, ["company", "account_type"], as_dict=True)
			if not a or a.company != self.sirket or a.account_type != need:
				frappe.throw(_("{0}, {1} türünde bir cari hesap olmalıdır.").format(self.karsi_cari_hesabi, _(need)))

	def _validate_fx(self, insts) -> None:
		company_ccy = frappe.get_cached_value("Company", self.sirket, "default_currency")
		fx = {i.para_birimi for i in insts if i.para_birimi and i.para_birimi != company_ccy}
		if flt(self.kur) and len(fx) > 1:
			frappe.throw(_("İşlem Kuru, yalnızca bordrodaki tüm dövizli belgeler aynı para birimindeyse girilebilir ({0}).").format(", ".join(sorted(fx))))
		if flt(self.kur) and not fx:
			self.kur = 0

	def _validate_charges(self, insts) -> None:
		if flt(self.masraf_tutari) < 0 or flt(self.iskonto_faizi) < 0:
			frappe.throw(_("Masraf ve faiz negatif olamaz."))
		if flt(self.iskonto_faizi) and self.islem_turu != "İskontoya Ver":
			self.iskonto_faizi = 0
		if cint(self.masrafi_cariye_yansit) and flt(self.masraf_tutari):
			parties = {(i.cari_tipi, i.cari) for i in insts}
			if len(parties) > 1:
				frappe.throw(_("Masrafı cariye yansıtmak için bordrodaki tüm belgeler aynı cariye ait olmalıdır."))
		if self.islem_turu == "İskontoya Ver":
			total = sum(flt(i.acik_tutar) * (flt(i.kur) or 1) for i in insts)
			if flt(self.iskonto_faizi) >= total:
				frappe.throw(_("İskonto faizi belge toplamından küçük olmalıdır."))

	# ------------------------------------------------------------------ submit
	def before_submit(self) -> None:
		settings = cs.get_settings(self.sirket)
		legs, updates = [], []
		for row in self.kalemler:
			# eşzamanlı işlemlere karşı belge satırını kilitle ve durumu yeniden doğrula
			frappe.db.get_value(cs.INSTRUMENT, row.cek_senet, "durum", for_update=True)
			inst = frappe.get_doc(cs.INSTRUMENT, row.cek_senet)
			self._validate_item(row, inst, cs.ISLEMLER[self.islem_turu])
			item_legs, new = cs.legs_for_item(self, inst, row, settings)
			legs += item_legs
			updates.append((inst, row, new))
		legs += cs.transaction_extra_legs(self, settings)

		names = ", ".join(i.seri_no or i.name for i, _r, _n in updates)
		self.yevmiye = cs.make_journal_entry(
			self.sirket,
			self.tarih,
			legs,
			_("Çek/Senet Bordrosu {0} — {1}: {2}").format(self.name, self.islem_turu, names)[:1000],
			cheque_no=names,
			cheque_date=self.tarih,
		)

		for inst, row, new in updates:
			karsi = None
			if self.islem_turu == "Ciro Et":
				karsi = {"party_type": self.karsi_cari_tipi, "party": self.karsi_cari}
			elif inst.ciro_cari and self.islem_turu in ("Cirodan Geri Al", "Karşılıksız / Protestolu"):
				karsi = {"party_type": inst.ciro_cari_tipi, "party": inst.ciro_cari}
			kalan = new.get("acik_tutar", inst.acik_tutar) if new.get("hesap") else 0
			mv = cs.add_movement(
				inst, self.islem_turu, new["durum"], self.tarih, row.tutar, kalan=kalan,
				hesap=new.get("hesap"), islem_belgesi=self.name, yevmiye=self.yevmiye, aciklama=self.aciklama, karsi=karsi,
			)
			mv.db_insert()
			inst.db_set(new)

	# ------------------------------------------------------------------ cancel
	def before_cancel(self) -> None:
		for row in self.kalemler:
			inst = frappe.get_doc(cs.INSTRUMENT, row.cek_senet)
			last = cs.last_active_movement(inst)
			if not last or last.islem_belgesi != self.name:
				frappe.throw(
					_("{0} bu bordrodan sonra başka işlem görmüş ({1}). Önce o işlemi iptal edin.").format(
						inst.name, last.islem_belgesi if last else "-"
					)
				)
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", cs.INSTRUMENT, cs.MOVEMENT)

	def on_cancel(self) -> None:
		cs.cancel_journal_entry(self.yevmiye)
		for row in self.kalemler:
			inst = frappe.get_doc(cs.INSTRUMENT, row.cek_senet)
			last = cs.last_active_movement(inst)
			prev = json.loads(last.onceki_degerler or "{}")
			last.db_set("iptal", 1)
			inst.db_set({k: prev.get(k) for k in cs.STATE_FIELDS})
