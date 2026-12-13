// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.ui.form.on("TR Cheque Note Settings", {
	setup(frm) {
		const leaf = (extra) => () => ({
			filters: Object.assign({ company: frm.doc.sirket, is_group: 0, disabled: 0 }, extra || {}),
		});
		[
			"cek_portfoy_hesabi", "cek_tahsil_hesabi", "cek_teminat_hesabi",
			"senet_portfoy_hesabi", "senet_tahsil_hesabi", "senet_teminat_hesabi",
			"verilen_cek_hesabi", "borc_senedi_hesabi",
		].forEach((f) => frm.set_query(f, leaf({ account_type: ["in", ["", null]] })));
		["karsiliksiz_cek_hesabi", "protestolu_senet_hesabi"].forEach((f) => frm.set_query(f, leaf()));
		["banka_masraf_hesabi", "iskonto_faiz_hesabi"].forEach((f) => frm.set_query(f, leaf({ root_type: "Expense" })));
		["dv_gider_hesabi", "dv_borc_hesabi", "alacak_reeskont_hesabi", "borc_reeskont_hesabi",
		 "reeskont_gider_hesabi", "reeskont_gelir_hesabi"].forEach((f) => frm.set_query(f, leaf()));
	},
});
