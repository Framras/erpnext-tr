// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.ui.form.on("TR Rediscount", {
	onload(frm) {
		if (frm.is_new() && frm.doc.sirket) frm.trigger("sirket");
	},
	sirket(frm) {
		if (!frm.doc.sirket) return;
		frappe.call({
			method: "erpnext_tr.cek_senet.reeskont_varsayilanlari",
			args: { sirket: frm.doc.sirket, tarih: frm.doc.tarih },
		}).then((r) => {
			const m = r.message || {};
			if (!frm.doc.oran && m.oran) frm.set_value("oran", m.oran);
			frm.set_value("cek_dahil", m.cek_dahil);
		});
	},
	tarih(frm) {
		if (frm.doc.tarih) frm.set_value("ters_kayit_tarihi", frappe.datetime.add_days(frm.doc.tarih, 1));
	},
	refresh(frm) {
		["yevmiye", "ters_yevmiye"].forEach((f) => {
			if (frm.doc[f]) frm.add_custom_button(__(f === "yevmiye" ? "Yevmiye" : "Ters Kayıt"), () => frappe.set_route("Form", "Journal Entry", frm.doc[f]), __("Görüntüle"));
		});
	},
});
