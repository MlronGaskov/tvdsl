# HW5. Temporal specifications and model checking

Модель протокола «запрос - ответ» из P09, проверка в NuSMV. Состояния: `idle`, `req`, `ack`, `error`. Начальное состояние - `idle`; `error` недостижимо. Один запрос обрабатывается за раз. В `model.smv` возможно бесконечное ожидание `req`; в `fixed.smv` ответ обязателен на следующем шаге.

## Запуск

Из корня репозитория:

```bash
NuSMV hw05_temporal_mc/model.smv
NuSMV hw05_temporal_mc/fixed.smv
```

Сохранение полных логов:

```bash
NuSMV hw05_temporal_mc/model.smv > hw05_temporal_mc/model.log
NuSMV hw05_temporal_mc/fixed.smv > hw05_temporal_mc/fixed.log
```

## Свойства

| № | Тип | Формула | Смысл |
|---|---|---|---|
| 1 | LTL, безопасность | `G !(state = error)` | Ошибка недостижима |
| 2 | LTL, безопасность | `G (state = ack -> X (state = idle))` | После ответа возврат к ожиданию |
| 3 | LTL, безопасность | `G (state = idle -> X (state = req))` | Из исходного состояния переходим к запросу |
| 4 | LTL, живость | `G (state = req -> F (state = ack))` | Каждый запрос когда-нибудь получает ответ |
| 5 | CTL, живость | `AG (state = req -> AF (state = ack))` | На всех продолжениях после запроса будет ответ |
| 6 | CTL, достижимость | `EF (state = ack)` | Есть путь к ответу |

Результаты и контрпример: [results.md](results.md).
