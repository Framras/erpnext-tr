// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.views.calendar["TR Cheque Note"] = {
	field_map: { start: "vade_tarihi", end: "vade_tarihi", id: "name", title: "cari_adi" },
	filters: [
		{ fieldtype: "Select", fieldname: "yon", options: "\nAlınan\nVerilen", label: __("Yön") },
		{ fieldtype: "Select", fieldname: "belge_turu", options: "\nÇek\nSenet", label: __("Belge Türü") },
	],
	get_events_method: "frappe.desk.calendar.get_events",
};
