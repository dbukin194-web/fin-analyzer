"""
Извлечение текста из PDF/DOCX и парсинг строк бухгалтерской отчётности.
Использует жесткий текстовый парсинг по кодам строк (надежно для выгрузок из 1С).
"""
import re
from io import BytesIO

import fitz  # PyMuPDF
import pytesseract
from PIL import Image
from docx import Document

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
    if not token: return None
    s = str(token).strip()
    negative = s.startswith('(') and s.endswith(')')
    if negative: s = s[1:-1]
    s = s.replace('\xa0', '').replace(' ', '').replace(',', '.')
    s = re.sub(r'[^\d.\-]', '', s)
    if not s or s in ('.', '-'): return None
    try:
        value = float(s)
        return -value if negative else value
    except ValueError:
        return None

def extract_text_from_pdf(data: bytes):
    """Читает PDF как обычный текст (построчно)."""
    text_pages = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            text_pages.append(page.get_text("text"))
    return "\n".join(text_pages)

def extract_text_from_docx(data: bytes) -> str:
    doc = Document(BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)

def parse_text_bruteforce(text: str) -> dict:
    """Ищет код строки и вытаскивает все числа, идущие после него."""
    found = {}
    lines = text.split("\n")
    
    for line in lines:
        line = line.strip()
        if not line: continue
        
        # Ищем, есть ли в строке один из наших кодов
        for code in KNOWN_CODES:
            # Регулярка ищет код как отдельное слово (чтобы 1100 не срабатывал на 11001)
            match = re.search(r'\b' + code + r'\b', line)
            if match:
                # Отрезаем левую часть (название) и правую часть (числа)
                left_part = line[:match.start()].strip()
                right_part = line[match.end():].strip()
                
                # Вытаскиваем все числа из правой части
                # Ищем числа формата: 123, 1 234, 1 234 567, (1 234), -1 234
                raw_numbers = re.findall(r'\(?-?\d{1,3}(?:\s\d{3})*(?:[.,]\d+)?\)?', right_part)
                
                numbers = []
                for n in raw_numbers:
                    val = parse_number(n)
                    if val is not None:
                        numbers.append(val)
                
                if numbers:
                    # Очищаем название от мусора (цифр, точек)
                    name = re.sub(r'^[\d\s.,]+', '', left_part).strip()
                    if not name:
                        name = TEMPLATE.get(code, "")
                        
                    found[code] = {
                        'code': code,
                        'name': name[:120],
                        'p1': numbers[0] if len(numbers) > 0 else None,
                        'p2': numbers[1] if len(numbers) > 1 else None,
                        'p3': numbers[2] if len(numbers) > 2 else None,
                    }
                    break # Нашли код в этой строке, переходим к следующей строке
                    
    return found

def parse_financial_lines(data: bytes, filename: str) -> list[dict]:
    found = {}
    
    if filename.lower().endswith('.pdf'):
        text = extract_text_from_pdf(data)
        found = parse_text_bruteforce(text)
        
        # Если нашли мало строк, значит это скан без текстового слоя. Запускаем OCR.
        if len(found) < 5:
            with fitz.open(stream=data, filetype="pdf") as doc:
                ocr_text = []
                for page in doc:
                    pix = page.get_pixmap(dpi=250)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    ocr_text.append(pytesseract.image_to_string(img, lang="rus+eng"))
                found = parse_text_bruteforce("\n".join(ocr_text))
    else:
        text = extract_text_from_docx(data)
        found = parse_text_bruteforce(text)

    # Дозаполняем пустые строки из шаблона
    for code, name in TEMPLATE.items():
        if code not in found:
            found[code] = {'code': code, 'name': name, 'p1': None, 'p2': None, 'p3': None}

    return sorted(found.values(), key=lambda x: x['code'])
