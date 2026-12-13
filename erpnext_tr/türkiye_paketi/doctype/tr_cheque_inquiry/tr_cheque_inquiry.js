// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.ui.form.on("TR Cheque Inquiry", {
	refresh(frm) {
		if (frm.is_new()) {
			frm.add_custom_button(__("Elektronik Sorgula"), () =>
				frappe.call({
					method: "erpnext_tr.cek_senet.sorgula",
					args: { cek_senet: frm.doc.cek_senet, cari_tipi: frm.doc.cari_tipi, cari: frm.doc.cari, sorgu_turu: frm.doc.sorgu_turu },
				}).then((r) => r.message && frm.set_value(r.message))
			);
		}
	},
	karsiliksiz_adet: (frm) => trcs_suggest(frm),
	hesap_acma_yasagi: (frm) => trcs_suggest(frm),
	tedbir_kaydi: (frm) => trcs_suggest(frm),
	iflas: (frm) => trcs_suggest(frm),
});

function trcs_suggest(frm) {
	const bad = frm.doc.karsiliksiz_adet || frm.doc.hesap_acma_yasagi || frm.doc.tedbir_kaydi || frm.doc.iflas;
	if (bad) frm.set_value("sonuc", "Olumsuz");
}
