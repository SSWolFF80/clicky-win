"""Есть ли в системе устройство вывода звука — от этого зависит QSoundEffect."""

import sys

from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaDevices

app = QApplication.instance() or QApplication(sys.argv)

outputs = QMediaDevices.audioOutputs()
print(f"устройств вывода: {len(outputs)}")
for device in outputs:
    print(f"   {device.description()!r} — default={device.isDefault()}")

default = QMediaDevices.defaultAudioOutput()
print(f"по умолчанию: {default.description()!r} isNull={default.isNull()}")

print("итог:", "звук возможен" if outputs else "НЕТ устройства вывода — играть некуда")
