"""Плагин «Финансы»: каждая фраза должна попадать в свою команду среди всех плагинов, а суммы — сходиться."""
import datetime as dt

import pytest

from zeta import api, core
from zeta.core import Assistant, DEFAULT_CONFIG


@pytest.fixture()
def zeta(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA_DIR", tmp_path)
    api._stores.clear()
    a = Assistant({**DEFAULT_CONFIG, "semantic": False, "disabled_plugins": []}, out=lambda *_: None)
    a.data = tmp_path
    yield a
    api._stores.clear()


def test_expenses_and_money_forms(zeta):
    assert "250 ₽" in zeta.handle("потратил 250 рублей на кофе")
    assert "2 250 ₽" in zeta.handle("потратил 2 тысячи на продукты")
    assert "1 500 ₽" in zeta.handle("купил наушники за 1,5 тысячи")
    assert "вчера" not in zeta.handle("вчера потратил 300 на такси")
    assert "3 750 ₽" in zeta.handle("сколько я потратил сегодня")
    assert "300 ₽" in zeta.handle("сколько я потратил вчера")
    assert "250 ₽" in zeta.handle("сколько я потратил на кофе")
    assert "продукты" in zeta.handle("на что я трачу больше всего")
    assert "→ 900 ₽" in zeta.handle("исправь последнюю трату на 900")
    assert "такси" in zeta.handle("удали последний расход")


def test_income_budget_and_limits(zeta):
    assert "80 000 ₽" in zeta.handle("получил зарплату 80 тысяч")
    assert "85 000 ₽" in zeta.handle("доход 5000 от фриланса")
    zeta.handle("бюджет на месяц 10 тысяч")
    zeta.handle("лимит на кофе 300")
    reply = zeta.handle("потратил 500 на кофе")
    assert "превышен на 200 ₽" in reply
    assert "9 500 ₽" in zeta.handle("сколько осталось от бюджета")
    assert "в день" in zeta.handle("сколько можно тратить в день")
    assert "500 ₽ из 300 ₽" in zeta.handle("мои лимиты")
    assert "+84 500 ₽" in zeta.handle("мой баланс")
    assert "Убрала лимит" in zeta.handle("убери лимит на кофе")


def test_debts(zeta):
    assert "вы должны 500 ₽" in zeta.handle("я должен маше 500")
    assert "вам должны 1 000 ₽" in zeta.handle("петя должен мне 1000")
    assert "Петя" in zeta.handle("кто мне должен")
    assert "Маше" in zeta.handle("кому я должен")
    assert "вам должны 600 ₽" in zeta.handle("петя вернул 400")
    assert "закрыт" in zeta.handle("петя вернул долг")
    assert "вы должны 300 ₽" in zeta.handle("я вернул маше 200")
    assert "закрыт" in zeta.handle("я вернул долг маше")
    assert "Долгов нет" in zeta.handle("мои долги")


def test_goals(zeta):
    assert "100 000 ₽" in zeta.handle("коплю на отпуск 100 тысяч")
    assert "5%" in zeta.handle("отложил 5000 на отпуск")
    assert "Осталось 95 000 ₽" in zeta.handle("сколько накоплено на отпуск")
    assert "4 000 ₽" in zeta.handle("сними 1000 из копилки на отпуск")
    assert "отпуск" in zeta.handle("мои цели")
    zeta.handle("удали цель отпуск")
    assert "удалена" in zeta.handle("да")


def test_payments(zeta):
    assert "каждое 10 число" in zeta.handle("подписка интернет 700 десятого числа")
    assert "каждое 25 число" in zeta.handle("регулярный платеж аренда 30 тысяч двадцать пятого числа")
    assert f"каждое {dt.date.today().day} число" in zeta.handle("подписка музыка 199")
    assert "30 899 ₽ в месяц" in zeta.handle("мои платежи")
    assert "музыка" in zeta.handle("какие платежи скоро")
    assert "Записала" in zeta.handle("оплатил музыка")
    assert "уже отмечен" in zeta.handle("оплатил музыка")
    assert "Убрала" in zeta.handle("отмени подписку интернет")


def test_report_export_and_wipe(zeta):
    zeta.handle("потратил 250 на кофе")
    assert "Финансы за" in zeta.handle("финансовый отчет")
    assert "finance.csv" in zeta.handle("экспорт расходов")
    assert "кофе;250" in (zeta.data / "finance.csv").read_text(encoding="utf-8-sig")
    zeta.handle("очисти все финансы")
    zeta.handle("да")
    assert "трат нет" in zeta.handle("сколько я потратил сегодня")


def test_every_fixed_phrase_reaches_finance(zeta):
    """Фразы без слотов не должны перехватываться другими плагинами."""
    wrong = []
    for cmd in [c for c in zeta.router.commands if c.plugin == "expenses"]:
        for pat in cmd.patterns:
            if "{" in pat.raw:
                continue
            found = zeta.router.parse(pat.raw)
            if not found or found[0].func is not cmd.func:
                wrong.append((pat.raw, found and f"{found[0].plugin}.{found[0].func.__name__}"))
    assert not wrong
