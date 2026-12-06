"""
Интерфейс: ручной ввод данных → расчёт показателей.
"""
import pandas as pd
import streamlit as st

from indicators import calculate_all, build_comparison_table

st.set_page_config(
    page_title="Финансовый анализ по бухотчётности",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Анализ бухгалтерской отчётности")
st.caption("Внесите данные в таблицу ниже, и программа рассчитает все финансовые показатели.")

# --- Шаблон для ручного ввода ---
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

# Создаем стартовую таблицу, если её еще нет в памяти
if 'df_input' not in st.session_state:
    st.session_state.df_input = pd.DataFrame([
        {
            'Код': k, 
            'Показатель': v, 
            'На 31.12.2023 (за 2023)': None, 
            'На 31.12.2024 (за 2024)': None, 
            'На 31.12.2025 (за 2025)': None
        }
        for k, v in TEMPLATE.items()
    ])

# --- Интерфейс ввода ---
st.subheader("1. Введите данные")

with st.expander("💡 Подсказка по заполнению", expanded=False):
    st.markdown("""
    * **Для строк Баланса (1XXX)**: 
      * Колонка *2023* — это данные на 31.12.2023 (начало 1-го периода).
      * Колонка *2024* — данные на 31.12.2024 (конец 1-го / начало 2-го периода).
      * Колонка *2025* — данные на 31.12.2025 (конец 2-го периода).
    * **Для строк ОФР и ОДДС (2XXX, 4XXX)**: 
      * Колонки означают значения за соответствующий год.
      * Колонку *2025* для этих строк заполнять не нужно, так как для расчета показателей за 2-й период (2024 год) достаточно данных за 2024 год.
    * Если данных нет, оставляйте ячейку пустой.
    """)

# Отображаем таблицу, в которую можно вписывать числа
edited_df = st.data_editor(
    st.session_state.df_input,
    use_container_width=True,
    height=600,
    column_config={
        "Код": st.column_config.TextColumn("Код", width="small", disabled=True),
        "Показатель": st.column_config.TextColumn("Показатель", width="large", disabled=True),
        "На 31.12.2023 (за 2023)": st.column_config.NumberColumn("На 31.12.2023", format="%.2f"),
        "На 31.12.2024 (за 2024)": st.column_config.NumberColumn("На 31.12.2024", format="%.2f"),
        "На 31.12.2025 (за 2025)": st.column_config.NumberColumn("На 31.12.2025", format="%.2f"),
    },
    key="data_editor"
)

# --- Кнопка расчета ---
if st.button("✅ Рассчитать показатели", type="primary", use_container_width=True):
    # Переименовываем колонки обратно в формат p1, p2, p3 для нашего indicators.py
    df_for_calc = edited_df.rename(columns={
        'Код': 'code',
        'Показатель': 'name',
        'На 31.12.2023 (за 2023)': 'p1',
        'На 31.12.2024 (за 2024)': 'p2',
        'На 31.12.2025 (за 2025)': 'p3',
    })
    
    # Проверяем, ввел ли пользователь хоть что-то
    if df_for_calc[['p1', 'p2', 'p3']].isna().all().all():
        st.warning("Вы не ввели ни одной цифры. Заполните таблицу!")
    else:
        try:
            st.session_state.results = calculate_all(df_for_calc)
            st.success("Расчет выполнен успешно!")
        except Exception as e:
            st.error(f"Ошибка при расчете: {e}")

# --- Вывод результатов ---
if 'results' in st.session_state:
    st.divider()
    st.subheader("2. Результаты анализа")
    
    labels = ("2023/2024", "2024/2025")
    table = build_comparison_table(st.session_state.results, labels)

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
        st.download_button("📥 Скачать CSV", csv, "indicators.csv", "text/csv", use_container_width=True)
    with col_b:
        import io
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            table.to_excel(writer, index=False, sheet_name='Показатели')
        st.download_button(
            "📥 Скачать Excel", buf.getvalue(), "indicators.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
