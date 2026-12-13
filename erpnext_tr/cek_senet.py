# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Çek / Senet portföy ve hareket motoru.

Hukuki çerçeve: TTK 776-779 (bono), 780-823 (çek), 5941 sayılı Çek Kanunu. Muhasebe: Tek Düzen
Hesap Planı (101 Alınan Çekler, 103 Verilen Çekler ve Ödeme Emirleri, 121/221 Alacak Senetleri,
321/421 Borç Senetleri).

Temel kural: çek/senet hesaplarına düşen her yevmiye satırı, belgenin asıl carisini (alınan belgede
belgeyi veren, verilen belgede lehtarı) taşır. Böylece cari bazında risk, mutabakat ve
GL-portföy uzlaştırması yapılabilir. Hesaplar şirketin hesap planında tanımlıdır ve
"TR Cheque Note Settings" kaydında seçilir; eksik ayar açık bir hata mesajıyla bildirilir.
"""

from __future__ import annotations

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, get_link_to_form, getdate, today

SETTINGS = "TR Cheque Note Settings"
INSTRUMENT = "TR Cheque Note"
MOVEMENT = "TR Cheque Note Movement"
TRANSACTION = "TR Cheque Note Transaction"

CEK, SENET = "Çek", "Senet"
ALINAN, VERILEN = "Alınan", "Verilen"

# Durumlar
TASLAK = "Taslak"
PORTFOY = "Portföyde"
TAHSILDE = "Tahsilde"
TEMINATTA = "Teminatta"
ISKONTODA = "İskontoda"
CIRO = "Ciro Edildi"
TAHSIL_EDILDI = "Tahsil Edildi"
KARSILIKSIZ = "Karşılıksız"
IADE_EDILDI = "İade Edildi"
KAPANDI = "Kapandı"
VERILDI = "Verildi"
ODENDI = "Ödendi"
IADE_ALINDI = "İade Alındı"
IPTAL = "İptal"

# Alınan belgelerde şirketin hâlâ risk taşıdığı durumlar (ciro/iskonto: rücu riski, TTK 808 / 690)
RISK_DURUMLARI = (PORTFOY, TAHSILDE, TEMINATTA, ISKONTODA, CIRO, KARSILIKSIZ)
SARTA_BAGLI_RISK = (CIRO, ISKONTODA)
ACIK_VERILEN = (VERILDI,)

# İşlem türleri: yön, izin verilen başlangıç durumları, sonuç durumu, zorunlu alanlar
ISLEMLER: dict[str, dict] = {
	"Tahsile Ver": {"yon": ALINAN, "from": (PORTFOY,), "to": TAHSILDE, "banka": 1},
	"Teminata Ver": {"yon": ALINAN, "from": (PORTFOY,), "to": TEMINATTA, "banka": 1},
	"Portföye Geri Al": {"yon": ALINAN, "from": (TAHSILDE, TEMINATTA), "to": PORTFOY},
	"Tahsil Et": {"yon": ALINAN, "from": (PORTFOY, TAHSILDE, TEMINATTA, KARSILIKSIZ), "to": TAHSIL_EDILDI, "banka": 1},
	"Ciro Et": {"yon": ALINAN, "from": (PORTFOY,), "to": CIRO, "karsi_cari": 1},
	"Cirodan Geri Al": {"yon": ALINAN, "from": (CIRO,), "to": PORTFOY},
	"İskontoya Ver": {"yon": ALINAN, "from": (PORTFOY,), "to": ISKONTODA, "banka": 1},
	"Karşılıksız / Protestolu": {"yon": ALINAN, "from": (PORTFOY, TAHSILDE, TEMINATTA, ISKONTODA, CIRO), "to": KARSILIKSIZ},
	"Cariye İade Et": {"yon": ALINAN, "from": (PORTFOY, KARSILIKSIZ), "to": IADE_EDILDI},
	"Riski Kapat": {"yon": ALINAN, "from": (CIRO, ISKONTODA), "to": KAPANDI},
	"Ödeme Yap": {"yon": VERILEN, "from": (VERILDI,), "to": ODENDI, "banka": 1},
	"İade Al": {"yon": VERILEN, "from": (VERILDI,), "to": IADE_ALINDI},
}

# Ayar alanı → (etiket, izin verilen hesap no ön ekleri; boş = serbest)
ACCOUNT_FIELDS: dict[str, tuple[str, tuple[str, ...]]] = {
	"cek_portfoy_hesabi": ("Portföydeki Çekler", ("101",)),
	"cek_tahsil_hesabi": ("Tahsile Verilen Çekler", ("101",)),
	"cek_teminat_hesabi": ("Teminata Verilen Çekler", ("101",)),
	"karsiliksiz_cek_hesabi": ("Karşılıksız Çekler", ()),
	"senet_portfoy_hesabi": ("Portföydeki Senetler", ("121", "221")),
	"senet_tahsil_hesabi": ("Tahsile Verilen Senetler", ("121", "221")),
	"senet_teminat_hesabi": ("Teminata Verilen Senetler", ("121", "221")),
	"protestolu_senet_hesabi": ("Protestolu Senetler", ()),
	"verilen_cek_hesabi": ("Verilen Çekler", ("103",)),
	"borc_senedi_hesabi": ("Borç Senetleri", ("321", "421")),
}
EXPENSE_FIELDS = {
	"banka_masraf_hesabi": "Banka / Protesto Masraf Hesabı",
	"iskonto_faiz_hesabi": "İskonto Faiz Gider Hesabı",
}
# Diğer ayar hesapları: (etiket, ön ekler) — tür serbest, şirket/yaprak/grup kontrol edilir
OTHER_ACCOUNT_FIELDS: dict[str, tuple[str, tuple[str, ...]]] = {
	"dv_gider_hesabi": ("Damga Vergisi Gider Hesabı", ("7", "6")),
	"dv_borc_hesabi": ("Ödenecek Damga Vergisi Hesabı", ("360",)),
	"alacak_reeskont_hesabi": ("Alacak Senetleri Reeskontu", ("122", "222")),
	"borc_reeskont_hesabi": ("Borç Senetleri Reeskontu", ("322", "422")),
	"reeskont_gider_hesabi": ("Reeskont Faiz Giderleri", ("657",)),
	"reeskont_gelir_hesabi": ("Reeskont Faiz Gelirleri", ("647",)),
}
# Hesap planında çek/senet grubu sayılan ön ekler (ayar yapılmamış şirketlerde de kontrol için)
INSTRUMENT_PREFIXES = ("101", "103", "121", "221", "321", "421")


def _norm(num) -> str:
	return "".join(ch for ch in str(num or "") if ch.isdigit())


# --------------------------------------------------------------------------- #
# Ayarlar
# --------------------------------------------------------------------------- #
def get_settings(company: str, throw: bool = True):
	name = frappe.db.exists(SETTINGS, {"sirket": company})
	if not name:
		if not throw:
			return None
		frappe.throw(
			_(
				"{0} şirketi için Çek/Senet Ayarları tanımlı değil. Önce {1} kaydını oluşturup "
				"portföy, tahsil, teminat ve verilen çek/senet hesaplarını seçin."
			).format(frappe.bold(company), frappe.bold(_(SETTINGS))),
			title=_("Çek/Senet Ayarları Eksik"),
		)
	return frappe.get_cached_doc(SETTINGS, name)


def required_account(settings, fieldname: str) -> str:
	acc = settings.get(fieldname)
	if not acc:
		label = (ACCOUNT_FIELDS.get(fieldname) or OTHER_ACCOUNT_FIELDS.get(fieldname) or (EXPENSE_FIELDS.get(fieldname, fieldname),))[0]
		frappe.throw(
			_("Çek/Senet Ayarları ({0}): '{1}' hesabı seçilmemiş. {2}").format(
				settings.sirket, _(label), get_link_to_form(SETTINGS, settings.name)
			),
			title=_("Çek/Senet Ayarları Eksik"),
		)
	return acc


def _prefix(belge_turu: str) -> str:
	return "cek" if belge_turu == CEK else "senet"


def status_account(settings, belge_turu: str, yon: str, durum: str, party_account: str | None = None):
	"""Belgenin verilen durumda durması gereken hesap; kapanmış durumlar için None."""
	p = _prefix(belge_turu)
	if yon == VERILEN:
		if durum == VERILDI:
			return required_account(settings, "verilen_cek_hesabi" if belge_turu == CEK else "borc_senedi_hesabi")
		return None
	if durum == PORTFOY:
		return required_account(settings, f"{p}_portfoy_hesabi")
	if durum == TAHSILDE:
		return settings.get(f"{p}_tahsil_hesabi") or required_account(settings, f"{p}_portfoy_hesabi")
	if durum == TEMINATTA:
		return settings.get(f"{p}_teminat_hesabi") or required_account(settings, f"{p}_portfoy_hesabi")
	if durum == KARSILIKSIZ:
		field = "karsiliksiz_cek_hesabi" if belge_turu == CEK else "protestolu_senet_hesabi"
		return settings.get(field) or party_account
	return None


def instrument_accounts(company: str) -> set[str]:
	"""Çek/senet hesabı sayılan yaprak hesaplar: ayarlardakiler + 101/103/121/221/321/421 altı."""
	key = f"tr_cek_senet_accounts::{company}"
	cached = frappe.flags.setdefault("tr_cek_senet_cache", {})
	if key in cached:
		return cached[key]
	out = set()
	for a in frappe.get_all(
		"Account", filters={"company": company, "is_group": 0}, fields=["name", "account_number", "account_type"]
	):
		if _norm(a.account_number).startswith(INSTRUMENT_PREFIXES) and a.account_type not in ("Receivable", "Payable"):
			out.add(a.name)
	settings = get_settings(company, throw=False)
	if settings:
		for f in ACCOUNT_FIELDS:
			acc = settings.get(f)
			if acc and frappe.get_cached_value("Account", acc, "account_type") not in ("Receivable", "Payable"):
				out.add(acc)
	cached[key] = out
	return out


# --------------------------------------------------------------------------- #
# Yardımcı doğrulamalar
# --------------------------------------------------------------------------- #
def validate_iban(iban: str | None) -> str | None:
	"""TR IBAN: 26 karakter, ISO 13616 mod-97 kontrolü. Normalize edilmiş IBAN döner."""
	if not iban:
		return None
	value = "".join(str(iban).split()).upper()
	if not value.startswith("TR") or len(value) != 26 or not value[2:].isdigit():
		frappe.throw(_("IBAN 'TR' ile başlamalı ve 26 karakter olmalıdır: {0}").format(iban))
	rearranged = value[4:] + value[:4]
	numeric = "".join(str(int(ch, 36)) for ch in rearranged)
	if int(numeric) % 97 != 1:
		frappe.throw(_("IBAN kontrol basamağı hatalı: {0}").format(iban))
	return value


def bank_code_from_iban(iban: str) -> str:
	"""TR IBAN'ın 5-9. haneleri banka kodudur (5 hane, TCMB kodu başında 0 ile)."""
	return iban[4:9]


def find_bank_by_code(code: str) -> str | None:
	if not code:
		return None
	target = int(code)
	for b in frappe.get_all("Bank", filters={"custom_tcmb_banka_kodu": ["is", "set"]}, fields=["name", "custom_tcmb_banka_kodu"]):
		if str(b.custom_tcmb_banka_kodu).isdigit() and int(b.custom_tcmb_banka_kodu) == target:
			return b.name
	return None


def ibraz_son_tarihi(keside_tarihi, ayni_yer: int | bool):
	"""TTK 796: ödeneceği yerde keşide edilen çek 10 gün, başka yerde keşide edilen çek 1 ay içinde
	ibraz edilmelidir (süre keşide tarihinden başlar)."""
	if not keside_tarihi:
		return None
	return add_days(keside_tarihi, 10) if cint(ayni_yer) else add_months(keside_tarihi, 1)


def party_account(company: str, party_type: str, party: str, override: str | None = None) -> str:
	if override:
		return override
	from erpnext.accounts.party import get_party_account

	acc = get_party_account(party_type, party, company)
	if not acc:
		frappe.throw(_("{0} {1} için {2} şirketinde cari hesap bulunamadı.").format(_(party_type), party, company))
	return acc


# --------------------------------------------------------------------------- #
# Yevmiye kurgusu
# --------------------------------------------------------------------------- #
class Leg(frappe._dict):
	"""Bir yevmiye ayağı. amount: ccy cinsinden; base = amount * rate (şirket para birimi)."""


def leg(account, side, amount, ccy, rate, party_type=None, party=None, remark=None, **extra) -> Leg:
	return Leg(
		account=account,
		side=side,  # "dr" / "cr"
		amount=flt(amount),
		ccy=ccy,
		rate=flt(rate) or 1.0,
		party_type=party_type,
		party=party,
		remark=remark,
		**extra,
	)


def _precision() -> int:
	return cint(frappe.get_precision("Journal Entry Account", "debit")) or 2


def build_je_rows(company: str, legs: list[Leg], company_ccy: str, account_ccy: dict[str, str]):
	"""Ayakları yevmiye satırlarına çevirir, kur farkını dengeler. (satırlar, multi_currency) döner."""
	prec = _precision()
	merged: dict[tuple, Leg] = {}
	ordered: list[Leg] = []
	for lg in legs:
		if not lg.amount:
			continue
		if lg.party:  # cari satırları belge bazında kalır (izlenebilirlik)
			ordered.append(lg)
			continue
		key = (lg.account, lg.side, lg.ccy, lg.rate)
		if key in merged:
			merged[key].amount += lg.amount
		else:
			merged[key] = Leg(lg)
			ordered.append(merged[key])

	rows, multi = [], False
	total = 0.0
	for lg in ordered:
		acc_ccy = account_ccy.get(lg.account) or company_ccy
		base = flt(lg.amount * lg.rate, prec)
		if acc_ccy == company_ccy:
			amt_acc, rate = base, 1.0
		elif acc_ccy == lg.ccy:
			amt_acc, rate = flt(lg.amount, prec), lg.rate
			multi = True
		else:
			frappe.throw(
				_("{0} hesabının para birimi ({1}) belgenin para birimi ({2}) ile uyumlu değil.").format(
					lg.account, acc_ccy, lg.ccy
				)
			)
		base = flt(amt_acc * rate, prec)
		total += base if lg.side == "dr" else -base
		row = {
			"account": lg.account,
			"party_type": lg.party_type,
			"party": lg.party,
			"exchange_rate": rate,
			"debit_in_account_currency" if lg.side == "dr" else "credit_in_account_currency": amt_acc,
			"user_remark": lg.remark,
		}
		for k in ("reference_type", "reference_name", "is_advance", "cost_center"):
			if lg.get(k):
				row[k] = lg[k]
		rows.append(row)

	diff = flt(total, prec)
	if diff:
		gl_acc = frappe.get_cached_value("Company", company, "exchange_gain_loss_account")
		if not gl_acc:
			frappe.throw(
				_("Kur farkı oluştu ({0}) ancak {1} şirket kartında 'Kur Farkı Kâr/Zarar Hesabı' tanımlı değil.").format(
					diff, company
				)
			)
		rows.append(
			{
				"account": gl_acc,
				"exchange_rate": 1.0,
				"credit_in_account_currency" if diff > 0 else "debit_in_account_currency": abs(diff),
				"user_remark": _("Çek/senet kur farkı"),
			}
		)
	return rows, multi


def make_journal_entry(company, posting_date, legs, remark, cheque_no=None, cheque_date=None):
	"""Ayaklardan yevmiye oluşturup gönderir; adını döner. Ayak yoksa None."""
	legs = [lg for lg in legs if flt(lg.amount)]
	if not legs:
		return None
	company_ccy = frappe.get_cached_value("Company", company, "default_currency")
	accounts = {lg.account for lg in legs}
	meta = {
		a.name: a
		for a in frappe.get_all(
			"Account",
			filters={"name": ["in", list(accounts)]},
			fields=["name", "account_currency", "account_type", "root_type", "company", "is_group", "disabled"],
		)
	}
	default_cc = frappe.get_cached_value("Company", company, "cost_center")
	for lg in legs:
		a = meta.get(lg.account)
		if not a:
			frappe.throw(_("Hesap bulunamadı: {0}").format(lg.account))
		if a.company != company or a.is_group or a.disabled:
			frappe.throw(_("{0} hesabı {1} şirketinin aktif bir alt (yaprak) hesabı olmalıdır.").format(lg.account, company))
		if a.root_type in ("Income", "Expense") and not lg.get("cost_center"):
			if not default_cc:
				frappe.throw(_("{0} şirketinde varsayılan Maliyet Merkezi tanımlı değil.").format(company))
			lg.cost_center = default_cc

	rows, multi = build_je_rows(company, legs, company_ccy, {k: v.account_currency for k, v in meta.items()})
	has_bank = any(meta.get(r["account"]) and meta[r["account"]].account_type in ("Bank", "Cash") for r in rows)

	je = frappe.new_doc("Journal Entry")
	je.voucher_type = "Bank Entry" if has_bank else "Journal Entry"
	je.company = company
	je.posting_date = getdate(posting_date)
	je.multi_currency = 1 if multi else 0
	je.user_remark = remark
	je.cheque_no = (cheque_no or "")[:140] or None
	je.cheque_date = cheque_date or (posting_date if has_bank else None)
	if has_bank and not je.cheque_no:
		je.cheque_no = remark[:140]
	for r in rows:
		je.append("accounts", r)
	je.flags.from_cek_senet = True
	je.insert()
	je.submit()
	return je.name


def cancel_journal_entry(name: str | None) -> None:
	if not name or not frappe.db.exists("Journal Entry", name):
		return
	je = frappe.get_doc("Journal Entry", name)
	if je.docstatus != 1:
		return
	je.flags.ignore_links = True
	je.flags.from_cek_senet = True
	je.cancel()


# --------------------------------------------------------------------------- #
# Belge (register) üzerindeki hareketler
# --------------------------------------------------------------------------- #
STATE_FIELDS = ("durum", "hesap", "acik_tutar", "bulundugu_banka_hesabi", "ciro_cari_tipi", "ciro_cari", "son_islem_tarihi")


def snapshot(inst) -> dict:
	return {f: (str(inst.get(f)) if f == "son_islem_tarihi" and inst.get(f) else inst.get(f)) for f in STATE_FIELDS}


def add_movement(inst, islem, yeni_durum, tarih, tutar, kalan=0, hesap=None, islem_belgesi=None, yevmiye=None, aciklama=None, karsi=None):
	"""tutar: işlem tutarı; kalan: işlemden sonra belgenin açık tutarı (hesapta duran)."""
	row = inst.append(
		"hareketler",
		{
			"tarih": getdate(tarih),
			"islem": islem,
			"onceki_durum": inst.get("durum"),
			"yeni_durum": yeni_durum,
			"hesap": hesap,
			"tutar": flt(tutar),
			"kalan_tutar": flt(kalan),
			"karsi_cari_tipi": (karsi or {}).get("party_type"),
			"karsi_cari": (karsi or {}).get("party"),
			"islem_belgesi": islem_belgesi,
			"yevmiye": yevmiye,
			"aciklama": aciklama,
			"onceki_degerler": json.dumps(snapshot(inst), default=str),
		},
	)
	return row


def last_active_movement(inst):
	rows = [r for r in inst.get("hareketler") or [] if not cint(r.iptal)]
	return rows[-1] if rows else None


# --------------------------------------------------------------------------- #
# İşlem (bordro) ayakları
# --------------------------------------------------------------------------- #
def legs_for_item(tx, inst, item, settings) -> tuple[list[Leg], dict]:
	"""Bir bordro satırı için yevmiye ayakları ve belgenin yeni durum alanları."""
	spec = ISLEMLER[tx.islem_turu]
	company_ccy = frappe.get_cached_value("Company", tx.sirket, "default_currency")
	ccy = inst.para_birimi or company_ccy
	irate = flt(inst.kur) or 1.0
	crate = flt(tx.kur) if (ccy != company_ccy and flt(tx.kur)) else irate
	amt = flt(inst.acik_tutar) or flt(inst.tutar)
	P = {"party_type": inst.cari_tipi, "party": inst.cari}
	pacc = party_account(tx.sirket, inst.cari_tipi, inst.cari, inst.cari_hesabi)
	cur = inst.hesap
	remark = f"{inst.belge_turu} {inst.seri_no or inst.name} ({inst.name})"

	def ileg(account, side, amount=amt, **party):
		p = party or P
		return leg(account, side, amount, ccy, irate, p.get("party_type"), p.get("party"), remark)

	def cleg(account, side, amount=amt):
		return leg(account, side, amount, ccy, crate, remark=remark)

	legs: list[Leg] = []
	new = {"durum": spec["to"], "son_islem_tarihi": tx.tarih}
	islem = tx.islem_turu
	target = status_account(settings, inst.belge_turu, inst.yon, spec["to"], pacc)

	if islem in ("Tahsile Ver", "Teminata Ver", "Portföye Geri Al"):
		if target != cur:
			legs += [ileg(target, "dr"), ileg(cur, "cr")]
		new["hesap"] = target
		new["bulundugu_banka_hesabi"] = tx.banka_hesabi if islem != "Portföye Geri Al" else None

	elif islem == "Tahsil Et":
		legs += [cleg(tx.banka_hesabi, "dr"), ileg(cur, "cr")]
		new.update(hesap=None, acik_tutar=0, bulundugu_banka_hesabi=tx.banka_hesabi)

	elif islem == "Ciro Et":
		kacc = party_account(tx.sirket, tx.karsi_cari_tipi, tx.karsi_cari, tx.karsi_cari_hesabi)
		legs += [ileg(kacc, "dr", party_type=tx.karsi_cari_tipi, party=tx.karsi_cari), ileg(cur, "cr")]
		new.update(hesap=None, ciro_cari_tipi=tx.karsi_cari_tipi, ciro_cari=tx.karsi_cari)

	elif islem == "Cirodan Geri Al":
		kacc = party_account(tx.sirket, inst.ciro_cari_tipi, inst.ciro_cari)
		legs += [ileg(target, "dr"), ileg(kacc, "cr", party_type=inst.ciro_cari_tipi, party=inst.ciro_cari)]
		new.update(hesap=target, ciro_cari_tipi=None, ciro_cari=None)

	elif islem == "İskontoya Ver":
		legs += [cleg(tx.banka_hesabi, "dr"), ileg(cur, "cr")]
		new.update(hesap=None, bulundugu_banka_hesabi=tx.banka_hesabi)

	elif islem == "Karşılıksız / Protestolu":
		bo = flt(item.banka_odemesi)
		kalan = flt(amt - bo)
		if inst.durum == ISKONTODA:
			# Banka iskonto ettiği belgeyi rücu eder: hesabımızdan geri alır.
			legs += [ileg(target, "dr"), cleg(tx.banka_hesabi, "cr")]
		elif inst.durum == CIRO:
			# Ciro edilen cari belgeyi iade eder, ona olan borcumuz geri döner.
			kacc = party_account(tx.sirket, inst.ciro_cari_tipi, inst.ciro_cari)
			legs += [ileg(target, "dr"), ileg(kacc, "cr", party_type=inst.ciro_cari_tipi, party=inst.ciro_cari)]
		else:
			legs += [ileg(target, "dr", kalan), ileg(cur, "cr")]
			if bo:
				legs.append(cleg(tx.banka_hesabi, "dr", bo))
		new.update(hesap=target, acik_tutar=kalan if inst.durum not in (ISKONTODA, CIRO) else amt)

	elif islem == "Cariye İade Et":
		if cur != pacc:
			legs += [ileg(pacc, "dr"), ileg(cur, "cr")]
		new.update(hesap=None, acik_tutar=0)

	elif islem == "Riski Kapat":
		new.update(hesap=None)

	elif islem == "Ödeme Yap":
		legs += [ileg(cur, "dr"), cleg(tx.banka_hesabi, "cr")]
		new.update(hesap=None, acik_tutar=0, bulundugu_banka_hesabi=tx.banka_hesabi)

	elif islem == "İade Al":
		legs += [ileg(cur, "dr"), ileg(pacc, "cr")]
		new.update(hesap=None, acik_tutar=0)

	return legs, new


def transaction_extra_legs(tx, settings) -> list[Leg]:
	"""Bordro düzeyi masraf ve iskonto faizi (şirket para birimi)."""
	ccy = frappe.get_cached_value("Company", tx.sirket, "default_currency")
	out = []
	if flt(tx.masraf_tutari):
		if cint(tx.masrafi_cariye_yansit):
			inst = frappe.get_cached_doc(INSTRUMENT, tx.kalemler[0].cek_senet)
			pacc = party_account(tx.sirket, inst.cari_tipi, inst.cari, inst.cari_hesabi)
			out.append(leg(pacc, "dr", tx.masraf_tutari, ccy, 1, inst.cari_tipi, inst.cari, _("Masraf yansıtma")))
		else:
			acc = tx.masraf_hesabi or required_account(settings, "banka_masraf_hesabi")
			out.append(leg(acc, "dr", tx.masraf_tutari, ccy, 1, remark=_("Banka / protesto masrafı")))
		out.append(leg(tx.banka_hesabi, "cr", tx.masraf_tutari, ccy, 1, remark=_("Masraf")))
	if flt(tx.iskonto_faizi):
		acc = tx.faiz_hesabi or required_account(settings, "iskonto_faiz_hesabi")
		out.append(leg(acc, "dr", tx.iskonto_faizi, ccy, 1, remark=_("İskonto faizi")))
		out.append(leg(tx.banka_hesabi, "cr", tx.iskonto_faizi, ccy, 1, remark=_("İskonto faizi")))
	return out


# --------------------------------------------------------------------------- #
# Whitelisted API (form ve bordro arayüzü)
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def get_islem_turleri():
	return {k: {"yon": v["yon"], "from": list(v["from"]), "to": v["to"], "banka": v.get("banka", 0), "karsi_cari": v.get("karsi_cari", 0)} for k, v in ISLEMLER.items()}


@frappe.whitelist()
def get_uygun_belgeler(sirket, islem_turu, belge_turu=None, cari=None, vade_baslangic=None, vade_bitis=None, bulundugu_banka_hesabi=None):
	"""Bordroya eklenebilecek belgeler (durumu işleme uygun, gönderilmiş)."""
	frappe.has_permission(INSTRUMENT, "read", throw=True)
	spec = ISLEMLER.get(islem_turu)
	if not spec:
		frappe.throw(_("Geçersiz işlem türü: {0}").format(islem_turu))
	filters = {"sirket": sirket, "docstatus": 1, "yon": spec["yon"], "durum": ["in", list(spec["from"])]}
	if belge_turu:
		filters["belge_turu"] = belge_turu
	if cari:
		filters["cari"] = cari
	if bulundugu_banka_hesabi:
		filters["bulundugu_banka_hesabi"] = bulundugu_banka_hesabi
	if vade_baslangic and vade_bitis:
		filters["vade_tarihi"] = ["between", [vade_baslangic, vade_bitis]]
	elif vade_bitis:
		filters["vade_tarihi"] = ["<=", vade_bitis]
	return frappe.get_all(
		INSTRUMENT,
		filters=filters,
		fields=["name", "belge_turu", "seri_no", "cari", "cari_adi", "vade_tarihi", "tutar", "acik_tutar", "para_birimi", "durum"],
		order_by="vade_tarihi asc",
		limit_page_length=500,
	)


@frappe.whitelist()
def islem_yap(cek_senet, islem_turu, tarih=None, banka_hesabi=None, karsi_cari_tipi=None, karsi_cari=None,
	masraf_tutari=0, masrafi_cariye_yansit=0, iskonto_faizi=0, banka_odemesi=0, kur=0, aciklama=None):
	"""Tek belge için bordro oluşturup gönderir (formdaki işlem butonları)."""
	inst = frappe.get_doc(INSTRUMENT, cek_senet)
	tx = frappe.new_doc(TRANSACTION)
	tx.update(
		{
			"sirket": inst.sirket,
			"tarih": tarih or today(),
			"islem_turu": islem_turu,
			"banka_hesabi": banka_hesabi,
			"karsi_cari_tipi": karsi_cari_tipi,
			"karsi_cari": karsi_cari,
			"masraf_tutari": flt(masraf_tutari),
			"masrafi_cariye_yansit": cint(masrafi_cariye_yansit),
			"iskonto_faizi": flt(iskonto_faizi),
			"kur": flt(kur),
			"aciklama": aciklama,
		}
	)
	tx.append("kalemler", {"cek_senet": inst.name, "banka_odemesi": flt(banka_odemesi)})
	tx.insert()
	tx.submit()
	return tx.name


@frappe.whitelist()
def iban_bilgisi(iban):
	"""IBAN'ı doğrular, bankayı TCMB kodundan bulur."""
	value = validate_iban(iban)
	code = bank_code_from_iban(value)
	return {"iban": value, "banka_kodu": code, "banka": find_bank_by_code(code)}


# --------------------------------------------------------------------------- #
# Doc event: çek/senet hesaplarına carisiz kayıt engeli (D23 kuralı aktifken)
# --------------------------------------------------------------------------- #
def validate_instrument_account_party(doc, method=None):
	company = doc.get("company")
	if not company or doc.flags.get("from_cek_senet"):
		return
	from erpnext_tr.rule_checks import _rule_enabled

	if not _rule_enabled(company, "D23"):
		return
	accounts = instrument_accounts(company)
	if not accounts:
		return
	if doc.doctype == "Journal Entry":
		for row in doc.get("accounts") or []:
			if row.account in accounts and not (row.party_type and row.party):
				frappe.throw(
					_(
						"Satır {0}: {1} bir çek/senet hesabıdır; Cari Tipi ve Cari zorunludur "
						"(cari bazında risk, mutabakat ve portföy uzlaştırması için). Çek ve senet "
						"hareketlerini 'TR Cheque Note Transaction' (Çek/Senet Bordrosu) ile yapmanız önerilir."
					).format(row.idx, frappe.bold(row.account)),
					title=_("Çek/Senet Hesabı"),
				)
	elif doc.doctype == "Payment Entry":
		for acc in (doc.get("paid_from"), doc.get("paid_to")):
			if acc and acc in accounts:
				frappe.throw(
					_(
						"{0} bir çek/senet hesabıdır. Ödeme Kaydı bu hesaba cari bilgisi yazamadığı için "
						"kullanılamaz. Alınan/verilen çek ve senetleri 'TR Cheque Note' (Çek/Senet) belgesiyle kaydedin."
					).format(frappe.bold(acc)),
					title=_("Çek/Senet Hesabı"),
				)


# --------------------------------------------------------------------------- #
# Zamanlanmış görev: ciro/iskonto riskinin vade sonrası kapanması
# --------------------------------------------------------------------------- #
def auto_close_risk():
	for s in frappe.get_all(SETTINGS, fields=["name", "sirket", "risk_kapanis_gun"]):
		days = cint(s.risk_kapanis_gun)
		if days <= 0:
			continue
		limit = add_days(today(), -days)
		for name in frappe.get_all(
			INSTRUMENT,
			filters={"sirket": s.sirket, "docstatus": 1, "durum": ["in", list(SARTA_BAGLI_RISK)], "vade_tarihi": ["<", limit]},
			pluck="name",
		):
			try:
				inst = frappe.get_doc(INSTRUMENT, name)
				row = add_movement(
					inst, "Riski Kapat", KAPANDI, today(), inst.acik_tutar, kalan=0,
					aciklama=_("Vadeden {0} gün sonra otomatik kapatıldı").format(days),
				)
				row.db_insert()
				inst.db_set({"durum": KAPANDI, "hesap": None, "son_islem_tarihi": today()})
				frappe.db.commit()
			except Exception:
				frappe.db.rollback()
				frappe.log_error(title=f"Çek/senet otomatik risk kapatma: {name}")


# --------------------------------------------------------------------------- #
# Raporlar için ortak: belge durumunun tarih itibarıyla yeniden kurulması
# --------------------------------------------------------------------------- #
def state_as_of(company: str, date) -> dict[str, frappe._dict]:
	"""{belge: {durum, hesap, tutar}} — tarih itibarıyla son aktif hareket."""
	date = getdate(date)
	insts = {
		d.name: d
		for d in frappe.get_all(
			INSTRUMENT,
			filters={"sirket": company, "docstatus": 1},
			fields=["name", "belge_turu", "yon", "cari_tipi", "cari", "kur", "vade_tarihi", "para_birimi", "tutar", "ciro_cari_tipi", "ciro_cari"],
		)
	}
	if not insts:
		return {}
	out = {}
	moves = frappe.get_all(
		MOVEMENT,
		filters={"parent": ["in", list(insts)], "parenttype": INSTRUMENT, "iptal": 0, "tarih": ["<=", date]},
		fields=["parent", "yeni_durum", "hesap", "kalan_tutar", "idx", "tarih"],
		order_by="parent, idx",
	)
	last = {}
	for m in moves:
		last[m.parent] = m
	for name, m in last.items():
		i = insts[name]
		out[name] = frappe._dict(i, durum=m.yeni_durum, hesap=m.hesap, acik=flt(m.kalan_tutar), base=flt(m.kalan_tutar) * (flt(i.kur) or 1))
	return out


def grouped_open_balances(company: str, date) -> dict[tuple, float]:
	"""{(hesap, cari_tipi, cari): bakiye (borç - alacak, TL)} kayıtlı portföyden."""
	out = defaultdict(float)
	for s in state_as_of(company, date).values():
		if not s.hesap:
			continue
		sign = -1 if s.yon == VERILEN else 1
		out[(s.hesap, s.cari_tipi, s.cari)] += sign * s.base
	return out


# --------------------------------------------------------------------------- #
# Karekod ayrıştırma
# --------------------------------------------------------------------------- #
# Karekodun veri içeriği (alan sırası, ayraçlar) Çeklerde Karekod Uygulamasına İlişkin Tebliğ'de
# yayımlanmamıştır; Tebliğ yalnızca sembolojiyi (ISO/IEC 16022 Data Matrix ECC 200) belirler.
# Bu nedenle iki katman kullanılır:
#   1) Ayarlardaki banka bazlı şablonlar (adlandırılmış gruplu düzenli ifade),
#   2) Doğrulanabilen alanların sezgisel tespiti (IBAN mod-97, VKN/TCKN algoritması, MERSİS).
KAREKOD_GROUPS = ("seri_no", "banka_kodu", "sube_kodu", "hesap_no", "iban", "vkn", "tckn", "mersis")


def karekod_ayristir(text: str, company: str | None = None) -> dict:
	"""Karekod metninden bulunan alanlar: {alan: değer, "kaynak": şablon adı | "sezgisel"}."""
	import re

	from erpnext_tr.validations import validate_tckn, validate_vkn

	raw = (text or "").strip()
	if not raw:
		return {}
	settings = get_settings(company, throw=False) if company else None
	for t in (settings.get("karekod_sablonlari") if settings else None) or []:
		try:
			m = re.search(t.desen, raw)
		except re.error as e:
			frappe.throw(_("Karekod şablonu '{0}' geçersiz: {1}").format(t.aciklama or t.idx, e))
		if m:
			out = {k: v for k, v in m.groupdict().items() if v and k in KAREKOD_GROUPS}
			out["kaynak"] = t.aciklama or _("Şablon {0}").format(t.idx)
			return _karekod_normalize(out)

	out = {"kaynak": "sezgisel"}
	compact = re.sub(r"\s", "", raw).upper()
	m = re.search(r"TR\d{24}", compact)
	if m:
		try:
			out["iban"] = validate_iban(m.group(0))
			out["banka_kodu"] = bank_code_from_iban(out["iban"])
		except frappe.ValidationError:
			frappe.local.message_log = []
	for num in re.findall(r"(?<!\d)\d{10,16}(?!\d)", raw):
		if len(num) == 16 and "mersis" not in out:
			out["mersis"] = num
		elif len(num) == 11 and "tckn" not in out and validate_tckn(num):
			out["tckn"] = num
		elif len(num) == 10 and "vkn" not in out and validate_vkn(num):
			out["vkn"] = num
	return _karekod_normalize(out)


def _karekod_normalize(out: dict) -> dict:
	if out.get("banka_kodu"):
		out["banka"] = find_bank_by_code(out["banka_kodu"])
	if out.get("mersis") and not out.get("vkn"):
		# MERSİS: 0 + VKN (10 hane) + 5 hane sıra no
		cand = out["mersis"][1:11]
		from erpnext_tr.validations import validate_vkn

		if validate_vkn(cand):
			out["vkn"] = cand
	return out


@frappe.whitelist()
def karekod_bilgisi(karekod, sirket=None):
	frappe.has_permission(INSTRUMENT, "read", throw=True)
	return karekod_ayristir(karekod, sirket)


# --------------------------------------------------------------------------- #
# Damga vergisi (verilen belgeler; oran ayarlardan, varsayılan kapalı)
# --------------------------------------------------------------------------- #
def damga_vergisi_tutari(settings, belge_turu: str, yon: str, tutar_tl: float) -> float:
	if not settings or not cint(settings.get("dv_uygula")) or yon != VERILEN:
		return 0.0
	kapsam = settings.get("dv_kapsam") or "Senet"
	if kapsam != "Çek ve Senet" and kapsam != belge_turu:
		return 0.0
	amt = flt(tutar_tl) * flt(settings.get("dv_oran_binde")) / 1000
	cap = flt(settings.get("dv_azami_tutar"))
	if cap and amt > cap:
		amt = cap
	return flt(amt, 2)


# --------------------------------------------------------------------------- #
# Reeskont (VUK 281 / 285) — iç iskonto
# --------------------------------------------------------------------------- #
def reeskont_tutari(nominal: float, gun: int, oran: float, gun_bazi: int = 360) -> float:
	"""İç iskonto: R = A·n·t / (B·100 + n·t); A nominal, n gün, t yıllık % oran, B gün bazı (360/365)."""
	nominal, gun, oran = flt(nominal), cint(gun), flt(oran)
	if nominal <= 0 or gun <= 0 or oran <= 0:
		return 0.0
	base = cint(gun_bazi) or 360
	return flt(nominal * gun * oran / (base * 100 + gun * oran), 2)


# --------------------------------------------------------------------------- #
# Çek karnesi
# --------------------------------------------------------------------------- #
BOOK = "TR Cheque Book"
LEAF = "TR Cheque Book Leaf"
INQUIRY = "TR Cheque Inquiry"


def find_leaf(book: str, seri_no: str | None):
	"""Karnedeki boş yaprak: seri_no verilmişse o yaprak, yoksa sıradaki ilk boş yaprak."""
	filters = {"parent": book, "parenttype": BOOK}
	if seri_no:
		filters["seri_no"] = seri_no
	else:
		filters["durum"] = "Boş"
	rows = frappe.get_all(LEAF, filters=filters, fields=["name", "seri_no", "durum", "cek_senet"], order_by="idx asc", limit=1)
	return rows[0] if rows else None


def use_leaf(book: str, seri_no: str, cek_senet: str) -> None:
	leaf = frappe.db.get_value(LEAF, {"parent": book, "seri_no": seri_no}, ["name", "durum", "cek_senet"], as_dict=True, for_update=True)
	if not leaf:
		frappe.throw(_("{0} seri numaralı yaprak {1} karnesinde yok.").format(seri_no, book))
	if leaf.durum != "Boş" and leaf.cek_senet != cek_senet:
		frappe.throw(_("{0} seri numaralı yaprak kullanılamaz: {1} {2}").format(seri_no, leaf.durum, leaf.cek_senet or ""))
	frappe.db.set_value(LEAF, leaf.name, {"durum": "Kullanıldı", "cek_senet": cek_senet, "kullanim_tarihi": today()})
	_refresh_book_status(book)


def release_leaf(book: str, cek_senet: str) -> None:
	for name in frappe.get_all(LEAF, filters={"parent": book, "cek_senet": cek_senet}, pluck="name"):
		frappe.db.set_value(LEAF, name, {"durum": "Boş", "cek_senet": None, "kullanim_tarihi": None})
	_refresh_book_status(book)


def _refresh_book_status(book: str) -> None:
	empty = frappe.db.count(LEAF, {"parent": book, "durum": "Boş"})
	used = frappe.db.count(LEAF, {"parent": book, "durum": "Kullanıldı"})
	durum = frappe.db.get_value(BOOK, book, "durum")
	if durum == "İptal":
		return
	frappe.db.set_value(BOOK, book, {"bos_yaprak": empty, "kullanilan_yaprak": used, "durum": "Aktif" if empty else "Bitti"})


# --------------------------------------------------------------------------- #
# Çek / risk sorgusu (Karekodlu çek raporu, Findeks)
# --------------------------------------------------------------------------- #
def latest_inquiry(company: str, cek_senet: str | None, party_type: str, party: str, days: int):
	"""Belge veya cari için son geçerli sorgu (gün sınırı içinde)."""
	limit = add_days(today(), -cint(days)) if cint(days) else "1900-01-01"
	base = {"sirket": company, "tarih": [">=", limit]}
	for filters in ({**base, "cek_senet": cek_senet} if cek_senet else None, {**base, "cari_tipi": party_type, "cari": party}):
		if not filters:
			continue
		rows = frappe.get_all(INQUIRY, filters=filters, fields=["name", "tarih", "sonuc"], order_by="tarih desc, creation desc", limit=1)
		if rows:
			return rows[0]
	return None


def check_inquiry_rule(inst, settings) -> str | None:
	"""Alınan çekte ayardaki tutarın üzerindeyse geçerli sorgu zorunluluğu. Sorgu adını döner."""
	if inst.yon != ALINAN or inst.belge_turu != CEK or not settings:
		return None
	esik = flt(settings.get("sorgu_zorunlu_tutar"))
	days = cint(settings.get("sorgu_gecerlilik_gun")) or 30
	q = latest_inquiry(inst.sirket, inst.name, inst.cari_tipi, inst.cari, days)
	if esik and flt(inst.tutar_tl) >= esik and not q:
		frappe.throw(
			_(
				"{0} ve üzeri alınan çeklerde son {1} gün içinde yapılmış bir çek/risk sorgusu (Karekodlu Çek Raporu "
				"veya Findeks) zorunludur. Sorgu sonucunu 'TR Cheque Inquiry' kaydına girip tekrar deneyin."
			).format(frappe.format_value(esik, {"fieldtype": "Currency"}), days),
			title=_("Çek Sorgusu Gerekli"),
		)
	if q and q.sonuc == "Olumsuz" and cint(settings.get("olumsuz_sorguda_engelle")):
		frappe.throw(_("Son sorgu ({0}) olumsuz; ayarlar gereği belge kabul edilemez.").format(q.name), title=_("Olumsuz Sorgu"))
	return q.name if q else None


@frappe.whitelist()
def sorgula(cek_senet=None, cari_tipi=None, cari=None, sorgu_turu=None):
	"""Elektronik sorgu: 'tr_cek_sorgu_saglayici' hook'u tanımlıysa onu çağırır (KKB/Findeks kurumsal
	sözleşmesi olan entegrasyon uygulamaları için). Yoksa sorgunun elle girileceğini bildirir."""
	frappe.has_permission(INQUIRY, "create", throw=True)
	providers = frappe.get_hooks("tr_cek_sorgu_saglayici")
	if not providers:
		frappe.throw(
			_(
				"Tanımlı bir elektronik sorgu sağlayıcısı yok. KKB/Findeks kurumsal web servisi KKB ile sözleşme "
				"gerektirir. Sorguyu Findeks (karekodlu çek için mobil uygulama) üzerinden yapıp sonucu ve raporu "
				"'TR Cheque Inquiry' kaydına girin."
			),
			title=_("Elektronik Sorgu Yok"),
		)
	return frappe.get_attr(providers[-1])(cek_senet=cek_senet, cari_tipi=cari_tipi, cari=cari, sorgu_turu=sorgu_turu)


@frappe.whitelist()
def get_party_details(cari_tipi, cari):
	if cari_tipi not in ("Customer", "Supplier"):
		frappe.throw(_("Cari tipi Customer veya Supplier olmalıdır."))
	frappe.has_permission(cari_tipi, "read", cari, throw=True)
	field = "customer_name" if cari_tipi == "Customer" else "supplier_name"
	return {"cari_adi": frappe.db.get_value(cari_tipi, cari, field), "vkn": frappe.db.get_value(cari_tipi, cari, "tax_id")}


@frappe.whitelist()
def reeskont_varsayilanlari(sirket, tarih=None):
	st = get_settings(sirket, throw=False)
	return {
		"oran": flt(st.reeskont_orani) if st else 0,
		"cek_dahil": cint(st.reeskont_cek_dahil) if st else 1,
		"ters_kayit_tarihi": add_days(tarih, 1) if tarih else None,
	}
