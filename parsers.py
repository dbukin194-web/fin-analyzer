"""
Извлечение текста из PDF/DOCX и парсинг строк бухгалтерской отчётности.
Поддерживает сканы (OCR через Tesseract) и текстовые PDF.
"""
import re
from io import BytesIO

import fitz  # PyMuPDF
import pytesseract
from PIL import Image
from docx import Document

# Коды строк, которые ищем в отчёте (РСБУ)
KNOWN_CODES = {
    # Баланс (1XXX)
    '1110', '1150', '1160', '1170', '1180', '1100',
    '1210', '1220', '1230', '1240', '1250', '1260', '1200', '1600',
    '1310', '1350', '1360', '1370', '1300',
    '1410', '1400', '1510', '1520', '1530', '1540', '1500', '1700',
    # ОФР (2XXX)
    '2110', '2120', '2100', '2210', '2220', '2200',
    '2310', '2320', '2330', '2340', '2350', '2300',
    '2410', '2430', '2450', '2400', '2510',
    # ОДДС (4XXX)
    '4100', '4200', '4300',
}

# Шаблон для ручного заполнения, если строка не найдена
TEMPLATE = {
    '1110': 'Нематериальные активы',
    '1150': 'Основные средства',
    '1170': 'Долгосрочные финансовые вложения',
    '1100': 'Итого внеоборотные активы',
    '1210': 'Запасы',
    '1230': 'Дебиторская задолженность',
    '1240': 'Краткосрочные финансовые вложения',
    '1250': 'Денежные средства',
    '1200': 'Итого оборотные активы',
    '1600': 'БАЛАНС (актив)',
    '1310': 'Уставный капитал',
    '1370': 'Нераспределённая прибыль',
    '1300': 'Итого собственный капитал',
    '1400': 'Долгосрочные обязательства',
    '1510': 'Краткосрочные заёмные средства',
    '1520': 'Кредиторская задолженность',
    '1500': 'Итого краткосрочные обязательства',
    '1700': 'БАЛАНС (пассив)',
    '2110': 'Выручка',
    '2120': 'Себестоимость продаж',
    '2100': 'Валовая прибыль',
    '2210': 'Коммерческие расходы',
    '2220': 'Управленческие расходы',
    '2200': 'Прибыль от продаж',
    '2320': 'Проценты к получению',
    '2330': 'Проценты к уплате',
    '2340': 'Прочие доходы',
    '2350': 'Прочие расходы',
    '2300': 'Прибыль до налогообложения',
    '2410': 'Налог на прибыль',
    '2400': 'Чистая прибыль',
    '4100': 'ЧДП от текущих операций',
    '4200': 'ЧДП от инвестиционных операций',
    '4300': 'ЧДП от финансовых операций',
}


def extract_text_from_pdf(data: bytes) -> str:
    """Текстовые PDF читаем напрямую; для сканов запускаем OCR постранично."""
    text_parts = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for page_num, page in enumerate(doc, 1):
            page_text = page.get_text().strip()
            if len(page_text) > 50:
                text_parts.append(page_text)
            else:
                # Скан или изображение — OCR
                pix = page.get_pixmap(dpi=250)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_text = pytesseract.image_to_string(img, lang="rus+eng")
                text_parts.append(ocr_text)
    return "\n".join(text_parts)


def extract_text_from_docx(data: bytes) -> str:
    """DOCX: параграфы + таблицы."""
    doc = Document(BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def parse_number(token: str):
    """Парсит число в русской нотации: '1 234,56', '(1234)', '-1234'."""
    if not token:
        return None
    s = str(token).strip()
    negative = s.startswith('(') and s.endswith(')')
    if negative:
        s = s[1:-1]
    s = s.replace('\xa0', '').replace(' ', '').replace(',', '.')
    s = re.sub(r'[^\d.\-]', '', s)
    if not s or s in ('.', '-'):
        return None
    try:
        value = float(s)
        return -value if negative else value
    except ValueError:
        return None


def parse_financial_lines(text: str) -> list[dict]:
    """
    Возвращает список словарей: {code, name, p1, p2, p3}.
    Для баланса: p1 — на начало периода 1, p2 — конец периода 1/начало 2, p3 — конец периода 2.
    Для ОФР/ОДДС: p1 — период 1, p2 — период 2.
    """
    lines = text.split("\n")
    found: dict[str, dict] = {}

    for line in lines:
        if not line.strip():
            continue
        # Ищем 4-значный код в строке
        for match in re.finditer(r'\b(\d{4})\b', line):
            code = match.group(1)
            if code not in KNOWN_CODES or code in found:
                continue

            rest = line[match.end():]

            # Имя строки — буквы до первого числа
            name_match = re.match(
                r'[\s|]*([А-ЯЁA-Za-z][А-Яа-яЁёA-Za-z\s\-\.\(\)]*)', rest
            )
            name = name_match.group(1).strip() if name_match else ""
            if name_match:
                rest = rest[name_match.end():]

            # Числа после имени
            raw_numbers = re.findall(r'\(?\d[\d\s\xa0]*(?:[.,]\d+)?\)?', rest)
            parsed = [parse_number(t) for t in raw_numbers]
            parsed = [v for v in parsed if v is not None]

            if not parsed:
                continue

            found[code] = {
                'code': code,
                'name': name[:120] or TEMPLATE.get(code, ''),
                'p1': parsed[0] if len(parsed) > 0 else None,
                'p2': parsed[1] if len(parsed) > 1 else None,
                'p3': parsed[2] if len(parsed) > 2 else None,
            }

    # Дозаполняем пропущенные коды из шаблона
    for code, name in TEMPLATE.items():
        if code not in found:
            found[code] = {
                'code': code, 'name': name,
                'p1': None, 'p2': None, 'p3': None,
            }

    return sorted(found.values(), key=lambda x: x['code'])