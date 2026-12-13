// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.query_reports["TR Cheque Note Portfolio"] = {
	filters: [
		{ fieldname: "sirket", label: __("Şirket"), fieldtype: "Link", options: "Company", reqd: 1,
		  default: frappe.defaults.get_user_default("Company") },
		{ fieldname: "tarih", label: __("Tarih İtibarıyla"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "yon", label: __("Yön"), fieldtype: "Select", options: "\nAlınan\nVerilen" },
		{ fieldname: "belge_turu", label: __("Belge Türü"), fieldtype: "Select", options: "\nÇek\nSenet" },
		{ fieldname: "durum", label: __("Durum"), fieldtype: "Select", default: "Açık",
		  options: "\nAçık\nPortföyde\nTahsilde\nTeminatta\nİskontoda\nCiro Edildi\nTahsil Edildi\nKarşılıksız\nİade Edildi\nKapandı\nVerildi\nÖdendi\nİade Alındı" },
		{ fieldname: "cari", label: __("Cari"), fieldtype: "Data" },
		{ fieldname: "banka", label: __("Muhatap Banka"), fieldtype: "Link", options: "Bank" },
		{ fieldname: "vade_baslangic", label: __("Vade Başlangıç"), fieldtype: "Date" },
		{ fieldname: "vade_bitis", label: __("Vade Bitiş"), fieldtype: "Date" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "gun" && data && data.acik_tutar && data.gun < 0) {
			value = `<span style="color:var(--red-600)">${value}</span>`;
		}
		if (column.fieldname === "durum" && data && data.durum === "Karşılıksız") {
			value = `<span style="color:var(--red-600);font-weight:600">${value}</span>`;
		}
		return value;
	},
};
