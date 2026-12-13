// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.listview_settings["TR Cheque Book"] = {
	add_fields: ["durum", "bos_yaprak"],
	get_indicator(doc) {
		const c = { "Aktif": "green", "Bitti": "gray", "İptal": "red" }[doc.durum] || "gray";
		return [`${__(doc.durum)} (${doc.bos_yaprak || 0})`, c, `durum,=,${doc.durum}`];
	},
};
