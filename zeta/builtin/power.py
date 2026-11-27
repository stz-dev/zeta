"""Питание и экран. Опасные действия — только после подтверждения «да»."""
from __future__ import annotations

from zeta.api import Plugin
from zeta.winutil import powershell, run_hidden

plugin = Plugin("power", "Выключение, перезагрузка, сон, яркость", icon="⚡", category="Система", title="Питание и экран")
# Умышленно БЕЗ examples: по смыслу такие команды не вызываются, только по прямой фразе + подтверждению.


@plugin.command("выключи компьютер", "заверши работу", "shut down", description="Выключение через 30 секунд, с подтверждением")
def shutdown(ctx):
    def yes():
        run_hidden(["shutdown", "/s", "/t", "30"])
        return "Выключаю через 30 секунд. Скажи «отмени выключение», чтобы остановить."
    return ctx.confirm("Выключить компьютер?", yes)


@plugin.command("перезагрузи компьютер", "перезагрузка", "restart computer", description="Перезагрузка через 30 секунд, с подтверждением")
def restart(ctx):
    def yes():
        run_hidden(["shutdown", "/r", "/t", "30"])
        return "Перезагружаю через 30 секунд. Скажи «отмени выключение», чтобы остановить."
    return ctx.confirm("Перезагрузить компьютер?", yes)


@plugin.command("отмени выключение", "отмени перезагрузку", "cancel shutdown")
def cancel(ctx):
    r = run_hidden(["shutdown", "/a"])
    return "Отменила" if r.returncode == 0 else "Сейчас ничего не запланировано"


@plugin.command("спящий режим", "усыпи компьютер", "sleep mode", description="Сон, с подтверждением")
def sleep(ctx):
    def yes():
        run_hidden(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return "Засыпаю"
    return ctx.confirm("Перевести компьютер в спящий режим?", yes)


@plugin.command("яркость {n:int}", "установи яркость {n:int}", "set brightness {n:int}", description="Яркость экрана 0-100 (ноутбуки)")
def brightness(ctx, n):
    n = max(0, min(100, n))
    r = powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods)"
                   f".WmiSetBrightness(1,{n})")
    if r.returncode != 0:
        return "Не получилось: яркость через Windows работает на ноутбуках и встроенных экранах"
    return f"Яркость {n}"
