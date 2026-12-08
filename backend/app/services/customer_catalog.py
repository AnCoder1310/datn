"""Vehicle browsing data from the published knowledge corpus."""

import re

from backend.app.knowledge.validity import today_in_vietnam

# Seating and usage categories are from the VinFast Vietnam passenger-car directory.
# https://vinfastauto.com/vn_vi/cho-xe-oto
_MODELS = {
    "VF 3": ("SUV đô thị cỡ nhỏ", "Đô thị", 4),
    "VF 5": ("SUV đô thị", "Gia đình", 5),
    "VF 6": ("SUV cỡ B", "Gia đình", 5),
    "VF 7": ("SUV cỡ C", "Cá nhân thể thao", 5),
    "VF 8": ("SUV cỡ D", "Đô thị", 5),
    "VF 9": ("SUV cỡ lớn", "Doanh nhân", 7),
    "VF Wild": ("Bán tải điện", "Bán tải", 5),
}
_PRICE = re.compile(r"^\s*(\d{1,3}(?:\.\d{3})+)\s*(?:VNĐ|VND|₫)\s*$", re.IGNORECASE)
_RANGE = re.compile(r"^\s*(?:\d{3}\s*[-–]\s*)?(\d{3}(?:[,.]\d+)?)\s+km(?:\s*(?:\*|/\s*(?:1\s*)?lần sạc)|\s*$)", re.I)
_VF3_RANGE = re.compile(r"Quãng đường chạy một lần sạc đầy \(km\)\s+(\d{3})\b", re.I)


def _variants(document, model, *, new_generation):
    if document is None:
        return []

    variants = []
    for line in document.content.splitlines():
        columns = [value.strip() for value in line.strip().strip("|").split("|")]
        if len(columns) != 4:
            continue
        name, trim, configuration, amount = columns
        if not re.match(rf"^{re.escape(model)}(?:\s|$)", name):
            continue
        if new_generation and "thế hệ mới" not in name.casefold():
            continue
        match = _PRICE.fullmatch(amount)
        if match:
            variants.append({"trim": trim if trim != "Không nêu" else configuration,
                             "configuration": configuration, "price_vnd": int(match[1].replace(".", ""))})
    return sorted(variants, key=lambda item: item["price_vnd"])


_SPEC_ROWS = {
    "dimensions": (r"dài\s*x\s*rộng\s*x\s*cao\s*\(mm\)", r"\d[\d.,]*\s*x\s*\d[\d.,]*\s*x\s*\d[\d.,]*(?:\s*mm)?"),
    "power": (r"công suất tối đa(?:\s*\(kW\))?", r"\d[\d.,]*\s*(?:kW(?:\s*/\s*(?:\d[\d.,]*\s*)?hp)?|hp|mã lực)"),
    "battery": (r"dung lượng pin(?: khả dụng)?", r"\d[\d.,]*\s*kWh"),
    "charging": (r"thời gian (?:sạc|nạp)(?: pin)?[^\n]{0,50}", r"[^\n]{0,45}\d[\d.,]*\s*phút[^\n]{0,45}"),
    "safety": (r"(?:số )?túi khí", r"\d{1,2}(?:\s+túi khí)?"),
}


def _specifications(content):
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    values = {}
    for key, (label, value) in _SPEC_ROWS.items():
        matches = []
        for index, line in enumerate(lines):
            if not re.fullmatch(label, line, re.I):
                continue
            before = lines[index - 1] if index else ""
            after = lines[index + 1] if index + 1 < len(lines) else ""
            candidates = (after, before) if index > 22 else (before, after)
            if key == "power" and "(kw)" in line.casefold() and re.fullmatch(r"\d+", after):
                matches.append(after + " kW")
            else:
                matched = next((candidate for candidate in candidates if re.fullmatch(value, candidate, re.I)), None)
                if matched:
                    if key == "charging" and "%" in line and "%" not in matched:
                        interval = re.search(r"\d+\s*%\s*[-–]\s*\d+\s*%", line)
                        if interval:
                            matched = f"{matched} ({interval.group()})"
                    matches.append(matched)
        if matches:
            values[key] = list(dict.fromkeys(matches))
    if re.search(r"\bhệ thống hỗ trợ lái nâng cao\b.{0,12}\bADAS\b", content, re.I):
        values["driver_assistance"] = ["Hệ thống hỗ trợ lái nâng cao (ADAS)"]
    screen = re.search(r"\bmàn hình cảm ứng\s+\d{1,2}(?:[,.]\d+)?\s*inch\b", content, re.I)
    if screen:
        values["comfort"] = [screen.group().capitalize()]
    return values


def _max_range(document):
    # Only explicit range lines with km next to the number. Warranty/tariff
    # numbers sit elsewhere or use different units.
    content = re.sub(r"(?<=\d)\n\s*(?=km(?:\s|\*|/|$))", " ", document.content)
    values = [float(match[1].replace(",", ".")) for line in content.splitlines()
              if (match := _RANGE.match(line))]
    if document.product_model == "VF 3" and (match := _VF3_RANGE.search(content)):
        values.append(float(match[1]))
    return max(values, default=None)


def customer_vehicle_catalog(documents, *, on_date=None):
    on_date = on_date or today_in_vietnam()
    current = [doc for doc in documents if doc.status == "active" and doc.effective_date <= on_date
               and (doc.expiry_date is None or doc.expiry_date >= on_date)]
    price_lists = sorted((doc for doc in current if doc.document_type == "price_list" and doc.product_model == "ALL"),
                         key=lambda doc: (doc.effective_date, doc.document_id), reverse=True)
    newest_prices = price_lists[0] if price_lists else None
    vehicles = []
    for model, (segment, usage, seats) in _MODELS.items():
        specs = max((doc for doc in current if doc.document_type == "product_specs" and doc.product_model == model),
                    key=lambda doc: (doc.effective_date, doc.document_id), default=None)
        new_generation = model == "VF 8" and specs is not None and "thế hệ mới" in (specs.title + specs.source).casefold()
        variants = _variants(newest_prices, model, new_generation=new_generation)
        if specs is None and not variants:
            continue
        price = variants[0]["price_vnd"] if variants else None
        vehicles.append({
            "model": model,
            "name": f"{model} Thế hệ mới" if new_generation else "VF 5 Plus" if model == "VF 5" else model,
            "segment": segment,
            "usage": usage,
            "seats": seats,
            "range_km": _max_range(specs) if specs else None,
            "list_price_vnd": price,
            "price_date": newest_prices.effective_date if price is not None else None,
            "spec_source": specs.source if specs else None,
            "variants": variants,
            "specs": _specifications(specs.content) if specs else {},
        })
    return vehicles
