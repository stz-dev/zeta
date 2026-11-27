@echo off
rem Build Zeta.exe with PyInstaller into dist\Zeta. Models, plugins, data and config live next to the exe.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --windowed --name Zeta --icon assets\zeta.ico ^
  --add-data "zeta\builtin;zeta\builtin" --add-data "zeta\web\static;zeta\web\static" --add-data "assets;assets" ^
  --collect-all sherpa_onnx --hidden-import sherpa_onnx --hidden-import sounddevice --hidden-import winreg --hidden-import tkinter --hidden-import tkinter.filedialog --hidden-import shlex --hidden-import zeta.phonetic --hidden-import zeta.asr ^
  --hidden-import zeta.winutil --hidden-import ast --hidden-import ctypes --hidden-import ctypes.wintypes --hidden-import operator ^
  --hidden-import webbrowser --hidden-import urllib.parse --hidden-import shutil --hidden-import subprocess --hidden-import datetime ^
  --hidden-import threading --hidden-import keyboard --hidden-import pyttsx3.drivers.sapi5 --hidden-import socket --hidden-import random ^
  --hidden-import secrets --hidden-import string --hidden-import winsound --hidden-import itertools --hidden-import re --hidden-import json ^
  --hidden-import calendar --hidden-import collections --hidden-import mimetypes --hidden-import http.server ^
  --exclude-module faster_whisper --exclude-module torch --exclude-module torchaudio --exclude-module torchvision --exclude-module numba ^
  --exclude-module scipy --exclude-module pandas --exclude-module matplotlib --exclude-module PIL --exclude-module IPython ^
  --exclude-module llvmlite --exclude-module sklearn --exclude-module transformers ^
  zeta_app.py
xcopy /E /I /Y plugins dist\Zeta\plugins >nul
copy /Y config.json dist\Zeta\config.json >nul
echo Done: dist\Zeta\Zeta.exe
