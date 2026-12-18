# Copyright (c) 2026, AgriTheory and contributors
# For license information, please see license.txt

import json
import os

import frappe
from frappe.modules.utils import sync_customizations_for_doctype


def execute():
	folder = frappe.get_app_path("beam", "beam", "custom")
	custom_path = os.path.join(folder, "workstation.json")
	if not os.path.isfile(custom_path):
		return

	with open(custom_path, encoding="utf-8") as f:
		data = json.load(f)
	sync_customizations_for_doctype(data, folder, "workstation.json")
