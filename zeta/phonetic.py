"""Английские названия, сказанные по-русски: «дискорд» → Discord, «хром» → Google Chrome, «ворд» → Word.

Распознаватель русской речи пишет названия так, как слышит. Сравниваем «на слух»: транслитерируем название программы
и держим словарик привычных произношений там, где буквальная транслитерация не помогает.
"""
from __future__ import annotations

import re

from .parser import normalize, similarity, translit

# фрагмент английского названия -> как его произносят
SPOKEN = {
    "youtube": ["ютуб", "ютюб"], "google chrome": ["гугл хром", "хром"], "chrome": ["хром"], "firefox": ["файрфокс", "фаерфокс", "лиса"],
    "microsoft edge": ["эдж"], "yandex": ["яндекс", "яндекс браузер"], "opera": ["опера"], "discord": ["дискорд"], "telegram": ["телеграм", "телега", "телеграмм"],
    "whatsapp": ["ватсап", "вотсап", "вацап"], "skype": ["скайп"], "zoom": ["зум"], "steam": ["стим"], "epic games": ["эпик геймс", "эпик"],
    "spotify": ["спотифай"], "obs studio": ["обс", "обс студио"], "vlc": ["влс", "ви эл си"], "photoshop": ["фотошоп"], "illustrator": ["иллюстратор"],
    "premiere": ["премьер", "премьер про"], "after effects": ["афтер эффектс"], "figma": ["фигма"], "blender": ["блендер"],
    "word": ["ворд"], "excel": ["эксель", "ексель"], "powerpoint": ["пауэр поинт", "поверпоинт", "презентации"], "outlook": ["аутлук"],
    "onenote": ["уан ноут"], "teams": ["тимс"], "notepad++": ["нотпад плюс плюс"], "visual studio code": ["вижуал студио код", "вс код", "вскод", "код"],
    "visual studio": ["вижуал студио"], "pycharm": ["пайчарм"], "intellij": ["интеллиджей", "идея"], "github desktop": ["гитхаб"],
    "docker": ["докер"], "postman": ["постман"], "unity": ["юнити"], "unreal": ["анрил"], "minecraft": ["майнкрафт"], "roblox": ["роблокс"],
    "nvidia": ["энвидиа", "нвидиа"], "geforce experience": ["джифорс", "джифорс экспириенс"], "winrar": ["винрар"], "7-zip": ["севен зип", "семь зип"],
    "utorrent": ["юторрент", "торрент"], "qbittorrent": ["кубиторрент", "торрент"], "audacity": ["аудасити"], "paint": ["пейнт", "паинт"],
    "anydesk": ["эни деск", "энидеск"], "teamviewer": ["тим вьюер"], "cursor": ["курсор"], "claude": ["клод"], "obsidian": ["обсидиан"], "notion": ["ноушен"],
}


def phonetic(s: str) -> str:
    """Грубая «звуковая» форма для сравнения: без пробелов, мягких знаков и двойных букв."""
    t = normalize(translit(s))
    t = t.replace("й", "и").replace("э", "е").replace("ь", "").replace("ъ", "").replace("ы", "и")
    t = re.sub(r"[\s\-_.]+", "", t)
    return re.sub(r"(.)\1+", r"\1", t)


def spoken_forms(name: str) -> list[str]:
    n = normalize(name)
    forms = [n]
    for english, russian in SPOKEN.items():
        if re.search(rf"(?<![a-z]){re.escape(english)}(?![a-z])", n):
            forms += russian
    return forms


def best_app(said: str, names, threshold: float = 0.8):
    """Самое похожее «на слух» название из списка. -> (название, оценка) | None."""
    target_text = normalize(said)
    target = phonetic(said)
    if not target:
        return None
    best, best_score = None, 0.0
    for name in names:
        score = 0.0
        for form in spoken_forms(name):
            if form == target_text:
                score = 1.0
                break
            score = max(score, similarity(phonetic(form), target) * 0.99)
        # более короткое название при равной оценке предпочтительнее («Steam», а не «Steam Support Center»)
        if score > best_score or (score == best_score and best is not None and len(name) < len(best)):
            best, best_score = name, score
    return (best, best_score) if best is not None and best_score >= threshold else None
