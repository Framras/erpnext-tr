// Copyright (c) 2026, Framras and contributors
// License: MIT

frappe.ui.form.on("TR Cheque Note Transaction", {
	setup(frm) {
		frm.set_query("banka_hesabi", () => ({
			filters: { company: frm.doc.sirket, is_group: 0, account_type: ["in", ["Bank", "Cash"]] },
		}));
		["masraf_hesabi", "faiz_hesabi"].forEach((f) =>
			frm.set_query(f, () => ({ filters: { company: frm.doc.sirket, is_group: 0, root_type: "Expense" } }))
		);
		frm.set_query("karsi_cari_hesabi", () => ({
			filters: {
				company: frm.doc.sirket, is_group: 0,
				account_type: frm.doc.karsi_cari_tipi === "Customer" ? "Receivable" : "Payable",
			},
		}));
		frm.set_query("cek_senet", "kalemler", () => {
			const spec = (frm.__trcs_map || {})[frm.doc.islem_turu];
			const f = { sirket: frm.doc.sirket, docstatus: 1 };
			if (spec) {
				f.yon = spec.yon;
				f.durum = ["in", spec.from];
			}
			if (frm.doc.belge_turu) f.belge_turu = frm.doc.belge_turu;
			return { filters: f };
		});
	},

	onload(frm) {
		frappe.call({ method: "erpnext_tr.cek_senet.get_islem_turleri" }).then((r) => {
			frm.__trcs_map = r.message || {};
		});
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Uygun Belgeleri Getir"), () => trcs_getir(frm));
		}
		if (frm.doc.yevmiye) {
			frm.add_custom_button(__("Yevmiye"), () => frappe.set_route("Form", "Journal Entry", frm.doc.yevmiye), __("Görüntüle"));
		}
	},

	islem_turu(frm) {
		if ((frm.doc.kalemler || []).length) {
			frappe.show_alert({ message: __("İşlem türü değişti; satırların durumu kayıtta yeniden kontrol edilir."), indicator: "orange" });
		}
	},
});

function trcs_getir(frm) {
	if (!frm.doc.sirket || !frm.doc.islem_turu) {
		frappe.msgprint(__("Önce Şirket ve İşlem Türü seçin."));
		return;
	}
	const d = new frappe.ui.Dialog({
		title: __("Uygun Belgeler: {0}", [__(frm.doc.islem_turu)]),
		fields: [
			{ fieldname: "belge_turu", fieldtype: "Select", options: "\nÇek\nSenet", label: __("Belge Türü"), default: frm.doc.belge_turu },
			{ fieldname: "cari", fieldtype: "Data", label: __("Cari (kod)") },
			{ fieldname: "cb", fieldtype: "Column Break" },
			{ fieldname: "vade_baslangic", fieldtype: "Date", label: __("Vade Başlangıç") },
			{ fieldname: "vade_bitis", fieldtype: "Date", label: __("Vade Bitiş") },
			{
				fieldname: "bulundugu_banka_hesabi", fieldtype: "Link", options: "Account", label: __("Bulunduğu Banka"),
				get_query: () => ({ filters: { company: frm.doc.sirket, account_type: "Bank" } }),
			},
		],
		primary_action_label: __("Getir"),
		primary_action(values) {
			frappe.call({
				method: "erpnext_tr.cek_senet.get_uygun_belgeler",
				args: Object.assign({ sirket: frm.doc.sirket, islem_turu: frm.doc.islem_turu }, values),
			}).then((r) => {
				// yeni formdaki boş satırı at
				frm.doc.kalemler = (frm.doc.kalemler || []).filter((k) => k.cek_senet);
				frm.doc.kalemler.forEach((k, i) => (k.idx = i + 1));
				const existing = new Set(frm.doc.kalemler.map((k) => k.cek_senet));
				let n = 0;
				(r.message || []).forEach((b) => {
					if (existing.has(b.name)) return;
					const row = frm.add_child("kalemler", {
						cek_senet: b.name, belge_turu: b.belge_turu, seri_no: b.seri_no, cari_adi: b.cari_adi,
						vade_tarihi: b.vade_tarihi, para_birimi: b.para_birimi, tutar: b.acik_tutar, mevcut_durum: b.durum,
					});
					n += row ? 1 : 0;
				});
				frm.refresh_field("kalemler");
				d.hide();
				frappe.show_alert({ message: __("{0} belge eklendi", [n]), indicator: n ? "green" : "orange" });
			});
		},
	});
	d.show();
}
