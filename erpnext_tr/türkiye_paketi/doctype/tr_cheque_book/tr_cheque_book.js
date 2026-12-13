// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.ui.form.on("TR Cheque Book", {
	setup(frm) {
		frm.set_query("banka_hesabi", () => ({ filters: { company: frm.doc.sirket, is_company_account: 1 } }));
	},
	refresh(frm) {
		if (!frm.is_new() && frm.doc.bos_yaprak) {
			frm.add_custom_button(__("Verilen Çek Yaz"), () =>
				frappe.new_doc("TR Cheque Note", {
					sirket: frm.doc.sirket, belge_turu: "Çek", yon: "Verilen", cari_tipi: "Supplier",
					cek_karnesi: frm.doc.name, sirket_banka_hesabi: frm.doc.banka_hesabi,
				})
			);
		}
	},
});
