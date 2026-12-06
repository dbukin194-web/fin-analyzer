"""
Интерфейс: загрузка → редактирование → расчёт.
"""
import pandas as pd
import streamlit as st

from parsers import (
    extract_text_from_pdf,
    extract_text_from_docx,
    parse_financial_lines,
    TEMPLATE,
)
from indicators import calculate_all, build_comparison_table

st.set_page_config(
    page_title="Финансовый анализ по бухотчётности",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Анализ бухгалтерской отчётности")
st.caption("Загрузите PDF/DOCX → проверьте таблицу → получите расчёт показателей")

# --- Состояние ---
ss = st.session_state
ss.setdefault('data', None)
ss.setdefault('results', None)
ss.setdefault('labels', ["Период 1", "Период 2"])

# --- Шаг 1: Загрузка ---
with st.sidebar:
    st.header("1. Загрузка отчёта")
    uploaded = st.file_uploader(
        "PDF или DOCX (можно скан)", type=['pdf', 'docx']
    )
    if st.button("🔄 Сбросить", use_container_width=True):
        ss.data = None
        ss.results = None
        st.rerun()

    st.markdown(
        """
        **Как заполнять колонки:**
        - **Баланс** (1XXX): p1 — начало периода 1, p2 — конец периода 1 / начало периода 2, p3 — конец периода 2
        - **ОФР/ОДДС** (2XXX, 4XXX): p1 — период 1, p2 — период 2, p3 — не заполняется
        """
    )

if uploaded and ss.data is None:
    with st.spinner("Извлекаю текст и парсинг строк..."):
        try:
            raw = uploaded.read()
            if uploaded.name.lower().endswith('.pdf'):
                text = extract_text_from_pdf(raw)
            else:
                text = extract_text_from_docx(raw)

            ss.data = parse_financial_lines(text)
            st.success(
                f"✅ Распознано строк: {len(ss.data)}. "
                "Проверьте значения и при необходимости отредактируйте."
            )
        except Exception as e:
            st.error(f"Ошибка чтения файла: {e}")
            # Резерв: показываем шаблон для ручного ввода
            ss.data = [
                {'code': c, 'name': n, 'p1': None, 'p2': None, 'p3': None}
                for c, n in TEMPLATE.items()
            ]
            st.info("Показан пустой шаблон — заполните вручную.")

# --- Шаг 2: Редактирование ---
if ss.data is not None:
    st.subheader("2. Проверьте данные")
    col1, col2 = st.columns(2)
    with col1:
        ss.labels[0] = st.text_input("Название 1-го периода", ss.labels[0])
    with col2:
        ss.labels[1] = st.text_input("Название 2-го периода", ss.labels[1])

    df = pd.DataFrame(ss.data)
    edited = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
        height=500,
        column_config={
            "code": st.column_config.TextColumn("Код", width="small", disabled=True),
            "name": st.column_config.TextColumn("Показатель", width="large"),
            "p1": st.column_config.NumberColumn("p1", format="%.2f"),
            "p2": st.column_config.NumberColumn("p2", format="%.2f"),
            "p3": st.column_config.NumberColumn("p3", format="%.2f"),
        },
        key="data_editor",
    )

    if st.button("✅ Далее — рассчитать показатели", type="primary", use_container_width=True):
        ss.data = edited.to_dict('records')
        try:
            ss.results = calculate_all(edited)
            st.success("Расчёт выполнен.")
            st.rerun()
        except Exception as e:
            st.error(f"Ошибка расчёта: {e}")

# --- Шаг 3: Результаты ---
if ss.results:
    st.subheader("3. Результаты анализа")

    table = build_comparison_table(ss.results, tuple(ss.labels))

    # Группировка для вкладок
    groups = {
        "Результаты": ['Валовая прибыль', 'Прибыль от продаж', 'Прибыль до налогообложения',
                       'Чистая прибыль', 'EBIT', 'ICR (покрытие процентов)',
                       'Чистый процентный доход', 'Прибыль от операционной деятельности',
                       'Прибыль от прочей деятельности'],
        "Рентабельность": [k for k in table['Показатель'] if
                           ('%' in k and any(w in k for w in
                           ['ROS', 'Рентабельность', 'ROA', 'ROE', 'Фондорентабельность', 'Валовая']))],
        "Ликвидность": [k for k in table['Показатель'] if 'ликвидности' in k or 'оборотный капитал' in k or 'СОС' in k],
        "Устойчивость": [k for k in table['Показатель'] if any(w in k for w in
                        ['автономии', 'зависимости', 'Плечо', 'манёвренности', 'Индекс',
                         'устойчивости', 'обеспеченности запасов'])],
        "Оборачиваемость": [k for k in table['Показатель'] if
                            any(w in k for w in ['Оборачиваемость', 'Период', 'цикл',
                                                 'Фондоотдача', 'закрепления'])],
        "Денежные потоки": [k for k in table['Показатель'] if 'ЧДП' in k or 'Денежная' in k],
        "Структура": [k for k in table['Показатель'] if 'Доля' in k],
        "Налоги": [k for k in table['Показатель'] if 'налог' in k.lower() or 'Налоговая' in k],
    }

    tabs = st.tabs(list(groups.keys()))
    for tab, (title, metrics) in zip(tabs, groups.items()):
        with tab:
            sub = table[table['Показатель'].isin(metrics)]
            if sub.empty:
                st.info("Нет данных для отображения.")
            else:
                st.dataframe(sub, hide_index=True, use_container_width=True)

    # Экспорт
    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        csv = table.to_csv(index=False).encode('utf-8-sig')
        st.download_button(
            "📥 Скачать CSV", csv,
            file_name="indicators.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with col_b:
        try:
            import io
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                table.to_excel(writer, index=False, sheet_name='Показатели')
            st.download_button(
                "📥 Скачать Excel", buf.getvalue(),
                file_name="indicators.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        except ImportError:
            st.caption("Excel-экспорт недоступен (нет openpyxl).")