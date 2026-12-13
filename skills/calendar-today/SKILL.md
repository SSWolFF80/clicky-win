---
name: calendar-today
description: Показать расписание пользователя на сегодня/завтра из Outlook; использовать для «что у меня сегодня», «какой следующий созвон», «календарь на завтра».
starter: Покажи мой календарь на сегодня и завтра — встречи, время и места, коротким списком по порядку.
---

# Календарь на сегодня

## Как делать
1. `run_shell` через COM Outlook (нужен установленный и настроенный Outlook). Возьми все элементы календаря и отфильтруй по дате в памяти — это надёжнее строковых фильтров `Find`:
   ```
   powershell -NoProfile -Command "$o=New-Object -ComObject Outlook.Application; $cal=$o.GetNamespace('MAPI').GetDefaultFolder(9); $t=[datetime]::Today; $days=$t.AddDays(2); $out=@(); foreach($i in $cal.Items){ $st=$i.Start; if($st -ge $t -and $st -lt $days){ $out += ('{0:ddd HH:mm}-{1:HH:mm} {2}' -f $st,$i.End,$i.Subject) } }; $out | Sort-Object | Select-Object -First 25"
   ```
2. Команда вернула пусто → на сегодня/завтра встреч нет; так и скажи.
3. `New-Object -ComObject Outlook.Application` падает → Outlook не установлен/не настроен. Честно скажи это и предложи альтернативу (файл `.ics`). Не выдумывай встречи.

## Правила
- Никогда не фантазируй события — только реальные данные из Outlook.
- Время человекочитаемо («14:30–15:00»), группируй «сегодня»/«завтра».
- Один запуск shell за раз; не спамь повторными запросами.
