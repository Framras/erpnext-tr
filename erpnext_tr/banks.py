# Copyright (c) 2026, Framras and contributors
# License: MIT
"""TCMB Kurum / Banka Kodu on ERPNext's Bank, and the bank list in ``data/tr_banks.csv``.

The list holds the banks operating in Türkiye with their TCMB institution code (the four-digit
EFT / FAST participant code) and SWIFT code. Sources: the Banks Association of Türkiye bank list
(TBB, "Bankalar Listesi") and, for the participation banks that are not TBB members, the TCMB
FAST participant list.

The sync (install and every migrate) never overwrites what is already there:
- a listed bank is found by its code, else by SWIFT, else by name; only its empty code and
  SWIFT fields are filled, its name is never changed;
- a listed bank that is not found is added;
- a bank whose code is no longer listed (closed or merged) is marked "TCMB Listesinde Yok" and
  disabled once, when it leaves the list; if a user enables it again, later syncs leave it so.
Banks without a code that match no listed bank are left as they are.
"""

from __future__ import annotations

import csv
import os
import re

import frappe
from frappe import _

CODE_FIELD = "custom_tcmb_banka_kodu"
NOT_LISTED_FIELD = "custom_tcmb_listesinde_yok"
DATA_FILE = os.path.join(os.path.dirname(__file__), "data", "tr_banks.csv")


def load_rows(path: str = DATA_FILE) -> list[dict[str, str]]:
	"""The listed banks: ``{"code", "name", "swift"}``; rows without a code are skipped."""
	if not os.path.exists(path):
		return []
	with open(path, encoding="utf-8") as handle:
		return [
			{
				"code": (row.get("kod") or "").strip(),
				"name": (row.get("ad") or "").strip(),
				"swift": normalize_swift(row.get("swift")),
			}
			for row in csv.DictReader(handle)
			if (row.get("kod") or "").strip() and (row.get("ad") or "").strip()
		]


def normalize_swift(value: str | None) -> str:
	"""The bank's 8-character SWIFT (BIC) code; a branch suffix (e.g. XXX) is dropped."""
	return re.sub(r"[^0-9A-Z]", "", (value or "").upper())[:8]


def normalize_name(value: str | None) -> str:
	"""Bank name for matching: Turkish upper case, letters and digits only."""
	upper = (value or "").replace("i", "İ").replace("ı", "I").upper()
	return re.sub(r"[^0-9A-ZÇĞİÖŞÜ]", "", upper)


def plan(banks: list[dict], rows: list[dict]) -> dict:
	"""What the sync does, without writing.

	``banks``: existing Bank records as dicts with ``name``, ``swift_number``, ``code``,
	``not_listed``. ``rows``: :func:`load_rows`.
	Returns ``{"insert": [row, ...], "update": {bank name: {field: value}}}``.
	"""
	by_code = {bank["code"]: bank for bank in banks if bank.get("code")}
	uncoded = [bank for bank in banks if not bank.get("code")]
	names = {bank["name"] for bank in banks}
	matched: set[str] = set()
	inserts: list[dict] = []
	updates: dict[str, dict] = {}

	def find_uncoded(row: dict) -> dict | None:
		free = [bank for bank in uncoded if bank["name"] not in matched]
		if row["swift"]:
			for bank in free:
				if normalize_swift(bank.get("swift_number")) == row["swift"]:
					return bank
		for bank in free:
			if normalize_name(bank["name"]) == normalize_name(row["name"]):
				return bank
		return None

	for row in rows:
		bank = by_code.get(row["code"]) or find_uncoded(row)
		if not bank:
			if row["name"] not in names:
				inserts.append(row)
				names.add(row["name"])
			continue
		matched.add(bank["name"])
		values = {}
		if not bank.get("code"):
			values[CODE_FIELD] = row["code"]
		if not normalize_swift(bank.get("swift_number")) and row["swift"]:
			values["swift_number"] = row["swift"]
		if bank.get("not_listed"):
			values[NOT_LISTED_FIELD] = 0
		if values:
			updates[bank["name"]] = values

	listed = {row["code"] for row in rows}
	for bank in banks:
		if bank.get("code") and bank["code"] not in listed and not bank.get("not_listed"):
			updates.setdefault(bank["name"], {}).update({NOT_LISTED_FIELD: 1, "disabled": 1})

	return {"insert": inserts, "update": updates}


def sync_banks() -> None:
	"""after_install / after_migrate: bring the bank list in without overwriting anything."""
	rows = load_rows()
	if not rows or not frappe.get_meta("Bank").has_field(CODE_FIELD):
		return
	banks = frappe.get_all(
		"Bank",
		fields=["name", "swift_number", f"{CODE_FIELD} as code", f"{NOT_LISTED_FIELD} as not_listed"],
	)
	actions = plan(banks, rows)
	for row in actions["insert"]:
		frappe.get_doc(
			{
				"doctype": "Bank",
				"bank_name": row["name"],
				"swift_number": row["swift"] or None,
				CODE_FIELD: row["code"],
			}
		).insert(ignore_permissions=True)
	for name, values in actions["update"].items():
		frappe.db.set_value("Bank", name, values, update_modified=False)


def validate_bank(doc, method=None) -> None:
	"""Bank validate: the TCMB code has four digits."""
	code = (doc.get(CODE_FIELD) or "").strip()
	doc.set(CODE_FIELD, code or None)
	if code and not re.fullmatch(r"\d{4}", code):
		frappe.throw(_("TCMB Kurum / Banka Kodu dört haneli bir sayı olmalıdır: {0}").format(code))
