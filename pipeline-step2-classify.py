#!/usr/bin/env python3
"""Шаг 2 пайплайна: плоский OCR JSON -> схема накладной (groups + unrecognized).

Использование:
  python3 pipeline-step2-classify.py step1.json > result.json
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from typing import Any


def imei_missing(imei: str | None) -> bool:
    if imei is None:
        return True
    s = str(imei).strip()
    return s == "" or s == "-"


def classify(raw_name: str) -> tuple[int, str] | None:
    """Вернуть (product_type_id, group_name) или None если unknown."""
    name = raw_name or ""
    lower = name.lower()

    # Laptop: MacBook / Air 13|14|15|16 + chip/RAM pattern
    if re.search(r"macbook", lower):
        return 1003, "Laptop"
    if re.search(r"\bair\s*(13|14|15|16)\b", lower) and re.search(
        r"\b(m[1-4]|ml)\b|\b\d+\s*gb\b", lower
    ):
        return 1003, "Laptop"
    if re.search(r"\b(mc6|mc7|mg3|mgn93|mct74|mcw74)", lower) and re.search(
        r"\bair\s*(13|15)\b", lower
    ):
        return 1003, "Laptop"

    # Smartphone — только явное
    if re.search(r"\biphone\b", lower):
        return 1001, "Smartphone"

    # Tablet
    if re.search(r"\bipad\b", lower):
        return 1004, "Tablet"
    # Air … WiFi без ноутбучного конфига — чаще планшет/Air-серия, не phone
    if re.search(r"\bair\b", lower) and re.search(r"\bwifi\b", lower):
        if not re.search(r"\bair\s*(13|14|15|16)\b", lower):
            return 1004, "Tablet"

    # Accessories
    if re.search(r"airpods|apple\s*pencil|cable|кабел|чехол|case", lower):
        return 1011, "Accessory"

    if re.search(r"\bwatch\b|apple\s*watch", lower):
        return 1002, "SmartWatch"

    return None


def parse_laptop_fields(raw_name: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    m = re.search(r"\b(M[1-4]|ML)\b", raw_name, re.I)
    if m:
        out["chip"] = m.group(1).upper() if m.group(1).upper() != "ML" else "ML"
    ram = re.search(r"(\d+)\s*GB(?!,?\s*\d+\s*GB)", raw_name, re.I)
    # better: find RAM near chip pattern "24GB, 512GB"
    pair = re.search(r"(\d+)\s*GB\s*,\s*(\d+)\s*GB", raw_name, re.I)
    if pair:
        out["ram"] = f"{pair.group(1)}GB"
        out["storage"] = f"{pair.group(2)}GB"
    else:
        stor = re.search(r"(\d+)\s*GB", raw_name, re.I)
        if stor:
            out["storage"] = f"{stor.group(1)}GB"
    screen = re.search(r"\bAir\s*(13|14|15|16)\b", raw_name, re.I)
    if screen:
        out["screen_size"] = float(screen.group(1))
    return out


def row_to_item(row: dict[str, Any], type_id: int) -> dict[str, Any]:
    price = float(row.get("price") or 0)
    qty = int(row.get("qty") or 0)
    imei = str(row.get("imei") or "").strip()
    raw_name = str(row.get("raw_name") or "")

    base = {
        "income_price": price,
        "currency": "RUB",
        "quantity": qty if qty > 0 else 1,
        "not_parsed_fields": [],
        "brand": "Apple" if re.search(r"apple|ipad|iphone|airpods|macbook|\bair\b", raw_name, re.I) else "",
        "model": raw_name,
    }

    if type_id == 1001:
        base["IMEI"] = imei
        return base

    base["serial_number"] = imei
    if type_id == 1003:
        base.update(parse_laptop_fields(raw_name))
    if type_id == 1004:
        if re.search(r"cellular", raw_name, re.I):
            base["connectivity"] = "Wi-Fi + Cellular"
        elif re.search(r"wifi", raw_name, re.I):
            base["connectivity"] = "Wi-Fi"
    if type_id == 1011:
        base["device_type"] = "accessory"
    return base


def transform(step1: dict[str, Any]) -> dict[str, Any]:
    groups_map: dict[int, dict[str, Any]] = {}
    unrecognized: list[dict[str, Any]] = []
    seen_imei: set[str] = set()

    currency = step1.get("currency") or "RUB"

    for row in step1.get("rows") or []:
        rid = int(row.get("id") or 0)
        raw_name = str(row.get("raw_name") or "")
        imei = str(row.get("imei") or "").strip()
        price = float(row.get("price") or 0)
        qty = int(row.get("qty") or 0)
        line_sum = row.get("sum")
        if line_sum is None:
            line_sum = price * qty
        else:
            line_sum = float(line_sum)

        if imei_missing(imei):
            unrecognized.append(
                {
                    "id": rid,
                    "reason": "missing_imei",
                    "message": f"{raw_name}: IMEI отсутствует",
                    "raw_name": raw_name,
                    "raw_imei": imei or "-",
                    "income_price": price,
                    "quantity": qty,
                    "line_sum": line_sum,
                }
            )
            continue

        # дедуп по IMEI
        if imei in seen_imei:
            unrecognized.append(
                {
                    "id": rid,
                    "reason": "parse_error",
                    "message": f"Дубликат IMEI/serial {imei}",
                    "raw_name": raw_name,
                    "raw_imei": imei,
                    "income_price": price,
                    "quantity": qty,
                    "line_sum": line_sum,
                }
            )
            continue
        seen_imei.add(imei)

        classified = classify(raw_name)
        if classified is None:
            unrecognized.append(
                {
                    "id": rid,
                    "reason": "unknown_type",
                    "message": f"Не удалось определить тип: {raw_name}",
                    "raw_name": raw_name,
                    "raw_imei": imei,
                    "income_price": price,
                    "quantity": qty,
                    "line_sum": line_sum,
                }
            )
            continue

        type_id, group_name = classified
        # Антигаллюцинация: WiFi без iPhone → не smartphone
        if type_id == 1001 and re.search(r"wifi", raw_name, re.I) and not re.search(
            r"iphone", raw_name, re.I
        ):
            type_id, group_name = 1004, "Tablet"

        if type_id not in groups_map:
            groups_map[type_id] = {
                "product_type_id": type_id,
                "group_name": group_name,
                "items": [],
                "not_parsed_fields": [],
            }
        groups_map[type_id]["items"].append(row_to_item(row, type_id))

    groups = []
    total_qty = 0
    total_sum = 0.0
    for type_id in sorted(groups_map):
        g = groups_map[type_id]
        g_qty = sum(int(i["quantity"]) for i in g["items"])
        g_sum = sum(float(i["income_price"]) * int(i["quantity"]) for i in g["items"])
        g["group_total_quantity"] = g_qty
        g["group_total_sum"] = g_sum
        groups.append(g)
        total_qty += g_qty
        total_sum += g_sum

    return {
        "supply_invoice_datetime": step1.get("supply_invoice_datetime") or "",
        "supply_invoice_number": step1.get("supply_invoice_number"),
        "supply_invoice_summary": {
            "currency": currency,
            "total_quantity": total_qty,
            "total_sum": total_sum,
        },
        "groups": groups,
        "unrecognized_objects": unrecognized,
    }


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: pipeline-step2-classify.py step1.json", file=sys.stderr)
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        step1 = json.load(f)
    result = transform(step1)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
