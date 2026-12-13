---
name: system-health
description: Быстрая проверка здоровья Windows — свободно на дисках, память, заряд батареи, аптайм; использовать для «проверь систему/диск/память», «не чистить ли диск», «сколько осталось на C».
starter: Проверь здоровье системы: сколько свободно на диске C и других дисках, сколько оперативки свободно, заряд батареи (если это ноутбук) и как давно включён ПК.
---

# Здоровье системы

## Как делать
1. `run_shell` PowerShell (всё штатное, без внешних программ):
   ```
   powershell -NoProfile -Command "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select DeviceID,@{n='FreeGB';e={[math]::Round($_.FreeSpace/1GB,1)}},@{n='TotalGB';e={[math]::Round($_.Size/1GB,1)}}; $os=Get-CimInstance Win32_OperatingSystem; 'RAM свободно: '+[math]::Round($os.FreePhysicalMemory/1MB,1)+' ГБ из '+[math]::Round($os.TotalVisibleMemorySize/1MB,1)+' ГБ'; 'Аптайм: '+((Get-Date)-$os.LastBootUpTime); $b=Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue; if($b){'Батарея: '+$b.EstimatedChargeRemaining+'% ('+$b.BatteryStatus+')'}else{'Батареи нет (десктоп)'}"
   ```
2. Если на диске C свободно < 10 ГБ (или < 10%) — отметь это и предложи скилл folder-report, чтобы найти, что почистить.
3. Батарея есть только на ноутбуке; на десктопе `Win32_Battery` пуст — так и скажи.

## Правила
- Числа — только реальные из вывода команды; ничего не округляй в выгодную сторону.
- Не чисти и не удаляй ничего сам — только диагностика; чистка по отдельному запросу.
- Если команда падает (редкая Windows/права), покажи что удалось и честно назови, что не прочиталось.
