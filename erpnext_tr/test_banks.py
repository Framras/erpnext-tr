# Copyright (c) 2026, Framras and contributors
# License: MIT
"""Bank list sync: nothing already there is overwritten; a bank that leaves the list is disabled once."""

from __future__ import annotations

from types import SimpleNamespace

import frappe
from frappe.tests import UnitTestCase

from erpnext_tr.banks import CODE_FIELD, NOT_LISTED_FIELD, load_rows, plan, validate_bank


def _bank(name: str, swift: str | None = None, code: str | None = None, not_listed: int = 0) -> dict:
	return {"name": name, "swift_number": swift, "code": code, "not_listed": not_listed}


def _row(code: str, name: str, swift: str = "") -> dict:
	return {"code": code, "name": name, "swift": swift}


class TestBankListSync(UnitTestCase):
	def test_missing_bank_is_added(self) -> None:
		result = plan([], [_row("0001", "Örnek Bankası A.Ş.", "ORNKTRIS")])
		self.assertEqual(result["insert"], [_row("0001", "Örnek Bankası A.Ş.", "ORNKTRIS")])
		self.assertEqual(result["update"], {})

	def test_existing_bank_found_by_swift_gets_only_its_empty_code(self) -> None:
		banks = [_bank("ÖRNEK BANK (ESKİ AD)", swift="ORNKTRISXXX")]
		result = plan(banks, [_row("0001", "Örnek Bankası A.Ş.", "ORNKTRIS")])
		self.assertEqual(result["insert"], [])
		self.assertEqual(result["update"], {"ÖRNEK BANK (ESKİ AD)": {CODE_FIELD: "0001"}})

	def test_existing_bank_found_by_name_gets_its_empty_swift(self) -> None:
		banks = [_bank("ÖRNEK BANKASI A.Ş.")]
		result = plan(banks, [_row("0001", "Örnek Bankası A.Ş.", "ORNKTRIS")])
		self.assertEqual(
			result["update"], {"ÖRNEK BANKASI A.Ş.": {CODE_FIELD: "0001", "swift_number": "ORNKTRIS"}}
		)

	def test_filled_fields_are_never_overwritten(self) -> None:
		banks = [_bank("Kullanıcının Adı", swift="KULLTRIS", code="0001")]
		result = plan(banks, [_row("0001", "Listedeki Ad", "LSTETRIS")])
		self.assertEqual(result, {"insert": [], "update": {}})

	def test_bank_that_left_the_list_is_disabled_once(self) -> None:
		rows = [_row("0001", "Kalan Bankası A.Ş.")]
		left = _bank("Kapanan Bankası A.Ş.", code="0002")
		self.assertEqual(
			plan([left], rows)["update"], {"Kapanan Bankası A.Ş.": {NOT_LISTED_FIELD: 1, "disabled": 1}}
		)
		# Already marked: a user who enabled it again is not overruled.
		left_marked = _bank("Kapanan Bankası A.Ş.", code="0002", not_listed=1)
		self.assertEqual(plan([left_marked], rows)["update"], {})

	def test_bank_back_on_the_list_loses_the_mark_and_keeps_disabled_as_the_user_left_it(self) -> None:
		banks = [_bank("Dönen Bankası A.Ş.", code="0001", not_listed=1)]
		self.assertEqual(
			plan(banks, [_row("0001", "Dönen Bankası A.Ş.")])["update"],
			{"Dönen Bankası A.Ş.": {NOT_LISTED_FIELD: 0}},
		)

	def test_unmatched_bank_without_a_code_is_left_alone(self) -> None:
		result = plan([_bank("Kodsuz Banka A.Ş.")], [_row("0001", "Başka Bankası A.Ş.")])
		self.assertEqual(result["update"], {})
		self.assertEqual(result["insert"], [_row("0001", "Başka Bankası A.Ş.")])

	def test_name_taken_by_another_coded_bank_is_not_inserted_twice(self) -> None:
		banks = [_bank("Örnek Bankası A.Ş.", code="0002")]
		result = plan(banks, [_row("0001", "Örnek Bankası A.Ş."), _row("0002", "Örnek Bankası A.Ş.")])
		self.assertEqual(result, {"insert": [], "update": {}})

	def test_shipped_list_has_unique_four_digit_codes(self) -> None:
		rows = load_rows()
		codes = [row["code"] for row in rows]
		self.assertTrue(rows)
		self.assertEqual(len(codes), len(set(codes)))
		self.assertTrue(all(len(code) == 4 and code.isdigit() for code in codes))


class TestBankCodeValidation(UnitTestCase):
	def _doc(self, code):
		values = {CODE_FIELD: code}
		return SimpleNamespace(get=values.get, set=values.__setitem__, values=values)

	def test_four_digit_code_is_accepted_and_trimmed(self) -> None:
		doc = self._doc(" 0010 ")
		validate_bank(doc)
		self.assertEqual(doc.values[CODE_FIELD], "0010")

	def test_empty_code_is_stored_empty(self) -> None:
		doc = self._doc("  ")
		validate_bank(doc)
		self.assertIsNone(doc.values[CODE_FIELD])

	def test_other_codes_are_refused(self) -> None:
		for code in ("10", "00100", "TCZB"):
			with self.assertRaises(frappe.ValidationError):
				validate_bank(self._doc(code))
