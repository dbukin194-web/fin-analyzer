"""
Извлечение текста из PDF/DOCX и парсинг строк бухгалтерской отчётности.
Умный парсер: ищет HTML-теги таблиц, если их нет — использует pdfplumber с сохранением макета.
"""
import re
from io import BytesIO

import pdfplumber
import fitz  # PyMuPDF
import pytesseract
from PIL import Image
from docx import Document
from bs4 import BeautifulSoup

# Коды строк, которые ищем в отчёте (РСБУ)
KNOWN_CODES = {
    '1110', '1150', '1160', '1170', '1180', '1100',
    '1210', '1220', '1230', '1240', '1250', '1260', '1200', '1600',
    '1310', '1350', '1360', '1370', '1300',
    '1410', '1400', '1510', '1520', '1530', '1540', '1500', '1700',
    '2110', '2120', '2100', '2210', '2220', '2200',
    '2310', '2320', '2330', '2340', '2350', '2300',
    '2410', '2430', '2450', '2400', '2510',
    '4100', '4200', '4300',
}

TEMPLATE = {
    '1110': 'Нематериальные активы', '1150': 'Основные средства',
    '1170': 'Долгосрочные финансовые вложения', '1100': 'Итого внеоборотные активы',
    '1210': 'Запасы', '1230': 'Дебиторская задолженность',
    '1240': 'Краткосрочные финансовые вложения', '1250': 'Денежные средства',
    '1200': 'Итого оборотные активы', '1600': 'БАЛАНС (актив)',
    '1310': 'Уставный капитал', '1370': 'Нераспределённая прибыль',
    '1300': 'Итого собственный капитал', '1400': 'Долгосрочные обязательства',
    '1510': 'Краткосрочные заёмные средства', '1520': 'Кредиторская задолженность',
    '1500': 'Итого краткосрочные обязательства', '1700': 'БАЛАНС (пассив)',
    '2110': 'Выручка', '2120': 'Себестоимость продаж', '2100': 'Валовая прибыль',
    '2210': 'Коммерческие расходы', '2220': 'Управленческие расходы',
    '2200': 'Прибыль от продаж', '2320': 'Проценты к получению',
    '2330': 'Проценты к уплате', '2340': 'Прочие доходы', '2350': 'Прочие расходы',
    '2300': 'Прибыль до налогообложения', '2410': 'Налог на прибыль',
    '2400': 'Чистая прибыль', '4100': 'ЧДП от текущих операций',
    '4200': 'ЧДП от инвестиционных операций', '4300': 'ЧДП от финансовых операций',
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

def extract_from_pdf_html(data: bytes):
    """Разбирает PDF, если в нем есть скрытые HTML-теги (как в 1С)."""
    found = {}
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        full_text = ""
        for page in doc:
            full_text += page.get_text("text") + "\n"
        
        if "<table" in full_text:
            soup = BeautifulSoup(full_text, 'lxml')
            for tr in soup.find_all('tr'):
                tds = tr.find_all('td')
                if not tds: continue
                cells = [td.get_text(strip=True) for td in tds]
                
                code = None
                code_idx = -1
                for i, cell in enumerate(cells):
                    if cell in KNOWN_CODES:
                        code = cell
                        code_idx = i
                        break
                
                if code and code not in found:
                    name = ""
                    if code_idx > 0:
                        name = cells[code_idx - 1]
                        if not name:
                            name = cells[code_idx - 2] if code_idx > 1 else ""
                    
                    if not name:
                        name = TEMPLATE.get(code, "")
                        
                    numbers = []
                    for cell in cells[code_idx+1:]:
                        if not cell or cell == '-':
                            numbers.append(None)
                        else:
                            num = parse_number(cell)
                            numbers.append(num)
                    
                    while numbers and numbers[-1] is None:
                        numbers.pop()
                        
                    if numbers:
                        found[code] = {
                            'code': code,
                            'name': name[:120],
                            'p1': numbers[0] if len(numbers) > 0 else None,
                            'p2': numbers[1] if len(numbers) > 1 else None,
                            'p3': numbers[2] if len(numbers) > 2 else None,
                        }
    except Exception as e:
        print(f"HTML Extraction error: {e}")
    return found

def extract_from_pdf_text(data: bytes):
    """Резервный метод: разбирает текст с сохранением пробелов (макета)."""
    found = {}
    try:
        with pdfplumber.open(BytesIO(data)) as pdf:
            for page in pdf.pages:
                text = page.extract_text(layout=True)
                if not text: continue
                
                lines = text.split('\n')
                for line in lines:
                    match = re.search(r'(?<!\d)(\d{4})(?!\d)', line)
                    if not match: continue
                    
                    code = match.group(1)
                    if code not in KNOWN_CODES: continue
                    if code in found: continue
                    
                    name_part = line[:match.start()].strip()
                    name = re.sub(r'^[\d\s.,]+', '', name_part).strip()
                    if not name:
                        name_part = line[match.end():].strip()
                        name = re.sub(r'^[\d\s.,]+', '', name_part).strip()
                        
                    if not name:
                        name = TEMPLATE.get(code, "")
                        
                    numbers_part = line[match.end():].strip()
                    raw_cols = re.split(r'\s{2,}', numbers_part)
                    
                    numbers = []
                    for col in raw_cols:
                        if not col: continue
                        if set(col.strip()) <= set('- '):
                            numbers.append(None)
                        else:
                            num = parse_number(col)
                            if num is not None:
                                numbers.append(num)
                    
                    while numbers and numbers[-1] is None:
                        numbers.pop()
                        
                    if numbers:
                        found[code] = {
                            'code': code,
                            'name': name[:120],
                            'p1': numbers[0] if len(numbers) > 0 else None,
                            'p2': numbers[1] if len(numbers) > 1 else None,
                            'p3': numbers[2] if len(numbers) > 2 else None,
                        }
    except Exception as e:
        print(f"Text extraction error: {e}")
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
        found = extract_from_pdf_html(data)
        
        if len(found) < 5:
            found = extract_from_pdf_text(data)
            
        if len(found) < 5:
            with fitz.open(stream=data, filetype="pdf") as doc:
                for page in doc:
                    pix = page.get_pixmap(dpi=250)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    text = pytesseract.image_to_string(img, lang="rus+eng")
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
