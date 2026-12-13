# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek / Senet Portföyü: belgelerin tarih itibarıyla durumu, bulunduğu hesap ve vadeleri."""

from __future__ import annotations

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_months, date_diff, flt, formatdate, get_first_day, getdate, today

from erpnext_tr import cek_senet as cs

ACIK = "Açık"


def execute(filters=None):
	f = frappe._dict(filters or {})
	if not f.sirket:
		frappe.throw(_("Şirket zorunludur"))
	f.tarih = getdate(f.tarih or today())
	data = get_data(f)
	return get_columns(), data, None, get_chart(data, f), get_summary(data)


def get_data(f):
	states = cs.state_as_of(f.sirket, f.tarih)
	if not states:
		return []
	details = {
		d.name: d
		for d in frappe.get_all(
			cs.INSTRUMENT,
			filters={"name": ["in", list(states)]},
			fields=["name", "seri_no", "cari_adi", "kesideci", "banka", "bulundugu_banka_hesabi", "ciro_cari", "kayit_tarihi"],
		)
	}
	open_states = set(cs.RISK_DURUMLARI) | set(cs.ACIK_VERILEN)
	out = []
	for name, s in states.items():
		if f.yon and s.yon != f.yon:
			continue
		if f.belge_turu and s.belge_turu != f.belge_turu:
			continue
		if f.durum == ACIK and s.durum not in open_states:
			continue
		if f.durum and f.durum != ACIK and s.durum != f.durum:
			continue
		if f.cari and s.cari != f.cari:
			continue
		if f.vade_baslangic and getdate(s.vade_tarihi) < getdate(f.vade_baslangic):
			continue
		if f.vade_bitis and getdate(s.vade_tarihi) > getdate(f.vade_bitis):
			continue
		d = details[name]
		if f.banka and d.banka != f.banka:
			continue
		open_amt = s.acik if s.durum in open_states else 0.0
		out.append(
			frappe._dict(
				name=name,
				belge_turu=s.belge_turu,
				yon=s.yon,
				durum=s.durum,
				seri_no=d.seri_no,
				cari_tipi=s.cari_tipi,
				cari=s.cari,
				cari_adi=d.cari_adi,
				kesideci=d.kesideci,
				banka=d.banka,
				vade_tarihi=s.vade_tarihi,
				gun=date_diff(s.vade_tarihi, f.tarih),
				tutar=s.tutar,
				para_birimi=s.para_birimi,
				acik_tutar=open_amt,
				acik_tl=flt(open_amt) * (flt(s.kur) or 1),
				hesap=s.hesap,
				bulundugu_banka_hesabi=d.bulundugu_banka_hesabi,
				ciro_cari=d.ciro_cari,
			)
		)
	out.sort(key=lambda r: (str(r.vade_tarihi), r.name))
	return out


def get_columns():
	return [
		{"label": _("Belge"), "fieldname": "name", "fieldtype": "Link", "options": cs.INSTRUMENT, "width": 140},
		{"label": _("Tür"), "fieldname": "belge_turu", "fieldtype": "Data", "width": 60},
		{"label": _("Yön"), "fieldname": "yon", "fieldtype": "Data", "width": 70},
		{"label": _("Durum"), "fieldname": "durum", "fieldtype": "Data", "width": 100},
		{"label": _("Seri No"), "fieldname": "seri_no", "fieldtype": "Data", "width": 100},
		{"label": _("Cari"), "fieldname": "cari", "fieldtype": "Dynamic Link", "options": "cari_tipi", "width": 120},
		{"label": _("Cari Adı"), "fieldname": "cari_adi", "fieldtype": "Data", "width": 180},
		{"label": _("Keşideci"), "fieldname": "kesideci", "fieldtype": "Data", "width": 150},
		{"label": _("Banka"), "fieldname": "banka", "fieldtype": "Link", "options": "Bank", "width": 120},
		{"label": _("Vade"), "fieldname": "vade_tarihi", "fieldtype": "Date", "width": 95},
		{"label": _("Kalan Gün"), "fieldname": "gun", "fieldtype": "Int", "width": 80},
		{"label": _("Tutar"), "fieldname": "tutar", "fieldtype": "Currency", "options": "para_birimi", "width": 120},
		{"label": _("Para Birimi"), "fieldname": "para_birimi", "fieldtype": "Link", "options": "Currency", "width": 60},
		{"label": _("Açık Tutar"), "fieldname": "acik_tutar", "fieldtype": "Currency", "options": "para_birimi", "width": 120},
		{"label": _("Açık (TL)"), "fieldname": "acik_tl", "fieldtype": "Currency", "width": 120},
		{"label": _("Bulunduğu Hesap"), "fieldname": "hesap", "fieldtype": "Link", "options": "Account", "width": 170},
		{"label": _("Bulunduğu Banka"), "fieldname": "bulundugu_banka_hesabi", "fieldtype": "Link", "options": "Account", "width": 150},
		{"label": _("Ciro Edilen"), "fieldname": "ciro_cari", "fieldtype": "Data", "width": 120},
	]


def get_chart(data, f):
	"""Önümüzdeki 12 ayın vade dağılımı (alınan / verilen, TL)."""
	start = get_first_day(f.tarih)
	months = [add_months(start, i) for i in range(12)]
	keys = [m.strftime("%Y-%m") for m in months]
	al, ver = defaultdict(float), defaultdict(float)
	for r in data:
		if not r.acik_tl:
			continue
		k = getdate(r.vade_tarihi).strftime("%Y-%m")
		if k < keys[0]:
			k = keys[0]
		(al if r.yon == cs.ALINAN else ver)[k] += r.acik_tl
	return {
		"data": {
			"labels": [formatdate(m, "MM.yyyy") for m in months],
			"datasets": [
				{"name": _("Alınan"), "values": [al[k] for k in keys]},
				{"name": _("Verilen"), "values": [ver[k] for k in keys]},
			],
		},
		"type": "bar",
		"fieldtype": "Currency",
	}


def get_summary(data):
	totals = defaultdict(float)
	for r in data:
		totals[(r.yon, r.durum)] += r.acik_tl
	out = []
	for (yon, durum), v in sorted(totals.items()):
		if v:
			out.append({"label": f"{_(yon)} — {_(durum)}", "value": v, "datatype": "Currency",
				"indicator": "Red" if durum == cs.KARSILIKSIZ else "Blue"})
	overdue = sum(r.acik_tl for r in data if r.gun < 0 and r.durum in (cs.PORTFOY, cs.TAHSILDE, cs.TEMINATTA, cs.VERILDI))
	if overdue:
		out.append({"label": _("Vadesi Geçmiş (açık)"), "value": overdue, "datatype": "Currency", "indicator": "Red"})
	return out
