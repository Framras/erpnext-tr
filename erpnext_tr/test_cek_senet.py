# Copyright (c) 2026, Framras and contributors
# License: MIT

from __future__ import annotations

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate

from erpnext_tr import cek_senet as cs


def _iban(bank5: str, rest16: str) -> str:
	"""Geçerli kontrol basamaklı TR IBAN üretir."""
	bban = bank5 + "0" + rest16
	numeric = "".join(str(int(ch, 36)) for ch in bban + "TR00")
	check = 98 - int(numeric) % 97
	return f"TR{check:02d}{bban}"


class TestCekSenetPure(FrappeTestCase):
	def test_iban_valid_and_bank_code(self) -> None:
		iban = _iban("00010", "0000000000012345")
		self.assertEqual(len(iban), 26)
		self.assertEqual(cs.validate_iban(iban[:4] + " " + iban[4:]), iban)
		self.assertEqual(cs.bank_code_from_iban(iban), "00010")

	def test_iban_bad_check_digit(self) -> None:
		iban = _iban("00010", "0000000000012345")
		bad = iban[:2] + ("00" if iban[2:4] != "00" else "01") + iban[4:]
		self.assertRaises(frappe.ValidationError, cs.validate_iban, bad)
		self.assertRaises(frappe.ValidationError, cs.validate_iban, "DE89370400440532013000")

	def test_ibraz_suresi_ttk_796(self) -> None:
		self.assertEqual(getdate(cs.ibraz_son_tarihi("2026-01-31", 1)), getdate("2026-02-10"))
		self.assertEqual(getdate(cs.ibraz_son_tarihi("2026-01-31", 0)), getdate("2026-02-28"))
		self.assertIsNone(cs.ibraz_son_tarihi(None, 1))

	def test_state_machine_consistency(self) -> None:
		alinan = set(cs.RISK_DURUMLARI) | {cs.TAHSIL_EDILDI, cs.IADE_EDILDI, cs.KAPANDI}
		verilen = {cs.VERILDI, cs.ODENDI, cs.IADE_ALINDI}
		for name, spec in cs.ISLEMLER.items():
			valid = alinan if spec["yon"] == cs.ALINAN else verilen
			self.assertTrue(set(spec["from"]) <= valid, name)
			self.assertIn(spec["to"], valid, name)
			self.assertNotIn(spec["to"], spec["from"], name)
		# her açık alınan durumdan çıkış olmalı
		for durum in cs.RISK_DURUMLARI:
			self.assertTrue(any(durum in s["from"] for s in cs.ISLEMLER.values()), durum)

	def test_je_rows_same_currency_balanced(self) -> None:
		legs = [
			cs.leg("101", "dr", 1000, "TRY", 1, "Customer", "C1"),
			cs.leg("120", "cr", 1000, "TRY", 1, "Customer", "C1"),
		]
		rows, multi = cs.build_je_rows("X", legs, "TRY", {"101": "TRY", "120": "TRY"})
		self.assertFalse(multi)
		self.assertEqual(len(rows), 2)
		self.assertEqual(rows[0]["debit_in_account_currency"], 1000)
		self.assertEqual(rows[1]["party"], "C1")

	def test_je_rows_fx_account_and_merge(self) -> None:
		legs = [
			cs.leg("102USD", "dr", 100, "USD", 40),
			cs.leg("102USD", "dr", 50, "USD", 40),
			cs.leg("101USD", "cr", 150, "USD", 40, "Customer", "C1"),
		]
		rows, multi = cs.build_je_rows("X", legs, "TRY", {"102USD": "USD", "101USD": "USD"})
		self.assertTrue(multi)
		self.assertEqual(len(rows), 2)  # banka ayakları birleşti, cari ayağı ayrı
		self.assertEqual(rows[0]["debit_in_account_currency"], 150)
		self.assertEqual(rows[0]["exchange_rate"], 40)

	def test_je_rows_reject_currency_mismatch(self) -> None:
		legs = [cs.leg("102EUR", "dr", 100, "USD", 40), cs.leg("101", "cr", 100, "USD", 40, "Customer", "C1")]
		self.assertRaises(frappe.ValidationError, cs.build_je_rows, "X", legs, "TRY", {"102EUR": "EUR", "101": "TRY"})
