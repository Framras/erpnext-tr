// Copyright (c) 2026, Framras and contributors
// License: MIT

const TRCS_API = "erpnext_tr.cek_senet";

frappe.ui.form.on("TR Cheque Note", {
	setup(frm) {
		frm.set_query("cari_hesabi", () => ({
			filters: {
				company: frm.doc.sirket,
				is_group: 0,
				account_type: frm.doc.cari_tipi === "Supplier" ? "Payable" : "Receivable",
			},
		}));
		frm.set_query("fatura", () => {
			const f = { docstatus: 1, company: frm.doc.sirket, outstanding_amount: ["!=", 0] };
			if (frm.doc.fatura_turu === "Sales Invoice") f.customer = frm.doc.cari;
			if (frm.doc.fatura_turu === "Purchase Invoice") f.supplier = frm.doc.cari;
			return { filters: f };
		});
		frm.set_query("cek_karnesi", () => ({
			filters: Object.assign(
				{ sirket: frm.doc.sirket, durum: "Aktif" },
				frm.doc.sirket_banka_hesabi ? { banka_hesabi: frm.doc.sirket_banka_hesabi } : {}
			),
		}));
		frm.set_query("sirket_banka_hesabi", () => ({
			filters: { company: frm.doc.sirket, is_company_account: 1 },
		}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.belge_turu === "Çek") {
			frm.add_custom_button(__("Karekod Okut"), () => trcs_karekod_dialog(frm));
		}
		if (frm.doc.yon === "Alınan" && frm.doc.belge_turu === "Çek" && !frm.is_new()) {
			frm.add_custom_button(__("Sorgu Ekle"), () =>
				frappe.new_doc("TR Cheque Inquiry", {
					sirket: frm.doc.sirket, cek_senet: frm.doc.name, cari_tipi: frm.doc.cari_tipi, cari: frm.doc.cari,
					kesideci_vkn: frm.doc.kesideci_vkn,
				})
			, __("Görüntüle"));
		}
		if (frm.doc.docstatus !== 1) return;
		frappe.call({ method: `${TRCS_API}.get_islem_turleri` }).then((r) => {
			const map = r.message || {};
			Object.entries(map).forEach(([islem, spec]) => {
				if (spec.yon !== frm.doc.yon || !spec.from.includes(frm.doc.durum)) return;
				frm.add_custom_button(__(islem), () => trcs_islem_dialog(frm, islem, spec), __("İşlem"));
			});
		});
		frm.add_custom_button(__("Bordrolar"), () =>
			frappe.set_route("List", "TR Cheque Note Transaction", { name: ["in", (frm.doc.hareketler || []).map((h) => h.islem_belgesi).filter(Boolean)] })
		, __("Görüntüle"));
		if (frm.doc.giris_yevmiye) {
			frm.add_custom_button(__("Giriş Yevmiyesi"), () => frappe.set_route("Form", "Journal Entry", frm.doc.giris_yevmiye), __("Görüntüle"));
		}
	},

	cari_tipi(frm) {
		frm.set_value("cari", null);
	},

	cari(frm) {
		if (!frm.doc.cari) return;
		frappe.call({
			method: `${TRCS_API}.get_party_details`,
			args: { cari_tipi: frm.doc.cari_tipi, cari: frm.doc.cari },
		}).then((r) => {
			frm.set_value("cari_adi", r.message.cari_adi);
			if (frm.doc.yon === "Alınan" && !frm.doc.kesideci) {
				frm.set_value("kesideci", r.message.cari_adi);
				if (r.message.vkn) frm.set_value("kesideci_vkn", r.message.vkn);
			}
		});
	},

	iban(frm) {
		if (!frm.doc.iban || frm.doc.iban.replace(/\s/g, "").length < 26) return;
		frappe.call({ method: `${TRCS_API}.iban_bilgisi`, args: { iban: frm.doc.iban } }).then((r) => {
			const m = r.message;
			frm.set_value("iban", m.iban);
			if (m.banka) frm.set_value("banka", m.banka);
			else frappe.show_alert({ message: __("IBAN'daki banka kodu ({0}) banka listesinde bulunamadı.", [m.banka_kodu]), indicator: "orange" });
		});
	},

	yon(frm) {
		frm.set_value("cari_tipi", frm.doc.yon === "Verilen" ? "Supplier" : "Customer");
	},

	vade_tarihi(frm) {
		if (frm.doc.belge_turu === "Çek" && !frm.doc.keside_tarihi) frm.set_value("keside_tarihi", frm.doc.vade_tarihi);
	},
});

function trcs_apply_karekod(frm, text) {
	frm.set_value("karekod", text);
	frappe.call({ method: `${TRCS_API}.karekod_bilgisi`, args: { karekod: text, sirket: frm.doc.sirket } }).then((r) => {
		const m = r.message || {};
		const map = { seri_no: "seri_no", iban: "iban", banka: "banka", sube_kodu: "sube_kodu", hesap_no: "hesap_no", mersis: "kesideci_mersis" };
		const filled = [];
		Object.entries(map).forEach(([src, dst]) => {
			if (m[src] && !frm.doc[dst]) { frm.set_value(dst, m[src]); filled.push(dst); }
		});
		const vkn = m.vkn || m.tckn;
		if (vkn && !frm.doc.kesideci_vkn) { frm.set_value("kesideci_vkn", vkn); filled.push("kesideci_vkn"); }
		frappe.show_alert({
			message: filled.length
				? __("Karekoddan dolduruldu ({0}): {1}", [m.kaynak || "", filled.join(", ")])
				: __("Karekoddan alan çıkarılamadı. Ayarlara bankanızın karekod şablonunu ekleyebilirsiniz."),
			indicator: filled.length ? "green" : "orange",
		});
	});
}

function trcs_karekod_dialog(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Karekod Okut"),
		fields: [
			{ fieldname: "karekod", fieldtype: "Small Text", label: __("Karekod Verisi"),
			  description: __("El tipi karekod okuyucu ile bu alana okutun veya yapıştırın.") },
		],
		primary_action_label: __("Uygula"),
		primary_action(v) { d.hide(); if (v.karekod) trcs_apply_karekod(frm, v.karekod.trim()); },
	});
	if (frappe.ui.Scanner) {
		d.add_custom_action(__("Kamera ile Tara"), () => {
			new frappe.ui.Scanner({
				dialog: true, multiple: false,
				on_scan(data) { d.hide(); trcs_apply_karekod(frm, (data && (data.decodedText || data.result && data.result.text)) || ""); },
			});
		});
	}
	d.show();
	setTimeout(() => d.fields_dict.karekod.$input.focus(), 300);
}

function trcs_islem_dialog(frm, islem, spec) {
	const ciro = islem === "Ciro Et";
	const karsiliksiz = islem === "Karşılıksız / Protestolu";
	const iskonto = islem === "İskontoya Ver";
	const bank_needed = spec.banka || (karsiliksiz && frm.doc.durum === "İskontoda");
	const fields = [
		{ fieldname: "tarih", fieldtype: "Date", label: __("Tarih"), default: frappe.datetime.get_today(), reqd: 1 },
		{
			fieldname: "banka_hesabi", fieldtype: "Link", options: "Account", label: __("Banka / Kasa Hesabı"),
			reqd: bank_needed ? 1 : 0,
			default: ["Tahsil Et", "Portföye Geri Al"].includes(islem) ? frm.doc.bulundugu_banka_hesabi : null,
			get_query: () => ({ filters: { company: frm.doc.sirket, is_group: 0, account_type: ["in", ["Bank", "Cash"]] } }),
		},
	];
	if (ciro) {
		fields.push(
			{ fieldname: "karsi_cari_tipi", fieldtype: "Select", options: "Supplier\nCustomer", default: "Supplier", label: __("Ciro Edilen Cari Tipi"), reqd: 1 },
			{ fieldname: "karsi_cari", fieldtype: "Dynamic Link", options: "karsi_cari_tipi", label: __("Ciro Edilen Cari"), reqd: 1 }
		);
	}
	if (karsiliksiz && frm.doc.belge_turu === "Çek" && !["İskontoda", "Ciro Edildi"].includes(frm.doc.durum)) {
		fields.push({
			fieldname: "banka_odemesi", fieldtype: "Currency", label: __("Bankanın Ödediği (5941 s.K. m.3)"),
			description: __("Karşılıksız çekte bankanın yasal sorumluluk tutarı kadar yaptığı ödeme. Girilirse banka hesabı zorunlu."),
		});
	}
	if (iskonto) {
		fields.push({ fieldname: "iskonto_faizi", fieldtype: "Currency", label: __("İskonto Faizi") });
	}
	if (frm.doc.para_birimi && frm.doc.tutar_tl && frm.doc.tutar !== frm.doc.tutar_tl && bank_needed) {
		fields.push({ fieldname: "kur", fieldtype: "Float", label: __("İşlem Kuru"), description: __("Boşsa belge kuru ({0}).", [frm.doc.kur]) });
	}
	fields.push(
		{ fieldname: "sb", fieldtype: "Section Break", label: __("Masraf"), collapsible: 1 },
		{ fieldname: "masraf_tutari", fieldtype: "Currency", label: __("Masraf Tutarı") },
		{ fieldname: "masrafi_cariye_yansit", fieldtype: "Check", label: __("Masrafı Cariye Yansıt") },
		{ fieldname: "aciklama", fieldtype: "Small Text", label: __("Açıklama") }
	);

	const d = new frappe.ui.Dialog({
		title: __("{0}: {1}", [__(islem), frm.doc.seri_no || frm.doc.name]),
		fields,
		primary_action_label: __("Kaydet"),
		primary_action(values) {
			frappe.call({
				method: `${TRCS_API}.islem_yap`,
				args: Object.assign({ cek_senet: frm.doc.name, islem_turu: islem }, values),
				freeze: true,
				freeze_message: __("Yevmiye oluşturuluyor..."),
			}).then((r) => {
				d.hide();
				frappe.show_alert({ message: __("Bordro {0} kaydedildi", [r.message]), indicator: "green" });
				frm.reload_doc();
			});
		},
	});
	d.show();
}
