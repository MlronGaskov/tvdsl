# Funny → JVM: отчёт и демонстрация

## Состав и переиспользование

- **HW1/HW2 (T0):** лексический анализ, парсер Funny, AST и сахар `a[i] = x → a = set(a,i,x)`.
- **HW3 (T0/T1):** таблицы символов, типы выражений, вывод типов `uses`, семантические ошибки с позициями. В `project_jvm/main.py` дополнительно запрещена запись в параметры и выведен тип `int[]` из первой записи `a[i] = x`.
- **HW4 (T1):** TAC-IR, CFG, распространение констант, алгебраические упрощения и DCE; `--opt` включает проход оптимизаций при компиляции.
- **Проект (финал):** `bytecode.py` напрямую формирует JVM `.class`. `FunnyRunner.java` вызывает скомпилированные статические методы через reflection для демонстрации.

## Генерация байт-кода

`const/copy/bin/un` → инструкции `iconst/ldc`, `iload/istore`, `iadd/isub/imul/idiv`, `ineg`, `if_icmp*`; `if/while` → `ifne/goto` с метками. Вызовы функций → `invokestatic`, возврат → `ireturn/areturn`. Для массивов `ImmutableIntArray` используются методы `get`, `with`, `length` и статическая фабрика `of`. Дескриптор массива - `LImmutableIntArray;`. Возврат нескольких `int` упаковывается в `int[]`, распаковка вызывающим кодом - через `iaload`.

Присваивание одного массива другому сохраняет ссылку на неизменяемый объект. При `a[i] = v` вызывается `with`, возвращающий новый объект. Параметр-массив не может быть целью такого присваивания. Возвращаемые и локальные массивы, включая с выведенным типом, изначально пустые.

В рантайме используются стандартные исключения `ArithmeticException` для деления на ноль и `ArrayIndexOutOfBoundsException` для неверного индекса чтения / отрицательного индекса записи.

## Бонус: runtime assert/assume (10 баллов)

`--runtime-asserts` включён: `requires`, `ensures`, `invariant`, `assert`, `assume` генерируют вычисления предиката, при ложном результате выбрасывают `java.lang.AssertionError`. Без флага эти аннотации не вычисляются и не изменяют исполнение. При использовании кванторов `forall/exists` включённая runtime-проверка пока не поддерживается; они разрешены при обычной компиляции и проверяются анализатором типов.

## Демонстрация

Установить JDK и положить официальный `funny-runtime.jar` в `project_jvm/runtime` (команды в README). Запускать из корня `tvdsl`:

```powershell
python -m project_jvm.main project_jvm/tests/fixtures/reverse.funny --class-name Reverse --run --args "[1,2,3,4]" 4
python -m project_jvm.main project_jvm/tests/fixtures/sqrt.funny --class-name Sqrt --run --args 17
python -m project_jvm.main project_jvm/examples/growarray.funny --class-name Growarray --run --call growarray
python -m project_jvm.main project_jvm/examples/tuple.funny --class-name Tuple --run --args 4
python -m project_jvm.main project_jvm/examples/recursion.funny --class-name Recursion --run --args 5
python -m project_jvm.main project_jvm/examples/asserts.funny --class-name Asserts --run --runtime-asserts --args 9
python -m project_jvm.main project_jvm/examples/invalid_param.funny
python -m project_jvm.main project_jvm/examples/divzero.funny --class-name Divzero --run --args 1
python -m unittest discover -s project_jvm/tests -v
```

Ожидаемые результаты: `reverse → [4, 3, 2, 1]`, `sqrt → 4`, `growarray → [42, 0, 0, 17]`, `tuple → 13`, `fact → 120`; `asserts` с флагом - `AssertionError`, запись в параметр - ошибка компиляции, деление на ноль - `ArithmeticException`.

Для инспекции методов класса:

```powershell
javap -classpath project_jvm/build -public Reverse
javap -classpath project_jvm/build -c Reverse
```

## Ограничения

- JVM `int` - 32-битный со стандартным переполнением; верификационные аннотации Funny используют математические целые.
- Несколько возвращаемых значений поддерживаются для `int` (ABI `int[]`); комбинация с `int[]` в кортеже не поддерживается.
- Кванторы остаются статическими аннотациями; runtime-проверка кванторов по флагу не реализована.
- Распределение слотов JVM выполняется без регистровой раскраски, однако анализ графа конфликтов доступен из HW4.
- Принудительная проверка всех возможных входов для контрактов (VC/Z3) не выполняется; это другой бонус.
