# Copyright (c) 2025, AgriTheory and contributors
# For license information, please see license.txt

import base64
import json
import os
from pathlib import Path

import frappe
import requests
from frappe.utils.jinja import get_jinja_hooks
from frappe.utils.safe_exec import get_safe_globals
from jinja2 import DebugUndefined, Environment
from pypdf import PdfWriter

from beam.beam.overrides.network_printer_settings import cups_connection, require_cups

try:
	cups = require_cups()
except Exception:
	cups = None
	frappe.log_error("CUPS is not installed on this server", "CUPS Import Error")


@frappe.whitelist()
def print_by_server(
	doctype,
	name,
	printer_setting,
	print_format=None,
	doc=None,
	no_letterhead=0,
	file_path=None,
):
	print_settings = frappe.get_doc("Network Printer Settings", printer_setting)
	if isinstance(doc, str):
		_doc = frappe._dict(json.loads(doc))
		doc = frappe.get_doc(_doc.doctype, _doc.name)
		doc.update(_doc)
	if not print_format:
		print_format = frappe.get_meta(doctype).get("default_print_format")
	# Default to "Standard" print format if still empty
	if not print_format:
		print_format = "Standard"
	print_format = frappe.get_doc("Print Format", print_format)
	if not cups:
		frappe.throw(frappe._("CUPS is not installed on this server"))
	try:
		if print_format.raw_printing == 1:
			output = render_raw_commands(print_format.raw_commands, doc)
			if not file_path:
				# use this path for testing, it will be available from the public server with the file name
				# file_path = f"{get_bench_path()}/sites{get_files_path()[1:]}/{name}{random_string(10).upper()}.txt"
				# use this technique for production
				file_path = os.path.join("/", "tmp", f"frappe-zpl-{frappe.generate_hash()}.txt")
			Path(file_path).write_text(output)
		else:
			output = PdfWriter()
			output = frappe.get_print(
				doctype,
				name,
				print_format.name,
				doc=doc,
				no_letterhead=no_letterhead,
				as_pdf=True,
				output=output,
			)
			if not file_path:
				file_path = os.path.join("/", "tmp", f"frappe-pdf-{frappe.generate_hash()}.pdf")
				output.write(open(file_path, "wb"))
		deliver_print_file(print_settings, file_path, name)
	except OSError as e:
		if (
			"ContentNotFoundError" in e.message
			or "ContentOperationNotPermittedError" in e.message
			or "UnknownContentError" in e.message
			or "RemoteHostClosedError" in e.message
		):
			frappe.throw(frappe._("PDF generation failed"))
	except cups.IPPError:
		frappe.throw(frappe._("Printing failed"))


def render_raw_commands(raw_commands, doc) -> str:
	"""Render a RAW print format the same way a full server print does."""
	methods = get_jinja_hooks()[0]
	environment = Environment(undefined=DebugUndefined)
	environment.globals.update(get_safe_globals())
	environment.filters.update(
		{
			"json": frappe.as_json,
			"len": len,
			"int": frappe.utils.data.cint,
			"str": frappe.utils.data.cstr,
			"flt": frappe.utils.data.flt,
		}
	)
	if methods:
		environment.globals.update(methods)
	template = environment.from_string(raw_commands)
	return template.render(doc=doc)


def deliver_print_file(print_settings, file_path, job_name):
	if not cups:
		frappe.throw(frappe._("CUPS is not installed on this server"))
	try:
		conn = cups_connection(print_settings.server_ip, print_settings.port)
		conn.printFile(print_settings.printer_name, file_path, job_name, {})
		frappe.msgprint(
			f"{job_name} printing on {print_settings.printer_name}", alert=True, indicator="green"
		)
	except OSError as e:
		if (
			"ContentNotFoundError" in e.message
			or "ContentOperationNotPermittedError" in e.message
			or "UnknownContentError" in e.message
			or "RemoteHostClosedError" in e.message
		):
			frappe.throw(frappe._("PDF generation failed"))
	except cups.IPPError:
		frappe.throw(frappe._("Printing failed"))


def print_zpl(printer_setting, zpl, job_name):
	"""Send already-rendered ZPL to a network printer."""
	print_settings = frappe.get_doc("Network Printer Settings", printer_setting)
	file_path = os.path.join("/", "tmp", f"frappe-zpl-{frappe.generate_hash()}.txt")
	Path(file_path).write_text(zpl)
	deliver_print_file(print_settings, file_path, job_name)


@frappe.whitelist()
def print_handling_units(
	doctype=None, name=None, printer_setting=None, print_format=None, doc=None
):
	if isinstance(doc, str):
		_doc = frappe._dict(json.loads(doc))
		doc = frappe.get_doc(_doc.doctype, _doc.name)
		doc.update(_doc)
	for row in doc.get("items"):
		if not row.get("handling_unit"):
			continue
		# only print output / scrap items from Stock Entry
		if doctype == "Stock Entry" and not row.get("t_warehouse"):
			continue
		# if one of the transfer types, use the 'to_handling_unit' field instead
		if doctype == "Stock Entry" and doc.get("purpose") in (
			"Material Transfer",
			"Send to Subcontractor",
			"Material Transfer for Manufacture",
		):
			handling_unit = frappe.get_doc("Handling Unit", row.get("to_handling_unit"))
		else:
			handling_unit = frappe.get_doc("Handling Unit", row.get("handling_unit"))
		print_by_server(
			handling_unit.doctype,
			handling_unit.name,
			printer_setting,
			print_format,
			handling_unit,
		)


"""
<img src="data:image/png;base64,{{ labelary_api(doc, 'Handling Unit 6x4 ZPL Format', {}) }}" />
"""


def labelary_api(doc, print_format, settings=None):
	if not settings:
		settings = {}
	print_format = frappe.get_doc("Print Format", print_format)
	if print_format.raw_printing != 1:
		frappe.throw("This is a not a RAW print format")
	output = ""
	# using a custom jinja environment so we don't have to use frappe's formatting
	methods, filters = get_jinja_hooks()
	e = Environment(undefined=DebugUndefined)
	e.globals.update(get_safe_globals())
	if methods:
		e.globals.update(methods)
	template = e.from_string(print_format.raw_commands)
	output = template.render(doc=doc)

	# Extract label dimensions and DPI from settings
	# dpmm: dots per millimeter (default 8 = ~203 DPI)
	# width: label width in inches (default 6)
	# height: label height in inches (default 4)
	# index: label index for multi-label formats (default 0)
	dpmm = settings.get("dpmm", 8)  # 8 dpmm ≈ 203 DPI, 12 dpmm ≈ 300 DPI
	width = settings.get("width", 6)
	height = settings.get("height", 4)
	index = settings.get("index", 0)

	url = f"http://api.labelary.com/v1/printers/{dpmm}dpmm/labels/{width}x{height}/{index}/"
	r = requests.post(url, files={"file": output})
	content = r.content
	return base64.b64encode(content).decode("ascii")
