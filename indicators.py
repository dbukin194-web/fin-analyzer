"""
Расчёт финансовых показателей по собранной таблице.
Баланс: 3 точки (p1, p2, p3) → средние для периодов 1 и 2.
ОФР/ОДДС: значения за период 1 (p1) и период 2 (p2).
"""
import pandas as pd


def _num(x):
    """Безопасное приведение к float."""
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace('\xa0', '').replace(' ', '').replace(',', '.')
    try:
        return float(s)
    except ValueError:
        return None


def _add(*args):
    vals = [a for a in args if a is not None]
    return sum(vals) if vals else None


def _sub(a, *args):
    if a is None:
        return None
    for x in args:
        if x is not None:
            a -= x
    return a


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _pct(x):
    return x * 100 if x is not None else None


def _safe(x):
    """Округление для отображения."""
    if x is None:
        return None
    try:
        return round(float(x), 4)
    except (TypeError, ValueError):
        return x


def calculate_all(df: pd.DataFrame) -> dict:
    """Возвращает {'period1': {...}, 'period2': {...}}."""
    v: dict[str, dict] = {}
    for _, row in df.iterrows():
        code = str(row.get('code', '')).strip()
        if not code or code == 'nan':
            continue
        v[code] = {
            'p1': _num(row.get('p1')),
            'p2': _num(row.get('p2')),
            'p3': _num(row.get('p3')),
        }

    def of(code, period):  # ОФР/ОДДС
        item = v.get(code)
        return item.get(period) if item else None

    def bal(code, when):
        """when: 'k1','k2','k3' — точка; 'avg1','avg2' — среднее."""
        item = v.get(code)
        if not item:
            return None
        if when == 'avg1':
            a, b = item['p1'], item['p2']
            return (a + b) / 2 if a is not None and b is not None else None
        if when == 'avg2':
            a, b = item['p2'], item['p3']
            return (a + b) / 2 if a is not None and b is not None else None
        return {'k1': item['p1'], 'k2': item['p2'], 'k3': item['p3']}[when]

    results = {'period1': {}, 'period2': {}}

    for i, label in enumerate(['period1', 'period2']):
        of_key = 'p1' if i == 0 else 'p2'
        avg_key = 'avg1' if i == 0 else 'avg2'
        k_end = 'k' + str(i + 2)   # k2 для периода 1, k3 для периода 2

        rev = of('2110', of_key)
        cost = of('2120', of_key)
        op_profit = of('2200', of_key)
        net = of('2400', of_key)
        ebit_val = _add(of('2300', of_key), of('2330', of_key))

        r: dict = {}

        # --- I. Финансовые результаты ---
        r['Валовая прибыль'] = _safe(_sub(of('2110', of_key), of('2120', of_key)))
        r['Прибыль от продаж'] = _safe(
            _sub(_sub(of('2100', of_key), of('2210', of_key)), of('2220', of_key))
        )
        r['Прибыль до налогообложения'] = _safe(of('2300', of_key))
        r['Чистая прибыль'] = _safe(net)
        r['EBIT'] = _safe(ebit_val)
        r['ICR (покрытие процентов)'] = _safe(
            _div(ebit_val, abs(of('2330', of_key)) if of('2330', of_key) else None)
        )
        r['Чистый процентный доход'] = _safe(
            _sub(of('2320', of_key), of('2330', of_key))
        )
        r['Прибыль от операционной деятельности'] = _safe(
            _sub(_add(_add(op_profit, of('2310', of_key)), of('2320', of_key)),
                 of('2330', of_key))
        )
        r['Прибыль от прочей деятельности'] = _safe(
            _sub(of('2340', of_key), of('2350', of_key))
        )

        # --- II. Рентабельность ---
        r['ROS, %'] = _safe(_pct(_div(op_profit, rev)))
        r['Рентабельность по чистой прибыли, %'] = _safe(_pct(_div(net, rev)))
        r['Рентабельность продукции, %'] = _safe(_pct(_div(op_profit, cost)))
        r['Валовая рентабельность, %'] = _safe(_pct(_div(of('2100', of_key), rev)))
        r['ROA, %'] = _safe(_pct(_div(net, bal('1600', avg_key))))
        r['ROE, %'] = _safe(_pct(_div(net, bal('1300', avg_key))))
        r['Рентабельность внеоборотных активов, %'] = _safe(
            _pct(_div(net, bal('1100', avg_key)))
        )
        r['Фондорентабельность, %'] = _safe(_pct(_div(net, bal('1150', avg_key))))
        r['Рентабельность заёмного капитала, %'] = _safe(
            _pct(_div(of('2330', of_key),
                      _div(_add(bal('1400', avg_key), bal('1500', avg_key)), 1)))
        )

        # --- III. Ликвидность ---
        oa = bal('1200', k_end)
        ko = bal('1500', k_end)
        r['Коэффициент текущей ликвидности'] = _safe(_div(oa, ko))
        r['Коэффициент быстрой ликвидности'] = _safe(_div(
            _add(_add(bal('1230', k_end), bal('1240', k_end)), bal('1250', k_end)),
            ko,
        ))
        r['Коэффициент абсолютной ликвидности'] = _safe(
            _div(bal('1250', k_end), ko)
        )
        r['Чистый оборотный капитал'] = _safe(_sub(oa, ko))
        r['СОС (собственные оборотные средства)'] = _safe(
            _sub(_add(bal('1300', k_end), bal('1400', k_end)), bal('1100', k_end))
        )
        r['Коэф. обеспеченности СОС'] = _safe(_div(r['СОС (собственные оборотные средства)'], oa))

        # --- IV. Финансовая устойчивость ---
        sk = bal('1300', k_end)
        total = bal('1600', k_end)
        zk = _add(bal('1400', k_end), bal('1500', k_end))
        r['Коэффициент автономии'] = _safe(_div(sk, total))
        r['Коэффициент финансовой зависимости'] = _safe(_div(total, sk))
        r['Плечо финансового рычага'] = _safe(_div(zk, sk))
        r['Коэффициент манёвренности СК'] = _safe(
            _div(_sub(sk, bal('1100', k_end)), sk)
        )
        r['Индекс постоянного актива'] = _safe(_div(bal('1100', k_end), sk))
        r['Коэф. обеспеченности запасов СОС'] = _safe(
            _div(_sub(sk, bal('1100', k_end)), bal('1210', k_end))
        )
        r['Коэффициент финансовой устойчивости'] = _safe(
            _div(_add(bal('1300', k_end), bal('1400', k_end)), total)
        )

        # --- V. Оборачиваемость ---
        avg_total = bal('1600', avg_key)
        avg_oa = bal('1200', avg_key)
        avg_zap = bal('1210', avg_key)
        avg_dz = bal('1230', avg_key)
        avg_kz = bal('1520', avg_key)

        r['Оборачиваемость активов'] = _safe(_div(rev, avg_total))
        r['Оборачиваемость ОА'] = _safe(_div(rev, avg_oa))
        r['Оборачиваемость запасов'] = _safe(_div(cost, avg_zap))
        r['Оборачиваемость ДЗ'] = _safe(_div(rev, avg_dz))
        r['Оборачиваемость КЗ'] = _safe(_div(cost, avg_kz))
        r['Оборачиваемость СК'] = _safe(_div(rev, bal('1300', avg_key)))

        r['Период оборота активов, дней'] = _safe(_div(365, r['Оборачиваемость активов']))
        r['Период оборота запасов, дней'] = _safe(_div(365, r['Оборачиваемость запасов']))
        r['Период инкассации ДЗ, дней'] = _safe(_div(365, r['Оборачиваемость ДЗ']))
        r['Период погашения КЗ, дней'] = _safe(_div(365, r['Оборачиваемость КЗ']))

        if (r['Период оборота запасов, дней'] is not None
                and r['Период инкассации ДЗ, дней'] is not None):
            op_cycle = r['Период оборота запасов, дней'] + r['Период инкассации ДЗ, дней']
            r['Операционный цикл, дней'] = _safe(op_cycle)
            if r['Период погашения КЗ, дней'] is not None:
                r['Финансовый цикл, дней'] = _safe(op_cycle - r['Период погашения КЗ, дней'])

        r['Фондоотдача'] = _safe(_div(rev, bal('1150', avg_key)))
        r['Коэффициент закрепления ОА'] = _safe(_div(avg_oa, rev))

        # --- VI. Денежные потоки ---
        r['ЧДП текущий'] = _safe(of('4100', of_key))
        r['ЧДП инвестиционный'] = _safe(of('4200', of_key))
        r['ЧДП финансовый'] = _safe(of('4300', of_key))
        r['Совокупный ЧДП'] = _safe(_add(
            of('4100', of_key), of('4200', of_key), of('4300', of_key)
        ))
        r['Денежная рентабельность продаж, %'] = _safe(
            _pct(_div(of('4100', of_key), rev))
        )

        # --- VII. Структура ---
        if total:
            r['Доля внеоборотных активов, %'] = _safe(_pct(_div(bal('1100', k_end), total)))
            r['Доля оборотных активов, %'] = _safe(_pct(_div(bal('1200', k_end), total)))
            r['Доля ОС, %'] = _safe(_pct(_div(bal('1150', k_end), total)))
            r['Доля запасов в ОА, %'] = _safe(_pct(_div(bal('1210', k_end), bal('1200', k_end))))
            r['Доля ДЗ в ОА, %'] = _safe(_pct(_div(bal('1230', k_end), bal('1200', k_end))))
            r['Доля денежных средств в ОА, %'] = _safe(
                _pct(_div(bal('1250', k_end), bal('1200', k_end)))
            )
        if total:
            r['Доля СК, %'] = _safe(_pct(_div(bal('1300', k_end), total)))
            r['Доля ЗК, %'] = _safe(_pct(_div(zk, total)))
            r['Доля долгосрочных обязательств, %'] = _safe(
                _pct(_div(bal('1400', k_end), total))
            )
            r['Доля краткосрочных обязательств, %'] = _safe(
                _pct(_div(bal('1500', k_end), total))
            )

        # --- XV. Налоговая нагрузка ---
        r['Эффективная ставка налога, %'] = _safe(
            _pct(_div(of('2410', of_key), of('2300', of_key)))
        )
        r['Налоговая нагрузка на выручку, %'] = _safe(
            _pct(_div(of('2410', of_key), rev))
        )

        results[label] = r

    return results


def build_comparison_table(results: dict, labels: tuple[str, str]) -> pd.DataFrame:
    """Сводная таблица: показатель | период 1 | период 2 | Δ | Δ%."""
    p1, p2 = results['period1'], results['period2']
    keys = list(p1.keys())
    rows = []
    for k in keys:
        a, b = p1.get(k), p2.get(k)
        delta = (b - a) if (a is not None and b is not None) else None
        pct = None
        if a not in (None, 0) and b is not None:
            pct = round((b - a) / abs(a) * 100, 2)
        rows.append({
            'Показатель': k,
            labels[0]: a,
            labels[1]: b,
            'Δ': round(delta, 4) if delta is not None else None,
            'Δ, %': pct,
        })
    return pd.DataFrame(rows)