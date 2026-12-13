// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.query_reports["TR Cheque Note Risk"] = {
	filters: [
		{ fieldname: "sirket", label: __("Şirket"), fieldtype: "Link", options: "Company", reqd: 1,
		  default: frappe.defaults.get_user_default("Company") },
		{ fieldname: "tarih", label: __("Tarih İtibarıyla"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "cari", label: __("Asıl Cari"), fieldtype: "Data" },
		{ fieldname: "yalnizca_riskli", label: __("Yalnızca Çek/Senedi Olanlar"), fieldtype: "Check", default: 1 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (["limit_asimi", "karsiliksiz", "vade_gecmis", "verilen_vade_gecmis"].includes(column.fieldname) && data && data[column.fieldname] > 0) {
			value = `<span style="color:var(--red-600);font-weight:600">${value}</span>`;
		}
		if (column.fieldname === "son_sorgu_sonucu" && data && data.son_sorgu_sonucu) {
			const c = { Olumlu: "green", Dikkat: "orange", Olumsuz: "red" }[data.son_sorgu_sonucu] || "gray";
			value = `<span style="color:var(--${c}-600);font-weight:600">${value}</span>`;
		}
		return value;
	},
};
