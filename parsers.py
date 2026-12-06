"""
Извлечение текста из PDF/DOCX и парсинг строк бухгалтерской отчётности.
Использует pdfplumber для текстовых PDF (лучше читает таблицы) и Tesseract для сканов.
"""
import re
from io import BytesIO

import pdfplumber
import fitz  # PyMuPDF (оставляем для сканов)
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

def parse_number(token: str):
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

def extract_tables_from_pdf(data: bytes):
    """Умное извлечение таблиц из PDF через pdfplumber."""
    found = {}
    try:
        with pdfplumber.open(BytesIO(data)) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        if not row: continue
                        # Ищем код в первых двух колонках
                        code = None
                        for cell in row[:2]:
                            if cell and str(cell).strip() in KNOWN_CODES:
                                code = str(cell).strip()
                                break
                        
                        if code and code not in found:
                            # Собираем числа из оставшихся ячеек
                            numbers = []
                            for cell in row:
                                if cell and cell != code:
                                    val = parse_number(cell)
                                    if val is not None:
                                        numbers.append(val)
                            
                            # Имя показателя (ищем самую длинную текстовую ячейку)
                            name_candidates = [str(c).strip() for c in row if c and not str(c).strip().isdigit()]
                            name = max(name_candidates, key=len) if name_candidates else TEMPLATE.get(code, "")

                            if numbers:
                                found[code] = {
                                    'code': code,
                                    'name': name[:120],
                                    'p1': numbers[0] if len(numbers) > 0 else None,
                                    'p2': numbers[1] if len(numbers) > 1 else None,
                                    'p3': numbers[2] if len(numbers) > 2 else None,
                                }
    except Exception as e:
        print(f"pdfplumber error: {e}")
    return found

def extract_text_from_docx(data: bytes) -> str:
    doc = Document(BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)

def parse_financial_lines(data: bytes, filename: str) -> list[dict]:
    found = {}
    
    if filename.lower().endswith('.pdf'):
        # Сначала пробуем умный парсер таблиц
        found = extract_tables_from_pdf(data)
        
        # Если pdfplumber не нашел таблиц (возможно, это скан), запускаем OCR
        if len(found) < 5:
            with fitz.open(stream=data, filetype="pdf") as doc:
                for page in doc:
                    pix = page.get_pixmap(dpi=250)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    text = pytesseract.image_to_string(img, lang="rus+eng")
                    # Простой парсинг текста (как было раньше)
                    for line in text.split("\n"):
                        for match in re.finditer(r'\b(\d{4})\b', line):
                            code = match.group(1)
                            if code in KNOWN_CODES and code not in found:
                                raw_numbers = re.findall(r'\(?\d[\d\s\xa0]*(?:[.,]\d+)?\)?', line)
                                parsed = [parse_number(t) for t in raw_numbers]
                                parsed = [v for v in parsed if v is not None]
                                if parsed:
                                    found[code] = {
                                        'code': code, 'name': TEMPLATE.get(code, ''),
                                        'p1': parsed[0] if len(parsed) > 0 else None,
                                        'p2': parsed[1] if len(parsed) > 1 else None,
                                        'p3': parsed[2] if len(parsed) > 2 else None,
                                    }
    else:
        text = extract_text_from_docx(data)
        # Старый текстовый парсер для DOCX
        for line in text.split("\n"):
            for match in re.finditer(r'\b(\d{4})\b', line):
                code = match.group(1)
                if code in KNOWN_CODES and code not in found:
                    raw_numbers = re.findall(r'\(?\d[\d\s\xa0]*(?:[.,]\d+)?\)?', line)
                    parsed = [parse_number(t) for t in raw_numbers]
                    parsed = [v for v in parsed if v is not None]
                    if parsed:
                        found[code] = {
                            'code': code, 'name': TEMPLATE.get(code, ''),
                            'p1': parsed[0] if len(parsed) > 0 else None,
                            'p2': parsed[1] if len(parsed) > 1 else None,
                            'p3': parsed[2] if len(parsed) > 2 else None,
                        }

    for code, name in TEMPLATE.items():
        if code not in found:
            found[code] = {'code': code, 'name': name, 'p1': None, 'p2': None, 'p3': None}

    return sorted(found.values(), key=lambda x: x['code'])
