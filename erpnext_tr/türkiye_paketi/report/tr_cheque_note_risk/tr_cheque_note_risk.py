# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek / Senet Risk: asıl cari (Party Link) bazında alınan belge riski, verilen belge taahhüdü,
cari bakiye ve kredi limiti. Ciro edilen ve iskontoya verilen belgeler vadede ödenene kadar
rücu riski taşır (TTK); bu nedenle toplam riske dahildir."""

from __future__ import annotations

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, today

from erpnext_tr import cek_senet as cs
from erpnext_tr.party_link_ar_ap import get_party_link_map, party_label, resolve

RISK_COLS = {
	cs.PORTFOY: "portfoy",
	cs.TAHSILDE: "tahsilde",
	cs.TEMINATTA: "teminatta",
	cs.ISKONTODA: "iskontoda",
	cs.CIRO: "cirolu",
	cs.KARSILIKSIZ: "karsiliksiz",
}
BUCKETS = (("vade_gecmis", None, -1), ("v0_30", 0, 30), ("v31_60", 31, 60), ("v61_90", 61, 90), ("v90", 91, None))


def execute(filters=None):
	f = frappe._dict(filters or {})
	if not f.sirket:
		frappe.throw(_("Şirket zorunludur"))
	f.tarih = getdate(f.tarih or today())
	data = get_data(f)
	return get_columns(f), data


def _bucket(days):
	for key, lo, hi in BUCKETS:
		if lo is None and days <= hi:
			return key
		if hi is None and days >= lo:
			return key
		if lo is not None and hi is not None and lo <= days <= hi:
			return key
	return "v90"


def get_data(f):
	link_map = get_party_link_map()
	party_acc_types = {
		a.name: a.account_type
		for a in frappe.get_all("Account", filters={"company": f.sirket, "account_type": ["in", ["Receivable", "Payable"]]}, fields=["name", "account_type"])
	}
	rows = {}

	def get(key):
		if key not in rows:
			r = frappe._dict(primary_role=key[0], primary_party=key[1], cari_adi=party_label(*key), cari_bakiye=0.0, verilen=0.0, verilen_vade_gecmis=0.0)
			for c in list(RISK_COLS.values()) + [b[0] for b in BUCKETS] + ["risk_toplam", "cek_senet_risk"]:
				r[c] = 0.0
			rows[key] = r
		return rows[key]

	for s in cs.state_as_of(f.sirket, f.tarih).values():
		key = resolve(s.cari_tipi, s.cari, link_map)
		if f.cari and key[1] != f.cari:
			continue
		# Hesapta duran belgede açık tutar; ciro/iskontodaki belgede (hesap dışı) nominal tutar riskte.
		base = s.base if s.hesap else flt(s.tutar) * (flt(s.kur) or 1)
		if s.yon == cs.ALINAN and s.durum in RISK_COLS:
			r = get(key)
			r[RISK_COLS[s.durum]] += base
			# Karşılıksız tutar carinin kendi hesabına (120) yazıldıysa cari bakiyede zaten var
			in_party_account = s.hesap in party_acc_types
			if not in_party_account:
				r.cek_senet_risk += base
			r[_bucket(date_diff(s.vade_tarihi, f.tarih))] += base
		elif s.yon == cs.VERILEN and s.durum in cs.ACIK_VERILEN:
			r = get(key)
			r.verilen += base
			if getdate(s.vade_tarihi) < f.tarih:
				r.verilen_vade_gecmis += base

	# Cari bakiye (120/320 vb. alacak-borç hesapları; alacak +)
	if party_acc_types:
		for d in frappe.db.sql(
			"""
			select party_type, party, sum(debit - credit) as bal
			from `tabGL Entry`
			where company = %s and is_cancelled = 0 and posting_date <= %s and account in %s
				and party_type in ('Customer', 'Supplier') and ifnull(party, '') != ''
			group by party_type, party
			""",
			(f.sirket, f.tarih, tuple(party_acc_types)),
			as_dict=True,
		):
			key = resolve(d.party_type, d.party, link_map)
			if key in rows:
				rows[key].cari_bakiye += flt(d.bal)

	# Kredi limiti (asıl cari müşteri ise)
	limits = {
		d.parent: flt(d.credit_limit)
		for d in frappe.get_all(
			"Customer Credit Limit", filters={"company": f.sirket, "parenttype": "Customer"}, fields=["parent", "credit_limit"]
		)
	}
	# Son çek/risk sorgusu (asıl cariye bağlı tüm cariler)
	for q in frappe.get_all(
		cs.INQUIRY, filters={"sirket": f.sirket, "tarih": ["<=", f.tarih]},
		fields=["cari_tipi", "cari", "tarih", "sonuc", "kredi_notu"], order_by="tarih asc, creation asc",
	):
		key = resolve(q.cari_tipi, q.cari, link_map)
		if key in rows:
			rows[key].son_sorgu_tarihi, rows[key].son_sorgu_sonucu = q.tarih, q.sonuc
			if q.kredi_notu:
				rows[key].kredi_notu = q.kredi_notu

	out = []
	for key, r in rows.items():
		r.risk_toplam = r.cari_bakiye + r.cek_senet_risk
		if key[0] == "Customer":
			r.kredi_limiti = limits.get(key[1], 0.0)
			r.limit_asimi = max(r.risk_toplam - r.kredi_limiti, 0.0) if r.kredi_limiti else 0.0
		if f.yalnizca_riskli and not (r.cek_senet_risk or r.verilen):
			continue
		out.append(r)
	out.sort(key=lambda r: r.risk_toplam, reverse=True)
	if out:
		total = frappe._dict(primary_party=_("Toplam"), bold=1)
		for k in out[0]:
			if isinstance(out[0][k], float):
				total[k] = sum(flt(r.get(k)) for r in out)
		out.append(total)
	return out


def get_columns(f):
	cur = lambda label, fn, w=120: {"label": label, "fieldname": fn, "fieldtype": "Currency", "width": w}
	return [
		{"label": _("Asıl Cari"), "fieldname": "primary_party", "fieldtype": "Dynamic Link", "options": "primary_role", "width": 130},
		{"label": _("Cari Adı"), "fieldname": "cari_adi", "fieldtype": "Data", "width": 200},
		cur(_("Portföyde"), "portfoy"),
		cur(_("Tahsilde"), "tahsilde"),
		cur(_("Teminatta"), "teminatta"),
		cur(_("İskontoda (rücu)"), "iskontoda"),
		cur(_("Ciro Edilen (rücu)"), "cirolu"),
		cur(_("Karşılıksız / Protestolu"), "karsiliksiz", 130),
		cur(_("Çek/Senet Riski"), "cek_senet_risk", 130),
		cur(_("Cari Bakiye (alacak +)"), "cari_bakiye", 140),
		cur(_("Toplam Risk"), "risk_toplam", 130),
		cur(_("Kredi Limiti"), "kredi_limiti"),
		cur(_("Limit Aşımı"), "limit_asimi"),
		cur(_("Vadesi Geçmiş"), "vade_gecmis"),
		cur(_("0-30 Gün"), "v0_30", 105),
		cur(_("31-60 Gün"), "v31_60", 105),
		cur(_("61-90 Gün"), "v61_90", 105),
		cur(_("90+ Gün"), "v90", 105),
		cur(_("Verilen (Ödenmemiş)"), "verilen", 130),
		cur(_("Verilen Vadesi Geçmiş"), "verilen_vade_gecmis", 140),
		{"label": _("Son Sorgu"), "fieldname": "son_sorgu_tarihi", "fieldtype": "Date", "width": 95},
		{"label": _("Sorgu Sonucu"), "fieldname": "son_sorgu_sonucu", "fieldtype": "Data", "width": 95},
		{"label": _("Findeks Notu"), "fieldname": "kredi_notu", "fieldtype": "Int", "width": 90},
	]
