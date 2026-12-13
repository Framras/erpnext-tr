// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.listview_settings["TR Cheque Note"] = {
	add_fields: ["durum", "vade_tarihi", "yon"],
	get_indicator(doc) {
		const colors = {
			"Taslak": "gray", "Portföyde": "blue", "Tahsilde": "cyan", "Teminatta": "purple",
			"İskontoda": "pink", "Ciro Edildi": "orange", "Tahsil Edildi": "green", "Kapandı": "green",
			"Karşılıksız": "red", "İade Edildi": "gray", "Verildi": "yellow", "Ödendi": "green",
			"İade Alındı": "gray", "İptal": "red",
		};
		const open = ["Portföyde", "Tahsilde", "Teminatta", "Verildi"].includes(doc.durum);
		if (open && doc.vade_tarihi && doc.vade_tarihi < frappe.datetime.get_today()) {
			return [__("{0} (Vadesi Geçti)", [__(doc.durum)]), "red", `durum,=,${doc.durum}`];
		}
		return [__(doc.durum), colors[doc.durum] || "gray", `durum,=,${doc.durum}`];
	},
};
