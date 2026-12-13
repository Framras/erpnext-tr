# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek / risk sorgusu kaydı: Karekodlu Çek Raporu (Çeklerde Karekod Uygulamasına İlişkin Tebliğ m.4)
veya Findeks raporu sonucu. KKB/Findeks kurumsal web servisi sözleşme gerektirdiğinden sonuç elle
girilir; 'tr_cek_sorgu_saglayici' hook'u ile elektronik sağlayıcı bağlanabilir."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class TRChequeInquiry(Document):
	def validate(self) -> None:
		if self.cek_senet:
			inst = frappe.db.get_value(
				"TR Cheque Note", self.cek_senet, ["sirket", "cari_tipi", "cari", "kesideci_vkn"], as_dict=True
			)
			if not inst:
				frappe.throw(_("Çek/senet bulunamadı: {0}").format(self.cek_senet))
			if inst.sirket != self.sirket:
				frappe.throw(_("Çek/senet başka şirkete ait."))
			self.cari_tipi, self.cari = inst.cari_tipi, inst.cari
			self.kesideci_vkn = self.kesideci_vkn or inst.kesideci_vkn
		if self.kesideci_vkn:
			from erpnext_tr.validations import validate_tax_id_value

			self.kesideci_vkn = str(self.kesideci_vkn).strip()
			validate_tax_id_value(self.kesideci_vkn)
		if self.kredi_notu and not (1 <= self.kredi_notu <= 1900):
			frappe.throw(_("Findeks kredi notu 1-1900 arasında olmalıdır."))
		for f in ("banka_sayisi", "ibraz_edilmemis_adet", "odenen_adet", "karsiliksiz_adet", "sonradan_odenen_adet"):
			if (self.get(f) or 0) < 0:
				frappe.throw(_("Adet alanları negatif olamaz."))
		negative = bool(self.karsiliksiz_adet or self.hesap_acma_yasagi or self.tedbir_kaydi or self.iflas)
		if not self.sonuc:
			if self.sorgu_turu != "Karekodlu Çek Raporu":
				frappe.throw(_("Değerlendirme (Olumlu / Dikkat / Olumsuz) seçin."))
			self.sonuc = "Olumsuz" if negative else "Olumlu"
		elif negative and self.sonuc == "Olumlu":
			frappe.msgprint(
				_("Raporda karşılıksız çek, hesap açma yasağı, tedbir veya iflas bilgisi var; değerlendirme 'Olumlu' girildi."),
				indicator="orange",
				alert=True,
			)

	def on_update(self) -> None:
		if self.cek_senet:
			frappe.db.set_value("TR Cheque Note", self.cek_senet, "son_sorgu", self.name, update_modified=False)
