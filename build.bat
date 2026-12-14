@echo off
rem Build Zeta.exe with PyInstaller into dist\Zeta. Models, plugins, data and config live next to the exe.
cd /d "%~dp0"
rem PyInstaller wipes dist\Zeta: keep the user data (API keys, expenses, memory), settings and own plugins.
for %%D in (data plugins) do if exist dist\Zeta\%%D robocopy dist\Zeta\%%D dist\_keep\%%D /E /XD __pycache__ webprofile >nul
if exist dist\Zeta\config.json (if not exist dist\_keep mkdir dist\_keep) & if exist dist\Zeta\config.json copy /Y dist\Zeta\config.json dist\_keep\config.json >nul
python -m PyInstaller --noconfirm --clean --windowed --name Zeta --icon assets\zeta.ico ^
  --add-data "zeta\builtin;zeta\builtin" --add-data "zeta\web\static;zeta\web\static" --add-data "assets;assets" ^
  --collect-all sherpa_onnx --hidden-import sherpa_onnx --hidden-import sounddevice --hidden-import winreg --hidden-import tkinter --hidden-import tkinter.filedialog --hidden-import shlex --hidden-import zeta.phonetic --hidden-import zeta.asr ^
  --hidden-import zeta.winutil --hidden-import ast --hidden-import ctypes --hidden-import ctypes.wintypes --hidden-import operator ^
  --hidden-import webbrowser --hidden-import urllib.parse --hidden-import shutil --hidden-import subprocess --hidden-import datetime ^
  --hidden-import threading --hidden-import keyboard --hidden-import pyttsx3.drivers.sapi5 --hidden-import socket --hidden-import random ^
  --hidden-import secrets --hidden-import string --hidden-import winsound --hidden-import itertools --hidden-import re --hidden-import json ^
  --hidden-import calendar --hidden-import csv --hidden-import ssl --hidden-import urllib.request --hidden-import urllib.error --hidden-import collections --hidden-import mimetypes --hidden-import http.server ^
  --exclude-module faster_whisper --exclude-module torch --exclude-module torchaudio --exclude-module torchvision --exclude-module numba ^
  --exclude-module scipy --exclude-module pandas --exclude-module matplotlib --exclude-module PIL --exclude-module IPython ^
  --exclude-module llvmlite --exclude-module sklearn --exclude-module transformers ^
  zeta_app.py
xcopy /E /I /Y plugins dist\Zeta\plugins >nul
if not exist dist\Zeta\Zeta.exe (echo Build failed. Your data is saved in dist\_keep & exit /b 1)
if exist dist\_keep\data robocopy dist\_keep\data dist\Zeta\data /E >nul
if exist dist\_keep\plugins robocopy dist\_keep\plugins dist\Zeta\plugins /E /XC /XN /XO >nul
if exist dist\_keep\config.json (copy /Y dist\_keep\config.json dist\Zeta\config.json >nul) else (if exist config.json copy /Y config.json dist\Zeta\config.json >nul)
if exist dist\_keep rmdir /S /Q dist\_keep
echo Done: dist\Zeta\Zeta.exe
