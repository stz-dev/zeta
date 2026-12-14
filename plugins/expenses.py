"""Финансы: расходы, доходы, бюджет и лимиты, долги, копилки, регулярные платежи, отчёты.

    «потратил 250 на кофе» → «бюджет на месяц 40 тысяч» → «сколько можно тратить в день»
    «я должен Маше 500» → «кому я должен» → «я вернул долг Маше»
    «коплю на отпуск 100 тысяч» → «отложил 5000 на отпуск» → «мои цели»
    «подписка интернет 700 десятого числа» → «какие платежи скоро» → «оплатил интернет»

Данные лежат в data/expenses.json и никуда не отправляются.
Имя плагина осталось «expenses», чтобы не потерять уже записанные траты.
"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import re
from collections import defaultdict

from zeta.api import Plugin, Skip
from zeta.parser import normalize, similarity, words_to_int
from zeta.winutil import plural

plugin = Plugin("expenses", "Расходы и доходы, бюджет и лимиты, долги, копилки, регулярные платежи и отчёты", version="2.0",
                icon="💰", category="Продуктивность", author="Zeta", title="Финансы")
command = plugin.command

MONTHS = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")
_CURRENCY = re.compile(r"^(р|руб\w*|долл\w*|евро|гривн\w*|гривен|тенге|сум\w{0,2})$")
_MULT = ((re.compile(r"^(тыс\w*|тыщ\w*|к)$"), 1000), (re.compile(r"^(млн|миллион\w*|лям\w*)$"), 1_000_000))


# ---------------------------------------------------------------- разбор и формат
def _money(text: str) -> int | None:
    """«250 рублей», «50 000», «1,5 тысячи», «тысяча двести» -> число; None, если это не сумма."""
    toks = normalize(text).split()
    while toks and _CURRENCY.match(toks[-1]):
        toks.pop()
    if not toks:
        return None
    value = words_to_int(toks)
    if value is None:
        mult = 1
        for rx, m in _MULT:
            if len(toks) > 1 and rx.match(toks[-1]):
                mult, toks = m, toks[:-1]
                break
        if all(t.isdigit() for t in toks) and all(len(t) == 3 for t in toks[1:]):
            value = int("".join(toks)) * mult
        elif len(toks) == 1 and re.fullmatch(r"\d+[.,]\d+", toks[0]):
            value = round(float(toks[0].replace(",", ".")) * mult)
        elif mult > 1 and words_to_int(toks) is not None:
            value = words_to_int(toks) * mult
    return value if value and value > 0 else None


def _need(text: str) -> int:
    value = _money(text)
    if value is None:
        raise Skip("Не разобрала сумму. Скажите, например: «250» или «2 тысячи»")
    return value


def _split(rest: str) -> tuple[str, int]:
    """«на море 100 тысяч» -> («на море», 100000): сумма — самый длинный числовой хвост."""
    toks = rest.split()
    for i in range(1, len(toks)):
        value = _money(" ".join(toks[i:]))
        if value is not None:
            return " ".join(toks[:i]), value
    raise Skip("Назовите название и сумму, например: «отпуск 50 тысяч»")


def _stem(word: str) -> str:
    return " ".join(w.rstrip("аеиоуыэюяьй") or w for w in normalize(word).split())


def _find(name: str, names) -> str | None:
    """Ищет название с учётом падежей: «Маше» -> «маша», «еду» -> «еда»."""
    want = _stem(name)
    scored = sorted(((similarity(want, _stem(n)), n) for n in names), reverse=True)
    return scored[0][1] if scored and scored[0][0] >= 0.8 else None


def _cur(ctx) -> str:
    return ctx.plugin_config.get("currency", "₽")


def _fmt(ctx, amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + f" {_cur(ctx)}"


def _today() -> dt.date:
    return dt.date.today()


def _prev_month(d: dt.date) -> tuple[int, int]:
    last = d.replace(day=1) - dt.timedelta(days=1)
    return last.year, last.month


def _get(ctx, key, default):
    return ctx.store.get(key, default)


def _in_month(items, year: int | None = None, month: int | None = None):
    today = _today()
    prefix = f"{year or today.year:04d}-{month or today.month:02d}"
    return [i for i in items if i["date"].startswith(prefix)]


def _last_days(items, days: int):
    since = (_today() - dt.timedelta(days=days - 1)).isoformat()
    return [i for i in items if since <= i["date"] <= _today().isoformat()]


def _on(items, date: dt.date):
    return [i for i in items if i["date"] == date.isoformat()]


def _sum(items) -> int:
    return sum(i["amount"] for i in items)


def _by_cat(items) -> list[tuple[str, int]]:
    by = defaultdict(int)
    for i in items:
        by[i["cat"]] += i["amount"]
    return sorted(by.items(), key=lambda kv: -kv[1])


def _count(n: int) -> str:
    return f"{n} {plural(n, ('покупка', 'покупки', 'покупок'))}"


# ---------------------------------------------------------------- расходы
def _warnings(ctx, cat: str) -> str:
    """Предупреждения о лимите категории и бюджете месяца после новой траты."""
    month = _in_month(_get(ctx, "items", []))
    out = []
    limits = _get(ctx, "limits", {})
    key = _find(cat, limits)
    if key:
        spent = _sum(i for i in month if _find(i["cat"], [key]))
        if spent > limits[key]:
            out.append(f"⚠ Лимит «{key}» превышен на {_fmt(ctx, spent - limits[key])}")
        elif spent >= limits[key] * 0.8:
            out.append(f"По лимиту «{key}» осталось {_fmt(ctx, limits[key] - spent)}")
    budget = _get(ctx, "budget", 0)
    if budget:
        spent = _sum(month)
        if spent > budget:
            out.append(f"⚠ Бюджет месяца превышен на {_fmt(ctx, spent - budget)}")
        elif spent >= budget * 0.8:
            out.append(f"От бюджета месяца осталось {_fmt(ctx, budget - spent)}")
    return "".join("\n" + line for line in out)


def _add(ctx, amount: int, cat: str, date: dt.date | None = None) -> str:
    date = date or _today()
    cat = normalize(cat)
    items = _get(ctx, "items", [])
    items.append({"date": date.isoformat(), "amount": amount, "cat": cat})
    ctx.store.set("items", items)
    day = "Сегодня" if date == _today() else date.strftime("%d.%m")
    return f"Записала: {cat} — {_fmt(ctx, amount)}. {day} всего {_fmt(ctx, _sum(_on(items, date)))}{_warnings(ctx, cat)}"


@command("потратил {sum} на {cat}", "расход {sum} на {cat}", "заплатил {sum} за {cat}", "spent {sum} on {cat}",
         description="Записать трату: «потратил 250 на кофе»", atomic=True)
def spend(ctx, sum, cat):
    return _add(ctx, _need(sum), cat)


@command("купил {cat} за {sum}", "оплатил {cat} за {sum}", description="«Купил книгу за 700»", atomic=True)
def bought(ctx, cat, sum):
    return _add(ctx, _need(sum), cat)


@command("вчера потратил {sum} на {cat}", "вчера купил {cat} за {sum}", description="Трата задним числом", atomic=True)
def spend_yesterday(ctx, sum, cat):
    return _add(ctx, _need(sum), cat, _today() - dt.timedelta(days=1))


@command("позавчера потратил {sum} на {cat}", "позавчера купил {cat} за {sum}", description="Трата за позавчера", atomic=True)
def spend_before(ctx, sum, cat):
    return _add(ctx, _need(sum), cat, _today() - dt.timedelta(days=2))


@command("удали последний расход", "отмени последнюю трату", "undo expense", description="Убрать последнюю трату")
def undo(ctx):
    items = _get(ctx, "items", [])
    if not items:
        return "Расходов нет"
    gone = items.pop()
    ctx.store.set("items", items)
    return f"Удалила: {gone['cat']} — {_fmt(ctx, gone['amount'])}"


@command("исправь последнюю трату на {sum}", "исправь последний расход на {sum}", description="Исправить сумму последней траты")
def fix_last(ctx, sum):
    items = _get(ctx, "items", [])
    if not items:
        return "Расходов нет"
    old, items[-1]["amount"] = items[-1]["amount"], _need(sum)
    ctx.store.set("items", items)
    return f"Исправила «{items[-1]['cat']}»: {_fmt(ctx, old)} → {_fmt(ctx, items[-1]['amount'])}"


@command("покажи последние траты", "последние расходы", "история расходов",
         examples=["что я недавно покупал", "на что ушли деньги в последний раз"])
def recent(ctx):
    items = _get(ctx, "items", [])
    if not items:
        return "Трат пока нет"
    rows = [f"• {dt.date.fromisoformat(i['date']):%d.%m} {i['cat']} — {_fmt(ctx, i['amount'])}" for i in items[-7:][::-1]]
    return "Последние траты:\n" + "\n".join(rows)


def _total(ctx, items, when: str, empty: str) -> str:
    return f"{when} потрачено {_fmt(ctx, _sum(items))} ({_count(len(items))})" if items else empty


@command("сколько я потратил сегодня", "расходы за сегодня",
         examples=["сколько денег я сегодня потратил", "какие у меня расходы за день", "сколько ушло денег сегодня"])
def today(ctx):
    return _total(ctx, _on(_get(ctx, "items", []), _today()), "Сегодня", "Сегодня трат нет")


@command("сколько я потратил вчера", "расходы за вчера", examples=["какие вчера были расходы"])
def yesterday(ctx):
    return _total(ctx, _on(_get(ctx, "items", []), _today() - dt.timedelta(days=1)), "Вчера", "Вчера трат не было")


@command("сколько я потратил за неделю", "расходы за неделю",
         examples=["сколько денег ушло за неделю", "какие расходы за последние семь дней"])
def week(ctx):
    return _total(ctx, _last_days(_get(ctx, "items", []), 7), "За 7 дней", "За неделю трат нет")


@command("сколько я потратил за месяц", "расходы за месяц",
         examples=["сколько денег ушло в этом месяце", "какие расходы за месяц", "сколько я истратил за этот месяц"])
def month(ctx):
    return _total(ctx, _in_month(_get(ctx, "items", [])), "В этом месяце", "В этом месяце трат нет")


@command("расходы за прошлый месяц", "сколько я потратил в прошлом месяце", examples=["что было по тратам в прошлом месяце"])
def last_month(ctx):
    y, m = _prev_month(_today())
    return _total(ctx, _in_month(_get(ctx, "items", []), y, m), f"За {MONTHS[m - 1]}", f"За {MONTHS[m - 1]} трат нет")


@command("сколько я потратил на {cat}", "расходы на {cat}", "сколько ушло на {cat}", description="Траты по одной статье за месяц")
def on_category(ctx, cat):
    items = [i for i in _in_month(_get(ctx, "items", [])) if _find(cat, [i["cat"]])]
    return _total(ctx, items, f"На «{cat}» в этом месяце", f"На «{cat}» в этом месяце трат нет")


@command("на что я трачу больше всего", "самые большие расходы",
         examples=["куда уходит больше всего денег", "на что я трачу деньги", "какие у меня главные траты"])
def top(ctx):
    items = _in_month(_get(ctx, "items", []))
    if not items:
        return "В этом месяце трат нет"
    total = _sum(items)
    rows = [f"• {c} — {_fmt(ctx, a)} ({round(a * 100 / total)}%)" for c, a in _by_cat(items)[:5]]
    return "Больше всего за месяц:\n" + "\n".join(rows)


@command("самая дорогая покупка", "самая большая трата", examples=["какая покупка была самой дорогой"])
def biggest(ctx):
    items = _in_month(_get(ctx, "items", []))
    if not items:
        return "В этом месяце трат нет"
    i = max(items, key=lambda x: x["amount"])
    return f"Самая дорогая покупка месяца: {i['cat']} — {_fmt(ctx, i['amount'])}, {dt.date.fromisoformat(i['date']):%d.%m}"


@command("средний расход в день", "сколько я трачу в день", examples=["сколько у меня в среднем уходит за день"])
def average(ctx):
    items = _in_month(_get(ctx, "items", []))
    if not items:
        return "В этом месяце трат нет"
    return f"В среднем {_fmt(ctx, round(_sum(items) / _today().day))} в день"


@command("прогноз расходов", "сколько я потрачу к концу месяца", examples=["на сколько денег я выйду в этом месяце"])
def forecast(ctx):
    items = _in_month(_get(ctx, "items", []))
    if not items:
        return "Пока нечего прогнозировать: в этом месяце трат нет"
    now = _today()
    expected = round(_sum(items) / now.day * calendar.monthrange(now.year, now.month)[1])
    text = f"Если тратить так же, за месяц выйдет около {_fmt(ctx, expected)}"
    budget = _get(ctx, "budget", 0)
    if budget:
        text += (f". Это на {_fmt(ctx, expected - budget)} больше бюджета" if expected > budget
                 else f". В бюджет вы укладываетесь, запас {_fmt(ctx, budget - expected)}")
    return text


@command("сравни расходы с прошлым месяцем", "сравни траты", examples=["я стал тратить больше или меньше"])
def compare(ctx):
    items = _get(ctx, "items", [])
    y, m = _prev_month(_today())
    now = _sum(_in_month(items))
    before = _sum(i for i in _in_month(items, y, m) if int(i["date"][8:]) <= _today().day)
    if not before:
        return f"За те же дни прошлого месяца трат нет, в этом — {_fmt(ctx, now)}"
    diff = now - before
    word = "больше" if diff > 0 else "меньше"
    return f"К этому числу потрачено {_fmt(ctx, now)}, в прошлом месяце было {_fmt(ctx, before)}: на {_fmt(ctx, abs(diff))} {word}"


# ---------------------------------------------------------------- доходы
def _earn(ctx, amount: int, source: str) -> str:
    incomes = _get(ctx, "incomes", [])
    incomes.append({"date": _today().isoformat(), "amount": amount, "cat": normalize(source)})
    ctx.store.set("incomes", incomes)
    return f"Записала доход: {source} — {_fmt(ctx, amount)}. За месяц получено {_fmt(ctx, _sum(_in_month(incomes)))}"


@command("получил зарплату {sum}", "пришла зарплата {sum}", "зарплата {sum}", description="«Получил зарплату 80 тысяч»", atomic=True)
def salary(ctx, sum):
    return _earn(ctx, _need(sum), "зарплата")


@command("доход {sum} от {source}", "получил {sum} от {source}", "заработал {sum} на {source}",
         description="«Доход 5000 от фриланса»", atomic=True)
def income_from(ctx, sum, source):
    return _earn(ctx, _need(sum), source)


@command("доход {sum}", "получил {sum}", "заработал {sum}", "мне пришло {sum}", description="Записать доход")
def income(ctx, sum):
    return _earn(ctx, _need(sum), "прочее")


@command("доходы за месяц", "сколько я заработал за месяц", "мои доходы", examples=["сколько денег пришло в этом месяце"])
def incomes_month(ctx):
    items = _in_month(_get(ctx, "incomes", []))
    if not items:
        return "В этом месяце доходов нет"
    rows = [f"• {c} — {_fmt(ctx, a)}" for c, a in _by_cat(items)]
    return f"Доходы за месяц: {_fmt(ctx, _sum(items))}\n" + "\n".join(rows)


@command("удали последний доход", "отмени последний доход")
def undo_income(ctx):
    incomes = _get(ctx, "incomes", [])
    if not incomes:
        return "Доходов нет"
    gone = incomes.pop()
    ctx.store.set("incomes", incomes)
    return f"Удалила доход: {gone['cat']} — {_fmt(ctx, gone['amount'])}"


@command("баланс за месяц", "мой баланс", "доходы минус расходы", examples=["я в плюсе или в минусе", "сколько у меня остается с зарплаты"])
def balance(ctx):
    got = _sum(_in_month(_get(ctx, "incomes", [])))
    spent = _sum(_in_month(_get(ctx, "items", [])))
    diff = got - spent
    sign = "+" if diff >= 0 else "−"
    return f"Доходы {_fmt(ctx, got)}, расходы {_fmt(ctx, spent)}. Баланс месяца: {sign}{_fmt(ctx, abs(diff))}"


# ---------------------------------------------------------------- бюджет и лимиты
@command("бюджет на месяц {sum}", "установи бюджет {sum}", "мой бюджет {sum}", description="Задать бюджет месяца")
def set_budget(ctx, sum):
    value = _need(sum)
    ctx.store.set("budget", value)
    return f"Бюджет на месяц: {_fmt(ctx, value)}"


@command("убери бюджет", "отмени бюджет")
def drop_budget(ctx):
    ctx.store.set("budget", 0)
    return "Бюджет убран"


def _days_left() -> int:
    now = _today()
    return calendar.monthrange(now.year, now.month)[1] - now.day + 1


@command("сколько осталось от бюджета", "остаток бюджета", "сколько осталось денег на месяц",
         examples=["сколько я еще могу потратить", "укладываюсь ли я в бюджет"])
def budget_left(ctx):
    budget = _get(ctx, "budget", 0)
    if not budget:
        return "Бюджет не задан. Скажите, например: «бюджет на месяц 40 тысяч»"
    left = budget - _sum(_in_month(_get(ctx, "items", [])))
    if left < 0:
        return f"Бюджет {_fmt(ctx, budget)} превышен на {_fmt(ctx, -left)}"
    return f"Осталось {_fmt(ctx, left)} из {_fmt(ctx, budget)}"


@command("сколько можно тратить в день", "дневной лимит", examples=["по сколько денег в день мне можно тратить"])
def per_day(ctx):
    budget = _get(ctx, "budget", 0)
    if not budget:
        return "Бюджет не задан. Скажите, например: «бюджет на месяц 40 тысяч»"
    left = budget - _sum(_in_month(_get(ctx, "items", [])))
    days = _days_left()
    if left <= 0:
        return "Бюджет месяца уже израсходован"
    return f"Можно тратить {_fmt(ctx, left // days)} в день: осталось {_fmt(ctx, left)} на {days} {plural(days, ('день', 'дня', 'дней'))}"


@command("лимит на {rest}", "установи лимит на {rest}", description="«Лимит на кофе 3000»", atomic=True)
def set_limit(ctx, rest):
    cat, value = _split(rest)
    limits = _get(ctx, "limits", {})
    limits[_find(cat, limits) or normalize(cat)] = value
    ctx.store.set("limits", limits)
    return f"Лимит на «{cat}»: {_fmt(ctx, value)} в месяц"


@command("убери лимит на {cat}", "удали лимит на {cat}")
def drop_limit(ctx, cat):
    limits = _get(ctx, "limits", {})
    key = _find(cat, limits)
    if not key:
        return f"Лимита на «{cat}» нет"
    del limits[key]
    ctx.store.set("limits", limits)
    return f"Убрала лимит на «{key}»"


@command("мои лимиты", "покажи лимиты", examples=["какие у меня ограничения по тратам"])
def show_limits(ctx):
    limits = _get(ctx, "limits", {})
    if not limits:
        return "Лимитов нет. Скажите: «лимит на кофе 3000»"
    month_items = _in_month(_get(ctx, "items", []))
    rows = []
    for cat, value in limits.items():
        spent = _sum(i for i in month_items if _find(i["cat"], [cat]))
        rows.append(f"• {cat}: {_fmt(ctx, spent)} из {_fmt(ctx, value)}{' ⚠' if spent > value else ''}")
    return "Лимиты на месяц:\n" + "\n".join(rows)


# ---------------------------------------------------------------- долги
def _debt(ctx, who: str, delta: int) -> int:
    """delta > 0 — должны мне, delta < 0 — должен я. -> итоговый баланс с человеком."""
    debts = _get(ctx, "debts", {})
    key = _find(who, debts) or who.capitalize()
    total = debts.get(key, 0) + delta
    if total:
        debts[key] = total
    else:
        debts.pop(key, None)
    ctx.store.set("debts", debts)
    return total


def _state(ctx, who: str, total: int) -> str:
    if total > 0:
        return f"{who}: вам должны {_fmt(ctx, total)}"
    if total < 0:
        return f"{who}: вы должны {_fmt(ctx, -total)}"
    return f"{who}: долгов нет"


@command("я должен {who:w} {sum}", "должен {who:w} {sum}", "я занял у {who:w} {sum}", "взял в долг у {who:w} {sum}",
         description="Записать свой долг: «я должен Маше 500»", atomic=True)
def i_owe(ctx, who, sum):
    value = _need(sum)
    return "Записала. " + _state(ctx, who.capitalize(), _debt(ctx, who, -value))


@command("{who:w} должен мне {sum}", "{who:w} занял у меня {sum}", "я дал в долг {who:w} {sum}", "я одолжил {who:w} {sum}",
         description="Записать долг вам: «Петя должен мне 1000»", atomic=True)
def owes_me(ctx, who, sum):
    value = _need(sum)
    return "Записала. " + _state(ctx, who.capitalize(), _debt(ctx, who, value))


def _person(ctx, who: str) -> tuple[str, int]:
    debts = _get(ctx, "debts", {})
    key = _find(who, debts)
    if not key:
        raise Skip(f"Не нашла долгов с именем «{who}»")
    return key, debts[key]


@command("{who:w} вернул долг", "{who:w} отдал долг", description="Человек вернул всё")
def returned_all(ctx, who):
    key, total = _person(ctx, who)
    if total < 0:
        return f"По записям это вы должны: {key}, {_fmt(ctx, -total)}. Скажите «я вернул долг {who}»"
    _debt(ctx, key, -total)
    return f"{key}: долг {_fmt(ctx, total)} закрыт"


@command("{who:w} вернул {sum}", "{who:w} отдал мне {sum}", description="Частичный возврат вам")
def returned_part(ctx, who, sum):
    value = _need(sum)
    key, total = _person(ctx, who)
    if total <= 0:
        return f"{key} вам не должен"
    return "Отметила. " + _state(ctx, key, _debt(ctx, key, -min(value, total)))


@command("я вернул долг {who:w}", "я отдал долг {who:w}", description="Вы вернули всё")
def i_returned_all(ctx, who):
    key, total = _person(ctx, who)
    if total > 0:
        return f"По записям это {key} должен вам {_fmt(ctx, total)}"
    _debt(ctx, key, -total)
    return f"Ваш долг «{key}» на {_fmt(ctx, -total)} закрыт"


@command("я вернул {who:w} {sum}", "я отдал {who:w} {sum}", description="Частичный возврат долга")
def i_returned_part(ctx, who, sum):
    value = _need(sum)
    key, total = _person(ctx, who)
    if total >= 0:
        return f"Вы не должны: {key}"
    return "Отметила. " + _state(ctx, key, _debt(ctx, key, min(value, -total)))


@command("мои долги", "покажи долги", examples=["что у меня с долгами", "список долгов"])
def debts_all(ctx):
    debts = _get(ctx, "debts", {})
    if not debts:
        return "Долгов нет — ни ваших, ни вам"
    return "Долги:\n" + "\n".join("• " + _state(ctx, who, total) for who, total in debts.items())


@command("кто мне должен", "кто мне должен денег", examples=["у кого мои деньги"])
def debtors(ctx):
    rows = [f"• {w} — {_fmt(ctx, t)}" for w, t in _get(ctx, "debts", {}).items() if t > 0]
    return "Вам должны:\n" + "\n".join(rows) if rows else "Вам никто не должен"


@command("кому я должен", "кому я должен денег", examples=["кому мне надо вернуть деньги"])
def creditors(ctx):
    rows = [f"• {w} — {_fmt(ctx, -t)}" for w, t in _get(ctx, "debts", {}).items() if t < 0]
    return "Вы должны:\n" + "\n".join(rows) if rows else "Вы никому не должны"


# ---------------------------------------------------------------- копилки
def _goal(ctx, name: str) -> tuple[dict, str]:
    goals = _get(ctx, "goals", {})
    key = _find(name, goals)
    if not key:
        raise Skip(f"Нет цели «{name}». Создайте: «коплю на {name} 50 тысяч»")
    return goals, key


def _progress(ctx, name: str, g: dict) -> str:
    pct = min(100, round(g["saved"] * 100 / g["target"]))
    bar = "▓" * (pct // 10) + "░" * (10 - pct // 10)
    return f"{name}: {_fmt(ctx, g['saved'])} из {_fmt(ctx, g['target'])} {bar} {pct}%"


@command("коплю на {rest}", "новая цель {rest}", description="Новая копилка: «коплю на отпуск 100 тысяч»", atomic=True)
def new_goal(ctx, rest):
    name, target = _split(rest)
    goals = _get(ctx, "goals", {})
    key = _find(name, goals) or normalize(name)
    goals[key] = {"target": target, "saved": goals.get(key, {}).get("saved", 0)}
    ctx.store.set("goals", goals)
    return "Копилка готова. " + _progress(ctx, key, goals[key])


@command("отложил {sum} на {goal}", "добавь в копилку {sum} на {goal}", "положил {sum} в копилку на {goal}",
         description="Пополнить копилку", atomic=True)
def save_up(ctx, sum, goal):
    value = _need(sum)
    goals, key = _goal(ctx, goal)
    goals[key]["saved"] += value
    ctx.store.set("goals", goals)
    done = " 🎉 Цель достигнута!" if goals[key]["saved"] >= goals[key]["target"] else ""
    return _progress(ctx, key, goals[key]) + done


@command("сними {sum} из копилки на {goal}", "взял {sum} из копилки на {goal}", description="Взять из копилки", atomic=True)
def take_out(ctx, sum, goal):
    value = _need(sum)
    goals, key = _goal(ctx, goal)
    goals[key]["saved"] = max(0, goals[key]["saved"] - value)
    ctx.store.set("goals", goals)
    return _progress(ctx, key, goals[key])


@command("сколько накоплено на {goal}", "сколько я накопил на {goal}", description="Прогресс одной цели")
def goal_status(ctx, goal):
    goals, key = _goal(ctx, goal)
    left = max(0, goals[key]["target"] - goals[key]["saved"])
    return _progress(ctx, key, goals[key]) + (f". Осталось {_fmt(ctx, left)}" if left else "")


@command("мои цели", "мои копилки", "сколько у меня накоплено", examples=["на что я коплю"])
def goals_all(ctx):
    goals = _get(ctx, "goals", {})
    if not goals:
        return "Целей пока нет. Скажите: «коплю на отпуск 100 тысяч»"
    return "Копилки:\n" + "\n".join("• " + _progress(ctx, n, g) for n, g in goals.items())


@command("удали цель {goal}", "удали копилку на {goal}", description="Удалить копилку (с подтверждением)")
def drop_goal(ctx, goal):
    goals, key = _goal(ctx, goal)

    def yes():
        goals.pop(key, None)
        ctx.store.set("goals", goals)
        return f"Копилка «{key}» удалена"
    return ctx.confirm(f"Удалить копилку «{key}», в ней {_fmt(ctx, goals[key]['saved'])}?", yes)


# ---------------------------------------------------------------- регулярные платежи
_ORDINALS = ("первого второго третьего четвертого пятого шестого седьмого восьмого девятого десятого одиннадцатого двенадцатого "
             "тринадцатого четырнадцатого пятнадцатого шестнадцатого семнадцатого восемнадцатого девятнадцатого двадцатого").split()


def _day(toks: list[str]) -> int | None:
    """«15», «15-го», «пятого», «двадцать пятого» -> число месяца."""
    text = " ".join(toks)
    m = re.fullmatch(r"(\d{1,2})(-?(го|е))?", text)
    if m:
        value = int(m.group(1))
    elif text in _ORDINALS:
        value = _ORDINALS.index(text) + 1
    elif text == "тридцатого":
        value = 30
    elif len(toks) == 2 and toks[0] in ("двадцать", "тридцать") and toks[1] in _ORDINALS[:9]:
        value = (20 if toks[0] == "двадцать" else 30) + _ORDINALS.index(toks[1]) + 1
    else:
        return None
    return value if 1 <= value <= 31 else None


def _due(p: dict) -> dt.date:
    """Ближайшая неоплаченная дата платежа (в коротком месяце 31-е число — последний день)."""
    now = _today()
    year, month = now.year, now.month
    if p.get("paid") == f"{year:04d}-{month:02d}":
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return dt.date(year, month, min(p["day"], calendar.monthrange(year, month)[1]))


@command("подписка {rest}", "регулярный платеж {rest}", "новый платеж {rest}",
         description="«Подписка интернет 700 десятого числа»", atomic=True)
def add_payment(ctx, rest):
    toks = [t for t in normalize(rest).split() if t not in ("числа", "число", "каждое", "каждого")]
    day, tail = _today().day, 0
    for size in (2, 1):                      # число месяца — в конце фразы, если после суммы осталось что-то ещё
        value = _day(toks[-size:])
        if value and len(toks) > size + 1:
            day, tail = value, size
            break
    body = " ".join(toks[:len(toks) - tail])
    try:
        name, amount = _split(body)
    except Skip:
        name, amount = _split(" ".join(toks))
        day = _today().day
    payments = _get(ctx, "payments", {})
    payments[_find(name, payments) or name] = {"amount": amount, "day": day}
    ctx.store.set("payments", payments)
    return f"Платёж «{name}»: {_fmt(ctx, amount)}, каждое {day} число"


def _payments_sorted(ctx):
    return sorted(_get(ctx, "payments", {}).items(), key=lambda kv: _due(kv[1]))


def _payment_line(ctx, name: str, p: dict) -> str:
    due = _due(p)
    days = (due - _today()).days
    when = "сегодня" if days == 0 else f"просрочен на {-days} дн." if days < 0 else f"через {days} дн."
    return f"• {name} — {_fmt(ctx, p['amount'])}, {due:%d.%m} ({when})"


@command("мои платежи", "мои подписки", "покажи платежи", examples=["за что я плачу каждый месяц"])
def payments_all(ctx):
    rows = _payments_sorted(ctx)
    if not rows:
        return "Регулярных платежей нет. Скажите: «подписка интернет 700 десятого числа»"
    total = sum(p["amount"] for _, p in rows)
    return f"Регулярные платежи, {_fmt(ctx, total)} в месяц:\n" + "\n".join(_payment_line(ctx, n, p) for n, p in rows)


@command("какие платежи скоро", "ближайшие платежи", "что нужно оплатить", examples=["за что скоро платить"])
def payments_soon(ctx):
    rows = [(n, p) for n, p in _payments_sorted(ctx) if (_due(p) - _today()).days <= 7]
    if not rows:
        return "На ближайшую неделю платежей нет"
    return "Скоро платить:\n" + "\n".join(_payment_line(ctx, n, p) for n, p in rows)


@command("оплатил {name}", "заплатил за {name}", description="Отметить платёж оплаченным и записать в расходы")
def pay(ctx, name):
    payments = _get(ctx, "payments", {})
    key = _find(name, payments)
    if not key:
        raise Skip(f"Нет регулярного платежа «{name}»")
    now = f"{_today():%Y-%m}"
    if payments[key].get("paid") == now:
        return f"«{key}» в этом месяце уже отмечен оплаченным"
    payments[key]["paid"] = now
    ctx.store.set("payments", payments)
    return _add(ctx, payments[key]["amount"], key)


@command("убери платеж {name}", "удали подписку {name}", "отмени подписку {name}", description="Удалить регулярный платёж")
def drop_payment(ctx, name):
    payments = _get(ctx, "payments", {})
    key = _find(name, payments)
    if not key:
        return f"Нет платежа «{name}»"
    del payments[key]
    ctx.store.set("payments", payments)
    return f"Убрала платёж «{key}»"


# ---------------------------------------------------------------- отчёты и данные
@command("финансовый отчет", "что у меня с деньгами", "сводка по финансам",
         examples=["как у меня дела с деньгами", "подведи итоги по деньгам за месяц"])
def report(ctx):
    items = _in_month(_get(ctx, "items", []))
    lines = [f"Финансы за {MONTHS[_today().month - 1]}:", balance(ctx)]
    if items:
        lines.append("Главное: " + ", ".join(f"{c} {_fmt(ctx, a)}" for c, a in _by_cat(items)[:3]))
    if _get(ctx, "budget", 0):
        lines.append(budget_left(ctx))
    debts = _get(ctx, "debts", {})
    if debts:
        lines.append(f"Вам должны {_fmt(ctx, sum(t for t in debts.values() if t > 0))}, "
                     f"вы должны {_fmt(ctx, -sum(t for t in debts.values() if t < 0))}")
    soon = [n for n, p in _payments_sorted(ctx) if (_due(p) - _today()).days <= 7]
    if soon:
        lines.append("Скоро платить: " + ", ".join(soon))
    goals = _get(ctx, "goals", {})
    lines += [_progress(ctx, n, g) for n, g in goals.items()]
    return "\n".join(lines)


@command("выгрузи расходы в таблицу", "экспорт расходов", "сохрани расходы в файл", description="CSV для Excel")
def export(ctx):
    rows = [("расход", i) for i in _get(ctx, "items", [])] + [("доход", i) for i in _get(ctx, "incomes", [])]
    if not rows:
        return "Выгружать пока нечего"
    path = ctx.store.path.with_name("finance.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f, delimiter=";")
        out.writerow(("Дата", "Тип", "Статья", "Сумма"))
        for kind, i in sorted(rows, key=lambda r: r[1]["date"]):
            cat = i["cat"]
            out.writerow((i["date"], kind, "'" + cat if cat.startswith(("=", "+", "-", "@")) else cat, i["amount"]))
    return f"Сохранила {len(rows)} {plural(len(rows), ('запись', 'записи', 'записей'))} в {path}"


@command("очисти все финансы", "удали все финансовые данные", description="Стереть всё (с подтверждением)")
def wipe(ctx):
    def yes():
        for key, empty in (("items", []), ("incomes", []), ("budget", 0), ("limits", {}), ("debts", {}), ("goals", {}), ("payments", {})):
            ctx.store.set(key, empty)
        return "Все финансовые данные стёрты"
    return ctx.confirm("Стереть расходы, доходы, бюджет, долги, копилки и платежи? Вернуть их будет нельзя.", yes)


@command("помощь по финансам", "что ты умеешь с деньгами", examples=["как вести бюджет"])
def help_finance(ctx):
    return ("Траты: «потратил 250 на кофе», «на что я трачу больше всего»\n"
            "Доходы: «получил зарплату 80 тысяч», «мой баланс»\n"
            "Бюджет: «бюджет на месяц 40 тысяч», «лимит на кофе 3000», «сколько можно тратить в день»\n"
            "Долги: «я должен Маше 500», «Петя должен мне 1000», «мои долги»\n"
            "Копилки: «коплю на отпуск 100 тысяч», «отложил 5000 на отпуск»\n"
            "Платежи: «подписка интернет 700 десятого числа», «какие платежи скоро»\n"
            "Всё вместе: «финансовый отчёт», «экспорт расходов»")
